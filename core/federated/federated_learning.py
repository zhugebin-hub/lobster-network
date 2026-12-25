#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
联邦学习系统 - 跨组织知识共享
"""

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Any
from pathlib import Path
from enum import Enum


class FedStatus(Enum):
    PENDING = "pending"
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"


class FedRole(Enum):
    SERVER = "server"
    CLIENT = "client"


@dataclass
class FedParticipant:
    """联邦学习参与者"""
    participant_id: str
    name: str
    role: str
    status: str = "active"
    datasets: List[str] = field(default_factory=list)
    model_version: str = "1.0.0"
    last_update: float = field(default_factory=time.time)
    contribution_score: float = 0.0
    metadata: Dict = field(default_factory=dict)


@dataclass
class FedTask:
    """联邦学习任务"""
    task_id: str
    name: str
    description: str
    participants: List[str]
    rounds: int
    current_round: int = 0
    status: str = "pending"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    global_model_version: str = "1.0.0"
    metrics: Dict = field(default_factory=dict)


class FederatedLearning:
    """联邦学习系统"""
    
    def __init__(self, data_dir: str = "/home/admin/lobster-network/core/federated/data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.participants: Dict[str, FedParticipant] = {}
        self.tasks: Dict[str, FedTask] = {}
        self.global_models: Dict[str, Dict] = {}
        self._load_state()
    
    def register_participant(self, participant_id: str, name: str, role: str,
                            datasets: List[str] = None, metadata: Dict = None) -> str:
        """注册参与者"""
        participant = FedParticipant(
            participant_id=participant_id,
            name=name,
            role=role,
            datasets=datasets or [],
            metadata=metadata or {}
        )
        self.participants[participant_id] = participant
        self._save_state()
        return participant_id
    
    def create_task(self, task_id: str, name: str, description: str,
                   participants: List[str], rounds: int = 10) -> str:
        """创建联邦学习任务"""
        task = FedTask(
            task_id=task_id,
            name=name,
            description=description,
            participants=participants,
            rounds=rounds
        )
        self.tasks[task_id] = task
        self._save_state()
        return task_id
    
    def start_task(self, task_id: str) -> bool:
        """启动任务"""
        if task_id not in self.tasks:
            return False
        
        task = self.tasks[task_id]
        task.status = "active"
        task.started_at = time.time()
        task.current_round = 0
        self._save_state()
        return True
    
    def submit_local_update(self, task_id: str, participant_id: str,
                           model_update: Dict, metrics: Dict = None) -> bool:
        """提交本地模型更新"""
        if task_id not in self.tasks:
            return False
        
        task = self.tasks[task_id]
        if participant_id not in task.participants:
            return False
        
        # 保存本地更新
        update_path = self.data_dir / f"{task_id}_{participant_id}_round{task.current_round}.json"
        with open(update_path, 'w') as f:
            json.dump({
                'task_id': task_id,
                'participant_id': participant_id,
                'round': task.current_round,
                'model_update': model_update,
                'metrics': metrics or {},
                'timestamp': time.time()
            }, f, ensure_ascii=False, indent=2)
        
        # 更新贡献分数
        if participant_id in self.participants:
            self.participants[participant_id].contribution_score += 1.0
        
        return True
    
    def aggregate_round(self, task_id: str) -> Dict:
        """聚合一轮更新"""
        if task_id not in self.tasks:
            return {}
        
        task = self.tasks[task_id]
        
        # 收集所有参与者的本地更新
        updates = []
        for pid in task.participants:
            update_path = self.data_dir / f"{task_id}_{pid}_round{task.current_round}.json"
            if update_path.exists():
                with open(update_path, 'r') as f:
                    updates.append(json.load(f))
        
        if not updates:
            return {}
        
        # 简单平均聚合（实际应用中应使用FedAvg等算法）
        aggregated = self._average_updates(updates)
        
        # 更新全局模型
        task.current_round += 1
        task.global_model_version = f"{task.current_round}.0.0"
        
        # 计算聚合指标
        task.metrics = {
            'round': task.current_round,
            'participants': len(updates),
            'avg_contribution': sum(u.get('metrics', {}).get('accuracy', 0) for u in updates) / len(updates) if updates else 0
        }
        
        # 检查是否完成
        if task.current_round >= task.rounds:
            task.status = "completed"
            task.completed_at = time.time()
        
        self._save_state()
        return aggregated
    
    def get_task_status(self, task_id: str) -> Dict:
        """获取任务状态"""
        if task_id not in self.tasks:
            return {}
        
        task = self.tasks[task_id]
        return {
            'task_id': task.task_id,
            'name': task.name,
            'status': task.status,
            'progress': f"{task.current_round}/{task.rounds}",
            'participants': task.participants,
            'global_model_version': task.global_model_version,
            'metrics': task.metrics
        }
    
    def list_tasks(self, status: str = None) -> List[Dict]:
        """列出任务"""
        tasks = []
        for task in self.tasks.values():
            if status and task.status != status:
                continue
            tasks.append({
                'task_id': task.task_id,
                'name': task.name,
                'status': task.status,
                'progress': f"{task.current_round}/{task.rounds}",
                'participants': len(task.participants)
            })
        return tasks
    
    def get_stats(self) -> Dict:
        """获取统计"""
        stats = {
            'total_participants': len(self.participants),
            'total_tasks': len(self.tasks),
            'active_tasks': sum(1 for t in self.tasks.values() if t.status == "active"),
            'completed_tasks': sum(1 for t in self.tasks.values() if t.status == "completed"),
            'total_updates': 0
        }
        
        for participant in self.participants.values():
            stats['total_updates'] += participant.contribution_score
        
        return stats
    
    def _average_updates(self, updates: List[Dict]) -> Dict:
        """平均聚合更新（简化版FedAvg）"""
        if not updates:
            return {}
        
        # 简单平均
        n = len(updates)
        aggregated = {}
        
        for key in updates[0].get('model_update', {}).keys():
            values = [u['model_update'][key] for u in updates if key in u.get('model_update', {})]
            if values:
                aggregated[key] = sum(values) / n
        
        return aggregated
    
    def _save_state(self):
        """保存状态"""
        state_path = self.data_dir / "state.json"
        state = {
            'participants': {pid: asdict(p) for pid, p in self.participants.items()},
            'tasks': {tid: asdict(t) for tid, t in self.tasks.items()},
            'global_models': self.global_models
        }
        with open(state_path, 'w') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    
    def _load_state(self):
        """加载状态"""
        state_path = self.data_dir / "state.json"
        if state_path.exists():
            with open(state_path, 'r') as f:
                state = json.load(f)
            
            for pid, data in state.get('participants', {}).items():
                self.participants[pid] = FedParticipant(**data)
            
            for tid, data in state.get('tasks', {}).items():
                self.tasks[tid] = FedTask(**data)
            
            self.global_models = state.get('global_models', {})


# ==================== 便捷函数 ====================

def create_federated_learning(data_dir: str = None) -> FederatedLearning:
    """创建联邦学习实例"""
    return FederatedLearning(data_dir=data_dir)


if __name__ == '__main__':
    fl = FederatedLearning()
    
    print("=" * 60)
    print("🤝 联邦学习系统")
    print("=" * 60)
    
    # 注册参与者
    fl.register_participant("coach", "教练", "server", ["go_training_data"])
    fl.register_participant("assistant_b", "助手乙", "client", ["go_training_data"])
    fl.register_participant("student_a", "学员甲", "client", ["go_training_data"])
    
    # 创建任务
    task_id = fl.create_task(
        task_id="fed-go-training-001",
        name="围棋训练联邦学习",
        description="跨节点共享围棋训练知识",
        participants=["coach", "assistant_b", "student_a"],
        rounds=5
    )
    
    # 启动任务
    fl.start_task(task_id)
    
    # 模拟多轮训练
    for round_num in range(5):
        # 提交本地更新
        for pid in ["assistant_b", "student_a"]:
            local_update = {
                "weights": [0.1 * round_num + 0.5, 0.2 * round_num + 0.3],
                "accuracy": 0.7 + 0.05 * round_num
            }
            fl.submit_local_update(task_id, pid, local_update, {"accuracy": 0.7 + 0.05 * round_num})
        
        # 聚合
        aggregated = fl.aggregate_round(task_id)
        status = fl.get_task_status(task_id)
        print(f"\n轮次 {round_num + 1}:")
        print(f"  状态: {status['status']}")
        print(f"  进度: {status['progress']}")
        print(f"  全局模型版本: {status['global_model_version']}")
        print(f"  平均准确率: {status['metrics'].get('avg_contribution', 0):.2f}")
    
    # 统计
    stats = fl.get_stats()
    print(f"\n📊 统计: {stats}")
