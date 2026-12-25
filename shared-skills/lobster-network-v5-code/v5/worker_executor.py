#!/usr/bin/env python3
"""
小龙虾网络 V5.0 Worker执行框架
基于DeepSeek超级Agent底座的Worker设计

核心职责：
1. 接收并执行Router分配的子任务
2. 能力注册与更新
3. 结果上报与状态同步
4. 健康检查与自我修复
5. 存算分离（状态持久化）
"""

import json
import time
import threading
import os
import pickle
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import uuid


class TaskStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass
class WorkerConfig:
    """Worker配置"""
    worker_id: str
    name: str
    capabilities: List[str]
    state_dir: str = "/tmp/worker_state"
    heartbeat_interval: int = 30  # 秒
    task_timeout: int = 300  # 秒
    max_retry: int = 3


@dataclass
class TaskExecution:
    """任务执行记录"""
    task_id: str
    description: str
    required_capabilities: List[str]
    status: TaskStatus = TaskStatus.PENDING
    result: Optional[Dict] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    retry_count: int = 0
    metadata: Dict = field(default_factory=dict)


class StateManager:
    """
    状态管理器（存算分离核心）
    
    将计算状态与环境隔离，实现：
    1. 状态持久化（重启后恢复）
    2. 状态快照（回滚能力）
    3. 状态迁移（跨节点同步）
    """
    
    def __init__(self, state_dir: str):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        
    def save_state(self, key: str, data: Any):
        """保存状态"""
        with self.lock:
            filepath = self.state_dir / f"{key}.pkl"
            with open(filepath, 'wb') as f:
                pickle.dump({
                    'data': data,
                    'timestamp': time.time(),
                    'version': '1.0'
                }, f)
    
    def load_state(self, key: str, default: Any = None) -> Any:
        """加载状态"""
        with self.lock:
            filepath = self.state_dir / f"{key}.pkl"
            if not filepath.exists():
                return default
            try:
                with open(filepath, 'rb') as f:
                    state = pickle.load(f)
                    return state.get('data', default)
            except Exception as e:
                print(f"[StateManager] 加载状态失败: {key}, 错误: {e}")
                return default
    
    def delete_state(self, key: str):
        """删除状态"""
        with self.lock:
            filepath = self.state_dir / f"{key}.pkl"
            if filepath.exists():
                filepath.unlink()
    
    def list_states(self) -> List[str]:
        """列出所有状态"""
        with self.lock:
            return [f.stem for f in self.state_dir.glob("*.pkl")]


class HealthChecker:
    """
    健康检查器（Watchdog核心）
    
    监控指标：
    1. CPU/内存使用率
    2. 任务执行成功率
    3. 响应时间
    4. 网络连接状态
    """
    
    def __init__(self, worker_id: str):
        self.worker_id = worker_id
        self.metrics = {
            'cpu_usage': 0.0,
            'memory_usage': 0.0,
            'task_success_rate': 1.0,
            'avg_response_time': 0.0,
            'network_latency': 0.0,
            'last_check': time.time()
        }
        self.thresholds = {
            'cpu_usage': 80.0,  # %
            'memory_usage': 85.0,  # %
            'task_success_rate': 0.7,  # 70%
            'avg_response_time': 10.0,  # 秒
            'network_latency': 1000  # 毫秒
        }
    
    def check_health(self) -> Dict:
        """执行健康检查"""
        import psutil
        
        # CPU使用率
        self.metrics['cpu_usage'] = psutil.cpu_percent(interval=1)
        
        # 内存使用率
        mem = psutil.virtual_memory()
        self.metrics['memory_usage'] = mem.percent
        
        # 网络延迟（模拟）
        self.metrics['network_latency'] = 50  # 毫秒
        
        self.metrics['last_check'] = time.time()
        
        # 判断健康状态
        health_status = "healthy"
        issues = []
        
        for metric, value in self.metrics.items():
            if metric in self.thresholds:
                threshold = self.thresholds[metric]
                if metric == 'task_success_rate':
                    if value < threshold:
                        health_status = "unhealthy"
                        issues.append(f"{metric}: {value:.2f} < {threshold}")
                else:
                    if value > threshold:
                        health_status = "unhealthy"
                        issues.append(f"{metric}: {value:.2f} > {threshold}")
        
        return {
            'worker_id': self.worker_id,
            'status': health_status,
            'metrics': self.metrics,
            'issues': issues,
            'timestamp': time.time()
        }
    
    def is_healthy(self) -> bool:
        """是否健康"""
        return self.check_health()['status'] == 'healthy'


class WorkerExecutor:
    """
    Worker执行器
    
    核心功能：
    1. 任务队列管理
    2. 任务执行引擎
    3. 能力注册与发现
    4. 结果上报
    5. 健康监控
    """
    
    def __init__(self, config: WorkerConfig):
        self.config = config
        self.state_manager = StateManager(config.state_dir)
        self.health_checker = HealthChecker(config.worker_id)
        
        # 任务队列
        self.task_queue: List[TaskExecution] = []
        self.running_tasks: Dict[str, TaskExecution] = {}
        self.completed_tasks: List[TaskExecution] = []
        
        # 能力处理器：capability -> handler_function
        self.capability_handlers: Dict[str, Callable] = {}
        
        # 回调函数
        self.on_task_completed: Optional[Callable] = None
        self.on_task_failed: Optional[Callable] = None
        self.on_heartbeat: Optional[Callable] = None
        
        # 控制标志
        self.running = False
        self.lock = threading.Lock()
        
        # 恢复状态
        self._restore_state()
    
    def _restore_state(self):
        """恢复状态（存算分离）"""
        # 恢复任务队列
        saved_queue = self.state_manager.load_state('task_queue', [])
        self.task_queue = [TaskExecution(**t) for t in saved_queue]
        
        # 恢复已完成任务
        saved_completed = self.state_manager.load_state('completed_tasks', [])
        self.completed_tasks = [TaskExecution(**t) for t in saved_completed]
        
        print(f"[Worker] 状态恢复完成: {len(self.task_queue)} 个待执行任务, {len(self.completed_tasks)} 个已完成")
    
    def _save_state(self):
        """保存状态（存算分离）"""
        # 保存任务队列
        queue_data = [
            {
                'task_id': t.task_id,
                'description': t.description,
                'required_capabilities': t.required_capabilities,
                'status': t.status.value,
                'result': t.result,
                'error': t.error,
                'started_at': t.started_at,
                'completed_at': t.completed_at,
                'retry_count': t.retry_count,
                'metadata': t.metadata
            }
            for t in self.task_queue
        ]
        self.state_manager.save_state('task_queue', queue_data)
        
        # 保存已完成任务
        completed_data = [
            {
                'task_id': t.task_id,
                'description': t.description,
                'required_capabilities': t.required_capabilities,
                'status': t.status.value,
                'result': t.result,
                'error': t.error,
                'started_at': t.started_at,
                'completed_at': t.completed_at,
                'retry_count': t.retry_count,
                'metadata': t.metadata
            }
            for t in self.completed_tasks
        ]
        self.state_manager.save_state('completed_tasks', completed_data)
    
    def register_capability(self, capability: str, handler: Callable):
        """注册能力处理器"""
        self.capability_handlers[capability] = handler
        print(f"[Worker] 注册能力: {capability}")
    
    def submit_task(self, task: TaskExecution):
        """提交任务到队列"""
        with self.lock:
            self.task_queue.append(task)
            self._save_state()
            print(f"[Worker] 任务入队: {task.task_id}")
            print(f"  描述: {task.description}")
            print(f"  能力: {', '.join(task.required_capabilities)}")
    
    def execute_task(self, task: TaskExecution) -> bool:
        """执行单个任务"""
        # 检查能力
        for cap in task.required_capabilities:
            if cap not in self.capability_handlers:
                task.status = TaskStatus.FAILED
                task.error = f"缺少能力: {cap}"
                print(f"[Worker] 任务失败: {task.task_id}, 原因: {task.error}")
                return False
        
        # 执行任务
        task.status = TaskStatus.RUNNING
        task.started_at = time.time()
        
        try:
            results = {}
            for cap in task.required_capabilities:
                handler = self.capability_handlers[cap]
                result = handler(task)
                results[cap] = result
            
            task.result = results
            task.status = TaskStatus.COMPLETED
            task.completed_at = time.time()
            
            print(f"[Worker] 任务完成: {task.task_id}")
            print(f"  耗时: {task.completed_at - task.started_at:.2f}秒")
            
            return True
            
        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error = str(e)
            task.completed_at = time.time()
            
            print(f"[Worker] 任务失败: {task.task_id}, 错误: {e}")
            
            # 重试逻辑
            if task.retry_count < self.config.max_retry:
                task.retry_count += 1
                task.status = TaskStatus.PENDING
                print(f"[Worker] 任务重试: {task.task_id} (第{task.retry_count}次)")
                return False
            
            return False
    
    def process_queue(self):
        """处理任务队列"""
        with self.lock:
            if not self.task_queue:
                return
            
            task = self.task_queue.pop(0)
            self.running_tasks[task.task_id] = task
        
        # 执行任务
        success = self.execute_task(task)
        
        with self.lock:
            if task.task_id in self.running_tasks:
                del self.running_tasks[task.task_id]
            
            if success:
                self.completed_tasks.append(task)
                if self.on_task_completed:
                    self.on_task_completed(task)
            else:
                if task.status == TaskStatus.PENDING:
                    # 重试，放回队列
                    self.task_queue.append(task)
                else:
                    # 彻底失败
                    self.completed_tasks.append(task)
                    if self.on_task_failed:
                        self.on_task_failed(task)
            
            self._save_state()
    
    def start(self):
        """启动Worker"""
        self.running = True
        print(f"[Worker] {self.config.name} 启动")
        print(f"  ID: {self.config.worker_id}")
        print(f"  能力: {', '.join(self.config.capabilities)}")
        
        # 启动任务处理循环
        def worker_loop():
            while self.running:
                self.process_queue()
                time.sleep(0.1)  # 避免CPU空转
        
        self.worker_thread = threading.Thread(target=worker_loop, daemon=True)
        self.worker_thread.start()
        
        # 启动健康检查循环
        def health_loop():
            while self.running:
                health = self.health_checker.check_health()
                if self.on_heartbeat:
                    self.on_heartbeat(health)
                time.sleep(self.config.heartbeat_interval)
        
        self.health_thread = threading.Thread(target=health_loop, daemon=True)
        self.health_thread.start()
    
    def stop(self):
        """停止Worker"""
        self.running = False
        self._save_state()
        print(f"[Worker] {self.config.name} 停止")
    
    def get_status(self) -> Dict:
        """获取Worker状态"""
        with self.lock:
            return {
                'worker_id': self.config.worker_id,
                'name': self.config.name,
                'capabilities': self.config.capabilities,
                'queue_size': len(self.task_queue),
                'running_tasks': len(self.running_tasks),
                'completed_tasks': len(self.completed_tasks),
                'health': self.health_checker.check_health(),
                'registered_capabilities': list(self.capability_handlers.keys())
            }


# 示例能力处理器
def research_handler(task: TaskExecution) -> Dict:
    """研究能力处理器"""
    print(f"  [研究] 执行研究任务: {task.description}")
    time.sleep(1)  # 模拟工作
    return {
        'findings': ['发现1', '发现2', '发现3'],
        'sources': ['来源A', '来源B'],
        'confidence': 0.85
    }


def coding_handler(task: TaskExecution) -> Dict:
    """编码能力处理器"""
    print(f"  [编码] 执行编码任务: {task.description}")
    time.sleep(1.5)  # 模拟工作
    return {
        'code': 'print("Hello World")',
        'language': 'python',
        'lines': 1,
        'tests_passed': True
    }


def testing_handler(task: TaskExecution) -> Dict:
    """测试能力处理器"""
    print(f"  [测试] 执行测试任务: {task.description}")
    time.sleep(0.8)  # 模拟工作
    return {
        'tests_run': 10,
        'tests_passed': 9,
        'coverage': 0.85,
        'bugs_found': 1
    }


# 示例用法
if __name__ == "__main__":
    # 创建Worker配置
    config = WorkerConfig(
        worker_id="zhugexia",
        name="助手乙",
        capabilities=["coding", "testing", "deployment"],
        state_dir="/tmp/zhugexia_state"
    )
    
    # 创建Worker执行器
    worker = WorkerExecutor(config)
    
    # 注册能力处理器
    worker.register_capability("coding", coding_handler)
    worker.register_capability("testing", testing_handler)
    
    # 设置回调
    def on_task_completed(task: TaskExecution):
        print(f"[回调] 任务完成: {task.task_id}")
    
    def on_task_failed(task: TaskExecution):
        print(f"[回调] 任务失败: {task.task_id}, 错误: {task.error}")
    
    worker.on_task_completed = on_task_completed
    worker.on_task_failed = on_task_failed
    
    # 提交任务
    task1 = TaskExecution(
        task_id="task_001",
        description="开发论文排版模块",
        required_capabilities=["coding"]
    )
    
    task2 = TaskExecution(
        task_id="task_002",
        description="测试排版功能",
        required_capabilities=["testing"]
    )
    
    worker.submit_task(task1)
    worker.submit_task(task2)
    
    # 启动Worker
    worker.start()
    
    # 运行一段时间
    time.sleep(5)
    
    # 查看状态
    status = worker.get_status()
    print("\n[Worker] 状态:")
    print(json.dumps(status, indent=2, ensure_ascii=False))
    
    # 停止Worker
    worker.stop()
