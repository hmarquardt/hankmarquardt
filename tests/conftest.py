"""Shared fixtures: a small content tree and a build helper."""

from __future__ import annotations

import json
import shutil
import struct
import zlib
from datetime import date
from pathlib import Path

import pytest

from sitegen.build import build_site

REPO = Path(__file__).resolve().parents[1]
TODAY = date(2026, 10, 26)
COMMIT = "a" * 40

PUBLISHED_NOTE = """---
title: "The First Note"
date: 2026-09-01
description: "A published note used by the tests to prove that rendering, feeds and the sitemap agree."
tags: [Testing, build]
status: published
---

## A heading

Body text with an [internal link](/work/) and an external [site](https://example.com/page).

## A heading

More text, and a `code span`.
"""

DRAFT_NOTE = """---
title: "Secret Draft Title"
date: 2026-10-20
description: "A draft note used by the tests to prove that unpublished content never reaches the build output."
tags: [testing]
status: draft
---

DRAFT-SECRET-MARKER: this text must never be published.
"""

DEFAULT_FEEDS = {
    "schema": 1,
    "refreshed": "2026-10-26",
    "sources": {
        "youtube": {
            "label": "Earwurmz of Whimsy",
            "url": "https://www.youtube.com/channel/UC_D3lgvy2XWLEZ1Uw4IU9Rg",
            "items": [
                {
                    "title": "Turkey Vultures in the Sky",
                    "url": "https://www.youtube.com/watch?v=WIpdHBTiNl4",
                    "published": "2026-10-26",
                }
            ],
        },
        "substack": {
            "label": "Hank Marquardt",
            "url": "https://hankmarquardt.substack.com",
            "items": [
                {
                    "title": "10MB to 1T, $5000 to $100, Wow :)",
                    "url": "https://hankmarquardt.substack.com/p/10mb-to-1t-5000-to-100-wow",
                    "published": "2026-10-01",
                }
            ],
        },
    },
}


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    payload = chunk_type + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def make_valid_card_png(marker: bytes = b"") -> bytes:
    """Create a minimal valid 1200x630 RGB PNG purely with stdlib."""
    ihdr = struct.pack(">IIBBBBB", 1200, 630, 8, 2, 0, 0, 0)
    raw = b"\x00" + (b"\x00\x00\x00" * 1200)
    idat = zlib.compress(raw * 630, level=6)
    chunks = [b"\x89PNG\r\n\x1a\n", _png_chunk(b"IHDR", ihdr), _png_chunk(b"IDAT", idat)]
    if marker:
        chunks.append(_png_chunk(b"tEXt", b"Comment\x00" + marker))
    chunks.append(_png_chunk(b"IEND", b""))
    return b"".join(chunks)


@pytest.fixture
def site_factory(tmp_path: Path):
    """Create a content tree; returns a (content_dir, feeds_path) pair."""

    def make(
        *,
        notes: dict[str, str] | None = None,
        feeds: object | None = None,
        directory: Path | None = None,
        create_cards: bool = True,
    ) -> tuple[Path, Path | None]:
        root = directory or tmp_path
        content = root / "content"
        notes_dir = content / "notes"
        if notes_dir.exists():
            shutil.rmtree(notes_dir)
        notes_dir.mkdir(parents=True, exist_ok=True)
        cards_dir = content / "cards"
        if create_cards and cards_dir.exists():
            shutil.rmtree(cards_dir)
        selected_notes = notes if notes is not None else {"first-note.md": PUBLISHED_NOTE}
        for name, text in selected_notes.items():
            (notes_dir / name).write_text(text, encoding="utf-8")
            if create_cards and "\nstatus: published" in ("\n" + text.replace("\r\n", "\n")):
                cards_dir.mkdir(parents=True, exist_ok=True)
                slug = Path(name).stem
                (cards_dir / f"{slug}.png").write_bytes(make_valid_card_png(slug.encode("utf-8")))
        feeds_path = content / "feeds.json"
        if feeds is not None:
            feeds_path.write_text(json.dumps(feeds), encoding="utf-8")
        return content, (feeds_path if feeds is not None else None)

    return make


@pytest.fixture
def build(site_factory):
    """Build the default fixture site and return the result."""

    def make(
        *,
        notes=None,
        feeds=None,
        directory: Path | None = None,
        commit: str = COMMIT,
        create_cards: bool = True,
    ):
        content, feeds_path = site_factory(
            notes=notes, feeds=feeds, directory=directory, create_cards=create_cards
        )
        out = (directory or content.parent) / "dist"
        return build_site(
            out=out,
            content_dir=content,
            templates_dir=REPO / "templates",
            static_dir=REPO / "static",
            feeds_file=feeds_path,
            commit=commit,
            today=TODAY,
        )

    return make
