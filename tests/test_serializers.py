"""Tests for the JSON given to the agent."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from typing import Any

import pytest
from conftest import CHANNEL, GROUP, USER
from telethon.tl import types

from telegram_mcp.security import REDACTED_TEXT
from telegram_mcp.serializers import serialize_dialog, serialize_entity, serialize_message

DATE = datetime(2026, 1, 1, tzinfo=UTC)


def _message(**fields: Any) -> types.Message:
    fields = {"peer_id": types.PeerUser(42), "message": "hi", **fields}
    return types.Message(id=1, date=DATE, **fields)


def _document(*attributes: Any) -> types.MessageMediaDocument:
    document = types.Document(
        id=1,
        access_hash=1,
        file_reference=b"",
        date=DATE,
        mime_type="x/y",
        size=5,
        dc_id=1,
        attributes=list(attributes),
    )
    return types.MessageMediaDocument(document=document)


def test_entity_ids_can_be_passed_back_to_the_tools() -> None:
    assert serialize_entity(USER) == {
        "id": 42,
        "type": "user",
        "name": "Alice",
        "username": "alice",
    }
    assert serialize_entity(CHANNEL)["id"] == -1000000000007
    assert serialize_entity(CHANNEL)["type"] == "supergroup"
    assert serialize_entity(GROUP)["id"] == -8


def test_simple_message_has_no_empty_field() -> None:
    assert serialize_message(_message()) == {
        "id": 1,
        "chat_id": 42,
        "date": "2026-01-01T00:00:00+00:00",
        "out": False,
        "sender_id": 42,
        "text": "hi",
    }


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ({"reply_to_msg_id": 5}, {"reply_to": 5}),
        ({"reply_to_msg_id": 5, "forum_topic": True}, {"topic_id": 5}),
        (
            {"reply_to_msg_id": 6, "reply_to_top_id": 5, "forum_topic": True},
            {"reply_to": 6, "topic_id": 5},
        ),
    ],
)
def test_replies_and_topics(header: dict[str, Any], expected: dict[str, int]) -> None:
    data = serialize_message(_message(reply_to=types.MessageReplyHeader(**header)))
    assert {k: data[k] for k in ("reply_to", "topic_id") if k in data} == expected


POLL = types.MessageMediaPoll(
    poll=types.Poll(
        id=1,
        question=types.TextWithEntities("Lunch?", []),
        answers=[types.PollAnswer(types.TextWithEntities("Yes", []), b"0")],
        hash=0,
    ),
    results=types.PollResults(results=[types.PollAnswerVoters(option=b"0", voters=3)]),
)


@pytest.mark.parametrize(
    ("media", "expected"),
    [
        (types.MessageMediaPhoto(), {"type": "photo"}),
        (
            _document(types.DocumentAttributeFilename("a.pdf")),
            {"type": "file", "mime_type": "x/y", "size_bytes": 5, "file_name": "a.pdf"},
        ),
        (
            _document(types.DocumentAttributeAudio(duration=3, voice=True)),
            {"type": "voice", "mime_type": "x/y", "size_bytes": 5, "duration": 3},
        ),
        (POLL, {"type": "poll", "question": "Lunch?", "answers": [{"text": "Yes", "voters": 3}]}),
        (
            types.MessageMediaGeo(types.GeoPoint(long=2.0, lat=1.0, access_hash=0)),
            {"type": "location", "latitude": 1.0, "longitude": 2.0},
        ),
        (
            types.MessageMediaContact("+331", "Bob", "", "", 0),
            {"type": "contact", "name": "Bob", "phone": "+331"},
        ),
        (types.MessageMediaUnsupported(), {"type": "MessageMediaUnsupported"}),
    ],
)
def test_media(media: Any, expected: dict[str, Any]) -> None:
    assert serialize_message(_message(media=media))["media"] == expected


def test_buttons_and_reactions() -> None:
    link = types.KeyboardButton("Open", types.InlineButtonTypeUrl("https://example.com"))
    reaction = types.ReactionCount(types.ReactionEmoji("👍"), count=2, chosen_order=0)
    data = serialize_message(
        _message(
            reply_markup=types.ReplyInlineMarkup([types.KeyboardButtonRow([link])]),
            reactions=types.MessageReactions(results=[reaction], recent_reactions=[]),
        )
    )
    assert data["buttons"] == [{"text": "Open", "url": "https://example.com"}]
    assert data["reactions"] == [{"emoji": "👍", "count": 2, "mine": True}]


def _forwarded(user_id: int) -> types.MessageFwdHeader:
    return types.MessageFwdHeader(date=DATE, from_id=types.PeerUser(user_id))


@pytest.mark.parametrize(
    "fields",
    [
        {"peer_id": types.PeerUser(777000)},
        {"peer_id": types.PeerUser(489000)},
        {"fwd_from": _forwarded(777000)},
    ],
)
def test_login_codes_are_redacted(fields: dict[str, Any]) -> None:
    message = _message(message="Login code: 12345", **fields)
    dialog = NS(
        id=1,
        entity=USER,
        name="x",
        message=message,
        unread_count=1,
        unread_mentions_count=0,
        dialog=NS(unread_mark=False),
        pinned=False,
        archived=False,
        draft=NS(text=""),
    )
    for output in (serialize_message(message), serialize_dialog(dialog)):
        text = json.dumps(output)
        assert "12345" not in text
        assert REDACTED_TEXT in text


def test_other_messages_are_not_redacted() -> None:
    message = _message(message="Login code: 12345", fwd_from=_forwarded(43))
    assert serialize_message(message)["text"] == "Login code: 12345"
