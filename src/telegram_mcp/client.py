"""Shared Telethon client and chat lookup."""

from __future__ import annotations

import asyncio
import os
import platform
import socket
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from telethon import TelegramClient
from telethon.sessions import StringSession

from . import __version__
from .config import Config, load_config


class TelegramNotAuthenticatedError(ToolError):
    """Raised when the Telegram session has not been authenticated yet."""


def build_client(cfg: Config) -> TelegramClient:
    """Create a Telethon client whose files are readable by the current user only."""
    os.umask(0o077)  # covers the session, its SQLite journal and the downloads
    if cfg.session_string:
        session: Any = StringSession(cfg.session_string)
    else:
        cfg.session_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if cfg.session_file.exists():
            cfg.session_file.chmod(0o600)
        session = str(cfg.session_file)
    return TelegramClient(
        session,
        cfg.api_id,
        cfg.api_hash,
        device_model=f"telegram-mcp ({socket.gethostname()})",
        system_version=platform.system(),
        app_version=__version__,
    )


class TelegramManager:
    """Owns the single Telethon client shared by all tools."""

    def __init__(self) -> None:
        self._client: TelegramClient | None = None
        self._lock = asyncio.Lock()

    async def get_client(self) -> TelegramClient:
        """Return the client, connected and logged in."""
        async with self._lock:
            if self._client is None:
                self._client = build_client(load_config())
            if not self._client.is_connected():
                await self._client.connect()
            if not await self._client.is_user_authorized():
                raise TelegramNotAuthenticatedError(
                    "Telegram session is not authenticated. "
                    "Run `uv run telegram-mcp-auth` in your terminal to log in."
                )
            return self._client

    async def disconnect(self) -> None:
        async with self._lock:
            if self._client is not None:
                await self._client.disconnect()
                self._client = None

    async def resolve_entity(self, target: str) -> Any:
        """Find a chat or user by ID, @username, t.me link, contact phone number, or 'me'."""
        client = await self.get_client()
        cleaned = target.strip()
        if cleaned.lower() == "me":
            return await client.get_me()
        # IDs may be negative, e.g. "-1001234567890" for a channel
        key = int(cleaned) if cleaned.removeprefix("-").isdecimal() else cleaned
        try:
            return await client.get_entity(key)
        except ValueError:
            # Telethon only knows the IDs it has already seen: load the recent chats and retry
            await client.get_dialogs(limit=200)
            return await client.get_entity(key)

    async def resolve_input_peer(self, target: str) -> Any:
        """Same as resolve_entity, in the form raw requests expect."""
        client = await self.get_client()
        return await client.get_input_entity(await self.resolve_entity(target))


manager = TelegramManager()
