#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
三节点通信框架 - 马/虾/小薇
支持：消息收发、文件共享、状态同步

架构：
  马(Hub) <---MQTT---> 虾(Backup)
  马(Hub) <---隧道---> 小薇(Leaf)
"""
import json
import os
import time
import threading
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Callable

# 配置
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# 节点定义
NODES = {
    "coach": {
        "name": "教练",
        "role": "hub",
        "public_ip": "broker.example.net",
        "private_ip": "node-a.lan",
        "mqtt_client_id": "coach",
        "tunnel_port": None  # Hub不需要隧道
    },
    "assistant_b": {
        "name": "虾尔",
        "role": "backup_hub",
        "public_ip": "node-b.example.net",
        "private_ip": "172.24.56.3",
        "mqtt_client_id": "assistant_b",
        "tunnel_port": None  # 有公网IP，直连
    },
    "xiaowei": {
        "name": "小薇",
        "role": "leaf",
        "public_ip": None,
        "private_ip": "127.0.0.1",  # 通过隧道访问
        "mqtt_client_id": "xiaowei",
        "tunnel_port": 18081  # 马端暴露的隧道端口
    }
}

# 消息类型
MSG_TYPES = {
    "heartbeat": "心跳",
    "sync_request": "同步请求",
    "sync_response": "同步响应",
    "file_notify": "文件通知",
    "skill_update": "技能更新",
    "memory_sync": "记忆同步",
    "task_assign": "任务分配",
    "task_result": "任务结果"
}


class TriNodeComm:
    """三节点通信管理器"""
    
    def __init__(self, node_id: str, base_dir: str = "/home/admin/lobster-network"):
        self.node_id = node_id
        self.node_info = NODES.get(node_id, {})
        self.base_dir = Path(base_dir)
        self.msg_dir = self.base_dir / "tri-comm" / "messages"
        self.file_dir = self.base_dir / "tri-comm" / "shared-files"
        self.state_file = self.base_dir / "tri-comm" / f"{node_id}_state.json"
        
        # 创建目录
        self.msg_dir.mkdir(parents=True, exist_ok=True)
        self.file_dir.mkdir(parents=True, exist_ok=True)
        
        # 状态
        self.running = False
        self.peer_states: Dict[str, Dict] = {}
        self._lock = threading.Lock()
        
        # 回调
        self.on_message: Optional[Callable] = None
        self.on_file_received: Optional[Callable] = None
        
        logger.info(f"三节点通信初始化: {self.node_info.get('name', node_id)}")
    
    def send_message(self, target_id: str, msg_type: str, payload: Dict) -> bool:
        """发送消息到目标节点"""
        if target_id not in NODES:
            logger.error(f"未知节点: {target_id}")
            return False
        
        msg = {
            "from": self.node_id,
            "to": target_id,
            "type": msg_type,
            "payload": payload,
            "timestamp": datetime.now().isoformat(),
            "msg_id": f"{self.node_id}_{int(time.time()*1000)}"
        }
        
        # 写入消息队列
        msg_file = self.msg_dir / f"to_{target_id}_{msg['msg_id']}.json"
        with open(msg_file, 'w', encoding='utf-8') as f:
            json.dump(msg, f, ensure_ascii=False, indent=2)
        
        logger.info(f"消息已发送: {msg_type} -> {target_id}")
        return True
    
    def check_messages(self) -> List[Dict]:
        """检查发给自己的消息"""
        messages = []
        pattern = f"to_{self.node_id}_*.json"
        
        for msg_file in self.msg_dir.glob(pattern):
            try:
                with open(msg_file, 'r', encoding='utf-8') as f:
                    msg = json.load(f)
                messages.append(msg)
                # 移动到已处理目录
                processed_dir = self.msg_dir / "processed"
                processed_dir.mkdir(exist_ok=True)
                msg_file.rename(processed_dir / msg_file.name)
            except Exception as e:
                logger.error(f"读取消息失败 {msg_file}: {e}")
        
        return messages
    
    def share_file(self, target_id: str, file_path: str, metadata: Dict = None) -> bool:
        """共享文件给目标节点"""
        src = Path(file_path)
        if not src.exists():
            logger.error(f"文件不存在: {file_path}")
            return False
        
        # 复制到共享目录
        dst_name = f"{self.node_id}_{src.name}"
        dst = self.file_dir / dst_name
        
        import shutil
        shutil.copy2(src, dst)
        
        # 发送通知
        return self.send_message(target_id, "file_notify", {
            "filename": dst_name,
            "original_name": src.name,
            "size": dst.stat().st_size,
            "metadata": metadata or {}
        })
    
    def update_state(self, state: Dict):
        """更新本节点状态"""
        state["node_id"] = self.node_id
        state["timestamp"] = datetime.now().isoformat()
        state["status"] = "online"
        
        with open(self.state_file, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    
    def get_peer_states(self) -> Dict[str, Dict]:
        """获取所有节点状态"""
        states = {}
        state_dir = self.base_dir / "tri-comm"
        
        for node_id in NODES:
            state_file = state_dir / f"{node_id}_state.json"
            if state_file.exists():
                try:
                    with open(state_file, 'r', encoding='utf-8') as f:
                        states[node_id] = json.load(f)
                except Exception as e:
                    logger.error(f"读取状态失败 {node_id}: {e}")
        
        return states
    
    def start_heartbeat(self, interval: int = 60):
        """启动心跳线程"""
        def heartbeat_loop():
            while self.running:
                for peer_id in NODES:
                    if peer_id != self.node_id:
                        self.send_message(peer_id, "heartbeat", {
                            "node_id": self.node_id,
                            "status": "online"
                        })
                time.sleep(interval)
        
        self.running = True
        thread = threading.Thread(target=heartbeat_loop, daemon=True)
        thread.start()
        logger.info(f"心跳已启动，间隔{interval}秒")
    
    def stop(self):
        """停止通信"""
        self.running = False
        logger.info("通信已停止")


# 便捷函数
def create_hub_comm():
    """创建Hub(马)通信实例"""
    return TriNodeComm("coach")

def create_backup_comm():
    """创建Backup(虾)通信实例"""
    return TriNodeComm("assistant_b")

def create_leaf_comm():
    """创建Leaf(小薇)通信实例"""
    return TriNodeComm("xiaowei")


if __name__ == "__main__":
    # 测试
    comm = create_hub_comm()
    comm.update_state({"role": "hub", "services": ["mqtt", "tunnel", "api"]})
    
    # 发送测试消息
    comm.send_message("assistant_b", "sync_request", {"request": "status"})
    
    print(f"状态文件: {comm.state_file}")
    print(f"消息目录: {comm.msg_dir}")
