"""Shared fixtures: no test ever reads the real .env, uses the real session or the network."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, create_autospec

import pytest
from telethon import TelegramClient, utils
from telethon.tl import types
from telethon.tl.tlobject import TLRequest

from telegram_mcp import config
from telegram_mcp.client import manager

USER = types.User(id=42, access_hash=1, first_name="Alice", username="alice")
CHANNEL = types.Channel(
    id=7, access_hash=2, title="Forum", photo=types.ChatPhotoEmpty(), date=None, megagroup=True
)
ME = types.User(id=1, access_hash=1, first_name="Me", is_self=True)
GROUP = types.Chat(
    id=8, title="Group", photo=types.ChatPhotoEmpty(), participants_count=2, date=None, version=1
)
ENTITIES = {"me": ME, "@alice": USER, "@forum": CHANNEL, "group": GROUP}


@pytest.fixture(autouse=True)
def configure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable[..., config.Config]:
    """Isolated configuration. Call it with TELEGRAM_* overrides (without the prefix)."""
    for name in ("SESSION_STRING", "UPLOAD_DIRS", "READ_ONLY", "REQUIRE_CONFIRM"):
        monkeypatch.delenv(f"TELEGRAM_{name}", raising=False)
    env_file = tmp_path / "secrets.env"
    env_file.touch()

    def _configure(**overrides: str) -> config.Config:
        values = {
            "API_ID": "12345",
            "API_HASH": "test-api-hash",
            "ENV_FILE": str(env_file),
            "SESSION_PATH": str(tmp_path / "data" / "telegram"),
            "DOWNLOAD_DIR": str(tmp_path / "downloads"),
            **overrides,
        }
        for name, value in values.items():
            monkeypatch.setenv(f"TELEGRAM_{name}", value)
        return config.load_config(reload=True)

    _configure()
    return _configure


class FakeClient:
    """Stands in for Telethon: checks call signatures and really serializes raw requests."""

    def __init__(self) -> None:
        self.requests: list[TLRequest] = []
        self.responses: dict[str, Any] = {}
        self.methods = create_autospec(TelegramClient, instance=True)
        self.methods.get_me.return_value = ME
        self.methods.get_input_entity = AsyncMock(side_effect=utils.get_input_peer)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.methods, name)

    async def __call__(self, request: TLRequest) -> Any:
        await request.resolve(self, utils)
        assert bytes(request)
        self.requests.append(request)
        return self.responses.get(type(request).__name__, True)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    fake = FakeClient()
    monkeypatch.setattr(manager, "get_client", AsyncMock(return_value=fake))
    monkeypatch.setattr(
        manager, "resolve_entity", AsyncMock(side_effect=lambda target: ENTITIES[target])
    )
    return fake
