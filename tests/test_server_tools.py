"""Run every tool against a fake Telethon client that serializes the real requests."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace as NS
from typing import Any
from unittest.mock import AsyncMock

import pytest
from conftest import USER
from mcp.server.mcpserver.exceptions import ToolError
from telethon.errors import FloodWaitError
from telethon.tl import types

from telegram_mcp.server import create_server

FILE = "<file>"  # replaced by a real temporary file
LATER = "2027-01-01T00:00:00Z"

READ_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("get_server_status", {}),
    ("list_dialogs", {"query": "a"}),
    ("get_chat_info", {"chat": "@alice"}),
    ("get_chat_info", {"chat": "@forum"}),
    ("get_chat_info", {"chat": "group"}),
    ("list_contacts", {"query": "ali"}),
    ("list_participants", {"chat": "@forum", "role": "admins"}),
    ("list_forum_topics", {"chat": "@forum"}),
    ("get_messages", {"chat": "@alice", "media_filter": "photos", "from_user": "@alice"}),
    ("get_messages", {"chat": "@alice", "message_ids": [1]}),
    ("search_global_messages", {"query": "hi"}),
    ("list_scheduled_messages", {"chat": "@alice"}),
]
LOCAL_CALLS = [("download_media", {"chat": "@alice", "message_id": 1})]
WRITE_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("mark_as_read", {"chat": "@alice"}),
    ("send_message", {"chat": "@alice", "text": "**x**", "schedule_iso": LATER}),
    ("send_media", {"chat": "@alice", "file_paths": [FILE], "caption": "x"}),
    ("send_media", {"chat": "@alice", "file_paths": [FILE, FILE], "as_document": True}),
    ("save_draft", {"chat": "@alice", "text": "**x**"}),
    ("edit_message", {"chat": "@alice", "message_id": 1, "text": "x"}),
    ("forward_messages", {"from_chat": "@alice", "to_chat": "me", "message_ids": [1]}),
    ("send_reaction", {"chat": "@alice", "message_id": 1, "emoji": "👍"}),
    ("send_reaction", {"chat": "@alice", "message_id": 1}),
    ("pin_message", {"chat": "@alice", "message_id": 1}),
    ("pin_message", {"chat": "@alice", "message_id": 1, "pinned": False}),
]
CONFIRMED_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("delete_messages", {"chat": "@alice", "message_ids": [1, 2]}),
    ("delete_scheduled_messages", {"chat": "@alice", "message_ids": [1]}),
]


def _message(msg_id: int, *, out: bool = True) -> types.Message:
    return types.Message(
        id=msg_id,
        peer_id=types.PeerUser(42),
        date=datetime(2026, 1, 1, tzinfo=UTC),
        message="hi",
        out=out,
        media=types.MessageMediaUnsupported(),
    )


@pytest.fixture
def telegram(client, tmp_path):
    """The fake client, with just enough canned answers for every tool to run to the end.

    Messages 1 and 2 were sent by the user, 3 by someone else, and 4 does not exist.
    """
    chat = {1: _message(1), 2: _message(2), 3: _message(3, out=False)}

    async def get_messages(*_args, ids=None, **_kwargs):
        if ids is None:
            return list(chat.values())
        return [chat.get(i) for i in ids] if isinstance(ids, list) else chat.get(ids)

    async def download_media(_msg, file):
        path = tmp_path / "downloads" / "x.jpg"
        path.write_bytes(b"x")
        return str(path)

    methods = client.methods
    methods.get_messages.side_effect = get_messages
    methods.download_media.side_effect = download_media
    methods.get_dialogs.return_value = []
    methods.get_drafts.return_value = AsyncMock()
    methods.get_participants.return_value = [USER]
    methods.send_message.return_value = _message(1)
    methods.edit_message.return_value = _message(1)
    methods.send_file.side_effect = lambda *_a, file, **_k: (
        [_message(1) for _ in file] if isinstance(file, list) else _message(1)
    )
    methods.forward_messages.return_value = [_message(1)]
    full = NS(full_user=NS(about="bio"), full_chat=NS(about="about", participants_count=2))
    client.responses = {
        "GetFullUserRequest": full,
        "GetFullChannelRequest": full,
        "GetFullChatRequest": full,
        "GetContactsRequest": NS(users=[USER]),
        "GetForumTopicsRequest": NS(topics=[]),
    }
    return client


@pytest.fixture(scope="module")
def server():
    return create_server()


@pytest.fixture
def run(server, tmp_path):
    file = tmp_path / "photo.jpg"
    file.write_bytes(b"x")

    async def _run(name: str, args: dict[str, Any], **extra: Any) -> dict[str, Any]:
        args = {**args, **extra}
        if "file_paths" in args:
            args["file_paths"] = [str(file) if p == FILE else p for p in args["file_paths"]]
        return (await server.call_tool(name, args)).structured_content

    return _run


def _acted(telegram) -> bool:
    return bool(telegram.requests or telegram.methods.method_calls)


async def test_every_tool_is_covered_by_these_tests(server) -> None:
    names = [t.name for t in await server.list_tools()]
    covered = {name for name, _ in READ_CALLS + LOCAL_CALLS + WRITE_CALLS + CONFIRMED_CALLS}
    assert set(names) == covered
    assert len(names) == 20, "The toolset is deliberately small: extend a tool before adding one"


@pytest.mark.parametrize(("name", "args"), READ_CALLS + LOCAL_CALLS)
async def test_reads_work_in_read_only_mode(telegram, run, configure, name, args) -> None:
    configure(READ_ONLY="true")
    await run(name, args)
    assert _acted(telegram)


@pytest.mark.parametrize(("name", "args"), WRITE_CALLS)
async def test_writes_work(telegram, run, name, args) -> None:
    assert (await run(name, args))["ok"] is True
    assert _acted(telegram)


@pytest.mark.parametrize(("name", "args"), CONFIRMED_CALLS)
async def test_deletions_wait_for_confirmation(telegram, run, name, args) -> None:
    assert (await run(name, args))["status"] == "confirmation_required"
    assert not _acted(telegram)

    assert (await run(name, args, confirm=True))["ok"] is True
    assert _acted(telegram)


@pytest.mark.parametrize(("name", "args"), WRITE_CALLS + CONFIRMED_CALLS)
async def test_read_only_mode_blocks_every_write(telegram, run, configure, name, args) -> None:
    configure(READ_ONLY="true")
    extra = {"confirm": True} if (name, args) in CONFIRMED_CALLS else {}
    with pytest.raises(ToolError, match="Read-only mode"):
        await run(name, args, **extra)
    assert not _acted(telegram)


async def test_annotations_match_the_guards(server) -> None:
    tools = {t.name: t.annotations for t in await server.list_tools()}
    assert {n for n, a in tools.items() if a.read_only_hint} == {n for n, _ in READ_CALLS}
    assert {n for n, a in tools.items() if a.destructive_hint} == {n for n, _ in CONFIRMED_CALLS}


@pytest.mark.parametrize("ids", [[1, 3], [1, 4]])
async def test_only_own_messages_can_be_deleted(telegram, run, ids) -> None:
    with pytest.raises(ToolError, match="Nothing was deleted"):
        await run("delete_messages", {"chat": "@alice", "message_ids": ids}, confirm=True)
    telegram.methods.delete_messages.assert_not_called()


async def test_any_saved_message_can_be_deleted(telegram, run) -> None:
    # Messages forwarded to Saved Messages are not flagged as sent by the user
    await run("delete_messages", {"chat": "me", "message_ids": [3]}, confirm=True)
    telegram.methods.delete_messages.assert_called_once()


async def test_several_files_are_sent_as_an_album(telegram, run) -> None:
    result = await run("send_media", {"chat": "@alice", "file_paths": [FILE, FILE]})
    assert len(result["messages"]) == 2


async def test_one_refused_file_blocks_the_whole_message(telegram, run, tmp_path) -> None:
    secret = tmp_path / ".env"
    secret.touch()
    with pytest.raises(ToolError, match="Upload refused"):
        await run("send_media", {"chat": "@alice", "file_paths": [FILE, str(secret)]})
    telegram.methods.send_file.assert_not_called()


async def test_drafts_are_formatted(telegram, run) -> None:
    await run("save_draft", {"chat": "@alice", "text": "**x**"})
    draft = telegram.methods.get_drafts.return_value
    draft.set_message.assert_awaited_once_with("**x**", reply_to=None, parse_mode="md")


async def test_admins_of_a_basic_group_are_filtered(telegram, run) -> None:
    admin, member = (types.User(id=i, first_name=str(i)) for i in (1, 2))
    admin.participant = types.ChatParticipantCreator(1)
    member.participant = types.ChatParticipant(2, 1, None)
    telegram.methods.get_participants.return_value = [admin, member]
    result = await run("list_participants", {"chat": "group", "role": "admins"})
    assert [u["id"] for u in result["participants"]] == [1]


async def test_expected_errors_reach_the_agent(telegram, run) -> None:
    telegram.methods.send_message.side_effect = FloodWaitError(request=None, capture=30)
    with pytest.raises(ToolError, match="30 seconds"):
        await run("send_message", {"chat": "@alice", "text": "x"})
