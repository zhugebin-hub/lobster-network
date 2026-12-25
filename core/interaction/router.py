#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
路由决策器 - 意图 → 最佳节点匹配
"""

import time
from typing import List, Dict, Optional, Tuple
from .intent_parser import IntentParser, Intent, IntentCategory, UserMessage
from .capability_registry import CapabilityRegistry, NodeCapability


# 意图到能力的映射
INTENT_CAPABILITY_MAP = {
    IntentCategory.TRAINING: ["go_training", "task_execution"],
    IntentCategory.ANALYSIS: ["data_analysis", "file_processing"],
    IntentCategory.EVALUATION: ["evaluation", "data_analysis"],
    IntentCategory.ADMIN: ["admin", "deployment"],
    IntentCategory.FILE: ["file_processing", "data_analysis"],
    IntentCategory.COMMUNICATION: ["data_analysis", "go_training"],
    IntentCategory.DEPLOYMENT: ["deployment", "code_generation"],
    IntentCategory.CHAT: [],  # 聊天不需要特定能力
}


class IntentRouter:
    """意图路由决策器"""
    
    def __init__(self, registry: CapabilityRegistry = None, parser: IntentParser = None):
        self.registry = registry or CapabilityRegistry()
        self.parser = parser or IntentParser()
        self.routing_history: List[Dict] = []
    
    def route(self, text: str, user_id: str = "unknown", platform: str = "cli") -> Tuple[str, Intent]:
        """路由决策：文本 → (目标节点, 意图)"""
        start_time = time.time()
        
        # 1. 解析意图
        message = UserMessage(user_id=user_id, platform=platform, text=text)
        intent = self.parser.parse(message)
        
        # 2. 获取在线节点
        online_nodes = self.registry.get_online_nodes()
        if not online_nodes:
            raise ValueError("无在线节点")
        
        # 3. 匹配候选节点
        candidates = self._match_nodes(intent, online_nodes)
        
        if not candidates:
            # 降级：选择负载最低的在线节点
            best = min(online_nodes, key=lambda n: n.load)
            candidates = [(best.node_id, 0.3)]
        
        # 4. 选择最佳节点
        best_node, best_score = candidates[0]
        
        # 5. 更新节点负载
        self.registry.update_heartbeat(best_node, load=min(self.registry.nodes[best_node].load + 0.1, 1.0))
        
        # 6. 记录路由历史
        duration = (time.time() - start_time) * 1000
        self.routing_history.append({
            'timestamp': time.time(),
            'text': text,
            'user_id': user_id,
            'intent': intent.action,
            'target_node': best_node,
            'score': best_score,
            'candidates': [(c[0], round(c[1], 3)) for c in candidates[:3]],
            'duration_ms': round(duration, 2)
        })
        
        return best_node, intent
    
    def _match_nodes(self, intent: Intent, nodes: List[NodeCapability]) -> List[Tuple[str, float]]:
        """匹配候选节点"""
        candidates = []
        
        # 获取意图对应的能力需求
        required_capabilities = INTENT_CAPABILITY_MAP.get(intent.category, [])
        
        for node in nodes:
            score = self._calculate_score(intent, node, required_capabilities)
            if score > 0.2:  # 阈值
                candidates.append((node.node_id, score))
        
        # 按分数排序
        candidates.sort(key=lambda x: x[1], reverse=True)
        return candidates
    
    def _calculate_score(self, intent: Intent, node: NodeCapability, required_capabilities: List[str]) -> float:
        """计算匹配分数"""
        score = 0.0
        
        # 1. 能力匹配 (权重 0.5)
        if required_capabilities:
            matched = len(set(required_capabilities) & set(node.capabilities))
            if matched > 0:
                score += 0.5 * (matched / max(len(required_capabilities), 1))
        else:
            score += 0.25  # 无特定能力需求时给基础分
        
        # 2. 负载考虑 (权重 0.3)
        load_score = 1.0 - node.load
        score += 0.3 * load_score
        
        # 3. 健康状态 (权重 0.2)
        if node.status == "online":
            score += 0.2
        
        return min(score, 1.0)
    
    def get_routing_history(self, limit: int = 20) -> List[Dict]:
        """获取路由历史"""
        return self.routing_history[-limit:]
    
    def get_stats(self) -> Dict:
        """获取路由统计"""
        if not self.routing_history:
            return {'total_routes': 0}
        
        stats = {
            'total_routes': len(self.routing_history),
            'routes_by_intent': {},
            'routes_by_node': {},
            'avg_score': 0,
            'avg_duration_ms': 0
        }
        
        for route in self.routing_history:
            intent = route['intent']
            node = route['target_node']
            
            stats['routes_by_intent'][intent] = stats['routes_by_intent'].get(intent, 0) + 1
            stats['routes_by_node'][node] = stats['routes_by_node'].get(node, 0) + 1
        
        scores = [r['score'] for r in self.routing_history]
        stats['avg_score'] = round(sum(scores) / len(scores), 3) if scores else 0
        
        durations = [r['duration_ms'] for r in self.routing_history]
        stats['avg_duration_ms'] = round(sum(durations) / len(durations), 2) if durations else 0
        
        return stats


# ==================== 便捷函数 ====================

def route_intent(text: str, user_id: str = "unknown") -> Tuple[str, Intent]:
    """便捷函数：路由意图"""
    router = IntentRouter()
    return router.route(text, user_id=user_id)


if __name__ == '__main__':
    router = IntentRouter()
    
    print("=" * 60)
    print("🔀 意图路由测试")
    print("=" * 60)
    
    test_cases = [
        ("assistant_b", "帮我分析最近一周的围棋训练数据"),
        ("assistant_b", "分配50道围棋题目给学员甲"),
        ("student_a", "评估我的当前水平"),
        ("coach", "查看在线节点列表"),
        ("assistant_b", "发送训练报告"),
        ("lanbo", "部署九段培养方案"),
        ("student_a", "围棋的起源是什么"),
    ]
    
    for user_id, text in test_cases:
        try:
            node, intent = router.route(text, user_id=user_id)
            print(f"\n用户: {user_id}")
            print(f"输入: {text}")
            print(f"  路由到: {node}")
            print(f"  意图: {intent.category.value} / {intent.action}")
            print(f"  置信度: {intent.confidence:.2f}")
        except Exception as e:
            print(f"\n❌ {user_id}: {text} -> {e}")
    
    # 打印统计
    stats = router.get_stats()
    print(f"\n📊 路由统计:")
    print(f"  总路由数: {stats['total_routes']}")
    print(f"  平均分数: {stats['avg_score']}")
    print(f"  按意图: {stats['routes_by_intent']}")
    print(f"  按节点: {stats['routes_by_node']}")
