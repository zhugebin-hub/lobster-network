#!/usr/bin/env python3
"""
小龙虾网络 V5.0 端到端集成演示
整合 Router + Worker + Watchdog + EventBus 四大模块

演示场景：
1. Router接收复合任务并分解
2. Worker执行子任务
3. Watchdog监控Worker健康
4. EventBus发布事件通知
5. 完整任务生命周期追踪
"""

import sys
import time
import threading
from pathlib import Path

# 添加当前目录到路径
sys.path.insert(0, str(Path(__file__).parent))

from router_engine import RouterEngine, SubTask, Worker, CompositeTask, TaskStatus, WorkerStatus
from worker_executor import WorkerExecutor, WorkerConfig, TaskExecution
from watchdog import WatchdogEngine, WatchdogConfig
from event_bus import EventBus, EventType, Event, create_task_event, create_worker_event


class V5IntegrationDemo:
    """V5.0集成演示"""
    
    def __init__(self):
        print("=" * 70)
        print("🦞 小龙虾网络 V5.0 端到端集成演示")
        print("=" * 70)
        
        # 1. 初始化事件总线
        print("\n📡 初始化事件总线...")
        self.event_bus = EventBus(persist_events=True, db_path="/tmp/v5_demo_events.db")
        
        # 2. 初始化Router
        print("🎯 初始化Router引擎...")
        self.router = RouterEngine()
        
        # 3. 初始化Watchdog（在Worker之前）
        print("🐕 初始化Watchdog看门狗...")
        self.watchdog = WatchdogEngine(WatchdogConfig(
            check_interval=3,
            silence_timeout=10,
            task_timeout=15
        ))
        
        # 4. 初始化Workers
        print("⚙️  初始化Worker执行器...")
        self.workers = {}
        self._init_workers()
        
        # 5. 订阅事件
        print("🔔 订阅事件通知...")
        self._subscribe_events()
        
        # 6. 启动服务
        print("🚀 启动服务...")
        self.event_bus.start()
        self.watchdog.start()
        
        print("\n✅ 所有组件初始化完成\n")
    
    def _init_workers(self):
        """初始化Worker节点"""
        # 助手乙
        config_xia = WorkerConfig(
            worker_id='zhugexia',
            name='助手乙',
            capabilities=['research', 'writing', 'code-review']
        )
        self.workers['zhugexia'] = WorkerExecutor(config_xia)
        
        # 注册到Router
        worker_xia = Worker('zhugexia', '助手乙', ['research', 'writing', 'code-review'])
        self.router.register_worker(worker_xia)
        
        # 学员甲
        config_chen = WorkerConfig(
            worker_id='student_a',
            name='学员甲',
            capabilities=['data-analysis', 'visualization']
        )
        self.workers['student_a'] = WorkerExecutor(config_chen)
        
        worker_chen = Worker('student_a', '学员甲', ['data-analysis', 'visualization'])
        self.router.register_worker(worker_chen)
        
        # 注册能力处理器
        self.workers['zhugexia'].capability_handlers['research'] = self._handle_research
        self.workers['zhugexia'].capability_handlers['writing'] = self._handle_writing
        self.workers['student_a'].capability_handlers['data-analysis'] = self._handle_data_analysis
        
        # 注册到Watchdog
        self.watchdog.register_worker('zhugexia', '助手乙', pid=None, metrics_getter=lambda: {
            'cpu_usage': 30.0,
            'memory_usage': 40.0,
            'response_time': 1.5,
            'success_rate': 0.98,
            'network_latency': 30,
            'last_heartbeat': time.time(),
            'last_task_completed': time.time() - 10,
            'current_task': None,
            'current_task_started': None
        })
        
        self.watchdog.register_worker('student_a', '学员甲', pid=None, metrics_getter=lambda: {
            'cpu_usage': 25.0,
            'memory_usage': 35.0,
            'response_time': 2.0,
            'success_rate': 0.95,
            'network_latency': 40,
            'last_heartbeat': time.time(),
            'last_task_completed': time.time() - 15,
            'current_task': None,
            'current_task_started': None
        })
        
        print(f"   ✅ 注册2个Worker: 助手乙、学员甲")
    
    def _subscribe_events(self):
        """订阅事件"""
        # 任务事件
        self.event_bus.subscribe(
            'demo_monitor',
            [EventType.TASK_CREATED, EventType.TASK_COMPLETED, EventType.TASK_FAILED],
            self._on_task_event
        )
        
        # Worker事件
        self.event_bus.subscribe(
            'demo_monitor',
            [EventType.WORKER_REGISTERED, EventType.WORKER_ONLINE],
            self._on_worker_event
        )
        
        # Watchdog事件
        self.event_bus.subscribe(
            'demo_monitor',
            [EventType.WATCHDOG_NUDGE, EventType.WATCHDOG_RESTART, EventType.WATCHDOG_ESCALATE],
            self._on_watchdog_event
        )
    
    def _on_task_event(self, event: Event):
        """任务事件处理"""
        task_id = event.payload.get('task_id', 'unknown')
        print(f"   📨 任务事件: {event.event_type.value} - {task_id}")
    
    def _on_worker_event(self, event: Event):
        """Worker事件处理"""
        worker_id = event.payload.get('worker_id', 'unknown')
        print(f"   📨 Worker事件: {event.event_type.value} - {worker_id}")
    
    def _on_watchdog_event(self, event: Event):
        """Watchdog事件处理"""
        worker_id = event.payload.get('worker_id', 'unknown')
        print(f"   📨 Watchdog事件: {event.event_type.value} - {worker_id}")
    
    # 任务处理器
    def _handle_research(self, task_exec: TaskExecution):
        """研究任务处理"""
        print(f"      🔬 助手乙执行研究任务: {task_exec.description}")
        time.sleep(1)
        task_exec.result = {'papers': 20, 'summary': '完成AI Agent文献调研'}
        return task_exec
    
    def _handle_writing(self, task_exec: TaskExecution):
        """写作任务处理"""
        print(f"      ✍️  助手乙执行写作任务: {task_exec.description}")
        time.sleep(1.5)
        task_exec.result = {'pages': 15, 'status': '初稿完成'}
        return task_exec
    
    def _handle_data_analysis(self, task_exec: TaskExecution):
        """数据分析任务处理"""
        print(f"      📊 学员甲执行数据分析任务: {task_exec.description}")
        time.sleep(1.2)
        task_exec.result = {'charts': 8, 'insights': 5}
        return task_exec
    
    def run_demo(self):
        """运行演示"""
        print("=" * 70)
        print("🎬 开始演示：论文研究任务")
        print("=" * 70)
        
        # 1. 创建复合任务
        print("\n📋 步骤1: 创建复合任务")
        composite = CompositeTask('paper_project', 'AI Agent论文研究项目')
        
        sub1 = SubTask('sub_001', 'paper_project', '文献调研', ['research'], priority=8)
        sub2 = SubTask('sub_002', 'paper_project', '数据分析', ['data-analysis'], priority=6)
        sub3 = SubTask('sub_003', 'paper_project', '论文撰写', ['writing'], priority=9, dependencies=['sub_001', 'sub_002'])
        
        composite.subtasks['sub_001'] = sub1
        composite.subtasks['sub_002'] = sub2
        composite.subtasks['sub_003'] = sub3
        
        self.router.tasks['paper_project'] = composite
        
        # 发布任务创建事件
        self.event_bus.publish(Event(
            event_id='evt_001',
            event_type=EventType.TASK_CREATED,
            source='system',
            payload={'task_id': 'paper_project', 'description': composite.description}
        ))
        
        print(f"   ✅ 创建任务: {composite.description}")
        print(f"   子任务数: {len(composite.subtasks)}")
        
        # 2. Router调度
        print("\n🎯 步骤2: Router调度子任务")
        self.router.schedule_task('paper_project')
        
        # 3. Worker执行
        print("\n⚙️  步骤3: Worker执行任务")
        
        # 执行sub_001（文献调研）
        if sub1.assigned_worker and sub1.status == TaskStatus.RUNNING:
            task_exec = TaskExecution(
                task_id=sub1.task_id,
                description=sub1.description,
                required_capabilities=sub1.required_capabilities
            )
            worker = self.workers[sub1.assigned_worker]
            worker.execute_task(task_exec)
            
            # 完成任务
            self.router.complete_subtask(sub1.task_id, task_exec.result)
            self.event_bus.publish(create_task_event(sub1.task_id, 'completed', sub1.assigned_worker))
        
        # 执行sub_002（数据分析）
        if sub2.assigned_worker and sub2.status == TaskStatus.RUNNING:
            task_exec = TaskExecution(
                task_id=sub2.task_id,
                description=sub2.description,
                required_capabilities=sub2.required_capabilities
            )
            worker = self.workers[sub2.assigned_worker]
            worker.execute_task(task_exec)
            
            # 完成任务
            self.router.complete_subtask(sub2.task_id, task_exec.result)
            self.event_bus.publish(create_task_event(sub2.task_id, 'completed', sub2.assigned_worker))
        
        # 4. 第二轮调度（依赖完成后）
        print("\n🔄 步骤4: 第二轮调度（依赖完成）")
        self.router.schedule_task('paper_project')
        
        # 执行sub_003（论文撰写）
        if sub3.assigned_worker and sub3.status == TaskStatus.RUNNING:
            task_exec = TaskExecution(
                task_id=sub3.task_id,
                description=sub3.description,
                required_capabilities=sub3.required_capabilities
            )
            worker = self.workers[sub3.assigned_worker]
            worker.execute_task(task_exec)
            
            # 完成任务
            self.router.complete_subtask(sub3.task_id, task_exec.result)
            self.event_bus.publish(create_task_event(sub3.task_id, 'completed', sub3.assigned_worker))
        
        # 5. 查看最终状态
        print("\n📊 步骤5: 最终状态")
        self._print_final_status()
        
        # 6. 事件重放
        print("\n🔄 步骤6: 事件历史重放")
        self._replay_events()
    
    def _print_final_status(self):
        """打印最终状态"""
        # Router状态
        router_status = self.router.get_status()
        print(f"\n   🎯 Router状态:")
        print(f"      Worker数: {len(router_status['workers'])}")
        print(f"      任务数: {len(router_status['tasks'])}")
        
        # 任务完成情况
        composite = self.router.tasks.get('paper_project')
        if composite:
            completed = sum(1 for st in composite.subtasks.values() if st.status == TaskStatus.COMPLETED)
            total = len(composite.subtasks)
            print(f"      任务进度: {completed}/{total} 子任务完成")
        
        # EventBus状态
        bus_status = self.event_bus.get_status()
        print(f"\n   🚌 EventBus状态:")
        print(f"      已发布: {bus_status['stats']['published']}")
        print(f"      已分发: {bus_status['stats']['delivered']}")
        print(f"      订阅数: {bus_status['subscriptions']}")
        
        # Watchdog状态
        watchdog_status = self.watchdog.get_status()
        print(f"\n   🐕 Watchdog状态:")
        print(f"      运行中: {watchdog_status.get('running', False)}")
    
    def _replay_events(self):
        """重放事件历史"""
        history = self.event_bus.replay(limit=10)
        print(f"\n   📜 事件历史（最近{len(history)}条）:")
        for event in history:
            print(f"      [{event.event_type.value}] {event.source} @ {time.strftime('%H:%M:%S', time.localtime(event.timestamp))}")
    
    def cleanup(self):
        """清理资源"""
        print("\n🧹 清理资源...")
        self.event_bus.stop()
        self.watchdog.stop()
        print("✅ 清理完成\n")


if __name__ == "__main__":
    demo = V5IntegrationDemo()
    
    try:
        demo.run_demo()
    finally:
        demo.cleanup()
    
    print("=" * 70)
    print("✅ V5.0 端到端集成演示完成")
    print("=" * 70)
    print("\n📝 演示总结:")
    print("   • Router引擎：任务分解、智能调度、依赖管理")
    print("   • Worker执行器：任务执行、结果上报")
    print("   • Watchdog看门狗：健康监控、自动修复")
    print("   • EventBus事件总线：事件发布/订阅、历史重放")
    print("\n🎯 所有模块协同工作，完成完整的任务生命周期！")
