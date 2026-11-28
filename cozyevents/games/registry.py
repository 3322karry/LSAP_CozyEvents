"""Game registry."""

from __future__ import annotations

from .adventure import AdventureGame
from .base import TextGame
from .hammurabi import HammurabiGame
from .wumpus import WumpusGame

GAMES: dict[str, TextGame] = {
    game.name: game for game in (WumpusGame(), HammurabiGame(), AdventureGame())
}
