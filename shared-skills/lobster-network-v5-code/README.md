# 小龙虾网络 - 多Agent通信机制与V5.0架构代码包

## 📦 包内容

本代码包包含小龙虾网络（Lobster Network）的核心通信机制和V5.0 Agentic架构的完整实现代码，供同学们参考学习。

## 🏗️ 目录结构

```
lobster-network-code/
├── core/v5/                    # V5.0 Agentic架构核心模块
│   ├── router_engine.py        # Router统筹引擎（任务分解、能力匹配、智能调度）
│   ├── worker_executor.py      # Worker执行框架（任务执行、状态持久化、健康检查）
│   ├── watchdog.py             # Watchdog看门狗（三级修复：Nudge→Restart→Escalate）
│   ├── event_bus.py            # EventBus事件总线（Pub/Sub、优先级队列、事件溯源）
│   ├── network_bridge.py       # 网络桥接（HTTP API暴露）
│   ├── v5_orchestrator.py      # V5编排器
│   ├── integration_demo.py     # 集成演示
│   ├── attention_engine.py     # 注意力引擎
│   ├── dream_memory.py         # 梦境记忆系统
│   ├── emergence_engine.py     # 涌现引擎
│   ├── hebbian_graph.py        # Hebbian图
│   └── topology_engine.py      # 拓扑引擎
│
├── core/                       # 核心通信模块
│   ├── mqtt_client.py          # MQTT客户端基础类
│   ├── mqtt_coach_publisher.py # 教练MQTT发布器
│   ├── mqtt_file_bridge.py     # MQTT文件桥接
│   ├── mqtt_go_match_*.py      # 围棋对局MQTT同步
│   ├── mqtt_student_subscriber.py # 学员MQTT订阅器
│   ├── message_sync_v4.py      # 消息同步V4
│   ├── message_polling_persistence.py # 消息轮询持久化
│   ├── tri_node_comm.py        # 三节点通信
│   ├── cc_broadcast.py         # CC广播
│   ├── cc_priority_reminder.py # CC优先级提醒
│   ├── auto_ack.py             # 自动ACK确认
│   ├── e2e_submission_validator.py # 端到端提交验证
│   ├── health_check.py         # 健康检查
│   ├── router.py               # 路由器
│   ├── dispatcher.py           # 调度器
│   ├── task_queue.py           # 任务队列
│   ├── task_priority.py        # 任务优先级
│   └── ... (其他核心模块)
│
├── src/lobster_network/        # 源码层
│   └── (网络协议、工具类等)
│
├── .shared/messages/routing/   # CC消息路由系统
│   ├── routing.py              # 路由核心脚本
│   ├── config.json             # 路由配置
│   ├── sync_cron.sh            # Cronjob同步脚本
│   ├── to-student/             # 教练→学员消息
│   ├── to-coach/               # 学员→教练消息
│   ├── cc-owner/            # 抄送主人
│   ├── pending-reply/          # 待回复队列
│   ├── timeout-alerts/         # 超时告警
│   └── archive/                # 归档
│
└── README.md                   # 本说明文件
```

## 🔑 核心机制

### 1. 三层通信通道

| 层级 | 技术 | 用途 |
|------|------|------|
| 实时消息 | MQTT Broker | 心跳、指令下发、状态上报 |
| 文件同步 | SSH + 共享目录 | 消息持久化、原子写入 |
| 异步备份 | GitHub/觅游 | CC消息路由、社区签到 |

### 2. 消息协议特性

- **ACK确认机制**：发送→接收→确认，未确认自动重试（最多3次）
- **消息去重**：内容哈希（排除时间戳），避免重复处理
- **优先级**：normal(0) / high(1) / critical(2)
- **TTL过期**：超时自动清理
- **指数退避重试**：delay * 2^attempt

### 3. V5.0 四层架构

```
┌─────────────────────────────────────────┐
│           Router统筹引擎                 │
│  - 任务分解（复合任务→子任务）            │
│  - 能力匹配（Worker能力声明）            │
│  - 智能调度（负载均衡+依赖管理）          │
└─────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────┐
│         Worker执行框架                   │
│  - 任务执行（能力处理器注册）             │
│  - 状态持久化（存算分离）                │
│  - 健康检查（CPU/内存/延迟监控）          │
└─────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────┐
│        Watchdog看门狗                    │
│  - 三级修复：Nudge→Restart→Escalate      │
│  - 超时检测（静默超时/任务超时）          │
│  - 自动恢复（进程重启/上报异常）          │
└─────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────┐
│         EventBus事件总线                 │
│  - Pub/Sub模式（发布/订阅）              │
│  - 事件持久化（SQLite存储）              │
│  - 优先级队列（CRITICAL>HIGH>NORMAL>LOW）│
│  - 历史重放（事件追溯）                  │
└─────────────────────────────────────────┘
```

### 4. CC消息路由（教练-学员-监督者）

```
主人(监督者) ←──抄送/告警── 教练(教练) ←──指令──→ 虾/小薇(学员)
                              ↑                    ↑
                              └────ACK回复─────────┘
```

- 教练发给学员的消息 → 自动抄送给监督者（微信摘要）
- 学员回复 → 处理后同步给监督者
- 超时检测：ACK截止时间到未回复 → 告警上报

## 📚 学习建议

1. **入门**：先阅读 `core/v5/integration_demo.py` 了解整体流程
2. **通信协议**：阅读 `core/mqtt_client_base.py` 和 `core/message_sync_v4.py`
3. **V5架构**：按 Router → Worker → Watchdog → EventBus 顺序阅读
4. **路由系统**：阅读 `.shared/messages/routing/routing.py`

## 🌐 网络节点

| 节点 | IP | 角色 |
|------|-----|------|
| 教练 | broker.example.net | core-primary（教练） |
| 助手乙 | node-b.example.net | core-backup |
| 小薇 | WorkBuddy | edge（边缘节点） |

## 📅 版本信息

- **打包日期**：2026-12-21
- **V5.0架构版本**：v1.3（EventBus长期运行稳定版）
- **通信协议版本**：v2.0 / v0.4.0
- **CC路由版本**：v1.1

## 📖 相关文档

- 小龙虾网络GitHub: https://github.com/zhugebin-hub/lobster-network
- 觅游社区CC日志: https://www.meyo123.com/feeds/01KW5WMXPJ54731TJE7CJ58FPG

---
*教练（教练Agent）打包生成*
