"""Send and download files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from ..client import manager
from ..guards import WRITE_ANNOTATIONS, ensure_writable
from ..parsing import parse_iso, resolve_parse_mode
from ..security import resolve_download_target, resolve_upload_path
from ..serializers import serialize_message


def register(mcp: MCPServer) -> None:
    @mcp.tool(annotations=WRITE_ANNOTATIONS)
    async def send_media(
        chat: str,
        file_paths: list[str],
        caption: str | None = None,
        reply_to: int | None = None,
        parse_mode: str = "markdown",
        as_document: bool = False,
        voice_note: bool = False,
        silent: bool = False,
        schedule_iso: str | None = None,
    ) -> dict[str, Any]:
        """Send one or more local files (photos, videos, audio, documents) with a caption.

        Several files are grouped into albums of 10. Telegram does not mix photos or videos with
        other files in one album: use as_document=True in that case (it also skips compression).
        voice_note: send a single OGG/Opus file as a voice message.
        reply_to, parse_mode, silent, schedule_iso: same as send_message.
        """
        ensure_writable("send_media")
        if not file_paths:
            raise ValueError("file_paths must contain at least one file.")
        if voice_note and len(file_paths) > 1:
            raise ValueError("voice_note only works with a single file.")
        files = [str(resolve_upload_path(p)) for p in file_paths]
        client = await manager.get_client()
        sent = await client.send_file(
            await manager.resolve_entity(chat),
            file=files if len(files) > 1 else files[0],
            caption=caption,
            reply_to=reply_to,
            parse_mode=resolve_parse_mode(parse_mode),
            force_document=as_document,
            voice_note=voice_note,
            silent=silent,
            schedule=parse_iso(schedule_iso),
        )
        messages = sent if isinstance(sent, list) else [sent]
        return {"ok": True, "messages": [serialize_message(m) for m in messages]}

    @mcp.tool(annotations=WRITE_ANNOTATIONS)
    async def download_media(
        chat: str, message_id: int, file_name: str | None = None
    ) -> dict[str, Any]:
        """Download a message's media into the download directory and return the saved path.

        file_name: optional plain file name (no directory). Existing files are never overwritten.
        """
        client = await manager.get_client()
        message = await client.get_messages(await manager.resolve_entity(chat), ids=message_id)
        if not message or not message.media:
            raise ValueError(f"Message {message_id} of {chat!r} has no media or does not exist.")
        saved = await client.download_media(message, file=str(resolve_download_target(file_name)))
        if not saved:
            raise ValueError(f"The media of message {message_id} is not a downloadable file.")
        path = Path(saved).resolve()
        return {"ok": True, "file_path": str(path), "size_bytes": path.stat().st_size}
