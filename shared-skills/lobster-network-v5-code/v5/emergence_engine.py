#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 V5.0 — 涌现引擎 (Emergence Engine)
核心原理: 简单个体规则 → 复杂群体智能
- 去中心化协商: 节点自主竞标，无需中央调度
- 能力宣言: 每个节点发布自己的能力边界
- 群体协商: 多轮投票/竞标达成共识
- 涌现检测: 监控是否出现预期外的协作模式

作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20
"""

import json
import time
import os
import random
import hashlib
from typing import Dict, List, Optional, Tuple
from collections import defaultdict

class EmergenceEngine:
    """涌现引擎 — 去中心化自组织协商系统"""
    
    # 协商协议参数
    BID_TIMEOUT = 3600        # 竞标超时（秒）= 1小时
    VOTE_THRESHOLD = 0.6      # 投票通过阈值
    MAX_BID_ROUNDS = 3        # 最大竞标轮数
    MIN_BIDDERS = 1           # 最少竞标者数
    
    def __init__(self, state_path: str = None):
        self.state_path = state_path or os.path.join(
            os.path.dirname(__file__), "emergence_state.json"
        )
        # 能力宣言: node_id -> capabilities
        self.declarations: Dict[str, dict] = {}
        # 活跃协商: proposal_id -> proposal_data
        self.proposals: Dict[str, dict] = {}
        # 涌现模式库: pattern_id -> pattern_data
        self.emergent_patterns: Dict[str, dict] = {}
        # 历史协商记录
        self.negotiation_history: List[dict] = []
        # 统计
        self.stats = {
            "total_proposals": 0,
            "total_completed": 0,
            "total_failed": 0,
            "total_emergent_patterns": 0,
            "avg_negotiation_rounds": 0,
        }
        self._load_state()
    
    # ── 能力宣言（去中心化基础）──────────────────────────
    
    def declare_capability(self, node_id: str, capabilities: List[str],
                           confidence: Dict[str, float] = None,
                           availability: float = 1.0):
        """
        节点发布能力宣言
        confidence: 每项能力的自信度 0-1
        availability: 当前可用度 0-1（1=完全空闲）
        """
        self.declarations[node_id] = {
            "capabilities": capabilities,
            "confidence": confidence or {c: 0.7 for c in capabilities},
            "availability": availability,
            "declared_at": time.time(),
            "updated_at": time.time(),
        }
        self._save_state()
        
        return {
            "node_id": node_id,
            "capabilities": capabilities,
            "availability": availability,
        }
    
    def update_availability(self, node_id: str, availability: float):
        """更新节点可用度"""
        if node_id in self.declarations:
            self.declarations[node_id]["availability"] = max(0, min(1, availability))
            self.declarations[node_id]["updated_at"] = time.time()
            self._save_state()
    
    def find_capable_nodes(self, required_capability: str, 
                           min_confidence: float = 0.3) -> List[dict]:
        """查找具备特定能力的节点"""
        results = []
        for node_id, decl in self.declarations.items():
            if required_capability in decl["capabilities"]:
                confidence = decl["confidence"].get(required_capability, 0.5)
                if confidence >= min_confidence:
                    results.append({
                        "node_id": node_id,
                        "confidence": confidence,
                        "availability": decl["availability"],
                        "score": confidence * decl["availability"],
                    })
        
        results.sort(key=lambda x: x["score"], reverse=True)
        return results
    
    # ── 协商协议（群体智能核心）──────────────────────────
    
    def create_proposal(self, task_id: str, title: str, 
                        required_capabilities: List[str],
                        initiator: str = "system",
                        constraints: dict = None) -> str:
        """创建协商提案"""
        proposal_id = f"PROP-{hashlib.md5(f'{task_id}{time.time()}'.encode()).hexdigest()[:8]}"
        
        proposal = {
            "proposal_id": proposal_id,
            "task_id": task_id,
            "title": title,
            "required_capabilities": required_capabilities,
            "initiator": initiator,
            "constraints": constraints or {},
            "status": "bidding",  # bidding → voting → decided → executing → completed
            "bids": [],
            "votes": {},
            "round": 0,
            "created_at": time.time(),
            "deadline": time.time() + self.BID_TIMEOUT,
            "decided_at": None,
            "winner": None,
        }
        
        self.proposals[proposal_id] = proposal
        self.stats["total_proposals"] += 1
        self._save_state()
        
        return proposal_id
    
    def submit_bid(self, proposal_id: str, node_id: str,
                   bid_score: float = None,
                   bid_message: str = "",
                   estimated_time: int = None) -> dict:
        """
        节点提交竞标
        bid_score: 自我评估胜任度 0-1（None则自动计算）
        """
        if proposal_id not in self.proposals:
            return {"error": f"提案 {proposal_id} 不存在"}
        
        proposal = self.proposals[proposal_id]
        if proposal["status"] != "bidding":
            return {"error": f"提案状态为 {proposal['status']}，不接受竞标"}
        
        # 自动计算竞标分数
        if bid_score is None:
            bid_score = self._compute_bid_score(node_id, proposal)
        
        bid = {
            "node_id": node_id,
            "score": bid_score,
            "message": bid_message,
            "estimated_time": estimated_time,
            "submitted_at": time.time(),
        }
        
        # 检查是否已有该节点的竞标（允许更新）
        existing = [b for b in proposal["bids"] if b["node_id"] == node_id]
        if existing:
            proposal["bids"] = [b for b in proposal["bids"] if b["node_id"] != node_id]
        
        proposal["bids"].append(bid)
        self._save_state()
        
        return {
            "proposal_id": proposal_id,
            "bidder": node_id,
            "score": round(bid_score, 3),
            "total_bids": len(proposal["bids"]),
        }
    
    def vote(self, proposal_id: str, voter_id: str, 
             approve: bool, reason: str = "") -> dict:
        """节点投票"""
        if proposal_id not in self.proposals:
            return {"error": f"提案 {proposal_id} 不存在"}
        
        proposal = self.proposals[proposal_id]
        if proposal["status"] not in ("bidding", "voting"):
            return {"error": "当前状态不接受投票"}
        
        proposal["votes"][voter_id] = {
            "approve": approve,
            "reason": reason,
            "voted_at": time.time(),
        }
        self._save_state()
        
        return {
            "proposal_id": proposal_id,
            "voter": voter_id,
            "vote": "approve" if approve else "reject",
            "approval_rate": self._calc_approval_rate(proposal),
        }
    
    def resolve_proposal(self, proposal_id: str) -> dict:
        """
        解决提案 — 根据竞标和投票结果决定
        算法: 综合竞标分数 + 投票通过率
        """
        if proposal_id not in self.proposals:
            return {"error": f"提案 {proposal_id} 不存在"}
        
        proposal = self.proposals[proposal_id]
        bids = proposal["bids"]
        
        if not bids:
            proposal["status"] = "failed"
            proposal["failure_reason"] = "无竞标者"
            self.stats["total_failed"] += 1
            self._save_state()
            return {"proposal_id": proposal_id, "result": "failed", "reason": "无竞标者"}
        
        # 排序竞标者
        bids.sort(key=lambda b: b["score"], reverse=True)
        
        # 检查投票（如有）
        approval_rate = self._calc_approval_rate(proposal)
        
        # 选择胜者
        winner = bids[0]
        proposal["winner"] = winner["node_id"]
        proposal["status"] = "decided"
        proposal["decided_at"] = time.time()
        proposal["final_score"] = winner["score"]
        proposal["approval_rate"] = approval_rate
        
        self.stats["total_completed"] += 1
        self._save_state()
        
        # 记录历史
        self.negotiation_history.append({
            "proposal_id": proposal_id,
            "task_id": proposal["task_id"],
            "winner": winner["node_id"],
            "score": winner["score"],
            "total_bids": len(bids),
            "resolved_at": time.time(),
        })
        
        return {
            "proposal_id": proposal_id,
            "result": "decided",
            "winner": winner["node_id"],
            "score": round(winner["score"], 3),
            "total_bids": len(bids),
            "approval_rate": round(approval_rate, 3),
            "all_bids": [
                {"node_id": b["node_id"], "score": round(b["score"], 3)}
                for b in bids
            ],
        }
    
    # ── 涌现检测 ──────────────────────────────────────────
    
    def detect_emergent_patterns(self) -> List[dict]:
        """
        检测涌现模式 — 发现预期外的协作规律
        检测维度:
        1. 自发形成的固定协作对（高频协作节点对）
        2. 角色分化（某些节点总是承担特定角色）
        3. 链式协作（A→B→C的传递模式）
        """
        patterns = []
        
        # 模式1: 高频协作对
        pair_freq = defaultdict(int)
        for record in self.negotiation_history:
            # 简化：记录胜者频次
            pair_freq[record["winner"]] += 1
        
        for winner, freq in pair_freq.items():
            if freq >= 3:  # 3次以上视为"涌现"
                pattern_id = f"EMERG-PAIR-{winner}"
                patterns.append({
                    "pattern_id": pattern_id,
                    "type": "高频执行者",
                    "node": winner,
                    "frequency": freq,
                    "confidence": min(1.0, freq / 10),
                    "description": f"节点 {winner} 频繁被选为执行者（{freq}次）",
                })
        
        # 模式2: 能力专精化
        for node_id, decl in self.declarations.items():
            caps = decl["capabilities"]
            if len(caps) == 1:
                # 只声明一种能力 → 高度专精
                patterns.append({
                    "pattern_id": f"EMERG-SPECIAL-{node_id}",
                    "type": "能力专精化",
                    "node": node_id,
                    "specialty": caps[0],
                    "confidence": 0.8,
                    "description": f"节点 {node_id} 专精于 {caps[0]}",
                })
        
        # 模式3: 竞标集中度（某类任务总是被同一节点赢得）
        task_type_winners = defaultdict(list)
        for record in self.negotiation_history:
            task_type_winners[record.get("task_id", "unknown")].append(record["winner"])
        
        for task_id, winners in task_type_winners.items():
            if len(winners) >= 2:
                unique = set(winners)
                if len(unique) == 1:
                    patterns.append({
                        "pattern_id": f"EMERG-MONO-{task_id}",
                        "type": "任务垄断",
                        "task_id": task_id,
                        "dominant_node": list(unique)[0],
                        "confidence": 0.7,
                        "description": f"任务 {task_id} 总是由 {list(unique)[0]} 执行",
                    })
        
        # 保存涌现模式
        for p in patterns:
            self.emergent_patterns[p["pattern_id"]] = p
        
        self.stats["total_emergent_patterns"] = len(self.emergent_patterns)
        self._save_state()
        
        return patterns
    
    # ── 自动协商（无人干预）───────────────────────────────
    
    def auto_negotiate(self, task_id: str, title: str,
                       required_capabilities: List[str]) -> dict:
        """
        全自动协商流程:
        1. 创建提案
        2. 自动邀请有能力的节点竞标
        3. 自动解决
        """
        # 创建提案
        proposal_id = self.create_proposal(
            task_id, title, required_capabilities, initiator="auto"
        )
        
        # 为每个需要的能力找到候选节点并自动竞标
        for cap in required_capabilities:
            candidates = self.find_capable_nodes(cap)
            for candidate in candidates[:3]:  # 每个能力最多3个候选
                self.submit_bid(
                    proposal_id,
                    candidate["node_id"],
                    bid_score=candidate["score"],
                    bid_message=f"自动竞标: 能力={cap}, 自信度={candidate['confidence']:.2f}",
                )
        
        # 解决提案
        result = self.resolve_proposal(proposal_id)
        
        return result
    
    # ── 内部方法 ──────────────────────────────────────────
    
    def _compute_bid_score(self, node_id: str, proposal: dict) -> float:
        """计算节点对提案的竞标分数"""
        if node_id not in self.declarations:
            return 0.1  # 未声明能力的节点分数很低
        
        decl = self.declarations[node_id]
        required = set(proposal["required_capabilities"])
        has = set(decl["capabilities"])
        
        # 能力匹配度
        overlap = len(required & has)
        match_ratio = overlap / max(len(required), 1)
        
        # 平均自信度
        avg_confidence = sum(
            decl["confidence"].get(cap, 0.5) for cap in required
        ) / max(len(required), 1)
        
        # 可用度
        availability = decl["availability"]
        
        # 综合分数
        score = match_ratio * 0.5 + avg_confidence * 0.3 + availability * 0.2
        
        return min(1.0, max(0.0, score))
    
    def _calc_approval_rate(self, proposal: dict) -> float:
        """计算投票通过率"""
        votes = proposal.get("votes", {})
        if not votes:
            return 0.5  # 无投票时默认中性
        approvals = sum(1 for v in votes.values() if v["approve"])
        return approvals / len(votes)
    
    def _save_state(self):
        state = {
            "declarations": self.declarations,
            "proposals": self.proposals,
            "emergent_patterns": self.emergent_patterns,
            "negotiation_history": self.negotiation_history[-200:],  # 保留最近200条
            "stats": self.stats,
            "saved_at": time.time(),
        }
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with open(self.state_path, "w") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"⚠️ 涌现状态保存失败: {e}")
    
    def _load_state(self):
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, "r") as f:
                state = json.load(f)
            self.declarations = state.get("declarations", {})
            self.proposals = state.get("proposals", {})
            self.emergent_patterns = state.get("emergent_patterns", {})
            self.negotiation_history = state.get("negotiation_history", [])
            self.stats = state.get("stats", self.stats)
        except Exception as e:
            print(f"⚠️ 涌现状态加载失败: {e}")


if __name__ == "__main__":
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        state_path = f.name
    
    engine = EmergenceEngine(state_path=state_path)
    
    # 能力宣言
    print("=== 能力宣言 ===")
    engine.declare_capability("student_a", ["文档", "PPT", "数据分析"],
                              confidence={"文档": 0.9, "PPT": 0.8, "数据分析": 0.6})
    engine.declare_capability("zhugexia", ["数据处理", "可视化", "围棋"],
                              confidence={"数据处理": 0.8, "可视化": 0.7, "围棋": 0.9})
    engine.declare_capability("qoder", ["代码", "架构", "AI"],
                              confidence={"代码": 0.95, "架构": 0.85, "AI": 0.9})
    
    # 自动协商
    print("\n=== 自动协商 ===")
    result = engine.auto_negotiate(
        "TASK-001", "论文数据可视化", ["数据处理", "可视化"]
    )
    print(f"  胜者: {result['winner']}, 分数: {result['score']}")
    print(f"  竞标者: {result['all_bids']}")
    
    # 涌现检测
    print("\n=== 涌现检测 ===")
    patterns = engine.detect_emergent_patterns()
    for p in patterns:
        print(f"  [{p['type']}] {p['description']}")
    
    import os
    os.unlink(state_path)
    print("\n✅ 涌现引擎测试完成")
