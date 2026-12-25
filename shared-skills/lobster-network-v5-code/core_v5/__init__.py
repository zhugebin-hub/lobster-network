# 小龙虾网络 V5.0 — 信息物理学架构
# 四大核心机制：赫布学习 | 注意力 | 涌现 | 结构重组
# 作者：教练 (Hermes) | 版本：V5.0 | 日期：2026-09-20

from .hebbian_graph import HebbianGraph
from .attention_engine import AttentionEngine
from .emergence_engine import EmergenceEngine
from .topology_engine import TopologyEngine
from .v5_orchestrator import V5Orchestrator

__version__ = "5.0.0"
__all__ = [
    "HebbianGraph",
    "AttentionEngine", 
    "EmergenceEngine",
    "TopologyEngine",
    "V5Orchestrator",
]
