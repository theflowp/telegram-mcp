"""Configuration loading for telegram-mcp."""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[2]
# Relative paths and the default .env live in the clone, or in the home directory when the
# package is installed (site-packages is no place for a session).
BASE_DIR = (
    _REPO_ROOT if (_REPO_ROOT / "pyproject.toml").is_file() else Path.home() / ".telegram-mcp"
)


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    # A typo in a safety switch must not silently turn it off.
    raise ValueError(f"{name} must be 'true' or 'false', got {raw!r}.")


def _resolve_path(raw: str) -> Path:
    return (BASE_DIR / Path(raw).expanduser()).resolve()


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str = field(repr=False)
    session_path: Path
    session_string: str | None = field(repr=False)
    env_file: Path | None
    download_dir: Path
    upload_dirs: tuple[Path, ...]
    read_only: bool
    require_confirm: bool
    log_level: str

    @property
    def session_file(self) -> Path:
        """The SQLite file Telethon really uses (it appends '.session' when missing)."""
        name = self.session_path.name
        return self.session_path.with_name(
            name if name.endswith(".session") else f"{name}.session"
        )


_cached_config: Config | None = None


def load_config(*, reload: bool = False) -> Config:
    """Load configuration from environment and .env file."""
    global _cached_config
    if _cached_config is not None and not reload:
        return _cached_config

    custom_env = os.environ.get("TELEGRAM_ENV_FILE")
    env_file: Path | None = Path(custom_env).expanduser() if custom_env else BASE_DIR / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)
    elif custom_env:
        raise ValueError(f"TELEGRAM_ENV_FILE does not exist: {env_file}")
    else:
        env_file = None

    api_id_raw = os.environ.get("TELEGRAM_API_ID", "").strip()
    api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip()
    if not api_id_raw or not api_hash:
        raise ValueError(
            "TELEGRAM_API_ID and TELEGRAM_API_HASH must be set in the environment or .env file."
        )
    if not api_id_raw.isdecimal():
        raise ValueError("TELEGRAM_API_ID must be an integer.")

    upload_dirs = os.environ.get("TELEGRAM_UPLOAD_DIRS", "").split(os.pathsep)

    _cached_config = Config(
        api_id=int(api_id_raw),
        api_hash=api_hash,
        session_path=_resolve_path(os.environ.get("TELEGRAM_SESSION_PATH") or "data/telegram"),
        session_string=os.environ.get("TELEGRAM_SESSION_STRING", "").strip() or None,
        env_file=env_file,
        download_dir=_resolve_path(os.environ.get("TELEGRAM_DOWNLOAD_DIR") or "downloads"),
        upload_dirs=tuple(_resolve_path(d.strip()) for d in upload_dirs if d.strip()),
        read_only=_env_bool("TELEGRAM_READ_ONLY", default=False),
        require_confirm=_env_bool("TELEGRAM_REQUIRE_CONFIRM", default=True),
        log_level=os.environ.get("TELEGRAM_LOG_LEVEL", "INFO").strip().upper(),
    )
    return _cached_config


def configure_logging(level: str) -> None:
    """Configure stderr logging so MCP stdio stdout remains clean."""
    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )
    logging.getLogger("telethon").setLevel(logging.WARNING)
