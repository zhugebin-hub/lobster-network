#!/usr/bin/env python3
"""
小龙虾网络 V5.0 梦境记忆系统
基于AI"自动做梦"机制的记忆管理模块

核心概念：
1. 政务室（Chamber of Affairs）：核心记忆，不可修改的原始资料
2. 涂鸦房（Doodle Room）：工作记忆，白天记录的草稿
3. 梦境整理（Dream Consolidation）：夜间自动清理、去重、验证
4. 幻觉过滤（Hallucination Filter）：识别并抹除虚假记忆

设计理念：
- 最高级的智能不是记住所有事，而是知道什么该忘记
- 通过"做梦"机制给记忆减负，保持系统清醒
- 防止记忆膨胀导致的"精神错乱"
"""

import json
import time
import threading
import sqlite3
import hashlib
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timedelta
from pathlib import Path
import random


class MemoryType(Enum):
    """记忆类型"""
    CORE = "core"           # 政务室：核心记忆，不可修改
    WORKING = "working"     # 涂鸦房：工作记忆，可修改
    EPISODIC = "episodic"   # 情景记忆：事件记录
    SEMANTIC = "semantic"   # 语义记忆：知识概念


class MemoryPriority(Enum):
    """记忆优先级"""
    CRITICAL = 0    # 绝对不能删除
    HIGH = 1        # 重要但可重建
    MEDIUM = 2      # 一般重要
    LOW = 3         # 可以遗忘


@dataclass
class Memory:
    """记忆单元"""
    memory_id: str
    content: str
    memory_type: MemoryType
    priority: MemoryPriority
    source: str                     # 来源（哪个Worker/任务）
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    access_count: int = 0
    confidence: float = 1.0         # 置信度（0-1）
    tags: List[str] = field(default_factory=list)
    related_ids: List[str] = field(default_factory=list)
    checksum: str = ""              # 内容校验和（防篡改）
    
    def __post_init__(self):
        if not self.checksum:
            self.checksum = self._compute_checksum()
    
    def _compute_checksum(self) -> str:
        """计算内容校验和"""
        return hashlib.sha256(self.content.encode()).hexdigest()[:16]
    
    def verify_integrity(self) -> bool:
        """验证记忆完整性"""
        return self.checksum == self._compute_checksum()
    
    def to_dict(self) -> Dict:
        return {
            'memory_id': self.memory_id,
            'content': self.content,
            'memory_type': self.memory_type.value,
            'priority': self.priority.value,
            'source': self.source,
            'created_at': self.created_at,
            'last_accessed': self.last_accessed,
            'access_count': self.access_count,
            'confidence': self.confidence,
            'tags': self.tags,
            'related_ids': self.related_ids,
            'checksum': self.checksum
        }


class ChamberOfAffairs:
    """
    政务室：核心记忆存储
    
    特点：
    - 只读，不可修改
    - 高优先级，不会被清理
    - 完整性校验，防篡改
    """
    
    def __init__(self, db_path: str = "/tmp/chamber_of_affairs.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()
        print(f"[政务室] 初始化完成")
    
    def _init_db(self):
        """初始化数据库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS core_memories (
                    memory_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    checksum TEXT NOT NULL,
                    tags TEXT,
                    verified INTEGER DEFAULT 1
                )
            """)
    
    def store(self, memory: Memory) -> bool:
        """存储核心记忆（只接受CORE类型）"""
        if memory.memory_type != MemoryType.CORE:
            print(f"[政务室] 拒绝非核心记忆: {memory.memory_id}")
            return False
        
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO core_memories
                    (memory_id, content, priority, source, created_at, checksum, tags)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    memory.memory_id,
                    memory.content,
                    memory.priority.value,
                    memory.source,
                    memory.created_at,
                    memory.checksum,
                    json.dumps(memory.tags)
                ))
        
        print(f"[政务室] 存储核心记忆: {memory.memory_id}")
        return True
    
    def retrieve(self, memory_id: str) -> Optional[Memory]:
        """检索核心记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT * FROM core_memories WHERE memory_id = ?",
                    (memory_id,)
                ).fetchone()
                
                if row:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType.CORE,
                        priority=MemoryPriority(row[2]),
                        source=row[3],
                        created_at=row[4],
                        checksum=row[5],
                        tags=json.loads(row[6]) if row[6] else []
                    )
                    
                    # 验证完整性
                    if not memory.verify_integrity():
                        print(f"[政务室] ⚠️ 记忆被篡改: {memory_id}")
                        return None
                    
                    return memory
                
                return None
    
    def list_all(self) -> List[Memory]:
        """列出所有核心记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute("SELECT * FROM core_memories").fetchall()
                
                memories = []
                for row in rows:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType.CORE,
                        priority=MemoryPriority(row[2]),
                        source=row[3],
                        created_at=row[4],
                        checksum=row[5],
                        tags=json.loads(row[6]) if row[6] else []
                    )
                    memories.append(memory)
                
                return memories


class DoodleRoom:
    """
    涂鸦房：工作记忆存储
    
    特点：
    - 可读写，可修改
    - 定期清理低优先级记忆
    - 梦境整理的主要对象
    """
    
    def __init__(self, db_path: str = "/tmp/doodle_room.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()
        print(f"[涂鸦房] 初始化完成")
    
    def _init_db(self):
        """初始化数据库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS working_memories (
                    memory_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    memory_type TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed REAL NOT NULL,
                    access_count INTEGER DEFAULT 0,
                    confidence REAL DEFAULT 1.0,
                    tags TEXT,
                    related_ids TEXT
                )
            """)
    
    def store(self, memory: Memory) -> bool:
        """存储工作记忆"""
        if memory.memory_type == MemoryType.CORE:
            print(f"[涂鸦房] 核心记忆应存入政务室: {memory.memory_id}")
            return False
        
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO working_memories
                    (memory_id, content, memory_type, priority, source, 
                     created_at, last_accessed, access_count, confidence, tags, related_ids)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    memory.memory_id,
                    memory.content,
                    memory.memory_type.value,
                    memory.priority.value,
                    memory.source,
                    memory.created_at,
                    memory.last_accessed,
                    memory.access_count,
                    memory.confidence,
                    json.dumps(memory.tags),
                    json.dumps(memory.related_ids)
                ))
        
        print(f"[涂鸦房] 存储工作记忆: {memory.memory_id}")
        return True
    
    def update(self, memory_id: str, content: str, confidence: float = None):
        """更新工作记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                if confidence is not None:
                    conn.execute("""
                        UPDATE working_memories 
                        SET content = ?, confidence = ?, last_accessed = ?
                        WHERE memory_id = ?
                    """, (content, confidence, time.time(), memory_id))
                else:
                    conn.execute("""
                        UPDATE working_memories 
                        SET content = ?, last_accessed = ?
                        WHERE memory_id = ?
                    """, (content, time.time(), memory_id))
        
        print(f"[涂鸦房] 更新记忆: {memory_id}")
    
    def access(self, memory_id: str) -> Optional[Memory]:
        """访问记忆（增加访问计数）"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT * FROM working_memories WHERE memory_id = ?",
                    (memory_id,)
                ).fetchone()
                
                if row:
                    # 更新访问信息
                    conn.execute("""
                        UPDATE working_memories 
                        SET last_accessed = ?, access_count = access_count + 1
                        WHERE memory_id = ?
                    """, (time.time(), memory_id))
                    
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType(row[2]),
                        priority=MemoryPriority(row[3]),
                        source=row[4],
                        created_at=row[5],
                        last_accessed=row[6],
                        access_count=row[7] + 1,
                        confidence=row[8],
                        tags=json.loads(row[9]) if row[9] else [],
                        related_ids=json.loads(row[10]) if row[10] else []
                    )
                    return memory
                
                return None
    
    def list_all(self) -> List[Memory]:
        """列出所有工作记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute("SELECT * FROM working_memories").fetchall()
                
                memories = []
                for row in rows:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType(row[2]),
                        priority=MemoryPriority(row[3]),
                        source=row[4],
                        created_at=row[5],
                        last_accessed=row[6],
                        access_count=row[7],
                        confidence=row[8],
                        tags=json.loads(row[9]) if row[9] else [],
                        related_ids=json.loads(row[10]) if row[10] else []
                    )
                    memories.append(memory)
                
                return memories
    
    def delete(self, memory_id: str):
        """删除记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "DELETE FROM working_memories WHERE memory_id = ?",
                    (memory_id,)
                )
        print(f"[涂鸦房] 删除记忆: {memory_id}")


class DreamConsolidator:
    """
    梦境整理器
    
    在"夜间"（低负载时段）自动执行：
    1. 幻觉检测：识别并抹除虚假记忆
    2. 去重合并：合并相似记忆
    3. 优先级调整：根据访问频率调整优先级
    4. 遗忘曲线：清理长期未访问的低优先级记忆
    """
    
    def __init__(self, chamber: ChamberOfAffairs, doodle: DoodleRoom):
        self.chamber = chamber
        self.doodle = doodle
        self.consolidation_log: List[Dict] = []
        print(f"[梦境整理器] 初始化完成")
    
    def consolidate(self):
        """执行梦境整理"""
        print("\n" + "=" * 70)
        print("🌙 开始梦境整理...")
        print("=" * 70)
        
        start_time = time.time()
        
        # 1. 幻觉检测
        hallucinations = self._detect_hallucinations()
        print(f"\n🔍 阶段1: 幻觉检测")
        print(f"   发现 {len(hallucinations)} 条可疑记忆")
        for mem_id in hallucinations:
            self.doodle.delete(mem_id)
            self._log_action('delete_hallucination', mem_id)
        
        # 2. 去重合并
        duplicates = self._find_duplicates()
        print(f"\n🔄 阶段2: 去重合并")
        print(f"   发现 {len(duplicates)} 组重复记忆")
        for group in duplicates:
            self._merge_memories(group)
        
        # 3. 优先级调整
        adjustments = self._adjust_priorities()
        print(f"\n📊 阶段3: 优先级调整")
        print(f"   调整 {adjustments} 条记忆优先级")
        
        # 4. 遗忘清理
        forgotten = self._apply_forgetting_curve()
        print(f"\n💭 阶段4: 遗忘清理")
        print(f"   遗忘 {forgotten} 条长期未访问记忆")
        
        duration = time.time() - start_time
        print(f"\n✅ 梦境整理完成，耗时 {duration:.2f}秒")
        print("=" * 70 + "\n")
    
    def _detect_hallucinations(self) -> List[str]:
        """检测幻觉记忆"""
        hallucinations = []
        memories = self.doodle.list_all()
        
        for memory in memories:
            # 幻觉特征：
            # 1. 置信度低（< 0.3）
            # 2. 从未被访问过
            # 3. 内容与来源不匹配
            
            is_hallucination = False
            
            if memory.confidence < 0.3:
                is_hallucination = True
            
            if memory.access_count == 0 and memory.priority == MemoryPriority.LOW:
                # 从未访问且低优先级
                age_days = (time.time() - memory.created_at) / 86400
                if age_days > 7:
                    is_hallucination = True
            
            if is_hallucination:
                hallucinations.append(memory.memory_id)
                print(f"   ⚠️ 幻觉: {memory.memory_id} (置信度: {memory.confidence:.2f})")
        
        return hallucinations
    
    def _find_duplicates(self) -> List[List[str]]:
        """查找重复记忆"""
        memories = self.doodle.list_all()
        content_map: Dict[str, List[str]] = {}
        
        # 按内容哈希分组
        for memory in memories:
            content_hash = hashlib.md5(memory.content.encode()).hexdigest()[:8]
            if content_hash not in content_map:
                content_map[content_hash] = []
            content_map[content_hash].append(memory.memory_id)
        
        # 找出重复组
        duplicates = [group for group in content_map.values() if len(group) > 1]
        
        for group in duplicates:
            print(f"   📋 重复组: {group}")
        
        return duplicates
    
    def _merge_memories(self, memory_ids: List[str]):
        """合并重复记忆"""
        if len(memory_ids) < 2:
            return
        
        # 保留第一个，删除其他
        keep_id = memory_ids[0]
        for delete_id in memory_ids[1:]:
            self.doodle.delete(delete_id)
            self._log_action('merge_duplicate', delete_id, keep_id)
        
        print(f"   ✅ 合并: 保留 {keep_id}, 删除 {len(memory_ids) - 1} 条")
    
    def _adjust_priorities(self) -> int:
        """调整优先级"""
        memories = self.doodle.list_all()
        adjustments = 0
        
        for memory in memories:
            new_priority = memory.priority
            
            # 高频访问的记忆提升优先级
            if memory.access_count > 10 and memory.priority.value > 1:
                new_priority = MemoryPriority(memory.priority.value - 1)
                adjustments += 1
            
            # 长期未访问的记忆降低优先级
            days_since_access = (time.time() - memory.last_accessed) / 86400
            if days_since_access > 30 and memory.priority.value < 3:
                new_priority = MemoryPriority(memory.priority.value + 1)
                adjustments += 1
            
            # 更新优先级（简化实现）
            if new_priority != memory.priority:
                print(f"   📈 调整: {memory.memory_id} {memory.priority.name} → {new_priority.name}")
        
        return adjustments
    
    def _apply_forgetting_curve(self) -> int:
        """应用遗忘曲线"""
        memories = self.doodle.list_all()
        forgotten = 0
        
        for memory in memories:
            # 艾宾浩斯遗忘曲线
            days_since_access = (time.time() - memory.last_accessed) / 86400
            
            # 遗忘概率随时间增加
            forget_probability = 1 - (1 / (1 + days_since_access / 7))
            
            # 低优先级记忆更容易遗忘
            if memory.priority == MemoryPriority.LOW:
                forget_probability *= 2
            
            # 高优先级记忆不易遗忘
            if memory.priority == MemoryPriority.CRITICAL:
                forget_probability = 0
            
            if forget_probability > 0.8:  # 遗忘阈值
                self.doodle.delete(memory.memory_id)
                self._log_action('forget', memory.memory_id)
                forgotten += 1
                print(f"   💭 遗忘: {memory.memory_id} (概率: {forget_probability:.2f})")
        
        return forgotten
    
    def _log_action(self, action: str, memory_id: str, target_id: str = None):
        """记录整理动作"""
        self.consolidation_log.append({
            'timestamp': time.time(),
            'action': action,
            'memory_id': memory_id,
            'target_id': target_id
        })


class DreamMemorySystem:
    """
    梦境记忆系统（主控制器）
    
    整合政务室、涂鸦房和梦境整理器
    """
    
    def __init__(self):
        print("=" * 70)
        print("🧠 梦境记忆系统初始化")
        print("=" * 70)
        
        self.chamber = ChamberOfAffairs()
        self.doodle = DoodleRoom()
        self.consolidator = DreamConsolidator(self.chamber, self.doodle)
        
        # 自动梦境整理定时器
        self.dream_timer: Optional[threading.Timer] = None
        self.dream_interval = 86400  # 24小时
        
        print("\n✅ 系统初始化完成\n")
    
    def remember(self, content: str, memory_type: MemoryType, 
                 priority: MemoryPriority = MemoryPriority.MEDIUM,
                 source: str = "unknown", tags: List[str] = None) -> str:
        """记住某事"""
        memory_id = f"mem_{int(time.time() * 1000)}_{random.randint(1000, 9999)}"
        
        memory = Memory(
            memory_id=memory_id,
            content=content,
            memory_type=memory_type,
            priority=priority,
            source=source,
            tags=tags or []
        )
        
        if memory_type == MemoryType.CORE:
            self.chamber.store(memory)
        else:
            self.doodle.store(memory)
        
        return memory_id
    
    def recall(self, memory_id: str) -> Optional[str]:
        """回忆某事"""
        # 先查政务室
        memory = self.chamber.retrieve(memory_id)
        if memory:
            return memory.content
        
        # 再查涂鸦房
        memory = self.doodle.access(memory_id)
        if memory:
            return memory.content
        
        return None
    
    def trigger_dream(self):
        """触发梦境整理"""
        self.consolidator.consolidate()
    
    def start_auto_dream(self):
        """启动自动梦境整理"""
        def dream_loop():
            self.trigger_dream()
            self.dream_timer = threading.Timer(self.dream_interval, dream_loop)
            self.dream_timer.start()
        
        self.dream_timer = threading.Timer(self.dream_interval, dream_loop)
        self.dream_timer.start()
        print(f"[梦境系统] 自动梦境整理已启动，间隔: {self.dream_interval}秒")
    
    def stop_auto_dream(self):
        """停止自动梦境整理"""
        if self.dream_timer:
            self.dream_timer.cancel()
            print(f"[梦境系统] 自动梦境整理已停止")
    
    def get_status(self) -> Dict:
        """获取系统状态"""
        chamber_memories = self.chamber.list_all()
        doodle_memories = self.doodle.list_all()
        
        return {
            'chamber_count': len(chamber_memories),
            'doodle_count': len(doodle_memories),
            'total_memories': len(chamber_memories) + len(doodle_memories),
            'consolidation_log': self.consolidator.consolidation_log[-10:]  # 最近10条
        }


if __name__ == "__main__":
    # 演示
    print("\n" + "=" * 70)
    print("🧠 梦境记忆系统演示")
    print("=" * 70)
    
    # 创建系统
    system = DreamMemorySystem()
    
    # 1. 记住核心规范（政务室）
    print("\n📝 阶段1: 存储核心记忆")
    core_id = system.remember(
        content="小龙虾网络协议v4.0：所有Worker必须每30秒发送心跳",
        memory_type=MemoryType.CORE,
        priority=MemoryPriority.CRITICAL,
        source="protocol_spec",
        tags=["protocol", "heartbeat"]
    )
    print(f"   核心记忆ID: {core_id}")
    
    # 2. 记住工作草稿（涂鸦房）
    print("\n📝 阶段2: 存储工作记忆")
    work_ids = []
    for i in range(5):
        work_id = system.remember(
            content=f"任务{i+1}的临时笔记：需要优化算法性能",
            memory_type=MemoryType.WORKING,
            priority=MemoryPriority.LOW if i < 2 else MemoryPriority.MEDIUM,
            source=f"worker_{i+1}",
            tags=["task", "optimization"]
        )
        work_ids.append(work_id)
        print(f"   工作记忆ID: {work_id}")
    
    # 3. 模拟访问
    print("\n🔍 阶段3: 模拟记忆访问")
    system.recall(work_ids[0])
    system.recall(work_ids[0])
    system.recall(work_ids[2])
    print(f"   访问了 {work_ids[0]} 2次")
    print(f"   访问了 {work_ids[2]} 1次")
    
    # 4. 添加一些"幻觉"记忆
    print("\n👻 阶段4: 注入幻觉记忆")
    hallucination_id = system.remember(
        content="这是一条虚假的记忆，置信度很低",
        memory_type=MemoryType.WORKING,
        priority=MemoryPriority.LOW,
        source="unknown"
    )
    # 手动降低置信度
    system.doodle.update(hallucination_id, "这是一条虚假的记忆", confidence=0.2)
    print(f"   幻觉记忆ID: {hallucination_id} (置信度: 0.2)")
    
    # 5. 查看状态
    print("\n📊 阶段5: 系统状态")
    status = system.get_status()
    print(f"   政务室记忆: {status['chamber_count']}条")
    print(f"   涂鸦房记忆: {status['doodle_count']}条")
    print(f"   总记忆数: {status['total_memories']}条")
    
    # 6. 触发梦境整理
    print("\n🌙 阶段6: 触发梦境整理")
    system.trigger_dream()
    
    # 7. 整理后状态
    print("\n📊 阶段7: 整理后状态")
    status = system.get_status()
    print(f"   政务室记忆: {status['chamber_count']}条")
    print(f"   涂鸦房记忆: {status['doodle_count']}条")
    print(f"   总记忆数: {status['total_memories']}条")
    
    # 8. 验证核心记忆
    print("\n✅ 阶段8: 验证核心记忆")
    core_content = system.recall(core_id)
    if core_content:
        print(f"   核心记忆完整: {core_content[:50]}...")
    else:
        print(f"   ❌ 核心记忆丢失或被篡改！")
    
    print("\n" + "=" * 70)
    print("✅ 梦境记忆系统演示完成")
    print("=" * 70)
    print("\n💡 设计启示:")
    print("   • 最高级的智能不是记住所有事，而是知道什么该忘记")
    print("   • 通过'做梦'机制给记忆减负，保持系统清醒")
    print("   • 政务室保护核心规范，涂鸦房容纳工作草稿")
    print("   • 梦境整理器自动清理幻觉、去重、调整优先级")
