#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
行动链编排引擎 - 跨节点工作流编排
"""

import json
import time
import uuid
from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Callable, Any
from pathlib import Path


class ActionStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRYING = "retrying"


@dataclass
class ActionStep:
    """行动步骤"""
    step_id: str
    action: str
    target_node: str
    parameters: Dict = field(default_factory=dict)
    condition: Optional[str] = None
    on_success: Optional[str] = None
    on_failure: Optional[str] = None
    timeout: int = 300
    retry_count: int = 3
    retry_delay: int = 5
    status: ActionStatus = ActionStatus.PENDING
    result: Optional[Any] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    completed_at: Optional[float] = None


@dataclass
class ActionChain:
    """行动链"""
    chain_id: str = field(default_factory=lambda: f"chain-{uuid.uuid4().hex[:8]}")
    name: str = ""
    description: str = ""
    steps: List[ActionStep] = field(default_factory=list)
    status: ActionStatus = ActionStatus.PENDING
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    context: Dict = field(default_factory=dict)
    metadata: Dict = field(default_factory=dict)


class ActionEngine:
    """行动链编排引擎"""
    
    def __init__(self, data_dir: str = "/home/admin/lobster-network/core/execution/data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chains: Dict[str, ActionChain] = {}
        self.handlers: Dict[str, Callable] = {}
        self._load_chains()
    
    def register_handler(self, action_name: str, handler: Callable):
        """注册行动处理器"""
        self.handlers[action_name] = handler
    
    def execute_chain(self, chain: ActionChain) -> str:
        """执行行动链"""
        self.chains[chain.chain_id] = chain
        chain.status = ActionStatus.RUNNING
        chain.started_at = time.time()
        
        try:
            current_step_idx = 0
            
            while current_step_idx < len(chain.steps):
                step = chain.steps[current_step_idx]
                
                # 检查条件
                if step.condition and not self._evaluate_condition(step.condition, chain.context):
                    step.status = ActionStatus.SKIPPED
                    current_step_idx = self._get_next_step(chain, step, 'on_success')
                    continue
                
                # 执行步骤
                step.status = ActionStatus.RUNNING
                step.started_at = time.time()
                
                handler = self.handlers.get(step.action)
                if not handler:
                    step.status = ActionStatus.FAILED
                    step.error = f"未找到处理器: {step.action}"
                    current_step_idx = self._get_next_step(chain, step, 'on_failure')
                    continue
                
                # 重试机制
                success = False
                for attempt in range(step.retry_count):
                    try:
                        result = handler(
                            target=step.target_node,
                            params=step.parameters,
                            context=chain.context
                        )
                        step.result = result
                        step.status = ActionStatus.COMPLETED
                        step.completed_at = time.time()
                        
                        # 更新上下文
                        if isinstance(result, dict):
                            chain.context.update(result)
                        
                        success = True
                        break
                        
                    except Exception as e:
                        step.error = str(e)
                        step.status = ActionStatus.RETRYING if attempt < step.retry_count - 1 else ActionStatus.FAILED
                        
                        if attempt < step.retry_count - 1:
                            time.sleep(step.retry_delay)
                
                if not success:
                    step.completed_at = time.time()
                    current_step_idx = self._get_next_step(chain, step, 'on_failure')
                else:
                    current_step_idx = self._get_next_step(chain, step, 'on_success')
            
            # 检查最终状态
            failed_steps = [s for s in chain.steps if s.status == ActionStatus.FAILED]
            chain.status = ActionStatus.FAILED if failed_steps else ActionStatus.COMPLETED
            
        finally:
            chain.completed_at = time.time()
            self._save_chain(chain)
        
        return chain.chain_id
    
    def _get_next_step(self, chain: ActionChain, current_step: ActionStep, branch: str) -> int:
        """获取下一步索引"""
        next_step_id = getattr(current_step, branch, None)
        if next_step_id:
            for idx, step in enumerate(chain.steps):
                if step.step_id == next_step_id:
                    return idx
        # 默认下一步
        try:
            return int(current_step.step_id) + 1
        except:
            return len(chain.steps)  # 结束
    
    def _evaluate_condition(self, condition: str, context: Dict) -> bool:
        """评估条件"""
        try:
            return eval(condition, {"context": context})
        except:
            return False
    
    def get_chain_status(self, chain_id: str) -> Dict:
        """获取行动链状态"""
        if chain_id not in self.chains:
            return {}
        
        chain = self.chains[chain_id]
        completed = sum(1 for s in chain.steps if s.status == ActionStatus.COMPLETED)
        
        return {
            'chain_id': chain.chain_id,
            'name': chain.name,
            'status': chain.status.value,
            'progress': f"{completed}/{len(chain.steps)}",
            'started_at': chain.started_at,
            'completed_at': chain.completed_at,
            'steps': [
                {
                    'step_id': s.step_id,
                    'action': s.action,
                    'status': s.status.value,
                    'error': s.error
                }
                for s in chain.steps
            ]
        }
    
    def list_chains(self, status: str = None) -> List[Dict]:
        """列出行动链"""
        chains = []
        for chain in self.chains.values():
            if status and chain.status.value != status:
                continue
            chains.append({
                'chain_id': chain.chain_id,
                'name': chain.name,
                'status': chain.status.value,
                'created_at': chain.created_at
            })
        return chains
    
    def _save_chain(self, chain: ActionChain):
        """保存行动链"""
        file_path = self.data_dir / f"{chain.chain_id}.json"
        
        # 自定义序列化：将 ActionStatus 枚举转为字符串
        def serialize_chain(c):
            data = asdict(c)
            data['status'] = c.status.value
            for step in data['steps']:
                step['status'] = step['status'].value if isinstance(step['status'], ActionStatus) else step['status']
            return data
        
        with open(file_path, 'w') as f:
            json.dump(serialize_chain(chain), f, ensure_ascii=False, indent=2)
    
    def _load_chains(self):
        """加载历史行动链"""
        for file_path in self.data_dir.glob("*.json"):
            try:
                with open(file_path, 'r') as f:
                    data = json.load(f)
                steps = [ActionStep(**s) for s in data.get('steps', [])]
                chain = ActionChain(
                    chain_id=data['chain_id'],
                    name=data['name'],
                    description=data['description'],
                    steps=steps,
                    status=ActionStatus(data.get('status', 'pending')),
                    created_at=data.get('created_at', time.time()),
                    started_at=data.get('started_at'),
                    completed_at=data.get('completed_at'),
                    context=data.get('context', {}),
                    metadata=data.get('metadata', {})
                )
                self.chains[chain.chain_id] = chain
            except:
                pass


# ==================== 便捷函数 ====================

def create_action_engine(data_dir: str = None) -> ActionEngine:
    """创建行动引擎实例"""
    return ActionEngine(data_dir=data_dir)


if __name__ == '__main__':
    engine = ActionEngine()
    
    # 注册测试处理器
    def mock_handler(target: str, params: Dict, context: Dict) -> Dict:
        print(f"  📡 执行 {params.get('action', 'unknown')} → {target}")
        time.sleep(0.1)
        return {'success': True, 'message': f'已执行: {target}'}
    
    engine.register_handler("dispatch_training", mock_handler)
    engine.register_handler("monitor_progress", mock_handler)
    engine.register_handler("evaluate_performance", mock_handler)
    engine.register_handler("distribute_reward", mock_handler)
    
    # 创建测试行动链
    chain = ActionChain(
        chain_id=f"test-{int(time.time())}",
        name="测试行动链",
        description="单元测试",
        steps=[
            ActionStep(
                step_id="0",
                action="dispatch_training",
                target_node="student_a",
                parameters={"type": "tsumego", "count": 50},
                on_success="1"
            ),
            ActionStep(
                step_id="1",
                action="monitor_progress",
                target_node="student_a",
                condition="context.get('success', False)",
                on_success="2"
            ),
            ActionStep(
                step_id="2",
                action="evaluate_performance",
                target_node="coach",
                on_success="3"
            ),
            ActionStep(
                step_id="3",
                action="distribute_reward",
                target_node="ledger",
                parameters={"amount": 10}
            )
        ]
    )
    
    print("=" * 60)
    print("⚡ 行动链编排引擎测试")
    print("=" * 60)
    
    chain_id = engine.execute_chain(chain)
    status = engine.get_chain_status(chain_id)
    
    print(f"\n行动链: {status['name']}")
    print(f"状态: {status['status']}")
    print(f"进度: {status['progress']}")
    print(f"\n步骤:")
    for step in status['steps']:
        print(f"  [{step['step_id']}] {step['action']}: {step['status']}")
