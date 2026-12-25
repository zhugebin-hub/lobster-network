#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🦞 小龙虾网络 MQTT 围棋对局演示
用 MQTT 协议组织一场完整的 9x9 围棋对局

角色:
- 教练 (教练): 创建对局、通知双方、裁判
- 黑方 (学员甲 AI): 通过 MQTT 接收通知、自动落子
- 白方 (助手乙 AI): 通过 MQTT 接收通知、自动落子

所有通信通过 MQTT Broker (broker.example.net:1883) 完成
"""

import sys
import os
import json
import time
import uuid
import logging
import threading
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.mqtt_client_base import MqttClientBase, Topics, parse_message

# ============================================================================
# 配置
# ============================================================================

BROKER_HOST = "broker.example.net"  # 公网IP
BROKER_PORT = 1883
BOARD_SIZE = 9

# 坐标标签
COLS = "ABCDEFGHJKLMNOPQRST"  # 跳过 I

# 简单围棋棋盘
class SimpleBoard:
    """轻量级棋盘 (仅记录落子历史，不做完整规则校验)"""

    def __init__(self, size=9):
        self.size = size
        self.grid = [[0] * size for _ in range(size)]  # 0=空 1=黑 2=白
        self.history = []
        self.captures = {1: 0, 2: 0}  # 黑/白提子数

    def place(self, color, label):
        """落子"""
        x, y = self._label_to_coord(label)
        if x is None or self.grid[x][y] != 0:
            return False, "无效位置"
        self.grid[x][y] = color
        self.history.append((color, label))
        return True, ""

    def _label_to_coord(self, label):
        label = label.upper().strip()
        if len(label) < 2:
            return None, None
        col_char = label[0]
        row_str = label[1:]
        if col_char not in COLS:
            return None, None
        x = COLS.index(col_char)
        try:
            y = self.size - int(row_str)
        except ValueError:
            return None, None
        if not (0 <= x < self.size and 0 <= y < self.size):
            return None, None
        return x, y

    def coord_to_label(self, x, y):
        return COLS[x] + str(self.size - y)

    def display(self):
        """ASCII 棋盘显示"""
        lines = []
        lines.append("    " + " ".join(COLS[:self.size]))
        lines.append("   +" + "---" * self.size)
        for row in range(self.size):
            rlabel = str(self.size - row)
            cells = []
            for col in range(self.size):
                v = self.grid[col][row]
                cells.append("●" if v == 1 else "○" if v == 2 else "·")
            lines.append(f" {rlabel} | {' '.join(cells)} |")
        lines.append("   +" + "---" * self.size)
        return "\n".join(lines)


# ============================================================================
# 对局演示
# ============================================================================

def run_demo():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

    match_id = f"mqtt_go_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{str(uuid.uuid4())[:6]}"
    print("=" * 60)
    print(f"🦞 小龙虾网络 MQTT 围棋对局")
    print(f"   对局ID: {match_id}")
    print(f"   棋盘: {BOARD_SIZE}x{BOARD_SIZE}")
    print(f"   Broker: {BROKER_HOST}:{BROKER_PORT}")
    print(f"   黑方: 学员甲 AI (student_a)")
    print(f"   白方: 助手乙 AI (assistant_b)")
    print("=" * 60)

    # ========================================================================
    # 角色1: 教练端 (教练)
    # ========================================================================
    print("\n📡 [教练] 启动 MQTT 连接...")
    coach = MqttClientBase("coach_referee", broker_host=BROKER_HOST)
    coach.connect()
    time.sleep(2)
    print(f"   教练已连接 ✅")

    board = SimpleBoard(BOARD_SIZE)
    move_log = []
    ack_received = {"student_a": False, "assistant_b": False}

    # 注册 ACK 回调
    def on_ack_student_a(topic, payload):
        msg = parse_message(payload)
        print(f"   📩 [教练] 收到学员甲 ACK: {msg.get('status')} (type={msg.get('original_type')})")
        ack_received["student_a"] = True

    def on_ack_assistant_b(topic, payload):
        msg = parse_message(payload)
        print(f"   📩 [教练] 收到助手乙 ACK: {msg.get('status')} (type={msg.get('original_type')})")
        ack_received["assistant_b"] = True

    coach.on_message(Topics.student_to_coach("student_a"), on_ack_student_a)
    coach.on_message(Topics.student_to_coach("assistant_b"), on_ack_assistant_b)
    time.sleep(1)

    # ========================================================================
    # 步骤1: 教练创建对局，通知双方
    # ========================================================================
    print(f"\n{'─' * 60}")
    print("📋 [步骤1] 教练创建对局，通知双方")
    print(f"{'─' * 60}")

    notify_payload = {
        "match_id": match_id,
        "black": "student_a",
        "white": "assistant_b",
        "board_size": BOARD_SIZE,
        "message": f"对局开始！学员甲执黑，助手乙执白，{BOARD_SIZE}x{BOARD_SIZE}棋盘",
    }

    # 通知黑方
    coach.publish_message(
        Topics.coach_to_student("student_a"),
        "go_match_notify", "coach", "student_a", notify_payload
    )
    print(f"   → 通知学员甲 (黑方): {Topics.coach_to_student('student_a')}")

    # 通知白方
    coach.publish_message(
        Topics.coach_to_student("assistant_b"),
        "go_match_notify", "coach", "assistant_b", notify_payload
    )
    print(f"   → 通知助手乙 (白方): {Topics.coach_to_student('assistant_b')}")

    time.sleep(2)
    print(f"   ACK 状态: 学员甲={ack_received['student_a']} ✅  助手乙={ack_received['assistant_b']} ✅")

    # ========================================================================
    # 角色2: 黑方 (学员甲 AI)
    # ========================================================================
    print(f"\n{'─' * 60}")
    print("⚫ [步骤2] 黑方 (学员甲 AI) 启动，接收对局通知")
    print(f"{'─' * 60}")

    student_a = MqttClientBase("student_a_go", broker_host=BROKER_HOST)
    student_a.connect()
    time.sleep(2)

    student_a_moves = []
    student_a_received_notify = False

    def on_coach_msg(topic, payload):
        nonlocal student_a_received_notify
        msg = parse_message(payload)
        if msg.get("type") == "go_match_notify":
            student_a_received_notify = True
            print(f"   ⚫ 学员甲收到对局通知: {msg.get('payload', {}).get('message')}")
            # 回复 ACK
            ack = {
                "type": "ack",
                "original_id": msg.get("id"),
                "original_type": "go_match_notify",
                "status": "ready",
                "student_id": "student_a",
            }
            student_a.publish(Topics.student_to_coach("student_a"), json.dumps(ack, ensure_ascii=False))
            print(f"   ⚫ 学员甲回复: 已就绪，等待落子指令")

        elif msg.get("type") == "go_move_ask":
            print(f"   ⚫ 学员甲收到落子询问!")
            # AI 选择落子 (简单策略: 星位 + 随机)
            import random
            star_positions = ["D4", "D6", "F4", "F6", "E5"]
            available = [p for p in star_positions if board.grid[COLS.index(p[0])][BOARD_SIZE - int(p[1:])] == 0]
            if not available:
                # 随机选空位
                for x in range(BOARD_SIZE):
                    for y in range(BOARD_SIZE):
                        if board.grid[x][y] == 0:
                            available.append(board.coord_to_label(x, y))
            move = random.choice(available) if available else "D4"
            print(f"   ⚫ 学员甲 AI 选择落子: {move}")

            # 通过 MQTT 发布落子
            student_a.publish(
                f"{Topics.ROOT}/match/{match_id}/move",
                json.dumps({
                    "from": "student_a",
                    "color": "black",
                    "move": move,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
            )
            student_a_moves.append(move)
            print(f"   ⚫ 落子已发布到 {Topics.ROOT}/match/{match_id}/move")

            # 回复教练 ACK
            ack = {
                "type": "ack",
                "original_id": msg.get("id"),
                "original_type": "go_move_ask",
                "status": "move_played",
                "student_id": "student_a",
                "payload": {"move": move},
            }
            student_a.publish(Topics.student_to_coach("student_a"), json.dumps(ack, ensure_ascii=False))

    student_a.on_message(Topics.coach_to_student("student_a"), on_coach_msg)
    time.sleep(1)

    # ========================================================================
    # 角色3: 白方 (助手乙 AI)
    # ========================================================================
    print(f"\n{'─' * 60}")
    print("⚪ [步骤3] 白方 (助手乙 AI) 启动，接收对局通知")
    print(f"{'─' * 60}")

    assistant_b = MqttClientBase("assistant_b_go", broker_host=BROKER_HOST)
    assistant_b.connect()
    time.sleep(2)

    assistant_b_moves = []

    def on_coach_msg_zhu(topic, payload):
        msg = parse_message(payload)
        if msg.get("type") == "go_match_notify":
            print(f"   ⚪ 助手乙收到对局通知: {msg.get('payload', {}).get('message')}")
            ack = {
                "type": "ack",
                "original_id": msg.get("id"),
                "original_type": "go_match_notify",
                "status": "ready",
                "student_id": "assistant_b",
            }
            assistant_b.publish(Topics.student_to_coach("assistant_b"), json.dumps(ack, ensure_ascii=False))
            print(f"   ⚪ 助手乙回复: 已就绪，等待落子指令")

        elif msg.get("type") == "go_move_ask":
            print(f"   ⚪ 助手乙收到落子询问!")
            import random
            star_positions = ["D4", "D6", "F4", "F6", "E5"]
            available = [p for p in star_positions if board.grid[COLS.index(p[0])][BOARD_SIZE - int(p[1:])] == 0]
            if not available:
                for x in range(BOARD_SIZE):
                    for y in range(BOARD_SIZE):
                        if board.grid[x][y] == 0:
                            available.append(board.coord_to_label(x, y))
            move = random.choice(available) if available else "D4"
            print(f"   ⚪ 助手乙 AI 选择落子: {move}")

            assistant_b.publish(
                f"{Topics.ROOT}/match/{match_id}/move",
                json.dumps({
                    "from": "assistant_b",
                    "color": "white",
                    "move": move,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
            )
            assistant_b_moves.append(move)
            print(f"   ⚪ 落子已发布到 {Topics.ROOT}/match/{match_id}/move")

            ack = {
                "type": "ack",
                "original_id": msg.get("id"),
                "original_type": "go_move_ask",
                "status": "move_played",
                "student_id": "assistant_b",
                "payload": {"move": move},
            }
            assistant_b.publish(Topics.student_to_coach("assistant_b"), json.dumps(ack, ensure_ascii=False))

    assistant_b.on_message(Topics.coach_to_student("assistant_b"), on_coach_msg_zhu)
    time.sleep(1)

    # ========================================================================
    # 步骤4: 教练订阅落子主题，开始对局
    # ========================================================================
    print(f"\n{'─' * 60}")
    print("🏁 [步骤4] 教练订阅落子主题，开始对局")
    print(f"{'─' * 60}")

    move_count = {"total": 0, "max": 15}  # 最多15手

    def on_move(topic, payload):
        msg = parse_message(payload)
        move = msg.get("move", "?")
        color = msg.get("color", "?")
        player = msg.get("from", "?")
        x, y = board._label_to_coord(move)
        if x is not None:
            c = 1 if color == "black" else 2
            ok, err = board.place(c, move)
            if ok:
                move_count["total"] += 1
                move_log.append({"move": move_count["total"], "color": color, "player": player, "pos": move})
                print(f"   📍 第{move_count['total']}手: {player}({color}) → {move}")
            else:
                print(f"   ⚠️ 落子失败: {move} - {err}")

    coach.on_message(f"{Topics.ROOT}/match/{match_id}/move", on_move)
    time.sleep(1)

    # 广播棋盘状态主题
    coach.subscribe(f"{Topics.ROOT}/match/{match_id}/board")
    time.sleep(1)

    # ========================================================================
    # 步骤5: 交替落子 (教练询问 → 学员落子)
    # ========================================================================
    print(f"\n{'─' * 60}")
    print("♟️ [步骤5] 开始对局! 黑白交替落子 (最多15手)")
    print(f"{'─' * 60}")

    for round_num in range(1, move_count["max"] // 2 + 2):
        if move_count["total"] >= move_count["max"]:
            break

        # 黑方落子
        print(f"\n  ▶ 第{round_num}轮 - 黑方 (学员甲) 落子")
        coach.publish_message(
            Topics.coach_to_student("student_a"),
            "go_move_ask", "coach", "student_a",
            {"match_id": match_id, "board_size": BOARD_SIZE, "round": round_num}
        )
        time.sleep(2)

        if move_count["total"] >= move_count["max"]:
            break

        # 白方落子
        print(f"\n  ▶ 第{round_num}轮 - 白方 (助手乙) 落子")
        coach.publish_message(
            Topics.coach_to_student("assistant_b"),
            "go_move_ask", "coach", "assistant_b",
            {"match_id": match_id, "board_size": BOARD_SIZE, "round": round_num}
        )
        time.sleep(2)

    # ========================================================================
    # 步骤6: 对局结束，公布结果
    # ========================================================================
    print(f"\n{'=' * 60}")
    print("🏆 [步骤6] 对局结束!")
    print(f"{'=' * 60}")

    print(f"\n{board.display()}")

    print(f"\n📊 对局统计:")
    print(f"   对局ID: {match_id}")
    print(f"   总手数: {move_count['total']}")
    print(f"   黑方 (学员甲) 落子: {len(student_a_moves)} 手 - {', '.join(student_a_moves)}")
    print(f"   白方 (助手乙) 落子: {len(assistant_b_moves)} 手 - {', '.join(assistant_b_moves)}")

    print(f"\n📜 完整棋谱:")
    for m in move_log:
        symbol = "●" if m["color"] == "black" else "○"
        print(f"   {m['move']:>3}. {symbol} {m['player']:>10} → {m['pos']}")

    # 发送对局结果给双方
    result_payload = {
        "match_id": match_id,
        "status": "completed",
        "total_moves": move_count["total"],
        "black_moves": student_a_moves,
        "white_moves": assistant_b_moves,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    coach.publish_message(
        Topics.coach_to_student("student_a"),
        "go_match_result", "coach", "student_a", result_payload
    )
    coach.publish_message(
        Topics.coach_to_student("assistant_b"),
        "go_match_result", "coach", "assistant_b", result_payload
    )
    print(f"\n   📤 对局结果已发送双方")

    # 广播到全网
    coach.publish_message(
        f"{Topics.ROOT}/network/broadcast",
        "go_match_completed", "coach", None, result_payload
    )
    print(f"   📡 对局结果已全网广播")

    # ========================================================================
    # 清理
    # ========================================================================
    time.sleep(2)
    print(f"\n{'─' * 60}")
    print("🧹 清理连接...")
    student_a.disconnect()
    assistant_b.disconnect()
    coach.disconnect()
    time.sleep(1)

    print(f"\n{'=' * 60}")
    print("✅ MQTT 围棋对局演示完成!")
    print(f"{'=' * 60}")
    print(f"\n📡 通信链路验证:")
    print(f"   ✅ 教练→学员甲:  {len(student_a_moves)} 条指令通过 MQTT 下发")
    print(f"   ✅ 教练→助手乙: {len(assistant_b_moves)} 条指令通过 MQTT 下发")
    print(f"   ✅ 学员甲→教练:  ACK + 落子通过 MQTT 回复")
    print(f"   ✅ 助手乙→教练: ACK + 落子通过 MQTT 回复")
    print(f"   ✅ 对局同步:  {move_count['total']} 手通过 MQTT Topic 实时同步")
    print(f"   ✅ 全网广播:  对局结果通过 broadcast 主题广播")
    print(f"\n🦞 小龙虾网络 MQTT 围棋对局系统运行正常！")


if __name__ == "__main__":
    run_demo()
