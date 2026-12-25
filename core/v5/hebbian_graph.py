#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 V5.0 — 赫布学习引擎 (Hebbian Graph)
核心原理: "Neurons that fire together, wire together"
- 协作成功 → 连接强化 → 下次优先协作
- 协作失败 → 连接弱化 → 下次避免组合
- 长期不活跃 → 连接衰减 → 自动剪枝

作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20
"""

import json
import time
import os
import math
from typing import Dict, List, Tuple, Optional
from collections import defaultdict

class HebbianGraph:
    """赫布学习协作图谱 — 节点间连接权重动态演化"""
    
    # 常量
    INITIAL_WEIGHT = 0.5      # 初始连接权重
    MAX_WEIGHT = 10.0         # 最大权重上限
    MIN_WEIGHT = 0.01         # 最小权重（低于此值剪枝）
    LEARNING_RATE = 0.3       # 学习率 Δ
    DECAY_RATE = 0.95         # 衰减系数（每次衰减周期）
    DECAY_INTERVAL = 86400    # 衰减间隔（秒）= 1天
    PRUNE_THRESHOLD = 0.05    # 剪枝阈值
    HISTORY_LIMIT = 100       # 每个连接保留的历史记录数
    
    def __init__(self, state_path: str = None):
        self.state_path = state_path or os.path.join(
            os.path.dirname(__file__), "hebbian_state.json"
        )
        # 权重矩阵: W[i][j] = float
        self.weights: Dict[str, Dict[str, float]] = defaultdict(
            lambda: defaultdict(lambda: self.INITIAL_WEIGHT)
        )
        # 协作历史: history[(i,j)] = [(timestamp, success, task_type), ...]
        self.history: Dict[str, List[Tuple]] = defaultdict(list)
        # 统计
        self.stats = {
            "total_reinforcements": 0,
            "total_penalties": 0,
            "total_prunes": 0,
            "total_decays": 0,
            "last_decay_time": time.time(),
        }
        # 节点注册表
        self.nodes: Dict[str, dict] = {}
        self._load_state()
    
    # ── 节点管理 ──────────────────────────────────────────
    
    def register_node(self, node_id: str, capabilities: List[str] = None,
                      metadata: dict = None):
        """注册节点及其能力"""
        self.nodes[node_id] = {
            "capabilities": capabilities or [],
            "metadata": metadata or {},
            "registered_at": time.time(),
            "last_active": time.time(),
        }
        # 确保自连接权重为MAX（自己最了解自己）
        self.weights[node_id][node_id] = self.MAX_WEIGHT
        self._save_state()
        return f"✅ 节点 {node_id} 已注册，能力: {capabilities}"
    
    def get_node_profile(self, node_id: str) -> dict:
        """获取节点画像"""
        if node_id not in self.nodes:
            return {"error": f"节点 {node_id} 未注册"}
        
        # 计算该节点的平均协作权重
        partners = self.weights[node_id]
        if len(partners) <= 1:  # 只有自连接
            avg_weight = self.INITIAL_WEIGHT
        else:
            avg_weight = sum(w for k, w in partners.items() if k != node_id) / (len(partners) - 1)
        
        return {
            "node_id": node_id,
            "capabilities": self.nodes[node_id]["capabilities"],
            "avg_collaboration_weight": round(avg_weight, 3),
            "active_connections": len([w for k, w in partners.items() 
                                       if k != node_id and w > self.PRUNE_THRESHOLD]),
            "last_active": self.nodes[node_id]["last_active"],
        }
    
    # ── 赫布学习核心 ──────────────────────────────────────
    
    def reinforce(self, node_a: str, node_b: str, 
                  success: bool, task_type: str = "general",
                  task_id: str = None):
        """
        赫布更新规则:
        - 成功协作: W += lr * (1 - W)  [接近上限时增长变慢]
        - 失败协作: W -= lr * W         [接近下限时下降变慢]
        """
        # 确保节点已注册
        if node_a not in self.nodes:
            self.register_node(node_a)
        if node_b not in self.nodes:
            self.register_node(node_b)
        
        # 当前权重
        w = self.weights[node_a][node_b]
        
        if success:
            # 成功强化: 增长量随权重增大而减小（对数增长）
            delta = self.LEARNING_RATE * (1 - w / self.MAX_WEIGHT)
            self.weights[node_a][node_b] = min(w + delta, self.MAX_WEIGHT)
            self.weights[node_b][node_a] = min(
                self.weights[node_b][node_a] + delta, self.MAX_WEIGHT
            )
            self.stats["total_reinforcements"] += 1
        else:
            # 失败惩罚: 下降量随权重减小而减小（指数衰减）
            delta = self.LEARNING_RATE * (w / self.MAX_WEIGHT)
            self.weights[node_a][node_b] = max(w - delta, self.MIN_WEIGHT)
            self.weights[node_b][node_a] = max(
                self.weights[node_b][node_a] - delta, self.MIN_WEIGHT
            )
            self.stats["total_penalties"] += 1
        
        # 记录历史
        history_key = self._edge_key(node_a, node_b)
        self.history[history_key].append((time.time(), success, task_type, task_id))
        if len(self.history[history_key]) > self.HISTORY_LIMIT:
            self.history[history_key] = self.history[history_key][-self.HISTORY_LIMIT:]
        
        # 更新活跃时间
        self.nodes[node_a]["last_active"] = time.time()
        self.nodes[node_b]["last_active"] = time.time()
        
        self._save_state()
        
        new_w = self.weights[node_a][node_b]
        direction = "↑" if success else "↓"
        return f"赫布更新 {direction}: {node_a}↔{node_b} W={w:.3f}→{new_w:.3f} (Δ={delta:+.3f})"
    
    def get_weight(self, node_a: str, node_b: str) -> float:
        """获取两个节点之间的连接权重"""
        return self.weights[node_a][node_b]
    
    def get_success_rate(self, node_a: str, node_b: str) -> float:
        """计算两个节点的历史协作成功率"""
        key = self._edge_key(node_a, node_b)
        records = self.history.get(key, [])
        if not records:
            return 0.5  # 无历史数据时返回中性值
        successes = sum(1 for _, s, _, _ in records if s)
        return successes / len(records)
    
    # ── 连接衰减与剪枝 ────────────────────────────────────
    
    def apply_decay(self):
        """对所有连接应用时间衰减（模拟遗忘）"""
        now = time.time()
        if now - self.stats["last_decay_time"] < self.DECAY_INTERVAL:
            return 0  # 未到衰减周期
        
        pruned = 0
        decayed = 0
        
        for i in list(self.weights.keys()):
            for j in list(self.weights[i].keys()):
                if i == j:  # 跳过自连接
                    continue
                old_w = self.weights[i][j]
                new_w = old_w * self.DECAY_RATE
                
                if new_w < self.PRUNE_THRESHOLD:
                    # 剪枝
                    del self.weights[i][j]
                    pruned += 1
                else:
                    self.weights[i][j] = new_w
                    decayed += 1
        
        self.stats["total_decays"] += 1
        self.stats["total_prunes"] += pruned
        self.stats["last_decay_time"] = now
        self._save_state()
        
        return f"衰减完成: {decayed}条连接衰减, {pruned}条连接被剪枝"
    
    def prune_weak_connections(self):
        """主动剪枝弱连接"""
        pruned = 0
        for i in list(self.weights.keys()):
            for j in list(self.weights[i].keys()):
                if i != j and self.weights[i][j] < self.PRUNE_THRESHOLD:
                    del self.weights[i][j]
                    pruned += 1
        self.stats["total_prunes"] += pruned
        self._save_state()
        return pruned
    
    # ── 团队推荐 ──────────────────────────────────────────
    
    def recommend_team(self, required_capabilities: List[str], 
                       team_size: int = 3) -> List[dict]:
        """
        基于赫布权重推荐最优协作团队
        算法: 贪心选择，每次选与已选团队总权重最高的节点
        """
        if not self.nodes:
            return []
        
        # 筛选有相关能力的节点
        candidates = []
        for node_id, info in self.nodes.items():
            caps = set(info.get("capabilities", []))
            overlap = len(caps & set(required_capabilities))
            if overlap > 0 or not required_capabilities:
                candidates.append((node_id, overlap))
        
        if not candidates:
            # 无匹配能力的节点，返回所有节点
            candidates = [(nid, 0) for nid in self.nodes]
        
        # 贪心组队
        team = []
        remaining = list(candidates)
        
        for _ in range(min(team_size, len(remaining))):
            best_node = None
            best_score = -1
            
            for node_id, cap_overlap in remaining:
                # 综合评分 = 能力匹配度 * 2 + 与已选团队的赫布权重之和
                team_weight = sum(
                    self.weights[node_id].get(member["node_id"], self.INITIAL_WEIGHT)
                    for member in team
                ) if team else 0
                
                score = cap_overlap * 2 + team_weight
                
                if score > best_score:
                    best_score = score
                    best_node = node_id
            
            if best_node:
                team.append({
                    "node_id": best_node,
                    "capabilities": self.nodes[best_node]["capabilities"],
                    "team_synergy": round(best_score, 3),
                })
                remaining = [(n, c) for n, c in remaining if n != best_node]
        
        return team
    
    # ── 可视化 ────────────────────────────────────────────
    
    def get_graph_summary(self) -> dict:
        """获取图谱摘要"""
        all_edges = []
        seen = set()
        
        for i in self.weights:
            for j in self.weights[i]:
                if i != j:
                    edge = tuple(sorted([i, j]))
                    if edge not in seen:
                        seen.add(edge)
                        all_edges.append({
                            "nodes": list(edge),
                            "weight": round(self.weights[i][j], 3),
                            "success_rate": round(self.get_success_rate(*edge), 3),
                            "history_count": len(self.history.get(
                                self._edge_key(*edge), []
                            )),
                        })
        
        if not all_edges:
            avg_weight = 0
            max_weight = 0
        else:
            avg_weight = sum(e["weight"] for e in all_edges) / len(all_edges)
            max_weight = max(e["weight"] for e in all_edges)
        
        return {
            "version": "V5.0",
            "total_nodes": len(self.nodes),
            "total_edges": len(all_edges),
            "avg_weight": round(avg_weight, 3),
            "max_weight": round(max_weight, 3),
            "strongest_bond": max(all_edges, key=lambda e: e["weight"]) if all_edges else None,
            "weakest_bond": min(all_edges, key=lambda e: e["weight"]) if all_edges else None,
            "stats": self.stats,
            "edges": sorted(all_edges, key=lambda e: e["weight"], reverse=True),
        }
    
    def get_heatmap(self) -> List[List]:
        """生成权重热力图矩阵"""
        node_ids = sorted(self.nodes.keys())
        matrix = []
        for i in node_ids:
            row = []
            for j in node_ids:
                row.append(round(self.weights[i][j], 3))
            matrix.append(row)
        return {"nodes": node_ids, "matrix": matrix}
    
    # ── 持久化 ────────────────────────────────────────────
    
    def _edge_key(self, a: str, b: str) -> str:
        return f"{min(a,b)}:{max(a,b)}"
    
    def _save_state(self):
        """保存状态到JSON"""
        state = {
            "weights": {k: dict(v) for k, v in self.weights.items()},
            "history": {k: v for k, v in self.history.items()},
            "nodes": self.nodes,
            "stats": self.stats,
            "saved_at": time.time(),
        }
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with open(self.state_path, "w") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"⚠️ 赫布状态保存失败: {e}")
    
    def _load_state(self):
        """从JSON加载状态"""
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, "r") as f:
                state = json.load(f)
            
            # 恢复权重
            for i, edges in state.get("weights", {}).items():
                for j, w in edges.items():
                    self.weights[i][j] = w
            
            # 恢复历史
            for key, records in state.get("history", {}).items():
                self.history[key] = [tuple(r) for r in records]
            
            # 恢复节点
            self.nodes = state.get("nodes", {})
            self.stats = state.get("stats", self.stats)
            
        except Exception as e:
            print(f"⚠️ 赫布状态加载失败: {e}")


# ── 独立测试 ──────────────────────────────────────────
if __name__ == "__main__":
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        state_path = f.name
    
    graph = HebbianGraph(state_path=state_path)
    
    # 注册节点
    graph.register_node("student_a", ["文档", "PPT", "数据分析"])
    graph.register_node("zhugexia", ["数据处理", "可视化", "围棋"])
    graph.register_node("qoder", ["代码", "架构", "AI"])
    graph.register_node("coach", ["架构", "教练", "全栈"])
    
    # 模拟协作
    print("=== 赫布学习模拟 ===")
    print(graph.reinforce("student_a", "coach", True, "文档协作"))
    print(graph.reinforce("student_a", "coach", True, "PPT制作"))
    print(graph.reinforce("student_a", "qoder", False, "代码协作"))
    print(graph.reinforce("zhugexia", "qoder", True, "数据可视化"))
    print(graph.reinforce("zhugexia", "coach", True, "围棋训练"))
    
    # 团队推荐
    print("\n=== 团队推荐 ===")
    team = graph.recommend_team(["文档", "代码", "数据"], team_size=3)
    for member in team:
        print(f"  {member['node_id']}: 协同度={member['team_synergy']}")
    
    # 图谱摘要
    print("\n=== 图谱摘要 ===")
    summary = graph.get_graph_summary()
    print(f"  节点数: {summary['total_nodes']}")
    print(f"  连接数: {summary['total_edges']}")
    print(f"  平均权重: {summary['avg_weight']}")
    print(f"  最强连接: {summary['strongest_bond']}")
    
    # 清理
    os.unlink(state_path)
    print("\n✅ 赫布学习引擎测试完成")
