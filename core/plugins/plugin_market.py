#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
插件市场框架 - 第三方能力接入与管理
"""

import json
import time
import uuid
import hashlib
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Callable, Any
from pathlib import Path
from enum import Enum


class PluginStatus(Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    PENDING = "pending"
    REJECTED = "rejected"


class PluginCategory(Enum):
    TRAINING = "training"
    ANALYSIS = "analysis"
    EVALUATION = "evaluation"
    INTEGRATION = "integration"
    UTILITIES = "utilities"
    SECURITY = "security"


@dataclass
class Plugin:
    """插件定义"""
    plugin_id: str
    name: str
    version: str
    author: str
    category: str
    description: str
    handler: Optional[Callable] = None
    handler_name: str = ""
    config: Dict = field(default_factory=dict)
    status: str = "active"
    installed_at: float = field(default_factory=time.time)
    usage_count: int = 0
    rating: float = 0.0
    tags: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    permissions: List[str] = field(default_factory=list)


class PluginMarket:
    """插件市场"""
    
    def __init__(self, data_dir: str = "/home/admin/lobster-network/plugins"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.plugins: Dict[str, Plugin] = {}
        self.handlers: Dict[str, Callable] = {}
        self._load_plugins()
    
    def install(self, plugin_id: str, name: str, version: str, author: str,
                category: str, description: str, handler: Callable = None,
                config: Dict = None, permissions: List[str] = None) -> str:
        """安装插件"""
        plugin = Plugin(
            plugin_id=plugin_id,
            name=name,
            version=version,
            author=author,
            category=category,
            description=description,
            handler=handler,
            handler_name=handler.__name__ if handler else "",
            config=config or {},
            permissions=permissions or [],
            installed_at=time.time()
        )
        
        self.plugins[plugin_id] = plugin
        
        # 注册处理器
        if handler:
            self.handlers[plugin_id] = handler
        
        self._save_plugins()
        return plugin_id
    
    def uninstall(self, plugin_id: str) -> bool:
        """卸载插件"""
        if plugin_id in self.plugins:
            del self.plugins[plugin_id]
            if plugin_id in self.handlers:
                del self.handlers[plugin_id]
            self._save_plugins()
            return True
        return False
    
    def get(self, plugin_id: str) -> Optional[Plugin]:
        """获取插件"""
        return self.plugins.get(plugin_id)
    
    def list_plugins(self, category: str = None, status: str = None) -> List[Dict]:
        """列出插件"""
        plugins = []
        for plugin in self.plugins.values():
            if category and plugin.category != category:
                continue
            if status and plugin.status != status:
                continue
            plugins.append({
                'plugin_id': plugin.plugin_id,
                'name': plugin.name,
                'version': plugin.version,
                'author': plugin.author,
                'category': plugin.category,
                'description': plugin.description,
                'status': plugin.status,
                'usage_count': plugin.usage_count,
                'rating': plugin.rating,
                'tags': plugin.tags
            })
        return plugins
    
    def execute(self, plugin_id: str, **kwargs) -> Any:
        """执行插件"""
        if plugin_id not in self.plugins:
            raise ValueError(f"插件不存在: {plugin_id}")
        
        plugin = self.plugins[plugin_id]
        if plugin.status != "active":
            raise RuntimeError(f"插件未激活: {plugin_id}")
        
        if plugin_id not in self.handlers:
            raise RuntimeError(f"插件处理器未注册: {plugin_id}")
        
        # 执行并记录使用
        result = self.handlers[plugin_id](**kwargs)
        plugin.usage_count += 1
        self._save_plugins()
        return result
    
    def get_stats(self) -> Dict:
        """获取统计"""
        stats = {
            'total_plugins': len(self.plugins),
            'categories': {},
            'total_usage': 0,
            'active_plugins': 0
        }
        
        for plugin in self.plugins.values():
            stats['categories'][plugin.category] = stats['categories'].get(plugin.category, 0) + 1
            stats['total_usage'] += plugin.usage_count
            if plugin.status == "active":
                stats['active_plugins'] += 1
        
        return stats
    
    def _save_plugins(self):
        """保存插件索引"""
        index_path = self.data_dir / "index.json"
        data = {}
        for pid, plugin in self.plugins.items():
            data[pid] = {
                'plugin_id': plugin.plugin_id,
                'name': plugin.name,
                'version': plugin.version,
                'author': plugin.author,
                'category': plugin.category,
                'description': plugin.description,
                'handler_name': plugin.handler_name,
                'config': plugin.config,
                'status': plugin.status,
                'installed_at': plugin.installed_at,
                'usage_count': plugin.usage_count,
                'rating': plugin.rating,
                'tags': plugin.tags,
                'dependencies': plugin.dependencies,
                'permissions': plugin.permissions
            }
        with open(index_path, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_plugins(self):
        """加载插件索引"""
        index_path = self.data_dir / "index.json"
        if index_path.exists():
            with open(index_path, 'r') as f:
                data = json.load(f)
            for pid, meta in data.items():
                plugin = Plugin(**meta)
                self.plugins[pid] = plugin


# ==================== 便捷函数 ====================

def create_plugin_market(data_dir: str = None) -> PluginMarket:
    """创建插件市场实例"""
    return PluginMarket(data_dir=data_dir)


if __name__ == '__main__':
    market = PluginMarket()
    
    print("=" * 60)
    print("🧩 插件市场")
    print("=" * 60)
    
    # 安装测试插件
    def weather_forecast(city: str = "北京") -> Dict:
        return {"city": city, "temperature": 25, "condition": "晴"}
    
    def stock_analysis(symbol: str = "AAPL") -> Dict:
        return {"symbol": symbol, "price": 150.0, "change": 2.5}
    
    market.install(
        plugin_id="weather_forecast",
        name="天气预报",
        version="1.0.0",
        author="coach",
        category="integration",
        description="提供天气查询服务",
        handler=weather_forecast,
        permissions=["network"]
    )
    
    market.install(
        plugin_id="stock_analysis",
        name="股票分析",
        version="1.0.0",
        author="coach",
        category="analysis",
        description="提供股票数据分析",
        handler=stock_analysis,
        permissions=["network", "data"]
    )
    
    # 列出插件
    plugins = market.list_plugins()
    print(f"\n已安装插件: {len(plugins)}")
    for p in plugins:
        print(f"  - {p['name']}:{p['version']} | {p['category']} | {p['status']}")
    
    # 执行插件
    result = market.execute("weather_forecast", city="义乌")
    print(f"\n📡 执行天气预报: {result}")
    
    result = market.execute("stock_analysis", symbol="002594")
    print(f"📡 执行股票分析: {result}")
    
    # 统计
    stats = market.get_stats()
    print(f"\n📊 统计: {stats}")
