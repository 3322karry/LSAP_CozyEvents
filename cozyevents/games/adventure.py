"""Clean-room mini text adventure."""

from __future__ import annotations

import random
from typing import Any

from .base import TextGame

ROOMS: dict[str, dict[str, Any]] = {
    "clearing": {
        "desc": "一片安静的林间空地，北边是森林，东边是洞穴。",
        "exits": {"north": "forest", "east": "cave"},
        "items": [],
    },
    "forest": {
        "desc": "潮湿的森林，树根下压着一把旧钥匙。",
        "exits": {"south": "clearing", "east": "lake"},
        "items": ["key"],
    },
    "cave": {
        "desc": "黑暗的洞穴，北边隐约有石阶。",
        "exits": {"west": "clearing", "north": "ruins"},
        "items": [],
    },
    "lake": {
        "desc": "地下湖边，水面映着微光。",
        "exits": {"west": "forest"},
        "items": [],
    },
    "ruins": {
        "desc": "古代遗迹，东边是一扇石门。",
        "exits": {"south": "cave", "east": "vault"},
        "items": [],
    },
    "vault": {
        "desc": "石门后的密室，中央放着一件宝物。",
        "exits": {"west": "ruins"},
        "items": ["treasure"],
    },
}


class AdventureGame(TextGame):
    name = "adventure"
    title = "遗迹探险"

    def new(self, rng: random.Random) -> dict[str, Any]:
        return {
            "room": "clearing",
            "inventory": ["lamp"],
            "vault_open": False,
            "won": False,
            "moves": 0,
            "taken": [],
        }

    def status(self, state: dict[str, Any]) -> str:
        room = ROOMS[state["room"]]
        exits = "、".join(
            f"{direction}→{target}" for direction, target in room["exits"].items()
        )
        items = [item for item in room["items"] if item not in state.get("taken", [])]
        return f"{room['desc']}\n出口：{exits}\n物品：{'、'.join(items) or '无'}"

    def handle(
        self, state: dict[str, Any], action: str
    ) -> tuple[dict[str, Any], str, bool]:
        state = dict(state)
        parts = action.strip().split()
        command = parts[0].lower() if parts else "look"
        if command in {"help", "?", "帮助"}:
            return state, self.help_text(), False
        if command in {"look", "status", "看"}:
            return state, self.status(state), False
        if command == "inventory":
            return state, "背包：" + ("、".join(state["inventory"]) or "空"), False
        if command == "go":
            if len(parts) != 2:
                return state, "用法：go <方向>", False
            return self._go(state, parts[1].lower())
        if command == "take":
            if len(parts) != 2:
                return state, "用法：take <物品>", False
            return self._take(state, parts[1].lower())
        if command == "use":
            if len(parts) != 2:
                return state, "用法：use <物品>", False
            return self._use(state, parts[1].lower())
        return state, "未知动作。\n" + self.help_text(), False

    def _go(
        self, state: dict[str, Any], direction: str
    ) -> tuple[dict[str, Any], str, bool]:
        room = ROOMS[state["room"]]
        target = room["exits"].get(direction)
        if target is None:
            return state, "这个方向没有路。", False
        if target == "vault" and not state["vault_open"]:
            if "key" not in state["inventory"]:
                return state, "石门锁着；需要一把钥匙。", False
            state["vault_open"] = True
        state["room"] = target
        state["moves"] += 1
        return state, self.status(state), False

    def _take(
        self, state: dict[str, Any], item: str
    ) -> tuple[dict[str, Any], str, bool]:
        room = ROOMS[state["room"]]
        if item not in room["items"] or item in state.get("taken", []):
            return state, "这里没有这个物品。", False
        state.setdefault("taken", []).append(item)
        state["inventory"].append(item)
        if item == "treasure":
            state["won"] = True
            return state, "你拿起了宝物，石门在身后缓缓关闭。你赢了。", True
        return state, f"你拿起了 {item}。", False

    def _use(
        self, state: dict[str, Any], item: str
    ) -> tuple[dict[str, Any], str, bool]:
        if item not in state["inventory"]:
            return state, "背包里没有这个物品。", False
        if item == "key":
            if state["room"] == "ruins":
                state["vault_open"] = True
                return state, "你用钥匙打开了石门。", False
            return state, "这里没有需要钥匙的门。", False
        if item == "lamp":
            return state, "灯已经亮着。", False
        return state, f"{item} 没有可用的地方。", False

    def help_text(self) -> str:
        return (
            "遗迹探险：\n"
            "  look                 查看周围\n"
            "  go <方向>            移动（north/south/east/west）\n"
            "  take <物品>          拾取\n"
            "  use <物品>           使用\n"
            "  inventory            查看背包\n"
            "  quit                 退出"
        )
