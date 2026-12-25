#!/usr/bin/env python3
"""
小龙虾网络 V5.0 Router统筹引擎
基于DeepSeek超级Agent底座的双层架构设计

核心职责：
1. 任务分解：将复杂任务拆分为可并行的子任务
2. 能力匹配：根据Worker能力分配任务
3. 负载均衡：动态调整任务分配策略
4. 结果聚合：收集Worker结果并合并
"""

import json
import time
import threading
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import uuid


class TaskStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"


class WorkerStatus(Enum):
    IDLE = "idle"
    BUSY = "busy"
    OFFLINE = "offline"
    ERROR = "error"


@dataclass
class SubTask:
    """子任务定义"""
    task_id: str
    parent_id: Optional[str]
    description: str
    required_capabilities: List[str]
    priority: int = 1  # 1-10，10最高
    timeout_seconds: int = 300
    dependencies: List[str] = field(default_factory=list)  # 依赖的其他子任务ID
    status: TaskStatus = TaskStatus.PENDING
    assigned_worker: Optional[str] = None
    result: Optional[Dict] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None


@dataclass
class Worker:
    """Worker节点定义"""
    worker_id: str
    name: str
    capabilities: List[str]
    status: WorkerStatus = WorkerStatus.IDLE
    current_task: Optional[str] = None
    tasks_completed: int = 0
    tasks_failed: int = 0
    avg_response_time: float = 0.0
    last_heartbeat: float = field(default_factory=time.time)
    load_score: float = 0.0  # 0-1，负载评分


@dataclass
class CompositeTask:
    """复合任务（由多个子任务组成）"""
    task_id: str
    description: str
    subtasks: Dict[str, SubTask] = field(default_factory=dict)
    status: TaskStatus = TaskStatus.PENDING
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    result: Optional[Dict] = None


class RouterEngine:
    """
    Router统筹引擎
    
    核心算法：
    1. 任务分解：基于能力图谱将任务拆分为子任务
    2. 依赖分析：构建子任务依赖图（DAG）
    3. 能力匹配：为每个子任务选择最佳Worker
    4. 并行调度：无依赖的子任务并行执行
    5. 结果聚合：按依赖顺序合并结果
    """
    
    def __init__(self):
        self.workers: Dict[str, Worker] = {}
        self.tasks: Dict[str, CompositeTask] = {}
        self.subtask_queue: List[SubTask] = []
        self.lock = threading.Lock()
        
        # 能力图谱：capability -> [worker_ids]
        self.capability_map: Dict[str, List[str]] = defaultdict(list)
        
        # 回调函数
        self.on_task_completed: Optional[Callable] = None
        self.on_task_failed: Optional[Callable] = None
        
    def register_worker(self, worker: Worker):
        """注册Worker节点"""
        with self.lock:
            self.workers[worker.worker_id] = worker
            # 更新能力图谱
            for cap in worker.capabilities:
                if worker.worker_id not in self.capability_map[cap]:
                    self.capability_map[cap].append(worker.worker_id)
            print(f"[Router] Worker注册: {worker.name} ({worker.worker_id})")
            print(f"  能力: {', '.join(worker.capabilities)}")
    
    def unregister_worker(self, worker_id: str):
        """注销Worker节点"""
        with self.lock:
            if worker_id in self.workers:
                worker = self.workers[worker_id]
                # 从能力图谱中移除
                for cap in worker.capabilities:
                    if worker_id in self.capability_map[cap]:
                        self.capability_map[cap].remove(worker_id)
                del self.workers[worker_id]
                print(f"[Router] Worker注销: {worker_id}")
    
    def decompose_task(self, description: str, capabilities_needed: List[str]) -> CompositeTask:
        """
        任务分解：将复杂任务拆分为子任务
        
        策略：
        1. 按能力需求拆分（每个能力对应一个子任务）
        2. 识别可并行的子任务（无依赖关系）
        3. 构建依赖图
        """
        task_id = str(uuid.uuid4())[:8]
        composite = CompositeTask(
            task_id=task_id,
            description=description
        )
        
        # 为每个能力需求创建子任务
        for i, cap in enumerate(capabilities_needed):
            subtask_id = f"{task_id}_sub{i}"
            subtask = SubTask(
                task_id=subtask_id,
                parent_id=task_id,
                description=f"执行能力: {cap}",
                required_capabilities=[cap],
                priority=5
            )
            composite.subtasks[subtask_id] = subtask
        
        self.tasks[task_id] = composite
        print(f"[Router] 任务分解: {task_id}")
        print(f"  描述: {description}")
        print(f"  子任务数: {len(composite.subtasks)}")
        
        return composite
    
    def find_best_worker(self, capabilities: List[str]) -> Optional[Worker]:
        """
        能力匹配：为子任务选择最佳Worker
        
        评分算法：
        1. 能力匹配度（必须满足）
        2. 当前负载（越低越好）
        3. 历史成功率（越高越好）
        4. 平均响应时间（越短越好）
        """
        candidates = []
        
        # 找出所有具备所需能力的Worker
        for cap in capabilities:
            for worker_id in self.capability_map.get(cap, []):
                worker = self.workers.get(worker_id)
                if worker and worker.status == WorkerStatus.IDLE:
                    candidates.append(worker)
        
        if not candidates:
            return None
        
        # 评分排序
        def score_worker(w: Worker) -> float:
            # 能力匹配度（所有能力都具备得满分）
            cap_match = sum(1 for c in capabilities if c in w.capabilities) / len(capabilities)
            
            # 负载评分（越低越好）
            load_score = 1.0 - w.load_score
            
            # 成功率
            total = w.tasks_completed + w.tasks_failed
            success_rate = w.tasks_completed / total if total > 0 else 0.5
            
            # 响应时间（归一化到0-1）
            response_score = 1.0 / (1.0 + w.avg_response_time / 10.0)
            
            # 综合评分（权重可调）
            return cap_match * 0.4 + load_score * 0.3 + success_rate * 0.2 + response_score * 0.1
        
        candidates.sort(key=score_worker, reverse=True)
        return candidates[0]
    
    def schedule_task(self, task_id: str) -> bool:
        """
        调度任务：将子任务分配给Worker
        
        策略：
        1. 拓扑排序：按依赖关系排序
        2. 并行调度：无依赖的子任务同时分配
        3. 阻塞等待：有依赖的子任务等待前置完成
        """
        if task_id not in self.tasks:
            return False
        
        composite = self.tasks[task_id]
        
        # 找出所有可执行的子任务（无依赖或依赖已完成）
        ready_subtasks = []
        for subtask in composite.subtasks.values():
            if subtask.status != TaskStatus.PENDING:
                continue
            
            # 检查依赖是否完成
            deps_met = all(
                composite.subtasks[dep_id].status == TaskStatus.COMPLETED
                for dep_id in subtask.dependencies
                if dep_id in composite.subtasks
            )
            
            if deps_met:
                ready_subtasks.append(subtask)
        
        # 为每个就绪的子任务分配Worker
        scheduled = 0
        for subtask in ready_subtasks:
            worker = self.find_best_worker(subtask.required_capabilities)
            if worker:
                subtask.assigned_worker = worker.worker_id
                subtask.status = TaskStatus.RUNNING
                subtask.started_at = time.time()
                
                worker.status = WorkerStatus.BUSY
                worker.current_task = subtask.task_id
                
                scheduled += 1
                print(f"[Router] 子任务调度: {subtask.task_id}")
                print(f"  Worker: {worker.name} ({worker.worker_id})")
                print(f"  能力: {', '.join(subtask.required_capabilities)}")
        
        return scheduled > 0
    
    def complete_subtask(self, subtask_id: str, result: Dict, success: bool = True):
        """子任务完成回调"""
        with self.lock:
            # 找到子任务
            subtask = None
            composite = None
            for task in self.tasks.values():
                if subtask_id in task.subtasks:
                    subtask = task.subtasks[subtask_id]
                    composite = task
                    break
            
            if not subtask:
                return
            
            # 更新子任务状态
            subtask.status = TaskStatus.COMPLETED if success else TaskStatus.FAILED
            subtask.result = result
            subtask.completed_at = time.time()
            
            # 更新Worker状态
            if subtask.assigned_worker:
                worker = self.workers.get(subtask.assigned_worker)
                if worker:
                    worker.status = WorkerStatus.IDLE
                    worker.current_task = None
                    if success:
                        worker.tasks_completed += 1
                    else:
                        worker.tasks_failed += 1
                    
                    # 更新平均响应时间
                    duration = subtask.completed_at - subtask.started_at
                    worker.avg_response_time = (worker.avg_response_time * 0.9 + duration * 0.1)
            
            # 检查复合任务是否全部完成
            all_done = all(
                st.status in [TaskStatus.COMPLETED, TaskStatus.FAILED]
                for st in composite.subtasks.values()
            )
            
            if all_done:
                composite.status = TaskStatus.COMPLETED
                composite.completed_at = time.time()
                composite.result = {
                    st.task_id: st.result
                    for st in composite.subtasks.values()
                }
                
                print(f"[Router] 复合任务完成: {composite.task_id}")
                print(f"  子任务: {len(composite.subtasks)}")
                print(f"  成功: {sum(1 for st in composite.subtasks.values() if st.status == TaskStatus.COMPLETED)}")
                print(f"  失败: {sum(1 for st in composite.subtasks.values() if st.status == TaskStatus.FAILED)}")
                
                if self.on_task_completed:
                    self.on_task_completed(composite)
    
    def get_status(self) -> Dict:
        """获取引擎状态"""
        with self.lock:
            return {
                "workers": {
                    wid: {
                        "name": w.name,
                        "status": w.status.value,
                        "capabilities": w.capabilities,
                        "tasks_completed": w.tasks_completed,
                        "tasks_failed": w.tasks_failed,
                        "load_score": w.load_score
                    }
                    for wid, w in self.workers.items()
                },
                "tasks": {
                    tid: {
                        "description": t.description,
                        "status": t.status.value,
                        "subtasks_count": len(t.subtasks),
                        "completed_subtasks": sum(
                            1 for st in t.subtasks.values()
                            if st.status == TaskStatus.COMPLETED
                        )
                    }
                    for tid, t in self.tasks.items()
                },
                "capability_map": {
                    cap: len(workers)
                    for cap, workers in self.capability_map.items()
                }
            }


# 示例用法
if __name__ == "__main__":
    router = RouterEngine()
    
    # 注册Workers
    router.register_worker(Worker(
        worker_id="coach",
        name="教练",
        capabilities=["research", "writing", "analysis"],
        status=WorkerStatus.IDLE
    ))
    
    router.register_worker(Worker(
        worker_id="zhugexia",
        name="助手乙",
        capabilities=["coding", "testing", "deployment"],
        status=WorkerStatus.IDLE
    ))
    
    # 创建复合任务
    task = router.decompose_task(
        description="开发并部署论文排版系统",
        capabilities_needed=["research", "coding", "testing", "writing"]
    )
    
    # 调度任务
    router.schedule_task(task.task_id)
    
    # 模拟子任务完成
    for subtask_id in list(task.subtasks.keys())[:2]:
        router.complete_subtask(subtask_id, {"result": "success"}, success=True)
    
    # 查看状态
    status = router.get_status()
    print("\n[Router] 引擎状态:")
    print(json.dumps(status, indent=2, ensure_ascii=False))
