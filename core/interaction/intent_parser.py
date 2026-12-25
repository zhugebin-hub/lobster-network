#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
意图解析引擎 - 自然语言 → 结构化意图
"""

import re
import json
import time
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Dict, Optional


class IntentCategory(Enum):
    """意图分类"""
    TRAINING = "training"
    ANALYSIS = "analysis"
    EVALUATION = "evaluation"
    ADMIN = "admin"
    FILE = "file"
    COMMUNICATION = "communication"
    DEPLOYMENT = "deployment"
    CHAT = "chat"


# 关键词映射表（用于快速匹配，避免每次都调LLM）
KEYWORD_MAP = {
    IntentCategory.TRAINING: [
        "训练", "题目", "做题", "刷题", "习题", "作业", "练习", "任务",
        "分配", "下发", "训练量", "训练计划", "训练任务", "训练进度"
    ],
    IntentCategory.ANALYSIS: [
        "分析", "统计", "数据", "趋势", "报告", "汇总", "对比", "排名",
        "准确率", "正确率", "完成率", "训练数据", "学习数据"
    ],
    IntentCategory.EVALUATION: [
        "评估", "测评", "测试", "水平", "段位", "评分", "打分", "考核",
        "能力画像", "评估报告", "段位评定", "水平测试"
    ],
    IntentCategory.ADMIN: [
        "管理", "配置", "设置", "节点", "系统", "状态", "健康", "在线",
        "离线", "重启", "部署", "安装", "升级", "维护"
    ],
    IntentCategory.FILE: [
        "文件", "发送", "传输", "上传", "下载", "文档", "报告", "PDF",
        "图片", "附件", "保存", "存储", "导入", "导出"
    ],
    IntentCategory.COMMUNICATION: [
        "通知", "消息", "发送", "通知", "提醒", "问候", "你好", "谢谢",
        "转发", "广播", "群发", "通知"
    ],
    IntentCategory.DEPLOYMENT: [
        "部署", "安装", "配置", "启动", "停止", "模板", "发布", "上线",
        "环境", "搭建", "初始化"
    ],
}


@dataclass
class Intent:
    """结构化意图"""
    category: IntentCategory
    action: str
    entities: Dict[str, str]
    confidence: float
    raw_text: str
    parameters: Dict = field(default_factory=dict)
    context: Dict = field(default_factory=dict)


@dataclass
class UserMessage:
    """用户消息"""
    user_id: str
    platform: str  # weixin, dingtalk, cli, api
    text: str
    media: Optional[Dict] = None
    timestamp: float = field(default_factory=time.time)
    conversation_id: Optional[str] = None


class IntentParser:
    """意图解析引擎"""
    
    def __init__(self):
        self.context_store: Dict[str, List[Dict]] = {}
        self._build_keyword_index()
    
    def _build_keyword_index(self):
        """构建关键词索引（用于快速匹配）"""
        self.keyword_index: Dict[str, IntentCategory] = {}
        for category, keywords in KEYWORD_MAP.items():
            for kw in keywords:
                self.keyword_index[kw] = category
    
    def parse(self, message: UserMessage) -> Intent:
        """解析用户消息为结构化意图"""
        # 1. 加载对话上下文
        context = self._get_context(message.conversation_id)
        
        # 2. 尝试快速匹配（关键词）
        intent = self._fast_match(message.text, context)
        if intent and intent.confidence >= 0.7:
            self._update_context(message.conversation_id, message, intent)
            return intent
        
        # 3. 降级：基于规则的解析
        intent = self._rule_based_parse(message.text, context)
        
        # 4. 更新上下文
        self._update_context(message.conversation_id, message, intent)
        
        return intent
    
    def _fast_match(self, text: str, context: List[Dict]) -> Optional[Intent]:
        """快速关键词匹配"""
        scores: Dict[IntentCategory, float] = {}
        
        for kw, category in self.keyword_index.items():
            if kw in text:
                scores[category] = scores.get(category, 0) + 1
        
        if not scores:
            return None
        
        # 选择得分最高的类别
        best_category = max(scores, key=scores.get)
        confidence = min(scores[best_category] / max(len(text.split()), 1) * 2, 0.95)
        
        # 提取实体
        entities = self._extract_entities(text, best_category)
        
        return Intent(
            category=best_category,
            action=f"{best_category.value}_request",
            entities=entities,
            confidence=confidence,
            raw_text=text,
            parameters=self._extract_parameters(text, best_category),
            context=context
        )
    
    def _rule_based_parse(self, text: str, context: List[Dict]) -> Intent:
        """基于规则的解析（降级方案）"""
        # 默认分类为聊天
        category = IntentCategory.CHAT
        action = "respond"
        confidence = 0.3
        
        # 判断句类型
        if any(c in text for c in ["？", "?", "吗", "呢", "什么", "怎么", "如何", "为什么"]):
            if any(kw in text for kw in ["训练", "题目", "做题"]):
                category = IntentCategory.TRAINING
                action = "training_inquiry"
                confidence = 0.6
            elif any(kw in text for kw in ["分析", "数据", "统计"]):
                category = IntentCategory.ANALYSIS
                action = "data_inquiry"
                confidence = 0.6
            else:
                category = IntentCategory.CHAT
                action = "question"
                confidence = 0.5
        
        # 判断命令类型
        elif any(kw in text for kw in ["帮我", "请", "帮我", "帮我", "帮我"]):
            category = IntentCategory.COMMUNICATION
            action = "help_request"
            confidence = 0.5
        
        # 提取实体
        entities = self._extract_entities(text, category)
        
        return Intent(
            category=category,
            action=action,
            entities=entities,
            confidence=confidence,
            raw_text=text,
            parameters=self._extract_parameters(text, category),
            context=context
        )
    
    def _extract_entities(self, text: str, category: IntentCategory) -> Dict[str, str]:
        """提取实体"""
        entities = {}
        
        # 提取数字
        numbers = re.findall(r'(\d+)', text)
        if numbers:
            entities['numbers'] = ','.join(numbers)
        
        # 提取时间范围
        time_patterns = [
            r'(\d+)\s*(天|周|月|年|小时|分钟)',
            r'(最近|过去|过去)\s*(\d+)\s*(天|周|月|年)',
            r'(\d+)\s*(月|号|日)',
        ]
        for pattern in time_patterns:
            match = re.search(pattern, text)
            if match:
                entities['time_range'] = match.group(0)
                break
        
        # 提取人名（简单匹配）
        names = ['助手乙', '学员甲', '主人', '兰博', 'lanbo', 'student_a', 'assistant_b']
        for name in names:
            if name in text:
                entities['person'] = name
                break
        
        return entities
    
    def _extract_parameters(self, text: str, category: IntentCategory) -> Dict:
        """提取参数"""
        params = {}
        
        # 提取数量参数
        count_match = re.search(r'(\d+)\s*(个|道|份|条|次|轮)', text)
        if count_match:
            params['count'] = int(count_match.group(1))
        
        # 提取难度参数
        difficulty_keywords = {
            '简单': 'easy', '容易': 'easy', '初级': 'beginner',
            '中等': 'medium', '普通': 'normal',
            '困难': 'hard', '难': 'hard', '高级': 'advanced',
            '自适应': 'adaptive', '自动': 'adaptive'
        }
        for cn, en in difficulty_keywords.items():
            if cn in text:
                params['difficulty'] = en
                break
        
        # 提取类型参数
        type_keywords = {
            '题目': 'problem', '训练': 'training', '测试': 'test',
            '报告': 'report', '文件': 'file', '消息': 'message'
        }
        for cn, en in type_keywords.items():
            if cn in text:
                params['type'] = en
                break
        
        return params
    
    def _get_context(self, conversation_id: Optional[str]) -> List[Dict]:
        """获取对话上下文"""
        if not conversation_id:
            return []
        return self.context_store.get(conversation_id, [])
    
    def _update_context(self, conversation_id: Optional[str],
                        message: UserMessage, intent: Intent):
        """更新对话上下文"""
        if not conversation_id:
            return
        
        if conversation_id not in self.context_store:
            self.context_store[conversation_id] = []
        
        self.context_store[conversation_id].append({
            'role': 'user',
            'content': message.text,
            'intent': intent.action,
            'timestamp': message.timestamp
        })
        
        # 限制上下文长度
        if len(self.context_store[conversation_id]) > 50:
            self.context_store[conversation_id] = self.context_store[conversation_id][-50:]


# ==================== 便捷函数 ====================

def parse_intent(text: str, user_id: str = "unknown", platform: str = "cli") -> Intent:
    """便捷函数：解析意图"""
    parser = IntentParser()
    message = UserMessage(user_id=user_id, platform=platform, text=text)
    return parser.parse(message)


if __name__ == '__main__':
    parser = IntentParser()
    
    test_cases = [
        "帮我分析最近一周的围棋训练数据",
        "分配50道围棋题目给学员甲",
        "评估助手乙当前水平",
        "查看在线节点列表",
        "发送训练报告给助手乙",
        "通知所有节点系统维护",
        "部署九段培养方案",
        "围棋的起源是什么",
        "你好，今天训练量多少",
        "帮我看看学员甲的训练进度",
    ]
    
    print("=" * 60)
    print("🔍 意图解析测试")
    print("=" * 60)
    
    for text in test_cases:
        message = UserMessage(user_id="assistant_b", platform="weixin", text=text)
        intent = parser.parse(message)
        print(f"\n输入: {text}")
        print(f"  类别: {intent.category.value}")
        print(f"  动作: {intent.action}")
        print(f"  置信度: {intent.confidence:.2f}")
        print(f"  实体: {intent.entities}")
        print(f"  参数: {intent.parameters}")
