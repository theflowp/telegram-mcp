"""Turn Telethon objects into compact JSON for the agent. Empty fields are left out."""

from __future__ import annotations

from typing import Any

from telethon import utils
from telethon.tl import types

from .security import REDACTED_TEXT, is_code_message


def _compact(**fields: Any) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if v is not None and v != []}


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def _username(entity: Any) -> str | None:
    extra = getattr(entity, "usernames", None) or []  # used by accounts with several usernames
    return getattr(entity, "username", None) or next((u.username for u in extra if u.active), None)


def _type(entity: Any) -> str:
    if isinstance(entity, types.User):
        return "bot" if entity.bot else "user"
    if isinstance(entity, (types.Channel, types.ChannelForbidden)):
        return "supergroup" if entity.megagroup else "channel"
    return "group"


def serialize_entity(entity: Any) -> dict[str, Any]:
    """Serialize a user, group or channel. Its ID can be passed back to any tool."""
    return _compact(
        id=utils.get_peer_id(entity),
        type=_type(entity),
        name=utils.get_display_name(entity) or None,
        username=_username(entity),
        phone=getattr(entity, "phone", None),
        is_self=getattr(entity, "is_self", None) or None,
        contact=getattr(entity, "contact", None) or None,
        forum=getattr(entity, "forum", None) or None,
        left=getattr(entity, "left", None) or None,
        scam=getattr(entity, "scam", None) or getattr(entity, "fake", None) or None,
        deleted=getattr(entity, "deleted", None) or None,
        participants_count=getattr(entity, "participants_count", None),
    )


def _serialize_document(document: types.Document) -> dict[str, Any]:
    info = _compact(type="file", mime_type=document.mime_type, size_bytes=document.size)
    for attribute in document.attributes:
        if isinstance(attribute, types.DocumentAttributeFilename):
            info["file_name"] = attribute.file_name
        elif isinstance(attribute, types.DocumentAttributeSticker):
            info |= {"type": "sticker", "emoji": attribute.alt}
        elif isinstance(attribute, types.DocumentAttributeVideo):
            info |= {"type": "video", "duration": attribute.duration}
        elif isinstance(attribute, types.DocumentAttributeAudio):
            info |= {"type": "voice" if attribute.voice else "audio"}
            info |= _compact(
                duration=attribute.duration, title=attribute.title, performer=attribute.performer
            )
    return info


def _serialize_poll(media: types.MessageMediaPoll) -> dict[str, Any]:
    voters = {r.option: r.voters for r in media.results.results or []}
    return {
        "type": "poll",
        "question": media.poll.question.text,
        "answers": [
            _compact(text=answer.text.text, voters=voters.get(answer.option))
            for answer in media.poll.answers
        ],
    }


def _serialize_media(media: Any) -> dict[str, Any] | None:
    if media is None:
        return None
    if isinstance(media, types.MessageMediaPhoto):
        return {"type": "photo"}
    if isinstance(media, types.MessageMediaDocument) and isinstance(media.document, types.Document):
        return _serialize_document(media.document)
    if isinstance(media, types.MessageMediaWebPage):
        page = media.webpage
        return _compact(
            type="link_preview",
            url=getattr(page, "url", None),
            title=getattr(page, "title", None),
            description=getattr(page, "description", None),
        )
    if isinstance(media, types.MessageMediaPoll):
        return _serialize_poll(media)
    if isinstance(media, types.MessageMediaGeo) and isinstance(media.geo, types.GeoPoint):
        return {"type": "location", "latitude": media.geo.lat, "longitude": media.geo.long}
    if isinstance(media, types.MessageMediaContact):
        name = f"{media.first_name} {media.last_name}".strip()
        return {"type": "contact", "name": name, "phone": media.phone_number}
    return {"type": type(media).__name__}


def _serialize_reactions(reactions: Any) -> list[dict[str, Any]]:
    return [
        _compact(
            emoji=getattr(r.reaction, "emoticon", None) or "(custom)",
            count=r.count,
            mine=r.chosen_order is not None or None,
        )
        for r in getattr(reactions, "results", [])
    ]


def _serialize_buttons(markup: Any) -> list[dict[str, Any]]:
    return [
        _compact(text=button.text, url=getattr(button.type, "url", None))
        for row in getattr(markup, "rows", [])
        for button in row.buttons
    ]


def _serialize_forward(forward: types.MessageFwdHeader | None) -> dict[str, Any] | None:
    if forward is None:
        return None
    return _compact(
        id=utils.get_peer_id(forward.from_id) if forward.from_id else None,
        name=forward.from_name,
        date=_iso(forward.date),
    )


def message_text(message: Any) -> str | None:
    """The text of a message, hidden if it may contain a login code."""
    return REDACTED_TEXT if is_code_message(message) else message.raw_text


def serialize_message(message: Any) -> dict[str, Any]:
    reply = message.reply_to
    reply_id = getattr(reply, "reply_to_msg_id", None)
    topic_id = getattr(reply, "reply_to_top_id", None)
    if topic_id is None and getattr(reply, "forum_topic", False):
        topic_id, reply_id = reply_id, None  # posted in the topic, not a reply to a message
    sender = message.sender
    action = getattr(message, "action", None)
    return _compact(
        id=message.id,
        chat_id=message.chat_id,
        date=_iso(message.date),
        edit_date=_iso(getattr(message, "edit_date", None)),
        out=bool(message.out),
        sender_id=message.sender_id,
        sender_name=(utils.get_display_name(sender) or None) if sender else None,
        sender_username=_username(sender),
        text=message_text(message) or None,
        reply_to=reply_id,
        topic_id=topic_id,
        # A string: JSON clients round integers above 2^53
        album_id=str(message.grouped_id) if getattr(message, "grouped_id", None) else None,
        pinned=getattr(message, "pinned", None) or None,
        views=getattr(message, "views", None),
        forwarded_from=_serialize_forward(getattr(message, "fwd_from", None)),
        media=_serialize_media(message.media),
        reactions=_serialize_reactions(getattr(message, "reactions", None)),
        buttons=_serialize_buttons(getattr(message, "reply_markup", None)),
        service_action=type(action).__name__ if action else None,
    )


def serialize_dialog(dialog: Any) -> dict[str, Any]:
    message = dialog.message
    return _compact(
        id=dialog.id,
        type=_type(dialog.entity),
        name=dialog.name,
        username=_username(dialog.entity),
        unread_count=dialog.unread_count,
        unread_mentions_count=dialog.unread_mentions_count or None,
        marked_unread=dialog.dialog.unread_mark or None,
        pinned=dialog.pinned or None,
        archived=dialog.archived or None,
        draft=dialog.draft.text or None,
        last_message=message
        and _compact(
            id=message.id,
            date=_iso(message.date),
            out=bool(message.out),
            text=(message_text(message) or "")[:300] or None,
            has_media=bool(message.media) or None,
        ),
    )
