"""Clean-room Hammurabi style resource game."""

from __future__ import annotations

import random
from typing import Any

from .base import TextGame


class HammurabiGame(TextGame):
    name = "hammurabi"
    title = "汉谟拉比"

    def new(self, rng: random.Random) -> dict[str, Any]:
        return {
            "year": 1,
            "people": 100,
            "acres": 1000,
            "grain": 3000,
            "land_price": rng.randint(17, 26),
            "planted": 0,
            "fed": 0,
            "seed": rng.randint(1, 1_000_000_000),
            "finished": False,
        }

    def status(self, state: dict[str, Any]) -> str:
        return (
            f"第 {state['year']}/10 年 | 人口 {state['people']} | "
            f"土地 {state['acres']} 英亩 | 粮食 {state['grain']} | "
            f"地价 {state['land_price']} | 已播种 {state['planted']} | "
            f"已分配口粮 {state['fed']}"
        )

    def handle(
        self, state: dict[str, Any], action: str
    ) -> tuple[dict[str, Any], str, bool]:
        state = dict(state)
        if state.get("finished"):
            return state, "游戏已结束。发送 /game start hammurabi 重新开始。", True
        parts = action.strip().split()
        command = parts[0].lower() if parts else "help"
        if command in {"help", "?", "帮助"}:
            return state, self.help_text(), False
        if command in {"status", "状态"}:
            return state, self.status(state), False
        if command in {"buy", "sell", "feed", "plant"}:
            if len(parts) != 2 or not parts[1].isdigit():
                return state, f"用法：{command} <数量>", False
            amount = int(parts[1])
            if command == "buy":
                return self._buy(state, amount)
            if command == "sell":
                return self._sell(state, amount)
            if command == "feed":
                return self._feed(state, amount)
            return self._plant(state, amount)
        if command in {"next", "继续"}:
            return self._next(state)
        return state, "未知动作。\n" + self.help_text(), False

    def _buy(
        self, state: dict[str, Any], acres: int
    ) -> tuple[dict[str, Any], str, bool]:
        cost = acres * state["land_price"]
        if acres <= 0 or cost > state["grain"]:
            return state, "粮食不够，买不了这么多土地。", False
        state["acres"] += acres
        state["grain"] -= cost
        return (
            state,
            f"买入 {acres} 英亩，花费 {cost} 粮食。\n{self.status(state)}",
            False,
        )

    def _sell(
        self, state: dict[str, Any], acres: int
    ) -> tuple[dict[str, Any], str, bool]:
        if acres <= 0 or acres > state["acres"]:
            return state, "没有这么多土地可卖。", False
        state["acres"] -= acres
        state["grain"] += acres * state["land_price"]
        return state, f"卖出 {acres} 英亩。\n{self.status(state)}", False

    def _feed(
        self, state: dict[str, Any], grain: int
    ) -> tuple[dict[str, Any], str, bool]:
        if grain <= 0 or grain > state["grain"]:
            return state, "口粮数量不合法。", False
        state["grain"] -= grain
        state["fed"] += grain
        return state, f"分配 {grain} 粮食作为口粮。\n{self.status(state)}", False

    def _plant(
        self, state: dict[str, Any], acres: int
    ) -> tuple[dict[str, Any], str, bool]:
        if state["planted"] > 0:
            return state, "今年已经播种过了；先 next 进入下一年。", False
        if acres <= 0 or acres > state["acres"]:
            return state, "播种面积不合法。", False
        if acres > state["grain"]:
            return state, "种子不够。", False
        if acres > state["people"] * 10:
            return state, "人手不足，最多只能种人口×10 英亩。", False
        state["grain"] -= acres
        state["planted"] = acres
        return state, f"播种 {acres} 英亩。\n{self.status(state)}", False

    def _next(self, state: dict[str, Any]) -> tuple[dict[str, Any], str, bool]:
        rng = random.Random(f"{state['seed']}:{state['year']}")
        harvest = state["planted"] * rng.randint(1, 6)
        state["grain"] += harvest
        rats = min(state["grain"], rng.randint(0, state["grain"] // 10))
        state["grain"] -= rats

        plague = rng.random() < 0.12
        if plague:
            state["people"] //= 2

        need = state["people"] * 20
        starved = max(0, (need - state["fed"] + 19) // 20)
        state["people"] = max(0, state["people"] - starved)
        if state["people"] <= 0:
            state["finished"] = True
            return state, "饥荒夺走了所有人。游戏结束。", True

        births = max(1, state["people"] // 20)
        state["people"] += births
        state["year"] += 1
        state["planted"] = 0
        state["fed"] = 0
        state["land_price"] = rng.randint(17, 26)

        report = (
            f"收成 {harvest}，鼠害 {rats}，饿死 {starved}，出生 {births}"
            f"{'，发生瘟疫' if plague else ''}。\n{self.status(state)}"
        )
        if state["year"] > 10:
            state["finished"] = True
            score = state["acres"] + state["grain"] // 10 + state["people"] * 5
            return state, report + f"\n十年结束，最终得分：{score}。", True
        return state, report, False

    def help_text(self) -> str:
        return (
            "汉谟拉比：\n"
            "  buy <英亩>    买地\n"
            "  sell <英亩>   卖地\n"
            "  feed <粮食>   分配口粮\n"
            "  plant <英亩>  播种（每年一次，消耗种子）\n"
            "  next          进入下一年（共 10 年）\n"
            "  status        查看状态\n"
            "  quit          退出"
        )
