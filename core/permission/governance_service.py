#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小龙虾网络 - 企业级权限治理服务（对标阿里 悟空）
整合：RBAC 权限控制 + 审批流引擎 + 审计日志 + JWT 认证
"""

import json
import time
import sqlite3
import uuid
import subprocess
from enum import Enum
from dataclasses import dataclass, asdict, field
from typing import List, Dict, Optional
from pathlib import Path

try:
    import jwt
except ImportError:
    jwt = None
    print("[WARN] PyJWT not installed. JWT features disabled. Run: pip install PyJWT")


# ==================== 数据模型 ====================

class AuthResult(Enum):
    ALLOWED = "allowed"
    DENIED = "denied"
    PENDING_APPROVAL = "pending_approval"

class ApprovalStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"

@dataclass
class AuthRequest:
    """鉴权请求"""
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    user_id: str = ""
    roles: List[str] = field(default_factory=list)
    resource: str = ""
    action: str = ""
    metadata: Optional[Dict] = None
    timestamp: float = field(default_factory=time.time)

@dataclass
class AuthResponse:
    """鉴权响应"""
    result: AuthResult
    reason: str
    approval_id: Optional[str] = None

@dataclass
class ApprovalRequest:
    """审批请求"""
    approval_id: str
    requester_id: str
    resource: str
    action: str
    reason: str
    status: str = "pending"
    created_at: float = field(default_factory=time.time)
    expires_at: Optional[float] = None
    approved_by: Optional[str] = None
    approved_at: Optional[float] = None
    metadata: Optional[Dict] = None

# ==================== 权限治理服务 ====================

class GovernanceService:
    """企业级权限治理服务（对标阿里 悟空）"""
    
    def __init__(self, 
                 base_dir: str = "/home/admin/lobster-network/core/permission",
                 jwt_secret: str = "lobster-network-secret-2026"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        
        self.jwt_secret = jwt_secret
        self.policy_path = self.base_dir / "policy.csv"
        self.db_path = self.base_dir / "governance.db"
        self.approvals_dir = self.base_dir / "approvals"
        self.approvals_dir.mkdir(parents=True, exist_ok=True)
        
        # 加载策略
        self.policies: List[Dict] = []
        self.role_inheritance: Dict[str, List[str]] = {}
        self._load_policies()
        
        # 初始化数据库
        self._init_db()
    
    # ==================== 身份验证 (JWT) ====================
    
    def create_token(self, user_id: str, roles: List[str], expires_in: int = 3600) -> str:
        """创建 JWT Token"""
        if jwt is None:
            # 降级：生成简单 token
            token_data = {
                'user_id': user_id,
                'roles': roles,
                'exp': time.time() + expires_in,
                'iat': time.time(),
                'jti': str(uuid.uuid4())[:8]
            }
            return f"tok_{uuid.uuid4().hex}"
        
        payload = {
            'user_id': user_id,
            'roles': roles,
            'exp': time.time() + expires_in,
            'iat': time.time(),
            'jti': str(uuid.uuid4())[:8]
        }
        return jwt.encode(payload, self.jwt_secret, algorithm='HS256')
    
    def verify_token(self, token: str) -> Optional[Dict]:
        """验证 JWT Token"""
        if jwt is None:
            # 降级：简单验证
            if token.startswith("tok_"):
                return {'user_id': 'unknown', 'roles': ['guest']}
            return None
        
        try:
            payload = jwt.decode(token, self.jwt_secret, algorithms=['HS256'])
            return payload
        except Exception:
            return None
    
    # ==================== RBAC 权限控制 ====================
    
    def _load_policies(self):
        """加载策略文件"""
        if not self.policy_path.exists():
            self._create_default_policies()
            return
        
        with open(self.policy_path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                
                parts = [p.strip() for p in line.split(',')]
                
                if parts[0] == 'p' and len(parts) >= 5:
                    self.policies.append({
                        'role': parts[1],
                        'resource': parts[2],
                        'action': parts[3],
                        'condition': parts[4]
                    })
                elif parts[0] == 'g' and len(parts) >= 3:
                    if parts[1] not in self.role_inheritance:
                        self.role_inheritance[parts[1]] = []
                    self.role_inheritance[parts[1]].append(parts[2])
    
    def _create_default_policies(self):
        """创建默认策略"""
        default_policies = """# 小龙虾网络权限策略文件 v1.0
# 格式: p, role, resource, action, condition
# 条件: * (任意) | owner (所有者) | approved (需审批)

# === 管理员 (Admin) ===
p, admin, *, *, *
p, admin, user, admin, *
p, admin, config, admin, *

# === 教练 (Coach) ===
p, coach, node, read, *
p, coach, node, write, approved
p, coach, task, execute, *
p, coach, task, write, *
p, coach, file, read, *
p, coach, file, write, approved
p, coach, model, read, *
p, coach, template, read, *

# === 学员 (Student) ===
p, student, node, read, *
p, student, task, read, *
p, student, task, execute, *
p, student, file, read, *
p, student, file, write, owner
p, student, model, read, *

# === 访客 (Guest) ===
p, guest, node, read, *
p, guest, task, read, *

# === FDE (前线部署工程师) ===
p, fde, node, admin, *
p, fde, task, admin, *
p, fde, file, admin, *
p, fde, model, admin, *
p, fde, template, admin, *
p, fde, config, write, approved

# === 角色继承 ===
g, coach, admin
g, assistant_b, coach
g, student_a, student
g, lanbo, student
"""
        with open(self.policy_path, 'w') as f:
            f.write(default_policies)
        self._load_policies()
    
    def get_user_roles(self, user_id: str) -> List[str]:
        """获取用户所有角色（含继承）"""
        roles = []
        if user_id in self.role_inheritance:
            roles.extend(self.role_inheritance[user_id])
        return roles if roles else ['guest']
    
    def check_permission(self, request: AuthRequest) -> AuthResponse:
        """检查权限"""
        start_time = time.time()
        
        # 1. 获取用户角色
        user_roles = request.roles if request.roles else self.get_user_roles(request.user_id)
        
        # 2. 遍历策略
        for policy in self.policies:
            if not self._matches(policy['role'], policy['resource'], policy['action'], 
                                policy['condition'], user_roles, request):
                continue
            
            # 匹配成功
            result = AuthResponse(result=AuthResult.ALLOWED, reason="策略允许")
            
            if policy['condition'] == 'approved':
                result = AuthResponse(
                    result=AuthResult.PENDING_APPROVAL,
                    reason="需要管理员审批",
                    approval_id=f"APR-{uuid.uuid4().hex[:8]}"
                )
            elif policy['condition'] == 'owner':
                if request.metadata and request.metadata.get('is_owner'):
                    result = AuthResponse(result=AuthResult.ALLOWED, reason="资源所有者")
                else:
                    result = AuthResponse(result=AuthResult.DENIED, reason="非资源所有者")
            
            # 记录审计
            duration = (time.time() - start_time) * 1000
            self._log_audit(request.user_id, user_roles, request.resource, request.action,
                          result.result.value, duration, request.metadata, result.approval_id)
            
            return result
        
        # 未匹配任何策略
        duration = (time.time() - start_time) * 1000
        self._log_audit(request.user_id, user_roles, request.resource, request.action,
                       "denied", duration, request.metadata)
        
        return AuthResponse(result=AuthResult.DENIED, reason="无权限")
    
    def _matches(self, policy_role: str, policy_resource: str, policy_action: str,
                 condition: str, user_roles: List[str], request: AuthRequest) -> bool:
        """统一匹配逻辑"""
        if policy_role != '*' and policy_role not in user_roles:
            return False
        if policy_resource != '*' and policy_resource != request.resource:
            return False
        if policy_action != '*' and policy_action != request.action:
            return False
        if condition == 'owner' and (not request.metadata or not request.metadata.get('is_owner')):
            return False
        return True
    
    # ==================== 审批流引擎 ====================
    
    def create_approval(self, request: ApprovalRequest) -> str:
        """创建审批请求"""
        request.expires_at = request.created_at + 86400  # 24小时
        self._save_approval(request)
        self._notify_admin(request)
        return request.approval_id
    
    def approve(self, approval_id: str, approver_id: str) -> bool:
        """审批通过"""
        req = self._load_approval(approval_id)
        if not req or req.status != "pending":
            return False
        
        req.status = "approved"
        req.approved_by = approver_id
        req.approved_at = time.time()
        self._save_approval(req)
        self._notify_requester(req)
        return True
    
    def reject(self, approval_id: str, approver_id: str, reason: str = "") -> bool:
        """审批拒绝"""
        req = self._load_approval(approval_id)
        if not req or req.status != "pending":
            return False
        
        req.status = "rejected"
        req.approved_by = approver_id
        req.approved_at = time.time()
        req.metadata = req.metadata or {}
        req.metadata['rejection_reason'] = reason
        self._save_approval(req)
        self._notify_requester(req)
        return True
    
    def get_pending_approvals(self) -> List[Dict]:
        """获取待审批列表"""
        pending = []
        for fp in self.approvals_dir.glob("*.json"):
            req = self._load_approval(fp.stem)
            if req and req.status == "pending":
                pending.append(asdict(req))
        return pending
    
    def _save_approval(self, req: ApprovalRequest):
        fp = self.approvals_dir / f"{req.approval_id}.json"
        with open(fp, 'w') as f:
            json.dump(asdict(req), f, ensure_ascii=False, indent=2)
    
    def _load_approval(self, approval_id: str) -> Optional[ApprovalRequest]:
        fp = self.approvals_dir / f"{approval_id}.json"
        if not fp.exists():
            return None
        with open(fp, 'r') as f:
            data = json.load(f)
        return ApprovalRequest(**data)
    
    def _notify_admin(self, req: ApprovalRequest):
        """通知管理员审批（通过 NATS Mesh）"""
        try:
            subprocess.Popen([
                'claw-mesh', 'send-text', '--to', 'coach',
                '--text', json.dumps({
                    'type': 'approval_request',
                    'approval_id': req.approval_id,
                    'requester': req.requester_id,
                    'resource': req.resource,
                    'action': req.action,
                    'reason': req.reason
                }, ensure_ascii=False)
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    
    def _notify_requester(self, req: ApprovalRequest):
        """通知请求者审批结果"""
        try:
            subprocess.Popen([
                'claw-mesh', 'send-text', '--to', req.requester_id,
                '--text', json.dumps({
                    'type': 'approval_result',
                    'approval_id': req.approval_id,
                    'status': req.status
                }, ensure_ascii=False)
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    
    # ==================== 审计日志 ====================
    
    def _init_db(self):
        """初始化审计数据库"""
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id TEXT UNIQUE,
                timestamp REAL,
                user_id TEXT,
                roles TEXT,
                resource TEXT,
                action TEXT,
                status TEXT,
                duration_ms REAL,
                metadata TEXT,
                approval_id TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(timestamp)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_logs(action)")
        conn.commit()
        conn.close()
    
    def _log_audit(self, user_id: str, roles: List[str], resource: str, action: str,
                   status: str, duration_ms: float, metadata: Dict = None, approval_id: str = None):
        """记录审计日志"""
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("""
            INSERT OR REPLACE INTO audit_logs 
            (entry_id, timestamp, user_id, roles, resource, action, status, duration_ms, metadata, approval_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(uuid.uuid4())[:8],
            time.time(),
            user_id,
            json.dumps(roles),
            resource,
            action,
            status,
            duration_ms,
            json.dumps(metadata) if metadata else None,
            approval_id
        ))
        conn.commit()
        conn.close()
    
    def query_audit(self, user_id: str = None, action: str = None, status: str = None,
                    start_time: float = None, end_time: float = None, limit: int = 100) -> List[Dict]:
        """查询审计日志"""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        query = "SELECT * FROM audit_logs WHERE 1=1"
        params = []
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
        if action:
            query += " AND action = ?"
            params.append(action)
        if status:
            query += " AND status = ?"
            params.append(status)
        if start_time:
            query += " AND timestamp >= ?"
            params.append(start_time)
        if end_time:
            query += " AND timestamp <= ?"
            params.append(end_time)
        
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            entry = dict(row)
            if entry.get('roles'):
                entry['roles'] = json.loads(entry['roles'])
            if entry.get('metadata'):
                entry['metadata'] = json.loads(entry['metadata'])
            results.append(entry)
        
        conn.close()
        return results
    
    def get_audit_stats(self, days: int = 7) -> Dict:
        """获取审计统计"""
        start_time = time.time() - (days * 86400)
        entries = self.query_audit(start_time=start_time, limit=10000)
        
        stats = {
            'total_actions': len(entries),
            'actions_by_type': {},
            'actions_by_user': {},
            'success_rate': 0,
            'avg_duration_ms': 0,
            'pending_approvals': len(self.get_pending_approvals())
        }
        
        if not entries:
            return stats
        
        for entry in entries:
            action = entry['action']
            user = entry['user_id']
            stats['actions_by_type'][action] = stats['actions_by_type'].get(action, 0) + 1
            stats['actions_by_user'][user] = stats['actions_by_user'].get(user, 0) + 1
        
        success_count = sum(1 for e in entries if e['status'] in ('allowed', 'success'))
        stats['success_rate'] = round(success_count / len(entries), 3) if entries else 0
        
        total_duration = sum(e['duration_ms'] for e in entries if e['duration_ms'])
        stats['avg_duration_ms'] = round(total_duration / len(entries), 2) if entries else 0
        
        return stats
    
    # ==================== 健康检查 ====================
    
    def health_check(self) -> Dict:
        """健康检查"""
        return {
            'status': 'healthy',
            'policies_loaded': len(self.policies),
            'roles_configured': len(self.role_inheritance),
            'pending_approvals': len(self.get_pending_approvals()),
            'timestamp': time.time()
        }


# ==================== 便捷函数 ====================

def create_governance_service(base_dir: str = None) -> GovernanceService:
    """创建治理服务实例"""
    return GovernanceService(base_dir=base_dir)


if __name__ == '__main__':
    # 快速测试
    svc = GovernanceService()
    print("✅ 权限治理服务初始化成功")
    print(f"   策略数量: {len(svc.policies)}")
    print(f"   角色配置: {list(svc.role_inheritance.keys())}")
    
    # 测试权限检查
    req = AuthRequest(user_id="assistant_b", resource="task", action="execute")
    resp = svc.check_permission(req)
    print(f"   教练执行任务: {resp.result.value} - {resp.reason}")
    
    req = AuthRequest(user_id="student_a", resource="node", action="write")
    resp = svc.check_permission(req)
    print(f"   学员写节点: {resp.result.value} - {resp.reason}")
    
    # 测试 JWT
    if jwt:
        token = svc.create_token("assistant_b", ["coach"])
        payload = svc.verify_token(token)
        print(f"   JWT Token: {payload['user_id']} - {payload['roles']}")
    
    print(f"\n📊 健康状态: {svc.health_check()}")
