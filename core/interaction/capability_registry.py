#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
节点能力注册中心 - 管理节点能力注册与发现
"""

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Tuple
from pathlib import Path


@dataclass
class NodeCapability:
    """节点能力定义"""
    node_id: str
    capabilities: List[str]
    load: float = 0.0  # 0.0-1.0
    status: str = "online"  # online, offline, busy
    last_heartbeat: float = field(default_factory=time.time)
    metadata: Dict = field(default_factory=dict)
    registered_at: float = field(default_factory=time.time)
    version: str = "1.0.0"


class CapabilityRegistry:
    """节点能力注册中心"""
    
    def __init__(self, data_dir: str = "/home/admin/lobster-network/core/interaction/data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.nodes: Dict[str, NodeCapability] = {}
        self._load_registry()
        
        # 注册默认节点（如果为空）
        if not self.nodes:
            self._register_default_nodes()
    
    def register(self, node_id: str, capabilities: List[str], metadata: Dict = None) -> str:
        """注册节点能力"""
        self.nodes[node_id] = NodeCapability(
            node_id=node_id,
            capabilities=capabilities,
            status="online",
            last_heartbeat=time.time(),
            metadata=metadata or {},
            registered_at=time.time()
        )
        self._save_registry()
        return node_id
    
    def get(self, node_id: str) -> Optional[NodeCapability]:
        """获取节点能力"""
        return self.nodes.get(node_id)
    
    def list_nodes(self, status: str = None) -> List[NodeCapability]:
        """列出所有节点"""
        nodes = list(self.nodes.values())
        if status:
            nodes = [n for n in nodes if n.status == status]
        return nodes
    
    def update_heartbeat(self, node_id: str, load: float = None, status: str = None):
        """更新节点心跳"""
        if node_id in self.nodes:
            self.nodes[node_id].last_heartbeat = time.time()
            if load is not None:
                self.nodes[node_id].load = load
            if status:
                self.nodes[node_id].status = status
            self._save_registry()
    
    def check_health(self, timeout: int = 45) -> Dict[str, str]:
        """检查节点健康状态"""
        now = time.time()
        status_map = {}
        
        for node_id, node in self.nodes.items():
            elapsed = now - node.last_heartbeat
            if elapsed > timeout * 2:
                node.status = "offline"
                status_map[node_id] = "offline"
            elif elapsed > timeout:
                node.status = "busy"
                status_map[node_id] = "busy"
            else:
                status_map[node_id] = node.status
        
        self._save_registry()
        return status_map
    
    def get_online_nodes(self) -> List[NodeCapability]:
        """获取在线节点"""
        self.check_health()
        return [n for n in self.nodes.values() if n.status == "online"]
    
    def find_nodes_by_capability(self, capability: str) -> List[NodeCapability]:
        """按能力查找节点"""
        return [
            n for n in self.nodes.values()
            if capability in n.capabilities and n.status == "online"
        ]
    
    def remove_node(self, node_id: str) -> bool:
        """移除节点"""
        if node_id in self.nodes:
            del self.nodes[node_id]
            self._save_registry()
            return True
        return False
    
    def _save_registry(self):
        """保存注册表"""
        data = {
            node_id: asdict(node) for node_id, node in self.nodes.items()
        }
        file_path = self.data_dir / "node_registry.json"
        with open(file_path, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_registry(self):
        """加载注册表"""
        file_path = self.data_dir / "node_registry.json"
        if file_path.exists():
            with open(file_path, 'r') as f:
                data = json.load(f)
            for node_id, node_data in data.items():
                self.nodes[node_id] = NodeCapability(**node_data)
    
    def _register_default_nodes(self):
        """注册默认节点"""
        defaults = {
            "coach": {
                "capabilities": ["go_training", "data_analysis", "evaluation", "admin", "file", "deployment"],
                "metadata": {"name": "教练", "role": "admin", "server": "node-a.lan"}
            },
            "assistant_b": {
                "capabilities": ["go_training", "data_analysis", "file_processing", "evaluation"],
                "metadata": {"name": "助手乙", "role": "coach", "server": "172.24.56.3"}
            },
            "student_a": {
                "capabilities": ["go_training", "task_execution"],
                "metadata": {"name": "学员甲", "role": "student", "server": "node-a.example.net"}
            },
            "lanbo": {
                "capabilities": ["code_generation", "deployment", "file_processing"],
                "metadata": {"name": "兰博", "role": "student", "server": "broker.example.net"}
            }
        }
        
        for node_id, config in defaults.items():
            self.register(node_id, config["capabilities"], config["metadata"])


# ==================== 便捷函数 ====================

def create_registry(data_dir: str = None) -> CapabilityRegistry:
    """创建注册中心实例"""
    return CapabilityRegistry(data_dir=data_dir)


if __name__ == '__main__':
    registry = CapabilityRegistry()
    
    print("=" * 60)
    print("📡 节点能力注册中心")
    print("=" * 60)
    
    # 列出所有节点
    nodes = registry.list_nodes()
    print(f"\n注册节点数: {len(nodes)}")
    for node in nodes:
        print(f"  - {node.node_id}: {node.status} | 能力: {node.capabilities}")
    
    # 检查健康
    health = registry.check_health()
    print(f"\n健康状态: {health}")
    
    # 按能力查找
    training_nodes = registry.find_nodes_by_capability("go_training")
    print(f"\n围棋训练节点: {[n.node_id for n in training_nodes]}")
