#!/usr/bin/env python3
"""
小龙虾网络 V5.0 事件总线
基于DeepSeek超级Agent底座的事件驱动架构

核心职责：
1. 事件发布/订阅（Pub/Sub）
2. 事件路由与过滤
3. 事件持久化（重放能力）
4. 事件优先级与队列管理
5. 跨节点事件传播
"""

import json
import time
import threading
import queue
import sqlite3
from typing import Dict, List, Optional, Callable, Any, Set
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from collections import defaultdict
import uuid


class EventType(Enum):
    """事件类型"""
    # 任务事件
    TASK_CREATED = "task.created"
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    TASK_TIMEOUT = "task.timeout"
    TASK_CANCELLED = "task.cancelled"
    
    # Worker事件
    WORKER_REGISTERED = "worker.registered"
    WORKER_ONLINE = "worker.online"
    WORKER_OFFLINE = "worker.offline"
    WORKER_HEALTHY = "worker.healthy"
    WORKER_UNHEALTHY = "worker.unhealthy"
    WORKER_CAPACITY_CHANGED = "worker.capacity_changed"
    
    # Watchdog事件
    WATCHDOG_NUDGE = "watchdog.nudge"
    WATCHDOG_RESTART = "watchdog.restart"
    WATCHDOG_ESCALATE = "watchdog.escalate"
    
    # 系统事件
    SYSTEM_START = "system.start"
    SYSTEM_STOP = "system.stop"
    SYSTEM_ERROR = "system.error"
    
    # 自定义事件
    CUSTOM = "custom"


class EventPriority(Enum):
    """事件优先级"""
    LOW = 0
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


@dataclass
class Event:
    """事件定义"""
    event_id: str
    event_type: EventType
    source: str  # 事件来源（worker_id或系统组件）
    priority: EventPriority = EventPriority.NORMAL
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    correlation_id: Optional[str] = None  # 关联ID（用于追踪事件链）
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        return {
            'event_id': self.event_id,
            'event_type': self.event_type.value,
            'source': self.source,
            'priority': self.priority.value,
            'payload': self.payload,
            'timestamp': self.timestamp,
            'correlation_id': self.correlation_id,
            'metadata': self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'Event':
        return cls(
            event_id=data['event_id'],
            event_type=EventType(data['event_type']),
            source=data['source'],
            priority=EventPriority(data.get('priority', 1)),
            payload=data.get('payload', {}),
            timestamp=data.get('timestamp', time.time()),
            correlation_id=data.get('correlation_id'),
            metadata=data.get('metadata', {})
        )


@dataclass
class Subscription:
    """订阅定义"""
    subscription_id: str
    subscriber_id: str
    event_types: List[EventType]  # 订阅的事件类型
    callback: Callable[[Event], None]
    filter_fn: Optional[Callable[[Event], bool]] = None  # 事件过滤函数
    priority: EventPriority = EventPriority.NORMAL
    created_at: float = field(default_factory=time.time)
    
    def matches(self, event: Event) -> bool:
        """检查事件是否匹配订阅"""
        # 检查事件类型
        if event.event_type not in self.event_types:
            return False
        
        # 应用过滤函数
        if self.filter_fn and not self.filter_fn(event):
            return False
        
        return True


class EventStore:
    """
    事件存储（持久化）
    
    支持：
    1. 事件持久化到SQLite
    2. 事件查询与重放
    3. 事件过期清理
    """
    
    def __init__(self, db_path: str = "/tmp/event_store.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()
    
    def _init_db(self):
        """初始化数据库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    correlation_id TEXT,
                    metadata TEXT
                )
            """)
            
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_event_type ON events(event_type)
            """)
            
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_timestamp ON events(timestamp)
            """)
            
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_source ON events(source)
            """)
    
    def store(self, event: Event):
        """存储事件"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO events 
                    (event_id, event_type, source, priority, payload, timestamp, correlation_id, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event.event_id,
                    event.event_type.value,
                    event.source,
                    event.priority.value,
                    json.dumps(event.payload),
                    event.timestamp,
                    event.correlation_id,
                    json.dumps(event.metadata)
                ))
    
    def query(
        self,
        event_types: Optional[List[EventType]] = None,
        source: Optional[str] = None,
        since: Optional[float] = None,
        limit: int = 100
    ) -> List[Event]:
        """查询事件"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                query = "SELECT * FROM events WHERE 1=1"
                params = []
                
                if event_types:
                    placeholders = ','.join('?' * len(event_types))
                    query += f" AND event_type IN ({placeholders})"
                    params.extend([et.value for et in event_types])
                
                if source:
                    query += " AND source = ?"
                    params.append(source)
                
                if since:
                    query += " AND timestamp >= ?"
                    params.append(since)
                
                query += " ORDER BY timestamp DESC LIMIT ?"
                params.append(limit)
                
                rows = conn.execute(query, params).fetchall()
                
                events = []
                for row in rows:
                    event = Event(
                        event_id=row[0],
                        event_type=EventType(row[1]),
                        source=row[2],
                        priority=EventPriority(row[3]),
                        payload=json.loads(row[4]),
                        timestamp=row[5],
                        correlation_id=row[6],
                        metadata=json.loads(row[7]) if row[7] else {}
                    )
                    events.append(event)
                
                return events
    
    def cleanup(self, older_than: float):
        """清理过期事件"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("DELETE FROM events WHERE timestamp < ?", (older_than,))


class EventBus:
    """
    事件总线
    
    核心功能：
    1. 事件发布（Publish）
    2. 事件订阅（Subscribe）
    3. 事件路由与分发
    4. 事件持久化
    5. 事件重放
    """
    
    def __init__(self, persist_events: bool = True, db_path: str = "/tmp/event_store.db"):
        self.persist_events = persist_events
        self.event_store = EventStore(db_path) if persist_events else None
        
        # 订阅列表
        self.subscriptions: List[Subscription] = []
        self.lock = threading.Lock()
        
        # 事件队列（按优先级）
        self.event_queues: Dict[EventPriority, queue.Queue] = {
            priority: queue.PriorityQueue()
            for priority in EventPriority
        }
        
        # 处理线程
        self.running = False
        self.processor_thread: Optional[threading.Thread] = None
        
        # 统计
        self.stats = {
            'published': 0,
            'delivered': 0,
            'failed': 0
        }
        
        print(f"[EventBus] 初始化完成")
        print(f"  持久化: {'启用' if persist_events else '禁用'}")
    
    def publish(self, event: Event):
        """发布事件"""
        # 持久化
        if self.event_store:
            self.event_store.store(event)
        
        # 加入队列
        self.event_queues[event.priority].put((-event.timestamp, event))
        
        with self.lock:
            self.stats['published'] += 1
        
        print(f"[EventBus] 发布事件: {event.event_type.value}")
        print(f"  来源: {event.source}")
        print(f"  优先级: {event.priority.name}")
    
    def subscribe(
        self,
        subscriber_id: str,
        event_types: List[EventType],
        callback: Callable[[Event], None],
        filter_fn: Optional[Callable[[Event], bool]] = None,
        priority: EventPriority = EventPriority.NORMAL
    ) -> str:
        """订阅事件"""
        subscription_id = str(uuid.uuid4())
        
        subscription = Subscription(
            subscription_id=subscription_id,
            subscriber_id=subscriber_id,
            event_types=event_types,
            callback=callback,
            filter_fn=filter_fn,
            priority=priority
        )
        
        with self.lock:
            self.subscriptions.append(subscription)
        
        print(f"[EventBus] 新订阅: {subscriber_id}")
        print(f"  事件类型: {[et.value for et in event_types]}")
        
        return subscription_id
    
    def unsubscribe(self, subscription_id: str):
        """取消订阅"""
        with self.lock:
            self.subscriptions = [
                s for s in self.subscriptions
                if s.subscription_id != subscription_id
            ]
        
        print(f"[EventBus] 取消订阅: {subscription_id}")
    
    def _process_events(self):
        """处理事件队列"""
        while self.running:
            # 按优先级处理（CRITICAL > HIGH > NORMAL > LOW）
            for priority in reversed(list(EventPriority)):
                try:
                    _, event = self.event_queues[priority].get_nowait()
                    self._dispatch_event(event)
                except queue.Empty:
                    pass
            
            time.sleep(0.01)  # 避免CPU空转
    
    def _dispatch_event(self, event: Event):
        """分发事件到订阅者"""
        with self.lock:
            matching_subs = [
                sub for sub in self.subscriptions
                if sub.matches(event)
            ]
        
        for sub in matching_subs:
            try:
                sub.callback(event)
                with self.lock:
                    self.stats['delivered'] += 1
            except Exception as e:
                print(f"[EventBus] 事件分发失败: {e}")
                with self.lock:
                    self.stats['failed'] += 1
    
    def start(self):
        """启动事件处理"""
        if self.running:
            return
        
        self.running = True
        self.processor_thread = threading.Thread(target=self._process_events, daemon=True)
        self.processor_thread.start()
        
        print(f"[EventBus] 启动事件处理")
    
    def stop(self):
        """停止事件处理"""
        self.running = False
        if self.processor_thread:
            self.processor_thread.join(timeout=5)
        
        print(f"[EventBus] 停止事件处理")
    
    def replay(
        self,
        event_types: Optional[List[EventType]] = None,
        since: Optional[float] = None,
        limit: int = 100
    ) -> List[Event]:
        """重放历史事件"""
        if not self.event_store:
            return []
        
        return self.event_store.query(
            event_types=event_types,
            since=since,
            limit=limit
        )
    
    def get_status(self) -> Dict:
        """获取状态"""
        with self.lock:
            return {
                'running': self.running,
                'subscriptions': len(self.subscriptions),
                'stats': self.stats.copy(),
                'queue_sizes': {
                    priority.name: q.qsize()
                    for priority, q in self.event_queues.items()
                }
            }


# 便捷函数
def create_task_event(task_id: str, status: str, source: str, **kwargs) -> Event:
    """创建任务事件"""
    event_type_map = {
        'created': EventType.TASK_CREATED,
        'started': EventType.TASK_STARTED,
        'completed': EventType.TASK_COMPLETED,
        'failed': EventType.TASK_FAILED,
        'timeout': EventType.TASK_TIMEOUT,
        'cancelled': EventType.TASK_CANCELLED
    }
    
    return Event(
        event_id=str(uuid.uuid4()),
        event_type=event_type_map.get(status, EventType.CUSTOM),
        source=source,
        payload={'task_id': task_id, **kwargs}
    )


def create_worker_event(worker_id: str, status: str, **kwargs) -> Event:
    """创建Worker事件"""
    event_type_map = {
        'registered': EventType.WORKER_REGISTERED,
        'online': EventType.WORKER_ONLINE,
        'offline': EventType.WORKER_OFFLINE,
        'healthy': EventType.WORKER_HEALTHY,
        'unhealthy': EventType.WORKER_UNHEALTHY
    }
    
    return Event(
        event_id=str(uuid.uuid4()),
        event_type=event_type_map.get(status, EventType.CUSTOM),
        source=worker_id,
        payload={'worker_id': worker_id, **kwargs}
    )


if __name__ == "__main__":
    # 演示
    print("=" * 60)
    print("🚌 V5.0 事件总线演示")
    print("=" * 60)
    
    # 创建事件总线
    bus = EventBus(persist_events=True)
    
    # 订阅事件
    def on_task_event(event: Event):
        print(f"  📬 收到任务事件: {event.event_type.value}")
        print(f"     任务ID: {event.payload.get('task_id')}")
    
    def on_worker_event(event: Event):
        print(f"  📬 收到Worker事件: {event.event_type.value}")
        print(f"     Worker: {event.payload.get('worker_id')}")
    
    bus.subscribe('monitor', [EventType.TASK_COMPLETED, EventType.TASK_FAILED], on_task_event)
    bus.subscribe('dashboard', [EventType.WORKER_ONLINE, EventType.WORKER_OFFLINE], on_worker_event)
    
    # 启动
    bus.start()
    
    # 发布事件
    bus.publish(create_task_event('task_001', 'completed', 'zhugexia', result='success'))
    bus.publish(create_worker_event('student_a', 'online', capabilities=['data-analysis']))
    bus.publish(create_task_event('task_002', 'failed', 'zhugexia', error='timeout'))
    
    time.sleep(1)
    
    # 查看状态
    status = bus.get_status()
    print(f"\n📊 事件总线状态:")
    print(f"   已发布: {status['stats']['published']}")
    print(f"   已分发: {status['stats']['delivered']}")
    print(f"   订阅数: {status['subscriptions']}")
    
    # 重放历史
    print(f"\n🔄 重放历史事件:")
    history = bus.replay(limit=5)
    for event in history:
        print(f"   {event.event_type.value} @ {event.source}")
    
    # 停止
    bus.stop()
    
    print("\n" + "=" * 60)
    print("✅ 事件总线演示完成")
    print("=" * 60)
