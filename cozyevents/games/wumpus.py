"""Clean-room Hunt the Wumpus style game."""

from __future__ import annotations

import random
from typing import Any

from .base import TextGame

ROOMS: dict[int, list[int]] = {
    1: [2, 5, 8],
    2: [1, 3, 10],
    3: [2, 4, 12],
    4: [3, 5, 11],
    5: [1, 4, 6],
    6: [5, 7, 12],
    7: [6, 8, 10],
    8: [1, 7, 9],
    9: [8, 10, 11],
    10: [2, 7, 9],
    11: [4, 9, 12],
    12: [3, 6, 11],
}


class WumpusGame(TextGame):
    name = "wumpus"
    title = "Wumpus 洞窟"

    def new(self, rng: random.Random) -> dict[str, Any]:
        rooms = list(ROOMS)
        rng.shuffle(rooms)
        player = 1
        hazards = [room for room in rooms if room != player]
        return {
            "room": player,
            "wumpus": hazards[0],
            "pits": hazards[1:3],
            "bats": hazards[3:5],
            "arrows": 5,
            "alive": True,
            "won": False,
            "turn": 0,
            "seed": rng.randint(1, 1_000_000_000),
        }

    def status(self, state: dict[str, Any]) -> str:
        room = state["room"]
        exits = "、".join(str(item) for item in ROOMS[room])
        lines = [f"你在 {room} 号房间。出口：{exits}。箭：{state['arrows']}。"]
        lines.extend(self._warnings(state))
        return "\n".join(lines)

    def handle(
        self, state: dict[str, Any], action: str
    ) -> tuple[dict[str, Any], str, bool]:
        state = dict(state)
        parts = action.strip().split()
        command = parts[0].lower() if parts else "help"
        if command in {"help", "?", "帮助"}:
            return state, self.help_text(), False
        if command in {"status", "look", "看"}:
            return state, self.status(state), False
        if command == "move":
            if len(parts) != 2 or not parts[1].isdigit():
                return state, "用法：move <房间号>", False
            return self._move(state, int(parts[1]))
        if command == "shoot":
            if len(parts) != 2 or not parts[1].isdigit():
                return state, "用法：shoot <相邻房间号>", False
            return self._shoot(state, int(parts[1]))
        return state, "未知动作。\n" + self.help_text(), False

    def _move(
        self, state: dict[str, Any], target: int
    ) -> tuple[dict[str, Any], str, bool]:
        if target not in ROOMS[state["room"]]:
            return state, f"{target} 不是相邻房间。", False
        state["room"] = target
        state["turn"] += 1
        if target == state["wumpus"]:
            state["alive"] = False
            return state, "你走进了 Wumpus 的巢穴。游戏结束。", True
        if target in state["pits"]:
            state["alive"] = False
            return state, "你掉进了无底洞。游戏结束。", True
        if target in state["bats"]:
            rng = random.Random(f"{state['seed']}:{state['turn']}")
            state["room"] = rng.choice([room for room in ROOMS if room != target])
            return (
                state,
                f"蝙蝠把你抓到了 {state['room']} 号房间。\n" + self.status(state),
                False,
            )
        return state, self.status(state), False

    def _shoot(
        self, state: dict[str, Any], target: int
    ) -> tuple[dict[str, Any], str, bool]:
        if target not in ROOMS[state["room"]]:
            return state, "箭只能射向相邻房间。", False
        if target == state["wumpus"]:
            state["won"] = True
            return state, "命中！Wumpus 倒下了，你赢了。", True
        state["arrows"] -= 1
        if state["arrows"] <= 0:
            state["alive"] = False
            return state, "箭用完了，Wumpus 还在洞窟里。游戏结束。", True
        return state, f"没有命中。剩余箭：{state['arrows']}。", False

    def _warnings(self, state: dict[str, Any]) -> list[str]:
        room = state["room"]
        warnings = []
        if state["wumpus"] in ROOMS[room]:
            warnings.append("你闻到一股恶臭。")
        if any(pit in ROOMS[room] for pit in state["pits"]):
            warnings.append("你感到一阵冷风。")
        if any(bat in ROOMS[room] for bat in state["bats"]):
            warnings.append("你听到翅膀扑动的声音。")
        return warnings

    def help_text(self) -> str:
        return (
            "Wumpus 洞窟：\n"
            "  move <房间号>  移动到相邻房间\n"
            "  shoot <房间号> 向相邻房间射箭（5 支）\n"
            "  status         查看位置与警告\n"
            "  quit           退出游戏"
        )
