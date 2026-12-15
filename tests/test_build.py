"""Build output, draft exclusion, feeds, sitemap, determinism and safety."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from conftest import COMMIT, DEFAULT_FEEDS, DRAFT_NOTE, PUBLISHED_NOTE, REPO, TODAY, make_valid_card_png

from sitegen.build import build_site, prepare_output
from sitegen.config import ANALYTICS_SCRIPT_URL, ANALYTICS_SITE_ID
from sitegen.checks import check_site
from sitegen.errors import BuildError

ALL_NOTES = {"first-note.md": PUBLISHED_NOTE, "secret-draft.md": DRAFT_NOTE}


def digest_tree(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_expected_output_files(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    expected = {
        "index.html",
        "work/index.html",
        "notes/index.html",
        "notes/first-note/index.html",
        "about/index.html",
        "elsewhere/index.html",
        "404.html",
        "notes/feed.xml",
        "sitemap.xml",
        "robots.txt",
        "styles.css",
        "favicon.svg",
        "version.json",
        ".assetsignore",
    }
    written = {str(path.relative_to(result.out)) for path in result.out.rglob("*") if path.is_file()}
    assert expected <= written
    assert [note.slug for note in result.published] == ["first-note"]
    assert [note.slug for note in result.drafts] == ["secret-draft"]
    assert result.commit == COMMIT
    assert result.feed_problems == ()


def test_article_metadata(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    html = (result.out / "notes" / "first-note" / "index.html").read_text(encoding="utf-8")
    assert "<title>The First Note — Hank Marquardt</title>" in html
    assert '<link rel="canonical" href="https://hankmarquardt.com/notes/first-note/">' in html
    assert 'property="og:type" content="article"' in html
    assert 'property="article:published_time" content="2026-09-01T12:00:00Z"' in html
    assert 'property="og:image" content="https://hankmarquardt.com/social/notes/first-note.png"' in html
    assert 'property="og:image:width" content="1200"' in html
    assert 'property="og:image:height" content="630"' in html
    assert 'name="twitter:card" content="summary_large_image"' in html
    assert 'name="twitter:image" content="https://hankmarquardt.com/social/notes/first-note.png"' in html
    assert '<time datetime="2026-09-01">' in html
    assert "September 1, 2026" in html
    assert '<span class="tag">testing</span>' in html
    assert 'id="a-heading"' in html
    assert 'id="a-heading-2"' in html
    assert "DRAFT-SECRET-MARKER" not in html


def test_drafts_never_reach_output(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    assert not (result.out / "notes" / "secret-draft").exists()
    for path in result.out.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert b"DRAFT-SECRET-MARKER" not in data, path
            assert b"secret-draft" not in data, path
            assert b"Secret Draft Title" not in data, path
    index = (result.out / "notes" / "index.html").read_text(encoding="utf-8")
    assert "No published notes yet" not in index
    assert "The First Note" in index


def test_published_article_card_is_copied_and_draft_card_is_excluded(build, tmp_path: Path) -> None:
    cards = tmp_path / "content" / "cards"
    cards.mkdir(parents=True)
    (cards / "first-note.png").write_bytes(make_valid_card_png(b"published card bytes"))
    (cards / "secret-draft.png").write_bytes(make_valid_card_png(b"draft card bytes"))
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS, directory=tmp_path, create_cards=False)
    article = (result.out / "notes" / "first-note" / "index.html").read_text(encoding="utf-8")
    assert 'property="og:image" content="https://hankmarquardt.com/social/notes/first-note.png"' in article
    assert 'property="og:image:alt" content="The First Note"' in article
    assert b"published card bytes" in (result.out / "social" / "notes" / "first-note.png").read_bytes()
    assert not (result.out / "social" / "notes" / "secret-draft.png").exists()


def test_published_note_without_card_fails_build(build, tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="requires a dedicated 1200x630 PNG social card"):
        build(notes={"first-note.md": PUBLISHED_NOTE}, feeds=DEFAULT_FEEDS, directory=tmp_path, create_cards=False)
    # A draft note does not require a social card.
    result = build(notes={"secret-draft.md": DRAFT_NOTE}, feeds=DEFAULT_FEEDS, directory=tmp_path / "draft-only", create_cards=False)
    assert [note.slug for note in result.drafts] == ["secret-draft"]


def test_major_public_pages_have_dedicated_unique_social_cards(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    expected = {
        "index.html": ("https://hankmarquardt.com/social/home.png", "Hank Marquardt — Still building. Just with better tools."),
        "work/index.html": ("https://hankmarquardt.com/social/work.png", "Work — Hank Marquardt: selected software and personal experiments"),
        "notes/index.html": ("https://hankmarquardt.com/social/field-notes.png", "Field Notes — occasional writing from Hank Marquardt"),
        "about/index.html": ("https://hankmarquardt.com/social/about.png", "About — Hank Marquardt: software engineering, data, AI, and the natural world"),
        "elsewhere/index.html": ("https://hankmarquardt.com/social/elsewhere.png", "Elsewhere — Earwurmz of Whimsy on YouTube, Substack writing, and GitHub"),
    }
    seen_urls: set[str] = set()
    for rel, (image_url, alt) in expected.items():
        html = (result.out / rel).read_text(encoding="utf-8")
        assert f'property="og:image" content="{image_url}"' in html
        assert f'name="twitter:image" content="{image_url}"' in html
        assert f'property="og:image:alt" content="{alt}"' in html
        assert image_url not in seen_urls
        seen_urls.add(image_url)
        card_file = result.out / image_url.removeprefix("https://hankmarquardt.com/")
        assert card_file.is_file()


def test_malformed_article_card_is_rejected(build, tmp_path: Path) -> None:
    cards = tmp_path / "content" / "cards"
    cards.mkdir(parents=True)
    (cards / "first-note.png").write_bytes(b"not a PNG")
    with pytest.raises(BuildError, match="1200x630 PNG"):
        build(notes={"first-note.md": PUBLISHED_NOTE}, feeds=DEFAULT_FEEDS, directory=tmp_path, create_cards=False)


def test_sitemap_and_feed_include_only_published_notes(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    sitemap = (result.out / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://hankmarquardt.com/notes/first-note/" in sitemap
    assert "<lastmod>2026-09-01</lastmod>" in sitemap
    assert "secret-draft" not in sitemap
    feed = (result.out / "notes" / "feed.xml").read_text(encoding="utf-8")
    assert "<title>The First Note</title>" in feed
    assert "<pubDate>Tue, 01 Sep 2026 12:00:00 +0000</pubDate>" in feed
    assert "secret-draft" not in feed
    assert feed.count("<item>") == 1


def test_empty_site_has_thoughtful_state_and_valid_feed(build) -> None:
    result = build(notes={}, feeds=DEFAULT_FEEDS)
    index = (result.out / "notes" / "index.html").read_text(encoding="utf-8")
    assert "No published notes yet" in index
    feed = (result.out / "notes" / "feed.xml").read_text(encoding="utf-8")
    assert "<item>" not in feed
    assert "lastBuildDate" not in feed
    sitemap = (result.out / "sitemap.xml").read_text(encoding="utf-8")
    assert "/notes/" in sitemap


ANALYTICS_OPEN_TAG = (
    f'<script defer src="{ANALYTICS_SCRIPT_URL}" data-site="{ANALYTICS_SITE_ID}">'
)
ANALYTICS_TAG = ANALYTICS_OPEN_TAG + "</script>"
JSONLD_BLOCK = re.compile(r'<script type="application/ld\+json">.*?</script>', re.S)


def test_only_the_approved_script_and_structured_data_execute(build) -> None:
    """The site ships exactly one script, from one origin, plus JSON-LD data blocks."""

    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    seen = set()
    for path in result.out.rglob("*.html"):
        rel = path.relative_to(result.out).as_posix()
        html = path.read_text(encoding="utf-8")
        seen.add(rel)
        if rel == "404.html":
            # A missing path is not a page view: the 404 page loads nothing.
            assert "<script" not in html.lower(), rel
            continue
        assert html.count(ANALYTICS_TAG) == 1, f"{rel}: approved analytics script missing or duplicated"
        assert html.count("<script") == len(JSONLD_BLOCK.findall(html)) + 1, rel
        if rel in {"index.html", "about/index.html"}:
            blocks = JSONLD_BLOCK.findall(html)
            assert len(blocks) == 1, rel
            data = json.loads(blocks[0].split(">", 1)[1].rsplit("<", 1)[0])
            assert data["@type"] == "Person"
        else:
            assert not JSONLD_BLOCK.findall(html), f"{rel}: unexpected structured data"
        # Remove the two allowed forms; nothing script-like may remain.
        remainder = JSONLD_BLOCK.sub("", html.replace(ANALYTICS_TAG, ""))
        assert "<script" not in remainder.lower(), f"{rel}: unapproved client JavaScript"
    assert {"index.html", "404.html", "about/index.html", "work/index.html", "notes/index.html",
            "elsewhere/index.html"} <= seen
    assert any(rel.startswith("notes/") and rel.endswith("/index.html") for rel in seen), seen


def test_the_analytics_tag_names_this_site_and_its_own_origin(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    html = (result.out / "index.html").read_text(encoding="utf-8")
    tags = [tag for tag in re.findall(r"<script\b[^>]*>", html) if "analytics" in tag]
    assert tags == [ANALYTICS_OPEN_TAG]
    assert 'data-site="as_LSLKDIyn2pzUxJFLdLjLhj"' in tags[0]
    assert "https://analytics.aismallbizguru.com/script.js" in tags[0]
    assert " defer" in tags[0], "the script must stay deferred so it cannot block parsing"


def test_metadata_is_escaped(build) -> None:
    hostile = PUBLISHED_NOTE.replace(
        'title: "The First Note"', 'title: "Frogs & <Toads> \\"Quoted\\""'
    )
    result = build(notes={"hostile.md": hostile}, feeds=DEFAULT_FEEDS)
    html = (result.out / "notes" / "hostile" / "index.html").read_text(encoding="utf-8")
    assert "<Toads>" not in html
    assert "Frogs &amp; &lt;Toads&gt;" in html
    feed = (result.out / "notes" / "feed.xml").read_text(encoding="utf-8")
    assert "&lt;Toads&gt;" in feed


def test_nav_marks_the_current_section(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    note = (result.out / "notes" / "first-note" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/notes/" aria-current="page">Field Notes</a>' in note
    home = (result.out / "index.html").read_text(encoding="utf-8")
    assert 'aria-current="page"' not in home
    not_found = (result.out / "404.html").read_text(encoding="utf-8")
    assert 'aria-current="page"' not in not_found


def test_structural_checks_pass(build) -> None:
    result = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    problems = check_site(
        result.out,
        draft_slugs=("secret-draft",),
        published_slugs=("first-note",),
    )
    assert problems == []


def test_build_is_deterministic(build, tmp_path: Path) -> None:
    first = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS, directory=tmp_path / "one")
    second = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS, directory=tmp_path / "two")
    assert digest_tree(first.out) == digest_tree(second.out)


def test_feed_snapshot_missing_omits_section_gracefully(build) -> None:
    result = build(notes=ALL_NOTES)
    assert result.feed_problems == ("feeds snapshot is missing",)
    elsewhere = (result.out / "elsewhere" / "index.html").read_text(encoding="utf-8")
    assert "Earwurmz of Whimsy" in elsewhere
    assert "aren't listed here right now" in elsewhere
    assert check_site(result.out) == []


def test_invalid_feed_snapshot_is_ignored(build, tmp_path: Path) -> None:
    content = tmp_path / "content"
    (content / "notes").mkdir(parents=True)
    (content / "notes" / "first-note.md").write_text(PUBLISHED_NOTE, encoding="utf-8")
    (content / "cards").mkdir(parents=True)
    (content / "cards" / "first-note.png").write_bytes(make_valid_card_png(b"first-note"))
    feeds = content / "feeds.json"
    feeds.write_text("{not json", encoding="utf-8")
    result = build_site(
        out=tmp_path / "dist",
        content_dir=content,
        templates_dir=REPO / "templates",
        static_dir=REPO / "static",
        feeds_file=feeds,
        commit=COMMIT,
        today=TODAY,
    )
    assert result.feed_problems and "unreadable" in result.feed_problems[0]
    assert check_site(result.out) == []


def test_feed_titles_are_escaped(build) -> None:
    feeds = json.loads(json.dumps(DEFAULT_FEEDS))
    feeds["sources"]["substack"]["items"][0]["title"] = "Post <script>alert(1)</script>"
    result = build(notes=ALL_NOTES, feeds=feeds)
    html = (result.out / "elsewhere" / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_external_canonical_is_excluded_from_sitemap(build) -> None:
    note = PUBLISHED_NOTE.replace(
        "status: published",
        "status: published\ncanonical: https://example.substack.com/p/reprint",
    )
    result = build(notes={"reprint.md": note}, feeds=DEFAULT_FEEDS)
    sitemap = (result.out / "sitemap.xml").read_text(encoding="utf-8")
    assert "/notes/reprint/" not in sitemap
    html = (result.out / "notes" / "reprint" / "index.html").read_text(encoding="utf-8")
    assert (
        '<link rel="canonical" href="https://example.substack.com/p/reprint">' in html
    )


def test_output_directory_must_be_marked_before_deletion(tmp_path: Path) -> None:
    unmarked = tmp_path / "important"
    unmarked.mkdir()
    (unmarked / "keep.txt").write_text("do not delete", encoding="utf-8")
    with pytest.raises(BuildError, match="refusing to delete"):
        prepare_output(unmarked)
    assert (unmarked / "keep.txt").exists()


def test_output_cannot_be_inside_content(tmp_path: Path) -> None:
    content = tmp_path / "content"
    content.mkdir()
    with pytest.raises(BuildError, match="refusing to write output inside"):
        prepare_output(content / "dist", protected=(content,))


def test_output_cannot_be_the_repository_root() -> None:
    with pytest.raises(BuildError):
        prepare_output(Path("/"))


def test_rebuild_removes_stale_files(build) -> None:
    first = build(notes=ALL_NOTES, feeds=DEFAULT_FEEDS)
    stale = first.out / "notes" / "first-note" / "index.html"
    assert stale.is_file()
    second = build(notes={}, feeds=DEFAULT_FEEDS)
    assert not stale.exists()
    assert second.out == first.out

