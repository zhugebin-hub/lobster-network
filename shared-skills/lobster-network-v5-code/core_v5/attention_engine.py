#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 V5.0 — 注意力引擎 (Attention Engine)
核心原理: 模拟Transformer多头注意力机制
- 每个任务获得动态注意力权重（紧急度×重要度×创新性）
- 资源分配跟随注意力权重倾斜
- 过时任务自动注意力衰减
- 多头并行关注多个维度

作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20
"""

import json
import time
import os
import math
from typing import Dict, List, Optional, Tuple
from collections import defaultdict

class AttentionEngine:
    """注意力引擎 — 任务焦点管理与资源倾斜分配"""
    
    # 注意力维度（多头注意力）
    HEADS = {
        "urgency":    {"weight": 0.30, "desc": "紧急度"},
        "importance": {"weight": 0.25, "desc": "重要度"},
        "innovation": {"weight": 0.15, "desc": "创新性"},
        "deadline":   {"weight": 0.15, "desc": "截止压力"},
        "dependency": {"weight": 0.10, "desc": "依赖度"},
        "progress":   {"weight": 0.05, "desc": "进展势头"},
    }
    
    # 资源分配参数
    TOTAL_API_BUDGET = 1000       # 每日API额度（tokens单位）
    MIN_ATTENTION_SCORE = 0.01    # 最低注意力阈值（低于此值暂停）
    DECAY_PER_HOUR = 0.98         # 每小时注意力自然衰减率
    BOOST_DECAY_RATE = 0.90       # 临时提升衰减速率
    
    def __init__(self, state_path: str = None):
        self.state_path = state_path or os.path.join(
            os.path.dirname(__file__), "attention_state.json"
        )
        # 任务注意力: task_id -> attention_data
        self.tasks: Dict[str, dict] = {}
        # 节点注意力: node_id -> 当前负载注意力
        self.node_attention: Dict[str, dict] = {}
        # 统计
        self.stats = {
            "total_tasks_tracked": 0,
            "total_resources_allocated": 0,
            "total_decays": 0,
            "last_decay_time": time.time(),
        }
        self._load_state()
    
    # ── 任务注意力管理 ────────────────────────────────────
    
    def register_task(self, task_id: str, title: str, 
                      assignee: str = None,
                      urgency: float = 0.5,
                      importance: float = 0.5,
                      innovation: float = 0.3,
                      deadline: float = None,
                      dependencies: List[str] = None,
                      estimated_tokens: int = 100):
        """注册新任务并计算初始注意力"""
        now = time.time()
        
        # 截止压力：距deadline越近压力越大
        if deadline:
            hours_left = max((deadline - now) / 3600, 0.1)
            deadline_pressure = min(1.0, 24.0 / hours_left)  # 24h内压力接近1
        else:
            deadline_pressure = 0.3  # 无截止日默认中等压力
        
        task = {
            "task_id": task_id,
            "title": title,
            "assignee": assignee,
            "created_at": now,
            "last_active": now,
            "deadline": deadline,
            "dependencies": dependencies or [],
            "estimated_tokens": estimated_tokens,
            "scores": {
                "urgency": urgency,
                "importance": importance,
                "innovation": innovation,
                "deadline": deadline_pressure,
                "dependency": 0.0,  # 稍后计算
                "progress": 0.5,    # 默认中等进展
            },
            "attention_score": 0.0,
            "resource_allocated": 0,
            "status": "active",
            "boost_until": 0,
            "boost_amount": 0,
        }
        
        # 计算依赖度（被多少其他任务依赖）
        dep_count = sum(1 for t in self.tasks.values() 
                       if task_id in t.get("dependencies", []))
        task["scores"]["dependency"] = min(1.0, dep_count * 0.3)
        
        # 计算综合注意力分数
        task["attention_score"] = self._compute_attention(task["scores"])
        
        self.tasks[task_id] = task
        self.stats["total_tasks_tracked"] += 1
        self._save_state()
        
        return {
            "task_id": task_id,
            "attention_score": round(task["attention_score"], 4),
            "scores": {k: round(v, 3) for k, v in task["scores"].items()},
        }
    
    def update_task_score(self, task_id: str, **score_updates):
        """更新任务的各维度分数"""
        if task_id not in self.tasks:
            return {"error": f"任务 {task_id} 不存在"}
        
        task = self.tasks[task_id]
        for key, value in score_updates.items():
            if key in task["scores"]:
                task["scores"][key] = max(0.0, min(1.0, value))
        
        # 重新计算截止时间压力
        if task.get("deadline"):
            hours_left = max((task["deadline"] - time.time()) / 3600, 0.1)
            task["scores"]["deadline"] = min(1.0, 24.0 / hours_left)
        
        task["attention_score"] = self._compute_attention(task["scores"])
        task["last_active"] = time.time()
        self._save_state()
        
        return {
            "task_id": task_id,
            "attention_score": round(task["attention_score"], 4),
            "scores": {k: round(v, 3) for k, v in task["scores"].items()},
        }
    
    def boost_task(self, task_id: str, amount: float = 0.3, 
                   duration_hours: float = 2.0):
        """临时提升任务注意力（如教练特别关注）"""
        if task_id not in self.tasks:
            return {"error": f"任务 {task_id} 不存在"}
        
        task = self.tasks[task_id]
        task["boost_until"] = time.time() + duration_hours * 3600
        task["boost_amount"] = amount
        task["attention_score"] = min(1.0, task["attention_score"] + amount)
        self._save_state()
        
        return {
            "task_id": task_id,
            "boosted_attention": round(task["attention_score"], 4),
            "boost_expires": time.strftime(
                "%H:%M", time.localtime(task["boost_until"])
            ),
        }
    
    def complete_task(self, task_id: str, success: bool = True):
        """标记任务完成"""
        if task_id not in self.tasks:
            return {"error": f"任务 {task_id} 不存在"}
        
        self.tasks[task_id]["status"] = "completed" if success else "failed"
        self.tasks[task_id]["completed_at"] = time.time()
        # 完成后注意力快速衰减
        self.tasks[task_id]["attention_score"] *= 0.1
        self._save_state()
        
        return {"task_id": task_id, "status": self.tasks[task_id]["status"]}
    
    # ── 资源分配 ──────────────────────────────────────────
    
    def allocate_resources(self) -> Dict[str, dict]:
        """
        基于注意力权重分配资源
        算法: Softmax注意力 → 资源比例分配
        """
        active_tasks = {
            tid: t for tid, t in self.tasks.items() 
            if t["status"] == "active" and t["attention_score"] > self.MIN_ATTENTION_SCORE
        }
        
        if not active_tasks:
            return {}
        
        # Softmax归一化
        scores = {tid: t["attention_score"] for tid, t in active_tasks.items()}
        max_score = max(scores.values())
        
        # 数值稳定的softmax
        exp_scores = {
            tid: math.exp((s - max_score) * 5)  # temperature=0.2
            for tid, s in scores.items()
        }
        total_exp = sum(exp_scores.values())
        
        allocation = {}
        for tid, exp_s in exp_scores.items():
            ratio = exp_s / total_exp
            tokens = int(self.TOTAL_API_BUDGET * ratio)
            
            active_tasks[tid]["resource_allocated"] = tokens
            allocation[tid] = {
                "title": active_tasks[tid]["title"],
                "attention": round(scores[tid], 4),
                "ratio": round(ratio, 4),
                "tokens_allocated": tokens,
                "assignee": active_tasks[tid].get("assignee"),
            }
        
        self.stats["total_resources_allocated"] += self.TOTAL_API_BUDGET
        self._save_state()
        
        return allocation
    
    # ── 注意力衰减 ────────────────────────────────────────
    
    def apply_decay(self):
        """对所有活跃任务应用注意力衰减"""
        now = time.time()
        hours_since_decay = (now - self.stats["last_decay_time"]) / 3600
        
        if hours_since_decay < 1.0:
            return 0
        
        decayed = 0
        for tid, task in self.tasks.items():
            if task["status"] != "active":
                continue
            
            # 检查boost是否过期
            if task["boost_until"] > 0 and now > task["boost_until"]:
                task["boost_until"] = 0
                task["boost_amount"] = 0
            
            # 自然衰减
            old_score = task["attention_score"]
            task["attention_score"] *= (self.DECAY_PER_HOUR ** hours_since_decay)
            
            # 更新截止压力
            if task.get("deadline"):
                hours_left = max((task["deadline"] - now) / 3600, 0.1)
                task["scores"]["deadline"] = min(1.0, 24.0 / hours_left)
                task["attention_score"] = self._compute_attention(task["scores"])
            
            if task["attention_score"] != old_score:
                decayed += 1
        
        self.stats["total_decays"] += 1
        self.stats["last_decay_time"] = now
        self._save_state()
        
        return decayed
    
    # ── 查询与可视化 ──────────────────────────────────────
    
    def get_attention_ranking(self, top_n: int = 10) -> List[dict]:
        """获取任务注意力排名"""
        active = [t for t in self.tasks.values() if t["status"] == "active"]
        active.sort(key=lambda t: t["attention_score"], reverse=True)
        
        return [
            {
                "rank": i + 1,
                "task_id": t["task_id"],
                "title": t["title"],
                "assignee": t.get("assignee"),
                "attention": round(t["attention_score"], 4),
                "top_head": max(t["scores"], key=t["scores"].get),
                "resource": t.get("resource_allocated", 0),
            }
            for i, t in enumerate(active[:top_n])
        ]
    
    def get_heatmap(self) -> dict:
        """生成注意力热力图"""
        active = [t for t in self.tasks.values() if t["status"] == "active"]
        
        return {
            "tasks": [
                {
                    "task_id": t["task_id"],
                    "title": t["title"][:20],
                    "scores": {k: round(v, 3) for k, v in t["scores"].items()},
                    "total": round(t["attention_score"], 4),
                }
                for t in sorted(active, key=lambda x: x["attention_score"], reverse=True)
            ],
            "heads": {k: v["desc"] for k, v in self.HEADS.items()},
        }
    
    def get_node_load(self) -> Dict[str, dict]:
        """获取各节点当前负载（被分配任务的总注意力）"""
        node_load = defaultdict(lambda: {"tasks": [], "total_attention": 0, "tokens": 0})
        
        for t in self.tasks.values():
            if t["status"] != "active" or not t.get("assignee"):
                continue
            assignee = t["assignee"]
            node_load[assignee]["tasks"].append(t["task_id"])
            node_load[assignee]["total_attention"] += t["attention_score"]
            node_load[assignee]["tokens"] += t.get("resource_allocated", 0)
        
        return {
            node: {
                "task_count": len(data["tasks"]),
                "total_attention": round(data["total_attention"], 4),
                "tokens_allocated": data["tokens"],
                "tasks": data["tasks"],
            }
            for node, data in node_load.items()
        }
    
    def get_dashboard(self) -> dict:
        """获取注意力仪表盘"""
        active = [t for t in self.tasks.values() if t["status"] == "active"]
        completed = [t for t in self.tasks.values() if t["status"] == "completed"]
        
        return {
            "summary": {
                "active_tasks": len(active),
                "completed_tasks": len(completed),
                "total_tracked": self.stats["total_tasks_tracked"],
                "avg_attention": round(
                    sum(t["attention_score"] for t in active) / max(len(active), 1), 4
                ),
            },
            "top_tasks": self.get_attention_ranking(5),
            "node_load": self.get_node_load(),
            "resource_budget": {
                "daily_total": self.TOTAL_API_BUDGET,
                "allocated_today": sum(
                    t.get("resource_allocated", 0) for t in active
                ),
            },
        }
    
    # ── 内部方法 ──────────────────────────────────────────
    
    def _compute_attention(self, scores: dict) -> float:
        """计算多头注意力加权总分"""
        total = 0.0
        for head, config in self.HEADS.items():
            total += scores.get(head, 0.0) * config["weight"]
        return min(1.0, max(0.0, total))
    
    def _save_state(self):
        state = {
            "tasks": self.tasks,
            "stats": self.stats,
            "saved_at": time.time(),
        }
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with open(self.state_path, "w") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"⚠️ 注意力状态保存失败: {e}")
    
    def _load_state(self):
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, "r") as f:
                state = json.load(f)
            self.tasks = state.get("tasks", {})
            self.stats = state.get("stats", self.stats)
        except Exception as e:
            print(f"⚠️ 注意力状态加载失败: {e}")


if __name__ == "__main__":
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        state_path = f.name
    
    engine = AttentionEngine(state_path=state_path)
    
    # 注册任务
    print("=== 注册任务 ===")
    r1 = engine.register_task("TASK-001", "论文模块开发", "qoder",
                              urgency=0.9, importance=0.8, innovation=0.7)
    print(f"  TASK-001: attention={r1['attention_score']}")
    
    r2 = engine.register_task("TASK-002", "围棋训练Day5", "zhugexia",
                              urgency=0.6, importance=0.7, innovation=0.5)
    print(f"  TASK-002: attention={r2['attention_score']}")
    
    r3 = engine.register_task("TASK-003", "PPT模板设计", "student_a",
                              urgency=0.4, importance=0.5, innovation=0.8)
    print(f"  TASK-003: attention={r3['attention_score']}")
    
    # 资源分配
    print("\n=== 资源分配 ===")
    alloc = engine.allocate_resources()
    for tid, info in alloc.items():
        print(f"  {tid}: {info['title']} → {info['tokens_allocated']} tokens ({info['ratio']*100:.1f}%)")
    
    # 注意力排名
    print("\n=== 注意力排名 ===")
    ranking = engine.get_attention_ranking()
    for r in ranking:
        print(f"  #{r['rank']} {r['task_id']} ({r['title']}): {r['attention']}")
    
    import os
    os.unlink(state_path)
    print("\n✅ 注意力引擎测试完成")
