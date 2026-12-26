"""Read, search, send and manage messages."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from telethon.tl import functions, types

from ..client import manager
from ..guards import (
    DESTRUCTIVE_ANNOTATIONS,
    READ_ONLY_ANNOTATIONS,
    WRITE_ANNOTATIONS,
    WRITE_IDEMPOTENT_ANNOTATIONS,
    ensure_writable,
    require_confirmation,
)
from ..parsing import parse_iso, resolve_parse_mode
from ..security import SecurityPolicyError
from ..serializers import serialize_message

_MEDIA_FILTERS: dict[str, type] = {
    "photos": types.InputMessagesFilterPhotos,
    "videos": types.InputMessagesFilterVideo,
    "documents": types.InputMessagesFilterDocument,
    "urls": types.InputMessagesFilterUrl,
    "voice": types.InputMessagesFilterVoice,
    "music": types.InputMessagesFilterMusic,
    "pinned": types.InputMessagesFilterPinned,
}


def _media_filter(name: str | None) -> Any:
    if not name:
        return None
    if name not in _MEDIA_FILTERS:
        raise ValueError(f"media_filter must be one of {list(_MEDIA_FILTERS)}.")
    return _MEDIA_FILTERS[name]()


def _message_list(messages: Any) -> dict[str, Any]:
    items = [serialize_message(m) for m in messages if m is not None]
    return {"count": len(items), "messages": items}


def register(mcp: MCPServer) -> None:
    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def get_messages(
        chat: str,
        limit: int = 30,
        search: str | None = None,
        from_user: str | None = None,
        reply_to: int | None = None,
        media_filter: str | None = None,
        offset_id: int = 0,
        message_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Read or search the messages of a chat, newest first.

        reply_to: message ID or forum topic ID, to read that thread only.
        media_filter: 'photos', 'videos', 'documents', 'urls', 'voice', 'music' or 'pinned'.
        offset_id: only messages older than this ID (to read the next page).
        message_ids: fetch exactly these messages instead; the other filters are ignored.
        """
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        if message_ids:
            return _message_list(await client.get_messages(entity, ids=message_ids))
        return _message_list(
            await client.get_messages(
                entity,
                limit=limit,
                search=search,
                from_user=await manager.resolve_entity(from_user) if from_user else None,
                reply_to=reply_to,
                filter=_media_filter(media_filter),
                offset_id=offset_id,
            )
        )

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def search_global_messages(
        query: str, limit: int = 30, media_filter: str | None = None
    ) -> dict[str, Any]:
        """Search messages across all chats. media_filter: same values as get_messages."""
        client = await manager.get_client()
        return _message_list(
            await client.get_messages(
                None, search=query, limit=limit, filter=_media_filter(media_filter)
            )
        )

    @mcp.tool(annotations=WRITE_ANNOTATIONS)
    async def send_message(
        chat: str,
        text: str,
        reply_to: int | None = None,
        parse_mode: str = "markdown",
        link_preview: bool = True,
        silent: bool = False,
        schedule_iso: str | None = None,
    ) -> dict[str, Any]:
        """Send a text message (chat='me' for Saved Messages).

        reply_to: message ID to reply to, or forum topic ID.
        parse_mode: 'markdown' (**bold**, __italic__, ~~strike~~, `code`, ```block```,
          [text](url)), 'html' (also <u>, <blockquote>, <tg-spoiler>) or 'none'.
        schedule_iso: ISO-8601 date to send it later (e.g. '2027-01-31T18:00:00Z').
        """
        ensure_writable("send_message")
        client = await manager.get_client()
        message = await client.send_message(
            await manager.resolve_entity(chat),
            text,
            reply_to=reply_to,
            parse_mode=resolve_parse_mode(parse_mode),
            link_preview=link_preview,
            silent=silent,
            schedule=parse_iso(schedule_iso),
        )
        return {"ok": True, "message": serialize_message(message)}

    @mcp.tool(annotations=WRITE_IDEMPOTENT_ANNOTATIONS)
    async def save_draft(
        chat: str, text: str, reply_to: int | None = None, parse_mode: str = "markdown"
    ) -> dict[str, Any]:
        """Prepare a message without sending it: the user reviews and sends it from Telegram.

        It replaces the chat's current draft; text='' clears it.
        """
        ensure_writable("save_draft")
        client = await manager.get_client()
        draft = await client.get_drafts(await manager.resolve_entity(chat))
        ok = await draft.set_message(
            text, reply_to=reply_to, parse_mode=resolve_parse_mode(parse_mode)
        )
        return {"ok": bool(ok), "chat": chat}

    @mcp.tool(annotations=WRITE_IDEMPOTENT_ANNOTATIONS)
    async def edit_message(
        chat: str,
        message_id: int,
        text: str,
        parse_mode: str = "markdown",
        link_preview: bool = True,
    ) -> dict[str, Any]:
        """Replace the text or caption of a message you sent."""
        ensure_writable("edit_message")
        client = await manager.get_client()
        message = await client.edit_message(
            await manager.resolve_entity(chat),
            message_id,
            text,
            parse_mode=resolve_parse_mode(parse_mode),
            link_preview=link_preview,
        )
        return {"ok": True, "message": serialize_message(message)}

    @mcp.tool(annotations=DESTRUCTIVE_ANNOTATIONS)
    async def delete_messages(
        chat: str, message_ids: list[int], confirm: bool = False
    ) -> dict[str, Any]:
        """Delete messages you sent, for everyone. Requires confirm=True.

        Nothing is deleted if one of them was sent by someone else.
        """
        guard = require_confirmation(
            confirm, "delete_messages", f"delete messages {message_ids} in {chat!r} for everyone"
        )
        if guard:
            return guard
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        own_chat = bool(getattr(entity, "is_self", False))  # Saved Messages
        found = await client.get_messages(entity, ids=message_ids)
        own = {m.id for m in found if m is not None and (m.out or own_chat)}
        if refused := [i for i in message_ids if i not in own]:
            raise SecurityPolicyError(
                f"Nothing was deleted: {refused} do not exist or were not sent by you."
            )
        await client.delete_messages(entity, message_ids, revoke=True)
        return {"ok": True, "chat": chat, "deleted_ids": message_ids}

    @mcp.tool(annotations=WRITE_ANNOTATIONS)
    async def forward_messages(
        from_chat: str,
        to_chat: str,
        message_ids: list[int],
        drop_author: bool = False,
        silent: bool = False,
    ) -> dict[str, Any]:
        """Forward messages to another chat (drop_author=True hides who wrote them)."""
        ensure_writable("forward_messages")
        client = await manager.get_client()
        sent = await client.forward_messages(
            await manager.resolve_entity(to_chat),
            message_ids,
            from_peer=await manager.resolve_entity(from_chat),
            drop_author=drop_author,
            silent=silent,
        )
        return {"ok": True, **_message_list(sent)}

    @mcp.tool(annotations=WRITE_IDEMPOTENT_ANNOTATIONS)
    async def send_reaction(
        chat: str, message_id: int, emoji: str | None = None
    ) -> dict[str, Any]:
        """React to a message with an emoji, or remove your reaction (no emoji)."""
        ensure_writable("send_reaction")
        client = await manager.get_client()
        await client(
            functions.messages.SendReactionRequest(
                peer=await manager.resolve_input_peer(chat),
                msg_id=message_id,
                reaction=[types.ReactionEmoji(emoticon=emoji)] if emoji else [],
            )
        )
        return {"ok": True, "chat": chat, "message_id": message_id, "emoji": emoji or None}

    @mcp.tool(annotations=WRITE_IDEMPOTENT_ANNOTATIONS)
    async def pin_message(
        chat: str, message_id: int, pinned: bool = True, notify: bool = False
    ) -> dict[str, Any]:
        """Pin a message for everyone in the chat, or unpin it (pinned=False)."""
        ensure_writable("pin_message")
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        if pinned:
            await client.pin_message(entity, message_id, notify=notify)
        else:
            await client.unpin_message(entity, message_id)
        return {"ok": True, "chat": chat, "message_id": message_id, "pinned": pinned}

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def list_scheduled_messages(chat: str) -> dict[str, Any]:
        """List the messages scheduled in a chat."""
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        return _message_list(await client.get_messages(entity, limit=100, scheduled=True))

    @mcp.tool(annotations=DESTRUCTIVE_ANNOTATIONS)
    async def delete_scheduled_messages(
        chat: str, message_ids: list[int], confirm: bool = False
    ) -> dict[str, Any]:
        """Cancel scheduled messages. Requires confirm=True."""
        guard = require_confirmation(
            confirm,
            "delete_scheduled_messages",
            f"cancel scheduled messages {message_ids} in {chat!r}",
        )
        if guard:
            return guard
        client = await manager.get_client()
        await client(
            functions.messages.DeleteScheduledMessagesRequest(
                peer=await manager.resolve_input_peer(chat), id=message_ids
            )
        )
        return {"ok": True, "chat": chat, "deleted_ids": message_ids}
