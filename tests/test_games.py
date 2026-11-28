"""Unit tests for the clean-room text games."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.games import GAMES  # noqa: E402
from cozyevents.games.adventure import AdventureGame  # noqa: E402
from cozyevents.games.hammurabi import HammurabiGame  # noqa: E402
from cozyevents.games.wumpus import ROOMS, WumpusGame  # noqa: E402


class WumpusGameTest(unittest.TestCase):
    def test_new_state(self) -> None:
        state = WumpusGame().new(random.Random(1))
        self.assertEqual(state["room"], 1)
        self.assertEqual(state["arrows"], 5)
        self.assertNotIn(state["wumpus"], state["pits"])

    def test_shoot_win(self) -> None:
        game = WumpusGame()
        target = ROOMS[1][0]
        state = {
            "room": 1,
            "wumpus": target,
            "pits": [],
            "bats": [],
            "arrows": 5,
            "alive": True,
            "won": False,
            "turn": 1,
            "seed": 1,
        }
        state, text, finished = game.handle(state, f"shoot {target}")
        self.assertTrue(finished)
        self.assertTrue(state["won"])
        self.assertIn("命中", text)

    def test_invalid_move(self) -> None:
        game = WumpusGame()
        state = game.new(random.Random(1))
        state, text, finished = game.handle(state, "move 99")
        self.assertFalse(finished)
        self.assertIn("不是相邻房间", text)


class HammurabiGameTest(unittest.TestCase):
    def test_buy_and_plant_and_next(self) -> None:
        game = HammurabiGame()
        state = game.new(random.Random(2))
        state["land_price"] = 20
        acres = state["acres"]
        grain = state["grain"]
        state, text, finished = game.handle(state, "buy 10")
        self.assertFalse(finished)
        self.assertEqual(state["acres"], acres + 10)
        self.assertEqual(state["grain"], grain - 200)

        state, _, _ = game.handle(state, "feed 100")
        state, _, _ = game.handle(state, "plant 100")
        state, text, finished = game.handle(state, "next")
        self.assertFalse(finished)
        self.assertEqual(state["year"], 2)
        self.assertIn("收成", text)


class AdventureGameTest(unittest.TestCase):
    def test_win_path(self) -> None:
        game = AdventureGame()
        state = game.new(random.Random(3))
        for action in (
            "go north",
            "take key",
            "go south",
            "go east",
            "go north",
            "go east",
            "take treasure",
        ):
            state, text, finished = game.handle(state, action)
            if action != "take treasure":
                self.assertFalse(finished)
        self.assertTrue(finished)
        self.assertTrue(state["won"])
        self.assertIn("宝物", text)


class RegistryTest(unittest.TestCase):
    def test_expected_games(self) -> None:
        self.assertEqual(set(GAMES), {"wumpus", "hammurabi", "adventure"})
        for game in GAMES.values():
            self.assertTrue(game.help_text())


if __name__ == "__main__":
    unittest.main()
