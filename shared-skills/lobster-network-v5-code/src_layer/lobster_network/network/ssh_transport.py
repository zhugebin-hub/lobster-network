"""
SSH 传输通道（集成教练版 ssh_channel_v2）
"""

import os
import re
import time
from typing import Tuple, Optional, Dict
from dataclasses import dataclass

try:
    import paramiko
    HAS_PARAMIKO = True
except ImportError:
    HAS_PARAMIKO = False
    paramiko = None

from ..messenger import Transport, ReliableMessage
from ..registry import TransportConfig
from ..utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class SSHConfig:
    """SSH 连接配置"""
    hostname: str
    username: str
    port: int = 22
    password: Optional[str] = None
    key_filename: Optional[str] = None
    timeout: int = 10


class SSHTransport(Transport):
    """
    SSH 文件传输通道。

    支持两种初始化方式：
    1. 传入固定的 ``SSHConfig``（兼容旧用法）。
    2. 不传配置，发送时根据 ``TransportConfig.endpoint`` 动态解析，
       endpoint 支持以下格式：
         - ``ssh://user@host:22/remote/path``
         - ``user@host:/remote/path``
         - ``user@host``              （默认路径 /tmp/lobster-messages）

    该通道现已接入 ``Messenger._transports``，作为 NFS → SSH → HTTP →
    File 自动降级链路中的一环。
    """

    def __init__(self, ssh_config: Optional[SSHConfig] = None):
        super().__init__("ssh")
        self._default_config = ssh_config
        # 按 host 缓存已建立的连接，避免每次发送都重连
        self._clients: Dict[str, object] = {}

    @staticmethod
    def _parse_endpoint(endpoint: Optional[str]) -> SSHConfig:
        """将 endpoint 字符串解析为 SSHConfig。"""
        e = (endpoint or "").strip()
        e = e.replace("ssh://", "")
        if not e:
            return SSHConfig(hostname="localhost", username="", port=22)

        # user@host:port/path
        m = re.match(
            r"^(?P<user>[^@]+)@(?P<host>[^:/]+)(?::(?P<port>\d+))?(?P<path>.*)$",
            e,
        )
        if not m:
            # 退化为纯主机名
            return SSHConfig(hostname=e, username="", port=22)

        user = m.group("user")
        host = m.group("host")
        port = int(m.group("port") or 22)
        path = m.group("path") or "/tmp/lobster-messages"
        return SSHConfig(hostname=host, username=user, port=port, timeout=10)

    def _resolve_config(self, config: TransportConfig) -> SSHConfig:
        if self._default_config is not None:
            return self._default_config
        return self._parse_endpoint(config.endpoint)

    def _connect(self, ssh_cfg: SSHConfig):
        """建立（或复用）SSH 连接"""
        if not HAS_PARAMIKO:
            raise ImportError("paramiko 未安装，无法使用 SSH 传输通道")

        cache_key = f"{ssh_cfg.username}@{ssh_cfg.hostname}:{ssh_cfg.port}"
        client = self._clients.get(cache_key)
        if client is not None and client.get_transport() and client.get_transport().is_active():
            return client

        new_client = paramiko.SSHClient()
        # 安全策略：拒绝未知主机密钥，防止中间人攻击
        # 使用 RejectPolicy 替代 AutoAddPolicy，已知主机需预先配置在 known_hosts
        new_client.set_missing_host_key_policy(paramiko.RejectPolicy())

        connect_kwargs = {
            "hostname": ssh_cfg.hostname,
            "port": ssh_cfg.port,
            "username": ssh_cfg.username,
            "timeout": ssh_cfg.timeout,
        }
        if ssh_cfg.password:
            connect_kwargs["password"] = ssh_cfg.password
        elif ssh_cfg.key_filename:
            connect_kwargs["key_filename"] = ssh_cfg.key_filename

        new_client.connect(**connect_kwargs)
        self._clients[cache_key] = new_client
        return new_client

    def send(self, message: ReliableMessage, config: TransportConfig) -> Tuple[bool, Optional[str], Optional[float]]:
        """通过 SSH 发送消息文件"""
        start = time.time()
        ssh_cfg = self._resolve_config(config)
        try:
            client = self._connect(ssh_cfg)
            sftp = client.open_sftp()

            # 解析目标目录
            target_dir = config.endpoint or f"/tmp/lobster-messages/from-{message.from_node}"

            # 创建目录（递归）
            try:
                sftp.mkdir(target_dir)
            except IOError:
                pass  # 目录可能已存在

            # 上传文件
            filename = f"{message.msg_id}.json"
            remote_path = os.path.join(target_dir, filename)

            import json
            content = json.dumps(message.to_dict(), ensure_ascii=False, indent=2).encode('utf-8')

            with sftp.file(remote_path, 'w') as f:
                f.write(content.decode('utf-8'))

            sftp.close()
            latency = (time.time() - start) * 1000

            logger.debug(f"SSH send: {remote_path} ({latency:.1f}ms)")
            return True, None, latency

        except Exception as e:
            latency = (time.time() - start) * 1000
            error = f"SSH send failed: {e}"
            logger.error(error)

            # 重置连接以便下次重试
            cache_key = f"{ssh_cfg.username}@{ssh_cfg.hostname}:{ssh_cfg.port}"
            client = self._clients.pop(cache_key, None)
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass

            return False, error, latency

    def can_use(self, config: TransportConfig) -> bool:
        """检查 SSH 通道是否可用（可达且能建立 SFTP 会话）"""
        if not config.enabled:
            return False
        if not HAS_PARAMIKO:
            logger.debug("SSH channel unavailable: paramiko 未安装")
            return False
        try:
            ssh_cfg = self._resolve_config(config)
            client = self._connect(ssh_cfg)
            sftp = client.open_sftp()
            sftp.close()
            return True
        except Exception as e:
            logger.debug(f"SSH channel unavailable: {e}")
            return False

    def close(self):
        """关闭所有 SSH 连接"""
        for client in self._clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._clients.clear()
