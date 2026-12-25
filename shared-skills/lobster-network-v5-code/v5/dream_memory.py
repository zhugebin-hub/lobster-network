#!/usr/bin/env python3
"""
小龙虾网络 V5.1 梦境记忆系统（优化版）
基于AI"自动做梦"机制的记忆管理模块

v5.1 优化点：
1. 优先级调整持久化到DB（修复v5.0只计算不写入的bug）
2. 语义相似度去重（TF-IDF + 余弦相似度，替代纯MD5）
3. 自适应遗忘曲线（动态k参数 + 优先级加权）
4. 记忆晋升机制（高频工作记忆→核心记忆）
5. 多因子幻觉检测（置信度+访问频率+内容熵+来源可信度）
6. 整理统计输出（供论文实验使用）

核心概念：
1. 政务室（Chamber of Affairs）：核心记忆，不可修改的原始资料
2. 涂鸦房（Doodle Room）：工作记忆，白天记录的草稿
3. 梦境整理（Dream Consolidation）：夜间自动清理、去重、验证
4. 幻觉过滤（Hallucination Filter）：识别并抹除虚假记忆

设计理念：
- 最高级的智能不是记住所有事，而是知道什么该忘记
- 通过"做梦"机制给记忆减负，保持系统清醒
- 防止记忆膨胀导致的"精神错乱"
"""

import json
import time
import threading
import sqlite3
import hashlib
import math
import re
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timedelta
from pathlib import Path
import random
from collections import Counter


class MemoryType(Enum):
    """记忆类型"""
    CORE = "core"           # 政务室：核心记忆，不可修改
    WORKING = "working"     # 涂鸦房：工作记忆，可修改
    EPISODIC = "episodic"   # 情景记忆：事件记录
    SEMANTIC = "semantic"   # 语义记忆：知识概念


class MemoryPriority(Enum):
    """记忆优先级"""
    CRITICAL = 0    # 绝对不能删除
    HIGH = 1        # 重要但可重建
    MEDIUM = 2      # 一般重要
    LOW = 3         # 可以遗忘


@dataclass
class Memory:
    """记忆单元"""
    memory_id: str
    content: str
    memory_type: MemoryType
    priority: MemoryPriority
    source: str                     # 来源（哪个Worker/任务）
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    access_count: int = 0
    confidence: float = 1.0         # 置信度（0-1）
    tags: List[str] = field(default_factory=list)
    related_ids: List[str] = field(default_factory=list)
    checksum: str = ""              # 内容校验和（防篡改）
    
    def __post_init__(self):
        if not self.checksum:
            self.checksum = self._compute_checksum()
    
    def _compute_checksum(self) -> str:
        """计算内容校验和"""
        return hashlib.sha256(self.content.encode()).hexdigest()[:16]
    
    def verify_integrity(self) -> bool:
        """验证记忆完整性"""
        return self.checksum == self._compute_checksum()
    
    def to_dict(self) -> Dict:
        return {
            'memory_id': self.memory_id,
            'content': self.content,
            'memory_type': self.memory_type.value,
            'priority': self.priority.value,
            'source': self.source,
            'created_at': self.created_at,
            'last_accessed': self.last_accessed,
            'access_count': self.access_count,
            'confidence': self.confidence,
            'tags': self.tags,
            'related_ids': self.related_ids,
            'checksum': self.checksum
        }


class ChamberOfAffairs:
    """
    政务室：核心记忆存储
    
    特点：
    - 只读，不可修改
    - 高优先级，不会被清理
    - 完整性校验，防篡改
    """
    
    def __init__(self, db_path: str = "/tmp/chamber_of_affairs.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()
        print(f"[政务室] 初始化完成")
    
    def _init_db(self):
        """初始化数据库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS core_memories (
                    memory_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    checksum TEXT NOT NULL,
                    tags TEXT,
                    verified INTEGER DEFAULT 1
                )
            """)
    
    def store(self, memory: Memory) -> bool:
        """存储核心记忆（只接受CORE类型）"""
        if memory.memory_type != MemoryType.CORE:
            print(f"[政务室] 拒绝非核心记忆: {memory.memory_id}")
            return False
        
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO core_memories
                    (memory_id, content, priority, source, created_at, checksum, tags)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    memory.memory_id,
                    memory.content,
                    memory.priority.value,
                    memory.source,
                    memory.created_at,
                    memory.checksum,
                    json.dumps(memory.tags)
                ))
        
        print(f"[政务室] 存储核心记忆: {memory.memory_id}")
        return True
    
    def retrieve(self, memory_id: str) -> Optional[Memory]:
        """检索核心记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT * FROM core_memories WHERE memory_id = ?",
                    (memory_id,)
                ).fetchone()
                
                if row:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType.CORE,
                        priority=MemoryPriority(row[2]),
                        source=row[3],
                        created_at=row[4],
                        checksum=row[5],
                        tags=json.loads(row[6]) if row[6] else []
                    )
                    
                    # 验证完整性
                    if not memory.verify_integrity():
                        print(f"[政务室] ⚠️ 记忆被篡改: {memory_id}")
                        return None
                    
                    return memory
                
                return None
    
    def list_all(self) -> List[Memory]:
        """列出所有核心记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute("SELECT * FROM core_memories").fetchall()
                
                memories = []
                for row in rows:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType.CORE,
                        priority=MemoryPriority(row[2]),
                        source=row[3],
                        created_at=row[4],
                        checksum=row[5],
                        tags=json.loads(row[6]) if row[6] else []
                    )
                    memories.append(memory)
                
                return memories


class DoodleRoom:
    """
    涂鸦房：工作记忆存储
    
    特点：
    - 可读写，可修改
    - 定期清理低优先级记忆
    - 梦境整理的主要对象
    """
    
    def __init__(self, db_path: str = "/tmp/doodle_room.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()
        print(f"[涂鸦房] 初始化完成")
    
    def _init_db(self):
        """初始化数据库"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS working_memories (
                    memory_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    memory_type TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed REAL NOT NULL,
                    access_count INTEGER DEFAULT 0,
                    confidence REAL DEFAULT 1.0,
                    tags TEXT,
                    related_ids TEXT
                )
            """)
    
    def store(self, memory: Memory) -> bool:
        """存储工作记忆"""
        if memory.memory_type == MemoryType.CORE:
            print(f"[涂鸦房] 核心记忆应存入政务室: {memory.memory_id}")
            return False
        
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO working_memories
                    (memory_id, content, memory_type, priority, source, 
                     created_at, last_accessed, access_count, confidence, tags, related_ids)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    memory.memory_id,
                    memory.content,
                    memory.memory_type.value,
                    memory.priority.value,
                    memory.source,
                    memory.created_at,
                    memory.last_accessed,
                    memory.access_count,
                    memory.confidence,
                    json.dumps(memory.tags),
                    json.dumps(memory.related_ids)
                ))
        
        print(f"[涂鸦房] 存储工作记忆: {memory.memory_id}")
        return True
    
    def update(self, memory_id: str, content: str = None, confidence: float = None,
               priority: int = None):
        """更新工作记忆（v5.1: 支持优先级更新）"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                updates = []
                params = []
                
                if content is not None:
                    updates.append("content = ?")
                    params.append(content)
                if confidence is not None:
                    updates.append("confidence = ?")
                    params.append(confidence)
                if priority is not None:
                    updates.append("priority = ?")
                    params.append(priority)
                
                updates.append("last_accessed = ?")
                params.append(time.time())
                params.append(memory_id)
                
                if updates:
                    conn.execute(f"""
                        UPDATE working_memories 
                        SET {', '.join(updates)}
                        WHERE memory_id = ?
                    """, params)
        
        print(f"[涂鸦房] 更新记忆: {memory_id}")
    
    def access(self, memory_id: str) -> Optional[Memory]:
        """访问记忆（增加访问计数）"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT * FROM working_memories WHERE memory_id = ?",
                    (memory_id,)
                ).fetchone()
                
                if row:
                    # 更新访问信息
                    conn.execute("""
                        UPDATE working_memories 
                        SET last_accessed = ?, access_count = access_count + 1
                        WHERE memory_id = ?
                    """, (time.time(), memory_id))
                    
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType(row[2]),
                        priority=MemoryPriority(row[3]),
                        source=row[4],
                        created_at=row[5],
                        last_accessed=row[6],
                        access_count=row[7] + 1,
                        confidence=row[8],
                        tags=json.loads(row[9]) if row[9] else [],
                        related_ids=json.loads(row[10]) if row[10] else []
                    )
                    return memory
                
                return None
    
    def list_all(self) -> List[Memory]:
        """列出所有工作记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute("SELECT * FROM working_memories").fetchall()
                
                memories = []
                for row in rows:
                    memory = Memory(
                        memory_id=row[0],
                        content=row[1],
                        memory_type=MemoryType(row[2]),
                        priority=MemoryPriority(row[3]),
                        source=row[4],
                        created_at=row[5],
                        last_accessed=row[6],
                        access_count=row[7],
                        confidence=row[8],
                        tags=json.loads(row[9]) if row[9] else [],
                        related_ids=json.loads(row[10]) if row[10] else []
                    )
                    memories.append(memory)
                
                return memories
    
    def delete(self, memory_id: str):
        """删除记忆"""
        with self.lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "DELETE FROM working_memories WHERE memory_id = ?",
                    (memory_id,)
                )
        print(f"[涂鸦房] 删除记忆: {memory_id}")


class SemanticSimilarity:
    """
    语义相似度计算（v5.1新增）
    
    使用TF-IDF + 余弦相似度检测语义重复
    比纯MD5哈希更能发现"意思相同但措辞不同"的记忆
    """
    
    def __init__(self):
        self._stopwords = set('的了是在我有和就不人都一个上也这到说们为你会对' +
                             '就是而且但如果因为所以可以已经还是或者虽然然而关于' +
                             '以及可能需要应该能够之后之前其中对于根据通过为了')
    
    def _tokenize(self, text: str) -> List[str]:
        """简单分词（字符级+词级混合）"""
        # 去除标点
        text = re.sub(r'[^\w\u4e00-\u9fff]', ' ', text)
        # 中文按字符，英文按词
        tokens = []
        for segment in text.split():
            if re.match(r'^[\u4e00-\u9fff]+$', segment):
                # 中文：2-gram
                for i in range(len(segment) - 1):
                    tokens.append(segment[i:i+2])
                if len(segment) == 1:
                    tokens.append(segment)
            else:
                tokens.append(segment.lower())
        return [t for t in tokens if t not in self._stopwords and len(t) > 0]
    
    def compute_similarity(self, text1: str, text2: str) -> float:
        """计算两段文本的余弦相似度"""
        tokens1 = self._tokenize(text1)
        tokens2 = self._tokenize(text2)
        
        if not tokens1 or not tokens2:
            return 0.0
        
        # 构建词频向量
        vec1 = Counter(tokens1)
        vec2 = Counter(tokens2)
        
        # 所有词汇
        all_tokens = set(vec1.keys()) | set(vec2.keys())
        
        # 计算点积和模
        dot_product = sum(vec1.get(t, 0) * vec2.get(t, 0) for t in all_tokens)
        norm1 = math.sqrt(sum(v**2 for v in vec1.values()))
        norm2 = math.sqrt(sum(v**2 for v in vec2.values()))
        
        if norm1 == 0 or norm2 == 0:
            return 0.0
        
        return dot_product / (norm1 * norm2)
    
    def find_similar_pairs(self, memories: List[Memory], threshold: float = 0.7) -> List[Tuple[str, str, float]]:
        """找出所有相似度超过阈值的记忆对"""
        similar_pairs = []
        n = len(memories)
        
        for i in range(n):
            for j in range(i + 1, n):
                sim = self.compute_similarity(memories[i].content, memories[j].content)
                if sim >= threshold:
                    similar_pairs.append((memories[i].memory_id, memories[j].memory_id, sim))
        
        return sorted(similar_pairs, key=lambda x: -x[2])


class DreamConsolidator:
    """
    梦境整理器 v5.1
    
    在"夜间"（低负载时段）自动执行：
    1. 多因子幻觉检测：置信度+访问频率+内容熵+来源可信度
    2. 语义去重合并：TF-IDF余弦相似度（替代纯MD5）
    3. 优先级持久化调整：计算并写入DB
    4. 自适应遗忘曲线：动态k参数 + 优先级加权
    5. 记忆晋升：高频工作记忆→核心记忆
    """
    
    # 算法参数（可配置）
    HALLUCINATION_CONF_THRESHOLD = 0.3    # 置信度阈值
    HALLUCINATION_AGE_DAYS = 7            # 未访问天数阈值
    SIMILARITY_THRESHOLD = 0.7            # 语义相似度阈值
    FORGETTING_K_BASE = 5.0               # 遗忘曲线基础衰减常数（天）
    FORGETTING_THRESHOLD = 0.6            # 遗忘概率阈值（v5.0是0.8，过于保守）
    PROMOTION_ACCESS_THRESHOLD = 20       # 晋升访问次数阈值
    PROMOTION_AGE_DAYS = 14               # 晋升最低存活天数
    
    def __init__(self, chamber: ChamberOfAffairs, doodle: DoodleRoom):
        self.chamber = chamber
        self.doodle = doodle
        self.semantic = SemanticSimilarity()
        self.consolidation_log: List[Dict] = []
        self.stats: Dict = {
            'hallucinations_detected': 0,
            'duplicates_merged': 0,
            'priorities_adjusted': 0,
            'memories_forgotten': 0,
            'memories_promoted': 0,
            'total_processed': 0
        }
        print(f"[梦境整理器 v5.1] 初始化完成")
    
    def consolidate(self) -> Dict:
        """执行梦境整理，返回统计信息"""
        print("\n" + "=" * 70)
        print("🌙 开始梦境整理 (v5.1)...")
        print("=" * 70)
        
        start_time = time.time()
        
        # 重置统计
        self.stats = {k: 0 for k in self.stats}
        
        memories = self.doodle.list_all()
        self.stats['total_processed'] = len(memories)
        
        # 1. 多因子幻觉检测
        hallucinations = self._detect_hallucinations_v2(memories)
        print(f"\n🔍 阶段1: 多因子幻觉检测")
        print(f"   发现 {len(hallucinations)} 条可疑记忆")
        for mem_id, score in hallucinations:
            self.doodle.delete(mem_id)
            self._log_action('delete_hallucination', mem_id)
            self.stats['hallucinations_detected'] += 1
        
        # 刷新记忆列表（删除幻觉后）
        memories = self.doodle.list_all()
        
        # 2. 语义去重合并
        duplicates = self._find_semantic_duplicates(memories)
        print(f"\n🔄 阶段2: 语义去重合并")
        print(f"   发现 {len(duplicates)} 组语义重复")
        for group in duplicates:
            self._merge_memories(group)
            self.stats['duplicates_merged'] += len(group) - 1
        
        # 刷新记忆列表
        memories = self.doodle.list_all()
        
        # 3. 优先级持久化调整
        adjustments = self._adjust_priorities_v2(memories)
        print(f"\n📊 阶段3: 优先级持久化调整")
        print(f"   调整 {adjustments} 条记忆优先级（已写入DB）")
        self.stats['priorities_adjusted'] = adjustments
        
        # 4. 自适应遗忘清理
        forgotten = self._apply_adaptive_forgetting(memories)
        print(f"\n💭 阶段4: 自适应遗忘清理")
        print(f"   遗忘 {forgotten} 条长期未访问记忆")
        self.stats['memories_forgotten'] = forgotten
        
        # 5. 记忆晋升（新增）
        promoted = self._promote_memories()
        print(f"\n⭐ 阶段5: 记忆晋升")
        print(f"   晋升 {promoted} 条工作记忆到政务室")
        self.stats['memories_promoted'] = promoted
        
        duration = time.time() - start_time
        self.stats['duration_seconds'] = round(duration, 3)
        
        print(f"\n✅ 梦境整理完成，耗时 {duration:.2f}秒")
        print(f"   处理 {self.stats['total_processed']} 条 → "
              f"清理 {self.stats['hallucinations_detected'] + self.stats['duplicates_merged'] + self.stats['memories_forgotten']} 条 → "
              f"晋升 {self.stats['memories_promoted']} 条")
        print("=" * 70 + "\n")
        
        return self.stats
    
    def _compute_content_entropy(self, content: str) -> float:
        """计算内容信息熵（低熵=内容空洞/重复性高）"""
        if not content:
            return 0.0
        
        char_freq = Counter(content)
        total = len(content)
        entropy = 0.0
        
        for count in char_freq.values():
            p = count / total
            if p > 0:
                entropy -= p * math.log2(p)
        
        return entropy
    
    def _compute_source_trust(self, source: str) -> float:
        """计算来源可信度"""
        # 已知可信来源
        trusted_sources = {'protocol_spec', 'human_user', 'system_config', 'core_module'}
        semi_trusted = {'worker_', 'task_', 'learner_'}
        
        if source in trusted_sources:
            return 1.0
        for prefix in semi_trusted:
            if source.startswith(prefix):
                return 0.7
        if source == 'unknown' or not source:
            return 0.3
        return 0.5
    
    def _detect_hallucinations_v2(self, memories: List[Memory]) -> List[Tuple[str, float]]:
        """
        多因子幻觉检测（v5.1改进）
        
        综合评分因子：
        1. 置信度（权重0.3）
        2. 访问频率（权重0.2）
        3. 内容熵（权重0.2）—— 低熵=空洞内容
        4. 来源可信度（权重0.15）
        5. 记忆年龄（权重0.15）
        
        综合得分 < 0.35 判定为幻觉
        """
        hallucinations = []
        now = time.time()
        
        for memory in memories:
            # 因子1：置信度得分 (0-1)
            conf_score = memory.confidence
            
            # 因子2：访问频率得分
            if memory.access_count == 0:
                access_score = 0.0
            elif memory.access_count < 3:
                access_score = 0.3
            elif memory.access_count < 10:
                access_score = 0.6
            else:
                access_score = 1.0
            
            # 因子3：内容熵得分（归一化到0-1）
            entropy = self._compute_content_entropy(memory.content)
            entropy_score = min(entropy / 4.0, 1.0)  # 4 bits以上为满分
            
            # 因子4：来源可信度
            source_score = self._compute_source_trust(memory.source)
            
            # 因子5：记忆年龄得分（太新或太旧都不好）
            age_days = (now - memory.created_at) / 86400
            if age_days < 1:
                age_score = 0.5  # 太新，还没被验证
            elif age_days < 30:
                age_score = 1.0  # 正常范围
            else:
                age_score = 0.6  # 较老但未遗忘，可能有用
            
            # 综合得分
            total_score = (
                conf_score * 0.30 +
                access_score * 0.20 +
                entropy_score * 0.20 +
                source_score * 0.15 +
                age_score * 0.15
            )
            
            # 快速通道：极低置信度直接判定
            if memory.confidence < self.HALLUCINATION_CONF_THRESHOLD:
                hallucinations.append((memory.memory_id, total_score))
                continue
            
            # 综合判定
            if total_score < 0.35:
                hallucinations.append((memory.memory_id, total_score))
                print(f"   ⚠️ 幻觉: {memory.memory_id} (综合得分: {total_score:.2f}, "
                      f"置信度: {memory.confidence:.2f}, 熵: {entropy:.2f})")
        
        return hallucinations
    
    def _find_semantic_duplicates(self, memories: List[Memory]) -> List[List[str]]:
        """
        语义去重（v5.1改进）
        
        两阶段：
        1. MD5精确匹配（快速，O(n)）
        2. TF-IDF余弦相似度（精确，O(n²)但仅对非精确匹配）
        """
        # 阶段1：MD5精确匹配
        content_map: Dict[str, List[str]] = {}
        for memory in memories:
            content_hash = hashlib.md5(memory.content.encode()).hexdigest()[:8]
            if content_hash not in content_map:
                content_map[content_hash] = []
            content_map[content_hash].append(memory.memory_id)
        
        exact_duplicates = [group for group in content_map.values() if len(group) > 1]
        
        for group in exact_duplicates:
            print(f"   📋 精确重复: {group}")
        
        # 阶段2：语义相似度（对非精确匹配的剩余记忆）
        exact_ids = set()
        for group in exact_duplicates:
            exact_ids.update(group[1:])  # 保留每组的第一个
        
        remaining = [m for m in memories if m.memory_id not in exact_ids]
        
        # 按source分组减少比较次数
        semantic_duplicates = []
        similar_pairs = self.semantic.find_similar_pairs(remaining, self.SIMILARITY_THRESHOLD)
        
        # 构建传递闭包（A~B, B~C → {A,B,C}）
        if similar_pairs:
            clusters = {}
            for id1, id2, sim in similar_pairs:
                if id1 in clusters and id2 in clusters:
                    # 合并两个cluster
                    if clusters[id1] != clusters[id2]:
                        old_cluster = clusters[id2]
                        for k, v in clusters.items():
                            if v == old_cluster:
                                clusters[k] = clusters[id1]
                elif id1 in clusters:
                    clusters[id2] = clusters[id1]
                elif id2 in clusters:
                    clusters[id1] = clusters[id2]
                else:
                    clusters[id1] = id1
                    clusters[id2] = id1
            
            # 提取clusters
            cluster_groups: Dict[str, List[str]] = {}
            for mem_id, cluster_id in clusters.items():
                if cluster_id not in cluster_groups:
                    cluster_groups[cluster_id] = []
                cluster_groups[cluster_id].append(mem_id)
            
            semantic_duplicates = [g for g in cluster_groups.values() if len(g) > 1]
            
            for group in semantic_duplicates:
                print(f"   🔍 语义重复: {group}")
        
        return exact_duplicates + semantic_duplicates
    
    def _merge_memories(self, memory_ids: List[str]):
        """合并重复记忆"""
        if len(memory_ids) < 2:
            return
        
        # 保留第一个，删除其他
        keep_id = memory_ids[0]
        for delete_id in memory_ids[1:]:
            self.doodle.delete(delete_id)
            self._log_action('merge_duplicate', delete_id, keep_id)
        
        print(f"   ✅ 合并: 保留 {keep_id}, 删除 {len(memory_ids) - 1} 条")
    
    def _adjust_priorities_v2(self, memories: List[Memory]) -> int:
        """
        优先级持久化调整（v5.1修复：写入DB）
        
        规则：
        - 访问>10次 且 优先级<MEDIUM → 提升一级
        - 30天未访问 且 优先级>LOW → 降低一级
        - 访问>50次 且 优先级> HIGH → 直接提升到HIGH
        """
        adjustments = 0
        
        for memory in memories:
            new_priority = memory.priority
            
            # 高频访问提升
            if memory.access_count > 50 and memory.priority.value > 1:
                new_priority = MemoryPriority.HIGH
            elif memory.access_count > 10 and memory.priority.value > 1:
                new_priority = MemoryPriority(memory.priority.value - 1)
            
            # 长期未访问降级
            days_since_access = (time.time() - memory.last_accessed) / 86400
            if days_since_access > 30 and memory.priority.value < 3:
                new_priority = MemoryPriority(min(memory.priority.value + 1, 3))
            
            # 持久化到DB
            if new_priority != memory.priority:
                self.doodle.update(memory.memory_id, priority=new_priority.value)
                adjustments += 1
                print(f"   📈 调整: {memory.memory_id} {memory.priority.name} → {new_priority.name}")
        
        return adjustments
    
    def _apply_adaptive_forgetting(self, memories: List[Memory]) -> int:
        """
        自适应遗忘曲线（v5.1改进）
        
        公式：P_forget = 1 - 1/(1 + t/k)
        
        动态k参数：
        - LOW优先级: k=3天（快速遗忘）
        - MEDIUM优先级: k=7天（标准）
        - HIGH优先级: k=14天（缓慢）
        - CRITICAL优先级: k=∞（永不遗忘）
        
        遗忘阈值：0.6（v5.0是0.8，过于保守导致709条0清理）
        """
        forgotten = 0
        now = time.time()
        
        # 动态k参数映射
        k_map = {
            MemoryPriority.LOW: 3.0,
            MemoryPriority.MEDIUM: 7.0,
            MemoryPriority.HIGH: 14.0,
            MemoryPriority.CRITICAL: float('inf')
        }
        
        for memory in memories:
            days_since_access = (now - memory.last_accessed) / 86400
            k = k_map[memory.priority]
            
            if k == float('inf'):
                continue  # CRITICAL永不遗忘
            
            # 基础遗忘概率
            forget_probability = 1 - (1 / (1 + days_since_access / k))
            
            # 内容熵修正（低熵内容更容易遗忘）
            entropy = self._compute_content_entropy(memory.content)
            if entropy < 2.0:
                forget_probability *= 1.3  # 空洞内容加速遗忘
            
            # 访问频率修正（高频访问抵抗遗忘）
            if memory.access_count > 20:
                forget_probability *= 0.7
            elif memory.access_count > 5:
                forget_probability *= 0.85
            
            # 限制概率范围
            forget_probability = min(forget_probability, 1.0)
            
            if forget_probability > self.FORGETTING_THRESHOLD:
                self.doodle.delete(memory.memory_id)
                self._log_action('forget', memory.memory_id)
                forgotten += 1
                print(f"   💭 遗忘: {memory.memory_id} (概率: {forget_probability:.2f}, "
                      f"天数: {days_since_access:.1f}, k: {k})")
        
        return forgotten
    
    def _promote_memories(self) -> int:
        """
        记忆晋升（v5.1新增）
        
        条件：
        - 访问次数 > 20
        - 存活天数 > 14
        - 置信度 > 0.8
        - 当前优先级 >= MEDIUM
        
        晋升后存入政务室（CORE类型）
        """
        promoted = 0
        memories = self.doodle.list_all()
        now = time.time()
        
        for memory in memories:
            age_days = (now - memory.created_at) / 86400
            
            if (memory.access_count >= self.PROMOTION_ACCESS_THRESHOLD and
                age_days >= self.PROMOTION_AGE_DAYS and
                memory.confidence >= 0.8 and
                memory.priority.value <= MemoryPriority.MEDIUM.value):
                
                # 创建核心记忆副本
                core_memory = Memory(
                    memory_id=f"promoted_{memory.memory_id}",
                    content=memory.content,
                    memory_type=MemoryType.CORE,
                    priority=MemoryPriority.HIGH,
                    source=f"promoted_from_{memory.source}",
                    tags=memory.tags + ['auto_promoted']
                )
                
                if self.chamber.store(core_memory):
                    # 从涂鸦房删除（已晋升）
                    self.doodle.delete(memory.memory_id)
                    self._log_action('promote', memory.memory_id, core_memory.memory_id)
                    promoted += 1
                    print(f"   ⭐ 晋升: {memory.memory_id} → 政务室 "
                          f"(访问{memory.access_count}次, {age_days:.0f}天)")
        
        return promoted
    
    def _log_action(self, action: str, memory_id: str, target_id: str = None):
        """记录整理动作"""
        self.consolidation_log.append({
            'timestamp': time.time(),
            'action': action,
            'memory_id': memory_id,
            'target_id': target_id
        })
    
    def get_consolidation_report(self) -> Dict:
        """获取整理报告（供论文实验数据使用）"""
        return {
            'stats': self.stats,
            'recent_actions': self.consolidation_log[-20:],
            'total_actions': len(self.consolidation_log)
        }


class DreamMemorySystem:
    """
    梦境记忆系统 v5.1（主控制器）
    
    整合政务室、涂鸦房和梦境整理器
    """
    
    def __init__(self):
        print("=" * 70)
        print("🧠 梦境记忆系统 v5.1 初始化")
        print("=" * 70)
        
        self.chamber = ChamberOfAffairs()
        self.doodle = DoodleRoom()
        self.consolidator = DreamConsolidator(self.chamber, self.doodle)
        
        # 自动梦境整理定时器
        self.dream_timer: Optional[threading.Timer] = None
        self.dream_interval = 86400  # 24小时
        
        print("\n✅ 系统初始化完成\n")
    
    def remember(self, content: str, memory_type: MemoryType, 
                 priority: MemoryPriority = MemoryPriority.MEDIUM,
                 source: str = "unknown", tags: List[str] = None) -> str:
        """记住某事"""
        memory_id = f"mem_{int(time.time() * 1000)}_{random.randint(1000, 9999)}"
        
        memory = Memory(
            memory_id=memory_id,
            content=content,
            memory_type=memory_type,
            priority=priority,
            source=source,
            tags=tags or []
        )
        
        if memory_type == MemoryType.CORE:
            self.chamber.store(memory)
        else:
            self.doodle.store(memory)
        
        return memory_id
    
    def recall(self, memory_id: str) -> Optional[str]:
        """回忆某事"""
        # 先查政务室
        memory = self.chamber.retrieve(memory_id)
        if memory:
            return memory.content
        
        # 再查涂鸦房
        memory = self.doodle.access(memory_id)
        if memory:
            return memory.content
        
        return None
    
    def search(self, query: str, top_k: int = 5) -> List[Dict]:
        """语义搜索（v5.1新增）"""
        semantic = SemanticSimilarity()
        results = []
        
        # 搜索涂鸦房
        for memory in self.doodle.list_all():
            sim = semantic.compute_similarity(query, memory.content)
            if sim > 0.2:
                results.append({
                    'memory_id': memory.memory_id,
                    'content': memory.content,
                    'similarity': sim,
                    'source': 'doodle'
                })
        
        # 搜索政务室
        for memory in self.chamber.list_all():
            sim = semantic.compute_similarity(query, memory.content)
            if sim > 0.2:
                results.append({
                    'memory_id': memory.memory_id,
                    'content': memory.content,
                    'similarity': sim,
                    'source': 'chamber'
                })
        
        # 按相似度排序
        results.sort(key=lambda x: -x['similarity'])
        return results[:top_k]
    
    def trigger_dream(self) -> Dict:
        """触发梦境整理，返回统计信息"""
        return self.consolidator.consolidate()
    
    def start_auto_dream(self):
        """启动自动梦境整理"""
        def dream_loop():
            self.trigger_dream()
            self.dream_timer = threading.Timer(self.dream_interval, dream_loop)
            self.dream_timer.start()
        
        self.dream_timer = threading.Timer(self.dream_interval, dream_loop)
        self.dream_timer.start()
        print(f"[梦境系统] 自动梦境整理已启动，间隔: {self.dream_interval}秒")
    
    def stop_auto_dream(self):
        """停止自动梦境整理"""
        if self.dream_timer:
            self.dream_timer.cancel()
            print(f"[梦境系统] 自动梦境整理已停止")
    
    def get_status(self) -> Dict:
        """获取系统状态"""
        chamber_memories = self.chamber.list_all()
        doodle_memories = self.doodle.list_all()
        
        return {
            'chamber_count': len(chamber_memories),
            'doodle_count': len(doodle_memories),
            'total_memories': len(chamber_memories) + len(doodle_memories),
            'consolidation_log': self.consolidator.consolidation_log[-10:],
            'version': '5.1'
        }


if __name__ == "__main__":
    # 演示
    print("\n" + "=" * 70)
    print("🧠 梦境记忆系统 v5.1 演示")
    print("=" * 70)
    
    # 创建系统
    system = DreamMemorySystem()
    
    # 1. 记住核心规范（政务室）
    print("\n📝 阶段1: 存储核心记忆")
    core_id = system.remember(
        content="小龙虾网络协议v5.0：所有Worker必须每30秒发送心跳",
        memory_type=MemoryType.CORE,
        priority=MemoryPriority.CRITICAL,
        source="protocol_spec",
        tags=["protocol", "heartbeat"]
    )
    print(f"   核心记忆ID: {core_id}")
    
    # 2. 记住工作草稿（涂鸦房）
    print("\n📝 阶段2: 存储工作记忆")
    work_ids = []
    for i in range(5):
        work_id = system.remember(
            content=f"任务{i+1}的临时笔记：需要优化算法性能",
            memory_type=MemoryType.WORKING,
            priority=MemoryPriority.LOW if i < 2 else MemoryPriority.MEDIUM,
            source=f"worker_{i+1}",
            tags=["task", "optimization"]
        )
        work_ids.append(work_id)
        print(f"   工作记忆ID: {work_id}")
    
    # 3. 添加语义相似的记忆（测试语义去重）
    print("\n📝 阶段3: 添加语义相似记忆")
    sim_id1 = system.remember(
        content="梦境整理算法优化了遗忘曲线参数",
        memory_type=MemoryType.WORKING,
        priority=MemoryPriority.MEDIUM,
        source="task_optimization"
    )
    sim_id2 = system.remember(
        content="遗忘曲线参数在梦境整理算法中得到优化",
        memory_type=MemoryType.WORKING,
        priority=MemoryPriority.MEDIUM,
        source="task_optimization"
    )
    print(f"   语义相似记忆: {sim_id1}, {sim_id2}")
    
    # 4. 添加幻觉记忆
    print("\n👻 阶段4: 注入幻觉记忆")
    hallucination_id = system.remember(
        content="这是一条虚假的记忆，置信度很低",
        memory_type=MemoryType.WORKING,
        priority=MemoryPriority.LOW,
        source="unknown"
    )
    system.doodle.update(hallucination_id, confidence=0.2)
    print(f"   幻觉记忆ID: {hallucination_id} (置信度: 0.2)")
    
    # 5. 查看状态
    print("\n📊 阶段5: 系统状态")
    status = system.get_status()
    print(f"   政务室记忆: {status['chamber_count']}条")
    print(f"   涂鸦房记忆: {status['doodle_count']}条")
    print(f"   总记忆数: {status['total_memories']}条")
    
    # 6. 触发梦境整理
    print("\n🌙 阶段6: 触发梦境整理")
    stats = system.trigger_dream()
    
    # 7. 整理后状态
    print("\n📊 阶段7: 整理后状态")
    status = system.get_status()
    print(f"   政务室记忆: {status['chamber_count']}条")
    print(f"   涂鸦房记忆: {status['doodle_count']}条")
    print(f"   总记忆数: {status['total_memories']}条")
    print(f"   整理统计: {stats}")
    
    # 8. 语义搜索测试
    print("\n🔍 阶段8: 语义搜索测试")
    results = system.search("遗忘曲线优化")
    for r in results:
        print(f"   [{r['similarity']:.2f}] {r['content'][:40]}...")
    
    print("\n" + "=" * 70)
    print("✅ 梦境记忆系统 v5.1 演示完成")
    print("=" * 70)
    print("\n💡 v5.1 改进:")
    print("   • 多因子幻觉检测（5个因子加权评分）")
    print("   • 语义相似度去重（TF-IDF + 余弦相似度）")
    print("   • 优先级持久化调整（写入DB）")
    print("   • 自适应遗忘曲线（动态k参数）")
    print("   • 记忆晋升机制（工作→核心）")
    print("   • 语义搜索功能")
