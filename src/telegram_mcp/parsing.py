"""Parsing helpers shared by the tool modules."""

from __future__ import annotations

from datetime import datetime


def parse_iso(value: str | None) -> datetime | None:
    """Parse an ISO-8601 datetime (Telethon treats a value without offset as UTC)."""
    return datetime.fromisoformat(value) if value else None


def resolve_parse_mode(mode: str | None) -> str | None:
    """Map a user-facing parse mode to Telethon's."""
    low = (mode or "none").lower()
    if low in {"none", "plain", "text"}:
        return None
    if low in {"md", "markdown"}:
        return "md"
    if low == "html":
        return "html"
    raise ValueError(f"Unsupported parse_mode {mode!r}. Use 'markdown', 'html', or 'none'.")
