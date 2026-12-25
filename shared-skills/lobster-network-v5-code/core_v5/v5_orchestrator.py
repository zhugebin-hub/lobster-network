#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 V5.0 — 总协调器 (V5 Orchestrator)
整合四大引擎: 赫布学习 + 注意力 + 涌现 + 拓扑
实现完整的"信息物理学"驱动的多智能体协作

工作流:
1. 任务到达 → 注意力引擎评估优先级
2. 涌现引擎发起去中心化协商
3. 赫布图谱推荐最优团队（基于历史协作权重）
4. 拓扑引擎生成协作结构
5. 执行完成后 → 赫布学习更新连接权重
6. 成功模式 → 拓扑引擎固化为模板

作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20
"""

import json
import time
import os
from typing import Dict, List, Optional

# 导入四大引擎
from .hebbian_graph import HebbianGraph
from .attention_engine import AttentionEngine
from .emergence_engine import EmergenceEngine
from .topology_engine import TopologyEngine


class V5Orchestrator:
    """V5.0 总协调器 — 信息物理学驱动的多智能体协作"""
    
    def __init__(self, state_dir: str = None):
        self.state_dir = state_dir or os.path.dirname(__file__)
        
        # 初始化四大引擎
        self.hebbian = HebbianGraph(
            state_path=os.path.join(self.state_dir, "hebbian_state.json")
        )
        self.attention = AttentionEngine(
            state_path=os.path.join(self.state_dir, "attention_state.json")
        )
        self.emergence = EmergenceEngine(
            state_path=os.path.join(self.state_dir, "emergence_state.json")
        )
        self.topology = TopologyEngine(
            state_path=os.path.join(self.state_dir, "topology_state.json")
        )
        
        # 运行日志
        self.decision_log: List[dict] = []
    
    # ── 节点管理 ──────────────────────────────────────────
    
    def register_node(self, node_id: str, capabilities: List[str],
                      metadata: dict = None):
        """注册新节点到所有引擎"""
        # 赫布图谱
        self.hebbian.register_node(node_id, capabilities, metadata)
        
        # 涌现引擎
        confidence = {c: 0.7 for c in capabilities}
        self.emergence.declare_capability(node_id, capabilities, confidence)
        
        self._log("register_node", {
            "node_id": node_id,
            "capabilities": capabilities,
        })
        
        return {
            "node_id": node_id,
            "status": "registered",
            "engines_updated": ["hebbian", "emergence"],
        }
    
    # ── 核心工作流: 任务处理 ──────────────────────────────
    
    def process_task(self, task_id: str, title: str,
                     required_capabilities: List[str],
                     urgency: float = 0.5,
                     importance: float = 0.5,
                     innovation: float = 0.3,
                     deadline: float = None,
                     auto_assign: bool = True) -> dict:
        """
        完整的V5.0任务处理流程:
        1. 注意力评估
        2. 涌现协商
        3. 赫布推荐
        4. 拓扑生成
        5. 资源分配
        """
        result = {
            "task_id": task_id,
            "title": title,
            "steps": [],
            "final_assignment": None,
        }
        
        # ── Step 1: 注意力评估 ──
        attn_result = self.attention.register_task(
            task_id, title,
            urgency=urgency,
            importance=importance,
            innovation=innovation,
            deadline=deadline,
        )
        result["steps"].append({
            "engine": "attention",
            "action": "register_task",
            "attention_score": attn_result["attention_score"],
            "scores": attn_result["scores"],
        })
        
        # ── Step 2: 赫布推荐团队 ──
        hebbian_team = self.hebbian.recommend_team(
            required_capabilities, team_size=3
        )
        result["steps"].append({
            "engine": "hebbian",
            "action": "recommend_team",
            "team": hebbian_team,
        })
        
        # ── Step 3: 涌现协商 ──
        if auto_assign:
            negotiation = self.emergence.auto_negotiate(
                task_id, title, required_capabilities
            )
        else:
            proposal_id = self.emergence.create_proposal(
                task_id, title, required_capabilities
            )
            negotiation = {"proposal_id": proposal_id, "result": "pending"}
        
        result["steps"].append({
            "engine": "emergence",
            "action": "negotiate",
            "result": negotiation,
        })
        
        # ── Step 4: 确定最终分配 ──
        winner = negotiation.get("winner")
        if not winner and hebbian_team:
            winner = hebbian_team[0]["node_id"]
        
        # 选择团队成员
        team_members = [winner] if winner else []
        for member in hebbian_team:
            if member["node_id"] not in team_members:
                team_members.append(member["node_id"])
        
        # ── Step 5: 生成拓扑 ──
        if len(team_members) >= 2:
            topo_type = "star" if len(team_members) <= 3 else "mesh"
            topo_id = self.topology.create_topology(
                task_id, team_members, topo_type, coordinator=winner
            )
            result["steps"].append({
                "engine": "topology",
                "action": "create_topology",
                "topology_id": topo_id,
                "type": topo_type,
            })
        
        # ── Step 6: 资源分配 ──
        self.attention.update_task_score(task_id, assignee=winner)
        allocation = self.attention.allocate_resources()
        
        result["final_assignment"] = {
            "coordinator": winner,
            "team": team_members,
            "attention_score": attn_result["attention_score"],
            "tokens_allocated": allocation.get(task_id, {}).get("tokens_allocated", 0),
        }
        
        self._log("process_task", result["final_assignment"])
        
        return result
    
    # ── 任务完成反馈 ──────────────────────────────────────
    
    def task_completed(self, task_id: str, success: bool,
                       participants: List[str] = None,
                       quality_score: float = None):
        """
        任务完成后的反馈循环:
        1. 赫布学习更新连接权重
        2. 注意力衰减
        3. 拓扑完成/固化
        """
        feedback = {"task_id": task_id, "success": success, "updates": []}
        
        # 1. 赫布学习: 更新所有参与者之间的连接
        if participants and len(participants) >= 2:
            for i in range(len(participants)):
                for j in range(i+1, len(participants)):
                    update = self.hebbian.reinforce(
                        participants[i], participants[j],
                        success=success,
                        task_id=task_id,
                    )
                    feedback["updates"].append({"engine": "hebbian", "detail": update})
        
        # 2. 注意力: 标记完成
        attn_update = self.attention.complete_task(task_id, success)
        feedback["updates"].append({"engine": "attention", "detail": attn_update})
        
        # 3. 涌现: 检测新模式
        patterns = self.emergence.detect_emergent_patterns()
        feedback["updates"].append({
            "engine": "emergence",
            "new_patterns": len(patterns),
        })
        
        self._log("task_completed", feedback)
        return feedback
    
    # ── 系统维护 ──────────────────────────────────────────
    
    def run_maintenance(self):
        """执行系统维护（建议每天运行一次）"""
        results = {}
        
        # 赫布: 衰减弱连接
        results["hebbian_decay"] = self.hebbian.apply_decay()
        
        # 注意力: 衰减过期任务
        results["attention_decay"] = self.attention.apply_decay()
        
        # 拓扑: 降解过时模板
        results["template_decay"] = self.topology.decay_templates()
        
        # 健康度评估
        results["health"] = self.topology.assess_health()
        
        return results
    
    # ── 全局仪表盘 ────────────────────────────────────────
    
    def get_dashboard(self) -> dict:
        """获取V5.0全局仪表盘"""
        return {
            "version": "V5.0",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            
            # 赫布图谱
            "hebbian": self.hebbian.get_graph_summary(),
            
            # 注意力
            "attention": self.attention.get_dashboard(),
            
            # 涌现
            "emergence": {
                "total_proposals": self.emergence.stats["total_proposals"],
                "total_completed": self.emergence.stats["total_completed"],
                "emergent_patterns": self.emergence.stats["total_emergent_patterns"],
                "active_declarations": len(self.emergence.declarations),
            },
            
            # 拓扑
            "topology": self.topology.assess_health(),
            
            # 最近决策
            "recent_decisions": self.decision_log[-10:],
        }
    
    def get_heatmap(self) -> dict:
        """获取综合热力图"""
        return {
            "hebbian_weights": self.hebbian.get_heatmap(),
            "attention_scores": self.attention.get_heatmap(),
        }
    
    # ── 内部方法 ──────────────────────────────────────────
    
    def _log(self, action: str, data: dict):
        self.decision_log.append({
            "action": action,
            "data": data,
            "timestamp": time.time(),
        })
        # 保留最近100条
        if len(self.decision_log) > 100:
            self.decision_log = self.decision_log[-100:]


# ── 独立测试 ──────────────────────────────────────────
if __name__ == "__main__":
    import tempfile
    tmpdir = tempfile.mkdtemp()
    
    orch = V5Orchestrator(state_dir=tmpdir)
    
    # 注册节点
    print("=== 注册节点 ===")
    for node_id, caps in [
        ("student_a", ["文档", "PPT", "数据分析"]),
        ("zhugexia", ["数据处理", "可视化", "围棋"]),
        ("qoder", ["代码", "架构", "AI"]),
        ("coach", ["架构", "教练", "全栈", "文档"]),
    ]:
        r = orch.register_node(node_id, caps)
        print(f"  {r['node_id']}: {r['status']}")
    
    # 处理任务
    print("\n=== 处理任务 ===")
    result = orch.process_task(
        "TASK-001", "论文数据可视化模块",
        required_capabilities=["数据处理", "可视化", "代码"],
        urgency=0.8, importance=0.9, innovation=0.6,
    )
    print(f"  注意力分数: {result['final_assignment']['attention_score']}")
    print(f"  协调者: {result['final_assignment']['coordinator']}")
    print(f"  团队: {result['final_assignment']['team']}")
    print(f"  分配tokens: {result['final_assignment']['tokens_allocated']}")
    
    # 模拟任务完成
    print("\n=== 任务完成反馈 ===")
    feedback = orch.task_completed(
        "TASK-001", success=True,
        participants=["qoder", "zhugexia", "coach"],
    )
    for update in feedback["updates"]:
        print(f"  {update['engine']}: {update.get('detail', update.get('new_patterns', ''))}")
    
    # 全局仪表盘
    print("\n=== V5.0 仪表盘 ===")
    dashboard = orch.get_dashboard()
    print(f"  赫布节点: {dashboard['hebbian']['total_nodes']}")
    print(f"  赫布连接: {dashboard['hebbian']['total_edges']}")
    print(f"  活跃任务: {dashboard['attention']['summary']['active_tasks']}")
    print(f"  涌现模式: {dashboard['emergence']['emergent_patterns']}")
    print(f"  网络健康度: {dashboard['topology']['health_score']}")
    
    # 清理
    import shutil
    shutil.rmtree(tmpdir)
    print("\n✅ V5.0 总协调器测试完成")
