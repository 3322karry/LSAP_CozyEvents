"""Domain errors shared by media sources and the adapter."""

from __future__ import annotations


class CozyError(Exception):
    """Base class for errors that can be shown to a chat user."""


class InvalidInput(CozyError):
    """The user supplied invalid arguments."""


class Unsupported(CozyError):
    """The source does not support the requested operation."""


class NotFound(CozyError):
    """The requested novel, chapter, or video does not exist."""


class AuthRequired(CozyError):
    """The source needs a login or a valid credential."""


class RateLimited(CozyError):
    """The upstream source asked us to slow down."""


class SourceUnavailable(CozyError):
    """The upstream source is temporarily unavailable."""
