"""Tests for configuration parsing and the read-only / confirmation guards."""

from __future__ import annotations

import stat

import pytest

from telegram_mcp import guards
from telegram_mcp.client import build_client


def test_read_only_blocks_writes_even_when_confirmed(configure) -> None:
    configure(READ_ONLY="true")
    with pytest.raises(guards.ReadOnlyModeError):
        guards.ensure_writable("send_message")
    with pytest.raises(guards.ReadOnlyModeError):
        guards.require_confirmation(True, "delete_messages", "delete 1 msg")


def test_confirmation_required_by_default() -> None:
    res = guards.require_confirmation(False, "delete_messages", "delete [1, 2]")
    assert res is not None
    assert res["status"] == "confirmation_required"
    assert guards.require_confirmation(True, "delete_messages", "delete [1, 2]") is None


def test_confirmation_can_be_disabled_via_env(configure) -> None:
    configure(REQUIRE_CONFIRM="false")
    assert guards.require_confirmation(False, "delete_messages", "delete [1]") is None


@pytest.mark.parametrize("name", ["READ_ONLY", "REQUIRE_CONFIRM"])
def test_typo_in_a_safety_switch_is_an_error(configure, name: str) -> None:
    with pytest.raises(ValueError, match=name):
        configure(**{name: "ture"})


def test_secrets_are_not_in_the_config_repr(configure) -> None:
    text = repr(configure(SESSION_STRING="super-secret-session"))
    assert "test-api-hash" not in text
    assert "super-secret-session" not in text


def test_session_file_is_private_and_keeps_dots_in_its_name(configure, tmp_path) -> None:
    folder = tmp_path / "existing"
    folder.mkdir(mode=0o755)
    cfg = configure(SESSION_PATH=str(folder / "my.account"))
    build_client(cfg).session.close()

    assert cfg.session_file == folder / "my.account.session"
    assert stat.S_IMODE(cfg.session_file.stat().st_mode) == 0o600
    # A folder we did not create (it could be the home directory) keeps its permissions
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755
