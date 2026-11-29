"""Test-only stub for ``astrbot.api.logger``.

Plugin modules must import the AstrBot logger. Unit tests run without the
AstrBot runtime, so this module installs a no-op ``astrbot.api`` package before
the plugin modules are imported. It deliberately does not import Python's
``logging`` module.
"""

from __future__ import annotations

import sys
import types


class _NoopLogger:
    def __getattr__(self, name: str):
        def _noop(*args, **kwargs) -> None:
            return None

        return _noop


if "astrbot" not in sys.modules:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.logger = _NoopLogger()
    astrbot.api = api
    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
