"""Security policy: local file access and login-code redaction.

Text read from Telegram is written by third parties and may try to steer the agent
(prompt injection). These checks therefore never rely on what the agent claims.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from .config import load_config


class SecurityPolicyError(ToolError):
    """Raised when an operation is refused by the server's security policy."""


# --- Local files -----------------------------------------------------------------------

_SESSION_SUFFIXES = (".session", ".session-journal", ".session-wal", ".session-shm")


def _is_same_file(a: Path, b: Path | None) -> bool:
    # samefile() also catches hard links and case-insensitive file systems.
    try:
        return b is not None and a.samefile(b)
    except OSError:
        return False


def resolve_upload_path(raw: str) -> Path:
    """Validate a local file about to be sent to Telegram and return its real path.

    The session, the env file and anything under a hidden file or directory (~/.ssh, .env...)
    are refused. If TELEGRAM_UPLOAD_DIRS is set, the file must also be in one of those folders.
    """
    cfg = load_config()
    path = Path(raw).expanduser().resolve()  # follows symlinks before any check

    roots = cfg.upload_dirs or (Path(path.anchor),)
    root = next((r for r in roots if path.is_relative_to(r)), None)
    if root is None:
        raise SecurityPolicyError(f"Upload refused: {path} is outside TELEGRAM_UPLOAD_DIRS.")
    if any(part.startswith(".") for part in path.relative_to(root).parts):
        raise SecurityPolicyError(f"Upload refused: {path} is in a hidden file or directory.")
    if (
        path.name.lower().endswith(_SESSION_SUFFIXES)
        or _is_same_file(path, cfg.session_file)
        or _is_same_file(path, cfg.env_file)
    ):
        raise SecurityPolicyError(f"Upload refused: {path} holds telegram-mcp credentials.")
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    return path


def resolve_download_target(file_name: str | None) -> Path:
    """Return where to save a download: always inside the download dir, never overwriting."""
    cfg = load_config()
    cfg.download_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not file_name:
        return cfg.download_dir
    if file_name in {".", ".."} or "/" in file_name or "\\" in file_name or "\0" in file_name:
        raise SecurityPolicyError("file_name must be a plain file name, without any directory.")
    target = cfg.download_dir / file_name
    if target.exists() or target.is_symlink():
        raise SecurityPolicyError(f"{file_name!r} already exists in the download directory.")
    return target


# --- Login codes -----------------------------------------------------------------------

# Telegram's own service account, and its official "Verification Codes" account.
_CODE_SENDER_IDS = {777000, 489000}
REDACTED_TEXT = "[redacted by telegram-mcp: may contain a login code, read it in Telegram]"


def is_code_message(message: Any) -> bool:
    """True if a message was sent by, or forwarded from, an account that sends login codes."""
    forward = getattr(message, "fwd_from", None)
    origin = getattr(getattr(forward, "from_id", None), "user_id", None)
    return not _CODE_SENDER_IDS.isdisjoint({message.chat_id, message.sender_id, origin})
