#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模板管理器 - YAML模板注册/部署/版本管理
"""

import json
import time
import uuid
import yaml
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Tuple
from pathlib import Path


@dataclass
class Template:
    """模板定义"""
    name: str
    version: str
    author: str
    category: str
    description: str
    workflow: Dict
    outputs: List[Dict] = field(default_factory=list)
    deployment: Dict = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    usage_count: int = 0


class TemplateManager:
    """模板管理器"""
    
    def __init__(self, template_dir: str = "/home/admin/lobster-network/templates"):
        self.template_dir = Path(template_dir)
        self.template_dir.mkdir(parents=True, exist_ok=True)
        self.registry: Dict[str, Template] = {}
        self._load_registry()
    
    def register(self, template_path: str) -> str:
        """注册模板（从YAML/JSON文件）"""
        path = Path(template_path)
        if not path.exists():
            raise FileNotFoundError(f"模板文件不存在: {path}")
        
        with open(path, 'r') as f:
            if path.suffix in ('.yaml', '.yml'):
                data = yaml.safe_load(f)
            else:
                data = json.load(f)
        
        meta = data.get('metadata', data)
        template = Template(
            name=meta['name'],
            version=meta['version'],
            author=meta.get('author', 'unknown'),
            category=meta.get('category', 'general'),
            description=meta.get('description', ''),
            workflow=data.get('workflow', {}),
            outputs=data.get('outputs', []),
            deployment=data.get('deployment', {}),
            tags=meta.get('tags', []),
            created_at=time.time()
        )
        
        key = f"{template.name}:{template.version}"
        self.registry[key] = template
        
        # 保存模板
        dest = self.template_dir / f"{template.name}_v{template.version}.yaml"
        with open(dest, 'w') as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
        
        self._save_index()
        return key
    
    def register_from_dict(self, data: Dict) -> str:
        """从字典注册模板"""
        meta = data.get('metadata', data)
        template = Template(
            name=meta['name'],
            version=meta['version'],
            author=meta.get('author', 'unknown'),
            category=meta.get('category', 'general'),
            description=meta.get('description', ''),
            workflow=data.get('workflow', {}),
            outputs=data.get('outputs', []),
            deployment=data.get('deployment', {}),
            tags=meta.get('tags', []),
            created_at=time.time()
        )
        
        key = f"{template.name}:{template.version}"
        self.registry[key] = template
        
        # 保存模板
        dest = self.template_dir / f"{template.name}_v{template.version}.yaml"
        with open(dest, 'w') as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
        
        self._save_index()
        return key
    
    def get(self, name: str, version: str = None) -> Optional[Template]:
        """获取模板"""
        if version:
            key = f"{name}:{version}"
            return self.registry.get(key)
        
        # 返回最新版本
        versions = sorted([k for k in self.registry.keys() if k.startswith(f"{name}:")])
        if not versions:
            return None
        
        latest = versions[-1]
        return self.registry[latest]
    
    def list_templates(self, category: str = None, tag: str = None) -> List[Dict]:
        """列出模板"""
        templates = []
        for key, template in self.registry.items():
            if category and template.category != category:
                continue
            if tag and tag not in template.tags:
                continue
            templates.append({
                'name': template.name,
                'version': template.version,
                'author': template.author,
                'category': template.category,
                'description': template.description,
                'tags': template.tags,
                'usage_count': template.usage_count,
                'created_at': template.created_at
            })
        return templates
    
    def delete(self, name: str, version: str = None) -> bool:
        """删除模板"""
        if version:
            key = f"{name}:{version}"
        else:
            versions = [k for k in self.registry.keys() if k.startswith(f"{name}:")]
            if not versions:
                return False
            key = versions[0]
        
        if key in self.registry:
            del self.registry[key]
            self._save_index()
            return True
        return False
    
    def increment_usage(self, key: str):
        """增加使用计数"""
        if key in self.registry:
            self.registry[key].usage_count += 1
            self._save_index()
    
    def export_template(self, name: str, version: str = None, output_path: str = None) -> str:
        """导出模板为YAML"""
        template = self.get(name, version)
        if not template:
            raise ValueError(f"模板不存在: {name}:{version}")
        
        data = {
            'metadata': {
                'name': template.name,
                'version': template.version,
                'author': template.author,
                'category': template.category,
                'description': template.description,
                'tags': template.tags
            },
            'workflow': template.workflow,
            'outputs': template.outputs,
            'deployment': template.deployment
        }
        
        if output_path:
            with open(output_path, 'w') as f:
                yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
            return output_path
        
        return yaml.dump(data, allow_unicode=True, default_flow_style=False)
    
    def get_categories(self) -> List[str]:
        """获取所有分类"""
        return list(set(t.category for t in self.registry.values()))
    
    def get_stats(self) -> Dict:
        """获取模板统计"""
        stats = {
            'total_templates': len(self.registry),
            'categories': {},
            'total_usage': 0,
            'authors': {}
        }
        
        for template in self.registry.values():
            stats['categories'][template.category] = stats['categories'].get(template.category, 0) + 1
            stats['total_usage'] += template.usage_count
            stats['authors'][template.author] = stats['authors'].get(template.author, 0) + 1
        
        return stats
    
    def _save_index(self):
        """保存索引"""
        index_path = self.template_dir / "index.json"
        data = {}
        for key, template in self.registry.items():
            data[key] = {
                'name': template.name,
                'version': template.version,
                'author': template.author,
                'category': template.category,
                'description': template.description,
                'tags': template.tags,
                'usage_count': template.usage_count,
                'created_at': template.created_at
            }
        with open(index_path, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_registry(self):
        """加载模板注册表"""
        index_path = self.template_dir / "index.json"
        if index_path.exists():
            with open(index_path, 'r') as f:
                data = json.load(f)
            for key, meta in data.items():
                template = Template(
                    name=meta['name'],
                    version=meta['version'],
                    author=meta['author'],
                    category=meta['category'],
                    description=meta['description'],
                    workflow={},
                    outputs=[],
                    deployment={},
                    tags=meta.get('tags', []),
                    created_at=meta.get('created_at', time.time()),
                    usage_count=meta.get('usage_count', 0)
                )
                self.registry[key] = template


# ==================== 便捷函数 ====================

def create_template_manager(template_dir: str = None) -> TemplateManager:
    """创建模板管理器实例"""
    return TemplateManager(template_dir=template_dir)


if __name__ == '__main__':
    manager = TemplateManager()
    
    print("=" * 60)
    print("📦 模板管理器")
    print("=" * 60)
    
    stats = manager.get_stats()
    print(f"\n模板总数: {stats['total_templates']}")
    print(f"分类: {stats['categories']}")
    print(f"总使用次数: {stats['total_usage']}")
    
    templates = manager.list_templates()
    if templates:
        print(f"\n已注册模板:")
        for t in templates:
            print(f"  - {t['name']}:{t['version']} | {t['category']} | 使用: {t['usage_count']}")
