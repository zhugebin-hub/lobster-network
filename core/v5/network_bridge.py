#!/usr/bin/env python3
"""
小龙虾网络 V5.0 网络桥接器
将V5.0核心模块与现有小龙虾网络架构对接

功能：
1. 将V5.0 Router暴露为HTTP API
2. 与现有Hub通信（注册/心跳/任务）
3. 跨节点Worker发现
4. 事件转发到现有监控系统
"""

import json
import time
import threading
import requests
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from router_engine import RouterEngine, SubTask, Worker, CompositeTask, TaskStatus
from worker_executor import WorkerExecutor, WorkerConfig, TaskExecution
from watchdog import WatchdogEngine, WatchdogConfig
from event_bus import EventBus, EventType, Event


@dataclass
class NetworkConfig:
    """网络配置"""
    hub_url: str = "http://localhost:8080"
    node_id: str = "v5_router"
    node_name: str = "V5 Router"
    api_port: int = 9000
    heartbeat_interval: int = 30


class NetworkBridge:
    """
    网络桥接器
    
    将V5.0模块接入现有小龙虾网络
    """
    
    def __init__(self, config: NetworkConfig):
        self.config = config
        self.session = requests.Session()
        
        # V5.0核心组件
        self.router = RouterEngine()
        self.event_bus = EventBus(persist_events=True)
        self.watchdog = None
        
        # 网络状态
        self.registered = False
        self.last_heartbeat = 0
        
        # API服务器
        self.api_server = None
        
        print(f"[NetworkBridge] 初始化")
        print(f"  Hub: {config.hub_url}")
        print(f"  Node: {config.node_name} ({config.node_id})")
    
    def register_with_hub(self) -> bool:
        """向Hub注册"""
        try:
            payload = {
                'node_id': self.config.node_id,
                'node_name': self.config.node_name,
                'node_type': 'v5_router',
                'capabilities': ['task-routing', 'worker-management', 'watchdog'],
                'api_endpoint': f"http://localhost:{self.config.api_port}",
                'timestamp': time.time()
            }
            
            response = self.session.post(
                f"{self.config.hub_url}/api/register",
                json=payload,
                timeout=10
            )
            
            if response.status_code == 200:
                self.registered = True
                print(f"[NetworkBridge] ✅ 注册成功")
                return True
            else:
                print(f"[NetworkBridge] ❌ 注册失败: {response.status_code}")
                return False
                
        except Exception as e:
            print(f"[NetworkBridge] ❌ 注册异常: {e}")
            return False
    
    def send_heartbeat(self) -> bool:
        """发送心跳"""
        if not self.registered:
            return False
        
        try:
            status = self.router.get_status()
            
            payload = {
                'node_id': self.config.node_id,
                'timestamp': time.time(),
                'status': {
                    'workers': len(status.get('workers', {})),
                    'tasks': len(status.get('tasks', {})),
                    'active_tasks': sum(
                        1 for t in status.get('tasks', {}).values()
                        if t.get('status') == 'running'
                    )
                }
            }
            
            response = self.session.post(
                f"{self.config.hub_url}/api/heartbeat",
                json=payload,
                timeout=5
            )
            
            self.last_heartbeat = time.time()
            return response.status_code == 200
            
        except Exception as e:
            print(f"[NetworkBridge] 心跳失败: {e}")
            return False
    
    def discover_workers(self) -> List[Dict]:
        """发现网络中的Worker"""
        try:
            response = self.session.get(
                f"{self.config.hub_url}/api/workers",
                timeout=10
            )
            
            if response.status_code == 200:
                workers = response.json().get('workers', [])
                print(f"[NetworkBridge] 发现 {len(workers)} 个Worker")
                return workers
            else:
                return []
                
        except Exception as e:
            print(f"[NetworkBridge] Worker发现失败: {e}")
            return []
    
    def register_remote_worker(self, worker_info: Dict):
        """注册远程Worker到Router"""
        worker = Worker(
            worker_id=worker_info['worker_id'],
            name=worker_info['name'],
            capabilities=worker_info.get('capabilities', [])
        )
        self.router.register_worker(worker)
        print(f"[NetworkBridge] 注册远程Worker: {worker.name}")
    
    def start_heartbeat_loop(self):
        """启动心跳循环"""
        def loop():
            while True:
                if self.registered:
                    self.send_heartbeat()
                time.sleep(self.config.heartbeat_interval)
        
        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        print(f"[NetworkBridge] 心跳循环启动")
    
    def start(self):
        """启动桥接器"""
        # 注册到Hub
        if not self.register_with_hub():
            print("[NetworkBridge] 警告: Hub注册失败，继续本地运行")
        
        # 启动心跳
        self.start_heartbeat_loop()
        
        # 启动事件总线
        self.event_bus.start()
        
        print(f"[NetworkBridge] ✅ 启动完成")
    
    def stop(self):
        """停止桥接器"""
        self.event_bus.stop()
        print(f"[NetworkBridge] 已停止")
    
    def get_status(self) -> Dict:
        """获取状态"""
        return {
            'node_id': self.config.node_id,
            'registered': self.registered,
            'hub_url': self.config.hub_url,
            'router_status': self.router.get_status(),
            'event_bus_status': self.event_bus.get_status(),
            'last_heartbeat': self.last_heartbeat
        }


class V5APIServer:
    """
    V5.0 API服务器
    
    暴露V5.0功能为HTTP API
    """
    
    def __init__(self, bridge: NetworkBridge, port: int = 9000):
        self.bridge = bridge
        self.port = port
        
        # 简单的HTTP服务器（实际部署用Flask/FastAPI）
        self.server_thread = None
        self.running = False
    
    def start(self):
        """启动API服务器"""
        print(f"[V5API] 启动API服务器 @ port {self.port}")
        # 实际实现需要HTTP框架，这里简化
        self.running = True
    
    def stop(self):
        """停止API服务器"""
        self.running = False
        print(f"[V5API] 已停止")


def main():
    """主函数"""
    print("=" * 70)
    print("🌐 小龙虾网络 V5.0 网络桥接演示")
    print("=" * 70)
    
    # 配置
    config = NetworkConfig(
        hub_url="http://localhost:8080",  # 本地Hub
        node_id="v5_router_001",
        node_name="V5 Router (教练)",
        api_port=9000
    )
    
    # 创建桥接器
    bridge = NetworkBridge(config)
    
    # 注册本地Worker（演示）
    print("\n📝 注册本地Worker...")
    worker1 = Worker('zhugexia_local', '助手乙(本地)', ['research', 'writing'])
    worker2 = Worker('student_a_local', '学员甲(本地)', ['data-analysis'])
    bridge.router.register_worker(worker1)
    bridge.router.register_worker(worker2)
    
    # 启动桥接器
    print("\n🚀 启动桥接器...")
    bridge.start()
    
    # 查看状态
    print("\n📊 桥接器状态:")
    status = bridge.get_status()
    print(f"   节点ID: {status['node_id']}")
    print(f"   Hub注册: {status['registered']}")
    print(f"   Worker数: {len(status['router_status'].get('workers', {}))}")
    
    # 运行一段时间
    print("\n⏳ 运行中... (Ctrl+C 停止)")
    try:
        time.sleep(5)
    except KeyboardInterrupt:
        pass
    
    # 停止
    bridge.stop()
    
    print("\n" + "=" * 70)
    print("✅ 网络桥接演示完成")
    print("=" * 70)


if __name__ == "__main__":
    main()
