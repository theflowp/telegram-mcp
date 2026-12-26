"""Interactive local CLI authentication for telegram-mcp (phone + code + 2FA, or QR code)."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from typing import Any

import qrcode
from telethon import TelegramClient
from telethon.errors import (
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.sessions import StringSession

from .client import build_client
from .config import load_config


def _describe(me: Any) -> str:
    name = " ".join(p for p in (me.first_name, me.last_name) if p)
    return f"{name} (@{me.username or 'no_username'}, id={me.id})"


def _print_qr(url: str) -> None:
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)


async def _login_phone(client: TelegramClient) -> None:
    phone = input("Phone number (international format, e.g. +33612345678): ").strip()
    if not phone:
        sys.exit("No phone number given, aborting.")

    await client.send_code_request(phone)
    print("A login code was sent to your Telegram app (or by SMS).")

    for attempt in range(3):
        code = input("Code: ").strip().replace(" ", "").replace("-", "")
        try:
            await client.sign_in(phone=phone, code=code)
            return
        except PhoneCodeInvalidError:
            print(f"Invalid code ({attempt + 1}/3).")
        except SessionPasswordNeededError:
            await _handle_2fa(client)
            return
    sys.exit("Login failed after 3 attempts.")


async def _handle_2fa(client: TelegramClient) -> None:
    print("Two-step verification is enabled on this account.")
    for attempt in range(3):
        password = getpass.getpass("Telegram 2FA password: ")
        try:
            await client.sign_in(password=password)
            return
        except PasswordHashInvalidError:
            print(f"Wrong password ({attempt + 1}/3).")
    sys.exit("2FA failed after 3 attempts.")


async def _login_qr(client: TelegramClient) -> None:
    print(
        "\nOn your phone, open Telegram:\n"
        "  Settings -> Devices -> Link Desktop Device\n"
        "and scan this QR code:\n"
    )
    qr_login = await client.qr_login()
    while True:
        _print_qr(qr_login.url)
        print("Waiting for the scan... (Ctrl+C to cancel)")
        try:
            await qr_login.wait(timeout=30)
            return
        except TimeoutError:
            print("\nQR code expired, generating a new one...\n")
            await qr_login.recreate()
        except SessionPasswordNeededError:
            await _handle_2fa(client)
            return


async def _run(args: argparse.Namespace) -> None:
    cfg = load_config()
    client = build_client(cfg)
    await client.connect()
    try:
        authorized = await client.is_user_authorized()

        if args.logout:
            # Telethon deletes the session file itself, but only once Telegram has revoked it.
            if not authorized:
                print("Not logged in.")
            elif await client.log_out():
                print("Logged out: the session is revoked and its local file deleted.")
            else:
                sys.exit(
                    "Telegram did not confirm the logout. Revoke this session from your phone "
                    "(Settings -> Devices)."
                )
            return

        if args.status or args.export_string:
            if not authorized:
                sys.exit("Not logged in. Run `telegram-mcp-auth` first.")
            if args.status:
                print(f"Logged in as {_describe(await client.get_me())}")
            else:
                print(
                    "This string gives full access to your account. Never share or commit it, and "
                    "do not use it on another machine while this one runs.",
                    file=sys.stderr,
                )
                print(StringSession.save(client.session))
            return

        if authorized:
            print(f"Already logged in as {_describe(await client.get_me())}")
            return

        method = args.method
        if method is None:
            print("How do you want to log in to Telegram?")
            print("  1) Phone number + login code (+ 2FA password if enabled)")
            print("  2) QR code, scanned from the Telegram app")
            method = "qr" if input("Choice [1/2] (default: 1): ").strip() == "2" else "phone"

        await (_login_qr(client) if method == "qr" else _login_phone(client))

        print(f"\nLogged in as {_describe(await client.get_me())}")
        if cfg.session_string is None:
            print(f"Session saved to {cfg.session_file}")
    finally:
        await client.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Authenticate your Telegram account locally for telegram-mcp."
    )
    parser.add_argument(
        "--method",
        choices=["phone", "qr"],
        help="Login method: 'phone' (code + 2FA) or 'qr' (QR code scan).",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--status", action="store_true", help="Check whether the local session is logged in."
    )
    action.add_argument(
        "--export-string",
        action="store_true",
        help="Print the session as a Telethon StringSession (full account access).",
    )
    action.add_argument(
        "--logout", action="store_true", help="Revoke the session and delete its local file."
    )
    args = parser.parse_args()
    try:
        asyncio.run(_run(args))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
