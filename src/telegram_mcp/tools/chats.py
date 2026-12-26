"""Find chats and people."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from telethon.tl import functions, types

from ..client import manager
from ..guards import READ_ONLY_ANNOTATIONS, WRITE_IDEMPOTENT_ANNOTATIONS, ensure_writable
from ..serializers import serialize_dialog, serialize_entity

_PARTICIPANT_FILTERS: dict[str, type | None] = {
    "all": None,
    "admins": types.ChannelParticipantsAdmins,
    "bots": types.ChannelParticipantsBots,
}


def _matches(query: str | None, *values: Any) -> bool:
    needle = (query or "").lower().strip()
    return any(needle in str(value or "").lower() for value in values)


def register(mcp: MCPServer) -> None:
    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def list_dialogs(
        limit: int = 50,
        query: str | None = None,
        only_unread: bool = False,
        chat_type: str | None = None,
        archived: bool | None = None,
    ) -> dict[str, Any]:
        """List recent chats with their unread count and last message.

        query: case-insensitive match against the chat name or username.
        chat_type: 'user', 'bot', 'group', 'supergroup' or 'channel'.
        archived: True for archived only, False for the main list only, None for all.
        """
        client = await manager.get_client()
        filtered = only_unread or query or chat_type
        dialogs = await client.get_dialogs(
            limit=max(limit * 3, 150) if filtered else limit, archived=archived
        )
        results = []
        for item in map(serialize_dialog, dialogs):
            if only_unread and not (item["unread_count"] or item.get("marked_unread")):
                continue
            if chat_type and item["type"] != chat_type.lower().strip():
                continue
            if _matches(query, item["name"], item.get("username")):
                results.append(item)
        results = results[:limit]
        return {"count": len(results), "dialogs": results}

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def get_chat_info(chat: str) -> dict[str, Any]:
        """Get the details of a user, group or channel (bio or description, member count...)."""
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        if isinstance(entity, types.User):
            response = await client(functions.users.GetFullUserRequest(id=entity))
            full = response.full_user
        elif isinstance(entity, types.Channel):
            response = await client(functions.channels.GetFullChannelRequest(channel=entity))
            full = response.full_chat
        else:
            response = await client(functions.messages.GetFullChatRequest(chat_id=entity.id))
            full = response.full_chat

        data = serialize_entity(entity)
        for field in ("about", "pinned_msg_id", "participants_count"):
            if value := getattr(full, field, None):
                data[field] = value
        return data

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def list_contacts(query: str | None = None) -> dict[str, Any]:
        """List contacts, optionally filtered by name, username or phone number."""
        client = await manager.get_client()
        response = await client(functions.contacts.GetContactsRequest(hash=0))
        contacts = [
            user
            for user in map(serialize_entity, response.users)
            if _matches(query, user.get("name"), user.get("username"), user.get("phone"))
        ]
        return {"count": len(contacts), "contacts": contacts}

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def list_participants(
        chat: str, limit: int = 100, search: str = "", role: str = "all"
    ) -> dict[str, Any]:
        """List the members of a group or channel. role: 'all', 'admins' or 'bots'."""
        if role not in _PARTICIPANT_FILTERS:
            raise ValueError(f"role must be one of {list(_PARTICIPANT_FILTERS)}.")
        client = await manager.get_client()
        entity = await manager.resolve_entity(chat)
        if isinstance(entity, types.Chat):
            # Telegram has no server-side role filter for basic groups (200 members at most)
            admin = (types.ChatParticipantAdmin, types.ChatParticipantCreator)
            users = [
                u
                for u in await client.get_participants(entity, search=search)
                if role == "all" or (u.bot if role == "bots" else isinstance(u.participant, admin))
            ][:limit]
        else:
            users = await client.get_participants(
                entity, limit=limit, search=search, filter=_PARTICIPANT_FILTERS[role]
            )
        return {"count": len(users), "participants": [serialize_entity(u) for u in users]}

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    async def list_forum_topics(
        chat: str, limit: int = 50, query: str | None = None
    ) -> dict[str, Any]:
        """List the topics of a forum group. A topic ID works as reply_to in the message tools."""
        client = await manager.get_client()
        response = await client(
            functions.messages.GetForumTopicsRequest(
                peer=await manager.resolve_input_peer(chat),
                offset_date=None,
                offset_id=0,
                offset_topic=0,
                limit=limit,
                q=query,
            )
        )
        topics = [
            {
                "id": t.id,
                "title": t.title,
                "unread_count": t.unread_count,
                "pinned": bool(t.pinned),
                "closed": bool(t.closed),
                            }
            for t in response.topics
            if isinstance(t, types.ForumTopic)
        ]
        return {"count": len(topics), "topics": topics}

    @mcp.tool(annotations=WRITE_IDEMPOTENT_ANNOTATIONS)
    async def mark_as_read(chat: str) -> dict[str, Any]:
        """Mark a chat as read."""
        ensure_writable("mark_as_read")
        client = await manager.get_client()
        await client.send_read_acknowledge(await manager.resolve_entity(chat))
        return {"ok": True, "chat": chat}
