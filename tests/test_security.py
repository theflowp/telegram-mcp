"""Tests for the policy on local files."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from telegram_mcp.security import (
    SecurityPolicyError,
    resolve_download_target,
    resolve_upload_path,
)

# --- Uploads ---------------------------------------------------------------------------


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "files"
    path.mkdir()
    return path


def test_upload_allows_a_regular_file(folder: Path) -> None:
    file = folder / "photo.jpg"
    file.touch()
    assert resolve_upload_path(str(file)) == file.resolve()


@pytest.mark.parametrize("name", [".env", ".ssh/id_rsa", "other.session", "x.SESSION-journal"])
def test_upload_refuses_secrets(folder: Path, name: str) -> None:
    file = folder / name
    file.parent.mkdir(exist_ok=True)
    file.touch()
    with pytest.raises(SecurityPolicyError):
        resolve_upload_path(str(file))


def test_upload_refuses_links_to_secrets(folder: Path, configure) -> None:
    cfg = configure()
    cfg.session_file.parent.mkdir()
    cfg.session_file.touch()
    symlink, hardlink, env_link = folder / "a.jpg", folder / "b.jpg", folder / "c.jpg"
    symlink.symlink_to(cfg.session_file)
    os.link(cfg.session_file, hardlink)
    os.link(cfg.env_file, env_link)
    for link in (symlink, hardlink, env_link):
        with pytest.raises(SecurityPolicyError):
            resolve_upload_path(str(link))


def test_upload_dirs_restrict_uploads(folder: Path, tmp_path: Path, configure) -> None:
    configure(UPLOAD_DIRS=str(folder))
    inside, outside = folder / "in.txt", tmp_path / "out.txt"
    inside.touch()
    outside.touch()
    assert resolve_upload_path(str(inside)) == inside.resolve()
    for path in (str(outside), f"{folder}/../out.txt"):
        with pytest.raises(SecurityPolicyError):
            resolve_upload_path(path)


# --- Downloads -------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["../x", "/etc/x", "a/b", "..", "a\\b", "a\0b"])
def test_download_name_cannot_leave_the_directory(name: str) -> None:
    with pytest.raises(SecurityPolicyError):
        resolve_download_target(name)


def test_download_never_overwrites_nor_follows_links(configure, tmp_path: Path) -> None:
    folder = configure().download_dir
    assert resolve_download_target("new.jpg") == folder / "new.jpg"
    (folder / "old.jpg").touch()
    (folder / "link.jpg").symlink_to(tmp_path / "missing")
    for name in ("old.jpg", "link.jpg"):
        with pytest.raises(SecurityPolicyError):
            resolve_download_target(name)
