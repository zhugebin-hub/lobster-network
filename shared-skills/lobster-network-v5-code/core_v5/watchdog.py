#!/usr/bin/env python3
"""
小龙虾网络 V5.0 Watchdog看门狗系统
基于hermes-superagent设计 + DeepSeek超级Agent底座

核心职责：
1. 健康监控：CPU/内存/网络/任务成功率
2. 异常检测：超时、静默、死循环、重复报告
3. 自动修复：nudge → restart → escalate（三级修复）
4. 目标漂移检测：判断Worker是否偏离原始目标
5. 预算管理：限制修复次数，防止无限修复

设计原则（来自hermes-superagent）：
- 外部控制循环：Watchdog独立于Router和Worker运行
- 持久化状态：SQLite存储，重启后恢复
- 最小权限：Judge无工具，只能返回on_track或drifting
- 安全边界： hostile report只能触发nudge/restart，不能扩大权限
"""

import json
import time
import threading
import sqlite3
import os
import signal
import subprocess
from typing import Dict, List, Optional, Callable, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from datetime import datetime, timedelta
import hashlib


class HealthStatus(Enum):
    HEALTHY = "healthy"
    WARNING = "warning"
    UNHEALTHY = "unhealthy"
    DEAD = "dead"


class RepairAction(Enum):
    """三级修复策略"""
    NUDGE = "nudge"        # 轻推：发送提醒
    RESTART = "restart"    # 重启：杀死并重启进程
    ESCALATE = "escalate"  # 升级：通知人工介入


class DriftVerdict(Enum):
    """目标漂移判定"""
    ON_TRACK = "on_track"
    DRIFTING = "drifting"


@dataclass
class WatchdogConfig:
    """Watchdog配置"""
    # 健康检查阈值
    cpu_threshold: float = 80.0          # CPU使用率上限(%)
    memory_threshold: float = 85.0       # 内存使用率上限(%)
    response_time_threshold: float = 10.0  # 响应时间上限(秒)
    success_rate_threshold: float = 0.7  # 任务成功率下限
    network_latency_threshold: float = 1000  # 网络延迟上限(ms)
    
    # 超时检测
    silence_timeout: int = 300           # 静默超时(秒)
    task_timeout: int = 600              # 任务超时(秒)
    
    # 修复预算
    max_nudge_per_hour: int = 3          # 每小时最多nudge次数
    max_restart_per_hour: int = 2        # 每小时最多restart次数
    max_escalate_per_hour: int = 1       # 每小时最多escalate次数
    
    # 检查间隔
    check_interval: int = 30             # 健康检查间隔(秒)
    
    # 数据库
    db_path: str = "/tmp/watchdog_state.db"


@dataclass
class WorkerHealth:
    """Worker健康状态"""
    worker_id: str
    name: str
    status: HealthStatus
    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    response_time: float = 0.0
    success_rate: float = 1.0
    network_latency: float = 0.0
    last_heartbeat: float = 0.0
    last_task_completed: float = 0.0
    current_task: Optional[str] = None
    current_task_started: Optional[float] = None
    issues: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class RepairRecord:
    """修复记录"""
    worker_id: str
    action: RepairAction
    reason: str
    timestamp: float = field(default_factory=time.time)
    success: bool = True
    details: str = ""


@dataclass
class DriftJudgeResult:
    """漂移判定结果"""
    worker_id: str
    task_id: str
    original_goal: str
    verdict: DriftVerdict
    confidence: float = 0.0
    evidence: str = ""
    timestamp: float = field(default_factory=time.time)


class StateStore:
    """
    持久化状态存储（SQLite）
    
    表结构：
    - worker_health: Worker健康状态
    - repair_history: 修复历史
    - drift_judgments: 漂移判定
    - repair_budget: 修复预算（每小时计数）
    """
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """初始化数据库"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        
        # Worker健康状态表
        c.execute('''CREATE TABLE IF NOT EXISTS worker_health (
            worker_id TEXT PRIMARY KEY,
            name TEXT,
            status TEXT,
            cpu_usage REAL,
            memory_usage REAL,
            response_time REAL,
            success_rate REAL,
            network_latency REAL,
            last_heartbeat REAL,
            last_task_completed REAL,
            current_task TEXT,
            current_task_started REAL,
            issues TEXT,
            updated_at REAL
        )''')
        
        # 修复历史表
        c.execute('''CREATE TABLE IF NOT EXISTS repair_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id TEXT,
            action TEXT,
            reason TEXT,
            timestamp REAL,
            success INTEGER,
            details TEXT
        )''')
        
        # 漂移判定表
        c.execute('''CREATE TABLE IF NOT EXISTS drift_judgments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id TEXT,
            task_id TEXT,
            original_goal TEXT,
            verdict TEXT,
            confidence REAL,
            evidence TEXT,
            timestamp REAL
        )''')
        
        # 修复预算表（每小时计数）
        c.execute('''CREATE TABLE IF NOT EXISTS repair_budget (
            hour_key TEXT,
            worker_id TEXT,
            action TEXT,
            count INTEGER DEFAULT 0,
            PRIMARY KEY (hour_key, worker_id, action)
        )''')
        
        conn.commit()
        conn.close()
    
    def update_health(self, health: WorkerHealth):
        """更新Worker健康状态"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''INSERT OR REPLACE INTO worker_health 
            (worker_id, name, status, cpu_usage, memory_usage, response_time,
             success_rate, network_latency, last_heartbeat, last_task_completed,
             current_task, current_task_started, issues, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (health.worker_id, health.name, health.status.value,
             health.cpu_usage, health.memory_usage, health.response_time,
             health.success_rate, health.network_latency,
             health.last_heartbeat, health.last_task_completed,
             health.current_task, health.current_task_started,
             json.dumps(health.issues), time.time()))
        conn.commit()
        conn.close()
    
    def get_health(self, worker_id: str) -> Optional[WorkerHealth]:
        """获取Worker健康状态"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('SELECT * FROM worker_health WHERE worker_id = ?', (worker_id,))
        row = c.fetchone()
        conn.close()
        
        if not row:
            return None
        
        return WorkerHealth(
            worker_id=row[0],
            name=row[1],
            status=HealthStatus(row[2]),
            cpu_usage=row[3],
            memory_usage=row[4],
            response_time=row[5],
            success_rate=row[6],
            network_latency=row[7],
            last_heartbeat=row[8],
            last_task_completed=row[9],
            current_task=row[10],
            current_task_started=row[11],
            issues=json.loads(row[12]) if row[12] else [],
            timestamp=row[13]
        )
    
    def get_all_health(self) -> List[WorkerHealth]:
        """获取所有Worker健康状态"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('SELECT * FROM worker_health')
        rows = c.fetchall()
        conn.close()
        
        result = []
        for row in rows:
            result.append(WorkerHealth(
                worker_id=row[0],
                name=row[1],
                status=HealthStatus(row[2]),
                cpu_usage=row[3],
                memory_usage=row[4],
                response_time=row[5],
                success_rate=row[6],
                network_latency=row[7],
                last_heartbeat=row[8],
                last_task_completed=row[9],
                current_task=row[10],
                current_task_started=row[11],
                issues=json.loads(row[12]) if row[12] else [],
                timestamp=row[13]
            ))
        return result
    
    def record_repair(self, record: RepairRecord):
        """记录修复操作"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''INSERT INTO repair_history 
            (worker_id, action, reason, timestamp, success, details)
            VALUES (?, ?, ?, ?, ?, ?)''',
            (record.worker_id, record.action.value, record.reason,
             record.timestamp, 1 if record.success else 0, record.details))
        conn.commit()
        conn.close()
        
        # 更新预算计数
        hour_key = datetime.fromtimestamp(record.timestamp).strftime('%Y-%m-%d-%H')
        self._increment_budget(hour_key, record.worker_id, record.action)
    
    def _increment_budget(self, hour_key: str, worker_id: str, action: RepairAction):
        """增加预算计数"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''INSERT INTO repair_budget (hour_key, worker_id, action, count)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(hour_key, worker_id, action) 
            DO UPDATE SET count = count + 1''',
            (hour_key, worker_id, action.value))
        conn.commit()
        conn.close()
    
    def check_budget(self, worker_id: str, action: RepairAction, config: WatchdogConfig) -> bool:
        """检查修复预算是否充足"""
        hour_key = datetime.now().strftime('%Y-%m-%d-%H')
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''SELECT count FROM repair_budget 
            WHERE hour_key = ? AND worker_id = ? AND action = ?''',
            (hour_key, worker_id, action.value))
        row = c.fetchone()
        conn.close()
        
        current_count = row[0] if row else 0
        
        # 检查预算
        limits = {
            RepairAction.NUDGE: config.max_nudge_per_hour,
            RepairAction.RESTART: config.max_restart_per_hour,
            RepairAction.ESCALATE: config.max_escalate_per_hour
        }
        
        return current_count < limits.get(action, 0)
    
    def record_drift_judgment(self, result: DriftJudgeResult):
        """记录漂移判定"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''INSERT INTO drift_judgments 
            (worker_id, task_id, original_goal, verdict, confidence, evidence, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (result.worker_id, result.task_id, result.original_goal,
             result.verdict.value, result.confidence, result.evidence, result.timestamp))
        conn.commit()
        conn.close()
    
    def get_repair_history(self, worker_id: str, hours: int = 24) -> List[RepairRecord]:
        """获取修复历史"""
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        since = time.time() - hours * 3600
        c.execute('''SELECT * FROM repair_history 
            WHERE worker_id = ? AND timestamp > ?
            ORDER BY timestamp DESC''', (worker_id, since))
        rows = c.fetchall()
        conn.close()
        
        return [
            RepairRecord(
                worker_id=row[1],
                action=RepairAction(row[2]),
                reason=row[3],
                timestamp=row[4],
                success=bool(row[5]),
                details=row[6]
            )
            for row in rows
        ]


class HealthChecker:
    """
    健康检查器
    
    检查项目：
    1. 进程存活
    2. CPU/内存使用率
    3. 响应时间
    4. 任务成功率
    5. 网络延迟
    6. 静默超时
    7. 任务超时
    """
    
    def __init__(self, config: WatchdogConfig):
        self.config = config
    
    def check(self, worker_id: str, name: str, pid: Optional[int] = None,
              metrics: Optional[Dict] = None) -> WorkerHealth:
        """执行健康检查"""
        issues = []
        status = HealthStatus.HEALTHY
        
        # 默认指标
        cpu_usage = 0.0
        memory_usage = 0.0
        response_time = 0.0
        success_rate = 1.0
        network_latency = 0.0
        last_heartbeat = time.time()
        last_task_completed = 0.0
        current_task = None
        current_task_started = None
        
        if metrics:
            cpu_usage = metrics.get('cpu_usage', 0.0)
            memory_usage = metrics.get('memory_usage', 0.0)
            response_time = metrics.get('response_time', 0.0)
            success_rate = metrics.get('success_rate', 1.0)
            network_latency = metrics.get('network_latency', 0.0)
            last_heartbeat = metrics.get('last_heartbeat', time.time())
            last_task_completed = metrics.get('last_task_completed', 0.0)
            current_task = metrics.get('current_task')
            current_task_started = metrics.get('current_task_started')
        
        # 检查1: 进程存活
        if pid:
            try:
                os.kill(pid, 0)
            except OSError:
                status = HealthStatus.DEAD
                issues.append(f"进程 {pid} 已死亡")
        
        # 检查2: CPU使用率
        if cpu_usage > self.config.cpu_threshold:
            status = max(status, HealthStatus.WARNING, key=lambda s: s.value)
            issues.append(f"CPU使用率过高: {cpu_usage:.1f}% > {self.config.cpu_threshold}%")
        
        # 检查3: 内存使用率
        if memory_usage > self.config.memory_threshold:
            status = max(status, HealthStatus.WARNING, key=lambda s: s.value)
            issues.append(f"内存使用率过高: {memory_usage:.1f}% > {self.config.memory_threshold}%")
        
        # 检查4: 响应时间
        if response_time > self.config.response_time_threshold:
            status = max(status, HealthStatus.WARNING, key=lambda s: s.value)
            issues.append(f"响应时间过长: {response_time:.1f}s > {self.config.response_time_threshold}s")
        
        # 检查5: 任务成功率
        if success_rate < self.config.success_rate_threshold:
            status = HealthStatus.UNHEALTHY
            issues.append(f"任务成功率过低: {success_rate:.1%} < {self.config.success_rate_threshold:.0%}")
        
        # 检查6: 网络延迟
        if network_latency > self.config.network_latency_threshold:
            status = max(status, HealthStatus.WARNING, key=lambda s: s.value)
            issues.append(f"网络延迟过高: {network_latency:.0f}ms > {self.config.network_latency_threshold}ms")
        
        # 检查7: 静默超时
        if time.time() - last_heartbeat > self.config.silence_timeout:
            status = HealthStatus.UNHEALTHY
            issues.append(f"静默超时: {time.time() - last_heartbeat:.0f}s > {self.config.silence_timeout}s")
        
        # 检查8: 任务超时
        if current_task_started and time.time() - current_task_started > self.config.task_timeout:
            status = HealthStatus.UNHEALTHY
            issues.append(f"任务超时: {current_task} 运行 {time.time() - current_task_started:.0f}s > {self.config.task_timeout}s")
        
        # 如果有任何UNHEALTHY问题，状态升级为UNHEALTHY
        if any("过高" in i or "过低" in i or "超时" in i or "死亡" in i for i in issues):
            if status != HealthStatus.DEAD:
                status = HealthStatus.UNHEALTHY
        
        return WorkerHealth(
            worker_id=worker_id,
            name=name,
            status=status,
            cpu_usage=cpu_usage,
            memory_usage=memory_usage,
            response_time=response_time,
            success_rate=success_rate,
            network_latency=network_latency,
            last_heartbeat=last_heartbeat,
            last_task_completed=last_task_completed,
            current_task=current_task,
            current_task_started=current_task_started,
            issues=issues,
            timestamp=time.time()
        )


class DriftJudge:
    """
    目标漂移判定器
    
    判断Worker是否偏离原始目标。
    设计原则（来自hermes-superagent）：
    - Judge无工具，只能返回on_track或drifting
    - 判定基于Worker报告与原始目标的对比
    - hostile report只能触发nudge/restart，不能扩大权限
    """
    
    def __init__(self):
        pass
    
    def judge(self, worker_id: str, task_id: str, original_goal: str,
              recent_reports: List[str], recent_actions: List[str]) -> DriftJudgeResult:
        """
        判定目标漂移
        
        简单规则（可升级为LLM判定）：
        1. 检查报告中是否包含目标关键词
        2. 检查动作是否与目标相关
        3. 检查是否有明显的偏离信号
        """
        # 简单关键词匹配
        goal_keywords = set(original_goal.lower().split())
        
        # 检查最近报告
        report_text = " ".join(recent_reports).lower()
        report_keywords = set(report_text.split())
        
        # 计算关键词重叠率
        overlap = len(goal_keywords & report_keywords) / max(len(goal_keywords), 1)
        
        # 判定
        if overlap > 0.3:  # 30%以上关键词重叠
            verdict = DriftVerdict.ON_TRACK
            confidence = overlap
            evidence = f"关键词重叠率: {overlap:.1%}"
        else:
            verdict = DriftVerdict.DRIFTING
            confidence = 1.0 - overlap
            evidence = f"关键词重叠率过低: {overlap:.1%}，可能偏离目标"
        
        return DriftJudgeResult(
            worker_id=worker_id,
            task_id=task_id,
            original_goal=original_goal,
            verdict=verdict,
            confidence=confidence,
            evidence=evidence,
            timestamp=time.time()
        )


class WatchdogEngine:
    """
    Watchdog看门狗引擎
    
    核心功能：
    1. 定期健康检查
    2. 异常检测与分类
    3. 自动修复（nudge → restart → escalate）
    4. 目标漂移检测
    5. 预算管理
    """
    
    def __init__(self, config: WatchdogConfig):
        self.config = config
        self.store = StateStore(config.db_path)
        self.checker = HealthChecker(config)
        self.judge = DriftJudge()
        
        # Worker进程信息：worker_id -> pid
        self.worker_pids: Dict[str, int] = {}
        
        # Worker指标获取函数
        self.metrics_getters: Dict[str, Callable] = {}
        
        # 回调函数
        self.on_nudge: Optional[Callable] = None
        self.on_restart: Optional[Callable] = None
        self.on_escalate: Optional[Callable] = None
        
        # 控制标志
        self.running = False
        self.lock = threading.Lock()
    
    def register_worker(self, worker_id: str, name: str, pid: Optional[int] = None,
                        metrics_getter: Optional[Callable] = None):
        """注册Worker"""
        with self.lock:
            if pid:
                self.worker_pids[worker_id] = pid
            if metrics_getter:
                self.metrics_getters[worker_id] = metrics_getter
            print(f"[Watchdog] 注册Worker: {name} ({worker_id})")
    
    def check_all_workers(self) -> List[WorkerHealth]:
        """检查所有Worker健康状态"""
        results = []
        
        for worker_id, pid in self.worker_pids.items():
            # 获取指标
            metrics = None
            if worker_id in self.metrics_getters:
                try:
                    metrics = self.metrics_getters[worker_id]()
                except Exception as e:
                    metrics = {'last_heartbeat': 0}  # 获取失败，标记为超时
            
            # 执行健康检查
            health = self.checker.check(worker_id, worker_id, pid, metrics)
            
            # 保存状态
            self.store.update_health(health)
            results.append(health)
        
        return results
    
    def determine_repair_action(self, health: WorkerHealth) -> Optional[RepairAction]:
        """
        确定修复动作
        
        策略：
        - DEAD → restart（如果预算允许）
        - UNHEALTHY → nudge（首次）→ restart（再次）→ escalate
        - WARNING → nudge
        """
        if health.status == HealthStatus.DEAD:
            if self.store.check_budget(health.worker_id, RepairAction.RESTART, self.config):
                return RepairAction.RESTART
            else:
                return RepairAction.ESCALATE
        
        elif health.status == HealthStatus.UNHEALTHY:
            # 检查历史修复记录
            history = self.store.get_repair_history(health.worker_id, hours=1)
            nudge_count = sum(1 for r in history if r.action == RepairAction.NUDGE)
            restart_count = sum(1 for r in history if r.action == RepairAction.RESTART)
            
            if nudge_count == 0 and self.store.check_budget(health.worker_id, RepairAction.NUDGE, self.config):
                return RepairAction.NUDGE
            elif restart_count == 0 and self.store.check_budget(health.worker_id, RepairAction.RESTART, self.config):
                return RepairAction.RESTART
            elif self.store.check_budget(health.worker_id, RepairAction.ESCALATE, self.config):
                return RepairAction.ESCALATE
        
        elif health.status == HealthStatus.WARNING:
            if self.store.check_budget(health.worker_id, RepairAction.NUDGE, self.config):
                return RepairAction.NUDGE
        
        return None
    
    def execute_repair(self, health: WorkerHealth, action: RepairAction) -> RepairRecord:
        """执行修复"""
        reason = "; ".join(health.issues) if health.issues else "未知原因"
        
        print(f"[Watchdog] 执行修复: {health.worker_id} → {action.value}")
        print(f"  原因: {reason}")
        
        success = True
        details = ""
        
        try:
            if action == RepairAction.NUDGE:
                # 发送提醒
                if self.on_nudge:
                    self.on_nudge(health.worker_id, reason)
                details = "已发送提醒"
            
            elif action == RepairAction.RESTART:
                # 重启进程
                if self.on_restart:
                    new_pid = self.on_restart(health.worker_id)
                    if new_pid:
                        self.worker_pids[health.worker_id] = new_pid
                        details = f"已重启，新PID: {new_pid}"
                    else:
                        success = False
                        details = "重启失败"
                else:
                    success = False
                    details = "无重启回调"
            
            elif action == RepairAction.ESCALATE:
                # 升级通知
                if self.on_escalate:
                    self.on_escalate(health.worker_id, reason)
                details = "已通知人工介入"
        
        except Exception as e:
            success = False
            details = f"修复异常: {str(e)}"
        
        record = RepairRecord(
            worker_id=health.worker_id,
            action=action,
            reason=reason,
            success=success,
            details=details
        )
        
        self.store.record_repair(record)
        return record
    
    def check_drift(self, worker_id: str, task_id: str, original_goal: str,
                    recent_reports: List[str], recent_actions: List[str]) -> DriftJudgeResult:
        """检查目标漂移"""
        result = self.judge.judge(worker_id, task_id, original_goal, recent_reports, recent_actions)
        self.store.record_drift_judgment(result)
        
        if result.verdict == DriftVerdict.DRIFTING:
            print(f"[Watchdog] 目标漂移检测: {worker_id} 正在偏离目标")
            print(f"  原始目标: {original_goal}")
            print(f"  证据: {result.evidence}")
        
        return result
    
    def run_tick(self):
        """执行一次检查周期"""
        print(f"[Watchdog] 执行检查周期 @ {datetime.now().strftime('%H:%M:%S')}")
        
        # 检查所有Worker
        health_results = self.check_all_workers()
        
        # 处理异常
        for health in health_results:
            if health.status in [HealthStatus.WARNING, HealthStatus.UNHEALTHY, HealthStatus.DEAD]:
                action = self.determine_repair_action(health)
                if action:
                    self.execute_repair(health, action)
        
        # 打印状态摘要
        healthy_count = sum(1 for h in health_results if h.status == HealthStatus.HEALTHY)
        print(f"[Watchdog] 检查完成: {healthy_count}/{len(health_results)} 健康")
    
    def start(self):
        """启动Watchdog"""
        self.running = True
        print(f"[Watchdog] 启动")
        print(f"  检查间隔: {self.config.check_interval}秒")
        print(f"  数据库: {self.config.db_path}")
        
        def watchdog_loop():
            while self.running:
                try:
                    self.run_tick()
                except Exception as e:
                    print(f"[Watchdog] 检查异常: {e}")
                time.sleep(self.config.check_interval)
        
        self.thread = threading.Thread(target=watchdog_loop, daemon=True)
        self.thread.start()
    
    def stop(self):
        """停止Watchdog"""
        self.running = False
        print(f"[Watchdog] 停止")
    
    def get_status(self) -> Dict:
        """获取Watchdog状态"""
        all_health = self.store.get_all_health()
        
        return {
            "running": self.running,
            "workers_monitored": len(self.worker_pids),
            "worker_status": {
                h.worker_id: {
                    "status": h.status.value,
                    "issues": h.issues,
                    "cpu": h.cpu_usage,
                    "memory": h.memory_usage,
                    "success_rate": h.success_rate
                }
                for h in all_health
            },
            "config": {
                "check_interval": self.config.check_interval,
                "cpu_threshold": self.config.cpu_threshold,
                "memory_threshold": self.config.memory_threshold,
                "silence_timeout": self.config.silence_timeout,
                "task_timeout": self.config.task_timeout
            }
        }


# 示例用法
if __name__ == "__main__":
    # 创建配置
    config = WatchdogConfig(
        check_interval=10,  # 10秒检查一次（演示用）
        silence_timeout=30,
        task_timeout=60
    )
    
    # 创建Watchdog引擎
    watchdog = WatchdogEngine(config)
    
    # 注册回调
    def on_nudge(worker_id: str, reason: str):
        print(f"  [回调] NUDGE: {worker_id} - {reason}")
    
    def on_restart(worker_id: str) -> int:
        print(f"  [回调] RESTART: {worker_id}")
        return 12345  # 返回新PID
    
    def on_escalate(worker_id: str, reason: str):
        print(f"  [回调] ESCALATE: {worker_id} - {reason}")
    
    watchdog.on_nudge = on_nudge
    watchdog.on_restart = on_restart
    watchdog.on_escalate = on_escalate
    
    # 注册Worker（模拟）
    watchdog.register_worker("zhugexia", "助手乙", pid=None, metrics_getter=lambda: {
        'cpu_usage': 45.0,
        'memory_usage': 60.0,
        'response_time': 2.5,
        'success_rate': 0.95,
        'network_latency': 50,
        'last_heartbeat': time.time(),
        'last_task_completed': time.time() - 60,
        'current_task': 'task_001',
        'current_task_started': time.time() - 30
    })
    
    # 启动Watchdog
    watchdog.start()
    
    # 运行一段时间
    time.sleep(25)
    
    # 查看状态
    status = watchdog.get_status()
    print("\n[Watchdog] 状态:")
    print(json.dumps(status, indent=2, ensure_ascii=False))
    
    # 停止
    watchdog.stop()
