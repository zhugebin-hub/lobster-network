#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 V5.0 — 拓扑引擎 (Topology Engine)
核心原理: 结构随任务演化，成功模式固化，过时模式降解
- 任务驱动拓扑: 每个任务生成临时协作拓扑
- 结构演化: 成功模式固化为"协作模板"
- 结构降解: 过时模板自动淘汰
- 健康度监控: 避免过度耦合或过度松散

作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20
"""

import json
import time
import os
from typing import Dict, List, Optional, Tuple, Set
from collections import defaultdict

class TopologyEngine:
    """拓扑引擎 — 动态自适应组织结构管理"""
    
    # 拓扑健康度参数
    IDEAL_DENSITY_MIN = 0.3    # 理想连接密度下限
    IDEAL_DENSITY_MAX = 0.8    # 理想连接密度上限
    TEMPLATE_MIN_USES = 3      # 模板固化最低使用次数
    TEMPLATE_DECAY_DAYS = 30   # 模板无使用后降解天数
    TEMPLATE_DECAY_RATE = 0.9  # 每次降解衰减率
    
    def __init__(self, state_path: str = None):
        self.state_path = state_path or os.path.join(
            os.path.dirname(__file__), "topology_state.json"
        )
        # 当前活跃拓扑: topology_id -> topology_data
        self.active_topologies: Dict[str, dict] = {}
        # 协作模板库: template_id -> template_data
        self.templates: Dict[str, dict] = {}
        # 节点角色: node_id -> role_history
        self.node_roles: Dict[str, List[dict]] = defaultdict(list)
        # 统计
        self.stats = {
            "total_topologies_created": 0,
            "total_templates_formed": 0,
            "total_templates_decayed": 0,
            "current_health_score": 0.5,
        }
        self._load_state()
    
    # ── 动态拓扑生成 ──────────────────────────────────────
    
    def create_topology(self, task_id: str, participants: List[str],
                        topology_type: str = "star",
                        coordinator: str = None) -> str:
        """
        为任务创建临时协作拓扑
        topology_type:
          - star: 星型（一个中心协调者）
          - chain: 链式（A→B→C传递）
          - mesh: 网状（全连接）
          - tree: 树型（层级结构）
        """
        topology_id = f"TOPO-{task_id}-{int(time.time())}"
        
        # 根据类型生成连接
        connections = self._generate_connections(participants, topology_type, coordinator)
        
        topology = {
            "topology_id": topology_id,
            "task_id": task_id,
            "type": topology_type,
            "participants": participants,
            "coordinator": coordinator,
            "connections": connections,
            "created_at": time.time(),
            "status": "active",
            "use_count": 0,
            "success_count": 0,
        }
        
        self.active_topologies[topology_id] = topology
        self.stats["total_topologies_created"] += 1
        
        # 记录节点角色
        self._record_roles(task_id, participants, topology_type, coordinator)
        
        self._save_state()
        return topology_id
    
    def complete_topology(self, topology_id: str, success: bool = True):
        """完成拓扑，检查是否可固化为模板"""
        if topology_id not in self.active_topologies:
            return {"error": f"拓扑 {topology_id} 不存在"}
        
        topo = self.active_topologies[topology_id]
        topo["status"] = "completed" if success else "failed"
        topo["completed_at"] = time.time()
        topo["use_count"] += 1
        if success:
            topo["success_count"] += 1
        
        # 检查是否可固化为模板
        if topo["success_count"] >= self.TEMPLATE_MIN_USES:
            template_id = self._solidify_template(topo)
            self._save_state()
            return {
                "topology_id": topology_id,
                "status": topo["status"],
                "template_formed": template_id,
            }
        
        self._save_state()
        return {"topology_id": topology_id, "status": topo["status"]}
    
    # ── 协作模板管理 ──────────────────────────────────────
    
    def _solidify_template(self, topology: dict) -> str:
        """将成功的拓扑固化为协作模板"""
        # 生成模板签名（基于参与者集合+拓扑类型）
        sig = self._topology_signature(topology)
        
        # 检查是否已有相同模板
        for tid, tmpl in self.templates.items():
            if tmpl["signature"] == sig:
                tmpl["use_count"] += 1
                tmpl["last_used"] = time.time()
                return tid
        
        # 创建新模板
        template_id = f"TMPL-{len(self.templates)+1:03d}"
        self.templates[template_id] = {
            "template_id": template_id,
            "signature": sig,
            "type": topology["type"],
            "participants": topology["participants"],
            "coordinator": topology.get("coordinator"),
            "connections": topology["connections"],
            "use_count": 1,
            "success_rate": topology["success_count"] / max(topology["use_count"], 1),
            "created_at": time.time(),
            "last_used": time.time(),
            "health": 1.0,
        }
        
        self.stats["total_templates_formed"] += 1
        return template_id
    
    def find_matching_template(self, participants: List[str], 
                               topology_type: str = None) -> Optional[dict]:
        """查找匹配的协作模板"""
        sig_parts = sorted(participants)
        
        best_match = None
        best_score = 0
        
        for tid, tmpl in self.templates.items():
            if tmpl["health"] < 0.1:
                continue  # 已降解的模板跳过
            
            # 参与者匹配度
            tmpl_parts = sorted(tmpl["participants"])
            overlap = len(set(sig_parts) & set(tmpl_parts))
            match_ratio = overlap / max(len(sig_parts), 1)
            
            # 类型匹配
            type_match = 1.0 if (not topology_type or tmpl["type"] == topology_type) else 0.5
            
            score = match_ratio * type_match * tmpl["health"]
            
            if score > best_score:
                best_score = score
                best_match = tmpl
        
        return best_match
    
    def decay_templates(self):
        """降解长期未使用的模板"""
        now = time.time()
        decayed = 0
        
        for tid, tmpl in list(self.templates.items()):
            days_unused = (now - tmpl["last_used"]) / 86400
            
            if days_unused > self.TEMPLATE_DECAY_DAYS:
                tmpl["health"] *= self.TEMPLATE_DECAY_RATE
                
                if tmpl["health"] < 0.01:
                    # 完全降解，删除模板
                    del self.templates[tid]
                    self.stats["total_templates_decayed"] += 1
                    decayed += 1
        
        self._save_state()
        return decayed
    
    # ── 拓扑健康度 ────────────────────────────────────────
    
    def assess_health(self, all_nodes: List[str] = None) -> dict:
        """
        评估当前网络拓扑健康度
        指标:
        1. 连接密度: 实际连接 / 最大可能连接
        2. 角色多样性: 节点是否承担多种角色
        3. 模板活跃度: 模板被使用的频率
        4. 孤立节点: 无连接的节点比例
        """
        if not all_nodes:
            all_nodes = list(set(
                n for topo in self.active_topologies.values()
                for n in topo["participants"]
            ))
        
        n = len(all_nodes)
        if n == 0:
            return {"health_score": 0, "issues": ["无活跃节点"]}
        
        # 1. 连接密度
        all_connections = set()
        for topo in self.active_topologies.values():
            if topo["status"] == "active":
                for conn in topo["connections"]:
                    edge = tuple(sorted([conn["from"], conn["to"]]))
                    all_connections.add(edge)
        
        max_connections = n * (n - 1) / 2
        density = len(all_connections) / max(max_connections, 1)
        
        # 2. 角色多样性
        role_diversity = 0
        for node in all_nodes:
            roles = self.node_roles.get(node, [])
            unique_roles = len(set(r["role"] for r in roles[-10:]))
            role_diversity += min(1.0, unique_roles / 3)
        role_diversity /= max(n, 1)
        
        # 3. 模板活跃度
        active_templates = sum(1 for t in self.templates.values() if t["health"] > 0.3)
        template_activity = min(1.0, active_templates / max(n, 1))
        
        # 4. 孤立节点
        connected_nodes = set()
        for conn in all_connections:
            connected_nodes.update(conn)
        isolated_ratio = 1 - len(connected_nodes & set(all_nodes)) / max(n, 1)
        
        # 综合健康度
        health_score = (
            self._score_density(density) * 0.3 +
            role_diversity * 0.2 +
            template_activity * 0.2 +
            (1 - isolated_ratio) * 0.3
        )
        
        # 诊断问题
        issues = []
        if density < self.IDEAL_DENSITY_MIN:
            issues.append(f"连接密度过低 ({density:.2f})，网络过于松散")
        elif density > self.IDEAL_DENSITY_MAX:
            issues.append(f"连接密度过高 ({density:.2f})，可能存在过度耦合")
        
        if isolated_ratio > 0.3:
            issues.append(f"孤立节点过多 ({isolated_ratio*100:.0f}%)")
        
        if role_diversity < 0.3:
            issues.append("角色多样性不足，节点功能单一")
        
        self.stats["current_health_score"] = round(health_score, 3)
        
        return {
            "health_score": round(health_score, 3),
            "metrics": {
                "connection_density": round(density, 3),
                "role_diversity": round(role_diversity, 3),
                "template_activity": round(template_activity, 3),
                "isolated_ratio": round(isolated_ratio, 3),
            },
            "issues": issues,
            "active_topologies": len([t for t in self.active_topologies.values() 
                                      if t["status"] == "active"]),
            "active_templates": active_templates,
            "total_nodes": n,
        }
    
    # ── 拓扑可视化 ────────────────────────────────────────
    
    def get_topology_map(self) -> dict:
        """获取当前拓扑地图"""
        active = [t for t in self.active_topologies.values() if t["status"] == "active"]
        
        return {
            "topologies": [
                {
                    "id": t["topology_id"],
                    "task_id": t["task_id"],
                    "type": t["type"],
                    "participants": t["participants"],
                    "connections": t["connections"],
                }
                for t in active
            ],
            "templates": [
                {
                    "id": t["template_id"],
                    "type": t["type"],
                    "participants": t["participants"],
                    "health": round(t["health"], 3),
                    "use_count": t["use_count"],
                }
                for t in sorted(self.templates.values(), 
                               key=lambda x: x["health"], reverse=True)
            ],
        }
    
    # ── 内部方法 ──────────────────────────────────────────
    
    def _generate_connections(self, participants: List[str], 
                              topology_type: str,
                              coordinator: str = None) -> List[dict]:
        """根据拓扑类型生成连接"""
        connections = []
        
        if topology_type == "star":
            # 星型: coordinator连接所有其他节点
            center = coordinator or participants[0]
            for p in participants:
                if p != center:
                    connections.append({"from": center, "to": p, "type": "bidirectional"})
        
        elif topology_type == "chain":
            # 链式: A→B→C→...
            for i in range(len(participants) - 1):
                connections.append({
                    "from": participants[i], 
                    "to": participants[i+1], 
                    "type": "directed"
                })
        
        elif topology_type == "mesh":
            # 网状: 全连接
            for i in range(len(participants)):
                for j in range(i+1, len(participants)):
                    connections.append({
                        "from": participants[i],
                        "to": participants[j],
                        "type": "bidirectional"
                    })
        
        elif topology_type == "tree":
            # 树型: 二分树结构
            for i in range(1, len(participants)):
                parent_idx = (i - 1) // 2
                connections.append({
                    "from": participants[parent_idx],
                    "to": participants[i],
                    "type": "directed"
                })
        
        return connections
    
    def _topology_signature(self, topology: dict) -> str:
        """生成拓扑签名"""
        parts = sorted(topology["participants"])
        return f"{topology['type']}:{','.join(parts)}"
    
    def _record_roles(self, task_id: str, participants: List[str],
                      topology_type: str, coordinator: str = None):
        """记录节点角色"""
        for p in participants:
            if p == coordinator:
                role = "coordinator"
            elif topology_type == "star" and p == participants[0]:
                role = "coordinator"
            else:
                role = "participant"
            
            self.node_roles[p].append({
                "task_id": task_id,
                "role": role,
                "topology_type": topology_type,
                "timestamp": time.time(),
            })
    
    def _score_density(self, density: float) -> float:
        """连接密度评分（理想区间内得分高）"""
        if self.IDEAL_DENSITY_MIN <= density <= self.IDEAL_DENSITY_MAX:
            return 1.0
        elif density < self.IDEAL_DENSITY_MIN:
            return density / self.IDEAL_DENSITY_MIN
        else:
            return max(0, 1 - (density - self.IDEAL_DENSITY_MAX) / (1 - self.IDEAL_DENSITY_MAX))
    
    def _save_state(self):
        state = {
            "active_topologies": self.active_topologies,
            "templates": self.templates,
            "node_roles": dict(self.node_roles),
            "stats": self.stats,
            "saved_at": time.time(),
        }
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with open(self.state_path, "w") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"⚠️ 拓扑状态保存失败: {e}")
    
    def _load_state(self):
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, "r") as f:
                state = json.load(f)
            self.active_topologies = state.get("active_topologies", {})
            self.templates = state.get("templates", {})
            self.node_roles = defaultdict(list, state.get("node_roles", {}))
            self.stats = state.get("stats", self.stats)
        except Exception as e:
            print(f"⚠️ 拓扑状态加载失败: {e}")


if __name__ == "__main__":
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        state_path = f.name
    
    engine = TopologyEngine(state_path=state_path)
    
    # 创建不同拓扑
    print("=== 创建拓扑 ===")
    t1 = engine.create_topology("TASK-001", ["coach", "student_a", "qoder"], 
                                "star", coordinator="coach")
    print(f"  星型拓扑: {t1}")
    
    t2 = engine.create_topology("TASK-002", ["zhugexia", "qoder", "student_a"], "chain")
    print(f"  链式拓扑: {t2}")
    
    t3 = engine.create_topology("TASK-003", ["coach", "student_a", "qoder", "zhugexia"], "mesh")
    print(f"  网状拓扑: {t3}")
    
    # 完成拓扑（模拟多次成功以触发模板固化）
    for _ in range(3):
        engine.complete_topology(t1, success=True)
    
    # 健康度评估
    print("\n=== 健康度评估 ===")
    health = engine.assess_health(["coach", "student_a", "qoder", "zhugexia"])
    print(f"  健康度: {health['health_score']}")
    print(f"  指标: {health['metrics']}")
    print(f"  问题: {health['issues']}")
    
    # 模板查找
    print("\n=== 模板库 ===")
    topo_map = engine.get_topology_map()
    print(f"  活跃拓扑: {len(topo_map['topologies'])}")
    print(f"  模板数: {len(topo_map['templates'])}")
    for tmpl in topo_map["templates"]:
        print(f"    {tmpl['id']}: {tmpl['type']} 健康度={tmpl['health']}")
    
    import os
    os.unlink(state_path)
    print("\n✅ 拓扑引擎测试完成")
