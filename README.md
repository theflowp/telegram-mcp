# telegram-mcp

A minimal MCP server that lets an AI agent read and send messages from **your personal Telegram account** (not a bot), built with [Telethon](https://github.com/LonamiWebs/Telethon) and the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). It is not affiliated with Telegram.

> [!WARNING]
> The agent acts as you: it can read your private messages and write to your contacts. Read [Security](#security) before connecting an account you care about. Automating a user account is also subject to the [Telegram API terms](https://core.telegram.org/api/terms): spam or abuse can get it banned.

## Setup

You need [uv](https://docs.astral.sh/uv/) and an `api_id` / `api_hash` from [my.telegram.org](https://my.telegram.org).

```bash
git clone https://github.com/theflowp/telegram-mcp.git
cd telegram-mcp
cp .env.example .env && chmod 600 .env   # then fill in your api_id and api_hash
uv sync
uv run telegram-mcp-auth                 # log in, by phone code or QR code
```

Then declare the server in your MCP client:

```json
{
  "mcpServers": {
    "telegram": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/telegram-mcp", "telegram-mcp"]
    }
  }
}
```

`telegram-mcp-auth` also has `--method phone|qr`, `--status`, `--logout` (revokes the session) and `--export-string`. Log in separately on each machine: Telegram revokes a session used from two places at once.

## Configuration

Set these in `.env` or in the environment, which wins.

| Variable | Default | Purpose |
| --- | --- | --- |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | required | Your Telegram API credentials |
| `TELEGRAM_READ_ONLY` | `false` | Block everything that changes the account or sends data |
| `TELEGRAM_REQUIRE_CONFIRM` | `true` | Require `confirm=True` on deletions |
| `TELEGRAM_UPLOAD_DIRS` | unset | Only directories files can be sent from (`:`-separated, `;` on Windows) |
| `TELEGRAM_DOWNLOAD_DIR` | `./downloads` | Only directory downloads are written to |
| `TELEGRAM_SESSION_PATH` | `./data/telegram` | Session file, without its `.session` suffix |
| `TELEGRAM_SESSION_STRING` | unset | Telethon StringSession, used instead of the file |
| `TELEGRAM_ENV_FILE` | `./.env` | Another env file to load |
| `TELEGRAM_LOG_LEVEL` | `INFO` | Log level (logs go to stderr) |

Relative paths start from the clone, or from `~/.telegram-mcp` if the package is installed without one.

## Security

**The main risk is prompt injection.** Anyone who can message you can write text that your agent will read, and that text may try to make it leak your data or act in your name. The server limits the damage, but cannot remove the risk:

- **Read-only mode** is enforced by the server on every tool.
- **Deletions** return `confirmation_required` until they are called with `confirm=True`, and only messages you sent can be deleted. The agent sets that flag itself: it prevents accidents, it does not prove that you agreed. Sending messages does not need it.
- **A small set of tools** is the only access to Telegram: none can change your profile, privacy, sessions or password, manage groups, pay, or delete the account.
- **Login codes**: messages from Telegram's service accounts are redacted, so that an agent cannot be tricked into handing over a code.
- **Files**: hidden files and directories (`~/.ssh`, `.env`...) and the session can never be sent. Downloads stay in one directory and never overwrite a file.
- **stdio only**: the server opens no network port.

For real protection:

- keep your MCP client's human approval on for `send_message`, `send_media` and `forward_messages`;
- set `TELEGRAM_UPLOAD_DIRS`, and `TELEGRAM_READ_ONLY=true` if you only need to read;
- treat `data/telegram.session` like a password: whoever has it has your account. If it leaks, run `uv run telegram-mcp-auth --logout` or end the session from Telegram → Settings → Devices. An agent that can also run shell commands on your machine can read this file directly.

Please report vulnerabilities privately, through the repository's **Security** tab, not in a public issue.

## Tools

| | |
| --- | --- |
| **Find** | `list_dialogs`, `get_chat_info`, `list_contacts`, `list_participants`, `list_forum_topics` |
| **Read** | `get_messages`, `search_global_messages`, `download_media`, `mark_as_read` |
| **Write** | `send_message`, `send_media`, `save_draft`, `edit_message`, `delete_messages`, `forward_messages` |
| **React** | `send_reaction`, `pin_message` |
| **Schedule** | `list_scheduled_messages`, `delete_scheduled_messages` (schedule with the `schedule_iso` option of `send_message` and `send_media`) |
| **Status** | `get_server_status` |

Messages support Markdown or HTML formatting, replies, forum topics, albums and silent sending. With `save_draft`, the agent prepares a message and you send it yourself from Telegram.

## Development

```bash
uv run pytest
uv run ruff check src tests
```

The tests use a fake client: they need neither credentials nor network access.

## License

[MIT](LICENSE)
