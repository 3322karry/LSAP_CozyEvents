"""Minimal game contract shared by the chat handlers."""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Any


class TextGame(ABC):
    name: str
    title: str

    @abstractmethod
    def new(self, rng: random.Random) -> dict[str, Any]:
        """Create a fresh state."""

    @abstractmethod
    def status(self, state: dict[str, Any]) -> str:
        """Render a short status/help line."""

    @abstractmethod
    def handle(
        self, state: dict[str, Any], action: str
    ) -> tuple[dict[str, Any], str, bool]:
        """Apply one action and return (state, text, finished)."""

    @abstractmethod
    def help_text(self) -> str:
        """Return command help."""
