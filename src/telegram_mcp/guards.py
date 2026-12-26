"""Safety guards (read-only mode, destructive confirmation) and MCP annotations."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .config import load_config

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

WRITE_IDEMPOTENT_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

DESTRUCTIVE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)


class ReadOnlyModeError(ToolError):
    """Raised when a mutating tool is called while TELEGRAM_READ_ONLY=true."""


def ensure_writable(action: str) -> None:
    """Block mutating operations if read-only mode is enabled."""
    cfg = load_config()
    if cfg.read_only:
        raise ReadOnlyModeError(
            f"Read-only mode is active (TELEGRAM_READ_ONLY=true). "
            f"Operation '{action}' is blocked."
        )


def require_confirmation(
    confirm: bool,
    action: str,
    summary: str,
) -> dict[str, Any] | None:
    """Enforce write permission and optional confirm=True guard for destructive actions.

    `confirm` is set by the agent: it prevents accidents, it is not proof that a human agreed.

    Returns a confirmation_required response dict when confirmation is missing,
    or None when execution is allowed to proceed.
    """
    ensure_writable(action)
    cfg = load_config()
    if cfg.require_confirm and not confirm:
        return {
            "status": "confirmation_required",
            "action": action,
            "summary": summary,
            "message": (
                f"Action '{action}' is sensitive/destructive and requires confirm=True. "
                f"Show the user what will happen ({summary}) and re-call with confirm=True "
                "only once they agree."
            ),
        }
    return None
