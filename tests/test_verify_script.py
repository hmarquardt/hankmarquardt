"""Guard the production smoke-test script itself."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from conftest import DRAFT_NOTE, PUBLISHED_NOTE, REPO

SPEC = importlib.util.spec_from_file_location(
    "verify_production", REPO / "scripts" / "verify_production.py"
)
assert SPEC and SPEC.loader
verify_production = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_production)


def test_draft_slugs_lists_only_drafts(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "first-note.md").write_text(PUBLISHED_NOTE, encoding="utf-8")
    (notes / "secret-draft.md").write_text(DRAFT_NOTE, encoding="utf-8")
    assert verify_production.draft_slugs(tmp_path) == ["secret-draft"]


def test_draft_slugs_handles_missing_directory(tmp_path: Path) -> None:
    assert verify_production.draft_slugs(tmp_path / "nothing") == []


def test_main_refuses_to_run_without_a_commit() -> None:
    assert verify_production.main(["--commit", ""]) == 2



def test_social_paths_includes_published_notes_not_drafts(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "first-note.md").write_text(PUBLISHED_NOTE, encoding="utf-8")
    (notes / "secret-draft.md").write_text(DRAFT_NOTE, encoding="utf-8")
    assert set(verify_production.social_paths(tmp_path)) == {
        "/", "/work/", "/notes/", "/about/", "/elsewhere/", "/notes/first-note/",
    }


def card_html(
    path: str = "/",
    image_path: str = "/social/home.png",
) -> bytes:
    origin = "https://hankmarquardt.com"
    values = {
        "og:type": "article" if path.startswith("/notes/") and path != "/notes/" else "website",
        "og:site_name": "Hank Marquardt",
        "og:title": "Title",
        "og:description": "Description",
        "og:url": origin + path,
        "og:image": origin + image_path,
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:alt": "Card alt text",
        "twitter:card": "summary_large_image",
        "twitter:title": "Title",
        "twitter:description": "Description",
        "twitter:image": origin + image_path,
        "twitter:image:alt": "Card alt text",
    }
    tags = "".join(
        f'<meta {"property" if key.startswith("og:") else "name"}="{key}" content="{value}">'
        for key, value in values.items()
    )
    return f'<html><head><link rel="canonical" href="{origin}{path}">{tags}</head></html>'.encode()


ROBOTS_OK = b"User-agent: *\nAllow: /\n\nSitemap: https://hankmarquardt.com/sitemap.xml\n"
IMG_HEADERS = {"content-type": "image/png", "cross-origin-resource-policy": "cross-origin"}


def test_social_audit_fetches_html_and_png_for_both_user_agents(monkeypatch) -> None:
    requests = []
    png = (REPO / "static" / "social" / "home.png").read_bytes()

    def fake_fetch(url, *, user_agent, accept):
        requests.append((url, user_agent))
        if url.endswith("/robots.txt"):
            return 200, {"content-type": "text/plain"}, ROBOTS_OK
        if url.endswith(".png"):
            return 200, IMG_HEADERS, png
        return 200, {"content-type": "text/html; charset=utf-8"}, card_html()

    monkeypatch.setattr(verify_production, "fetch_card_resource", fake_fetch)
    origin = "https://hankmarquardt.com"
    assert verify_production.verify_social_cards(origin, ["/"]) == []
    assert len(requests) == 6
    for ua in verify_production.SOCIAL_USER_AGENTS:
        assert (origin + "/robots.txt", ua) in requests
        assert (origin + "/", ua) in requests
        assert (origin + "/social/home.png", ua) in requests


def test_social_audit_rejects_crawler_block_and_html_image_response(monkeypatch) -> None:
    def fake_fetch(url, *, user_agent, accept):
        if url.endswith("/robots.txt"):
            return 200, {"content-type": "text/plain"}, ROBOTS_OK
        if url.endswith(".png"):
            return 200, {"content-type": "text/html"}, b"challenge"
        if user_agent == "Twitterbot/1.0":
            return 403, {"content-type": "text/html"}, b"blocked"
        return 200, {"content-type": "text/html"}, card_html()

    monkeypatch.setattr(verify_production, "fetch_card_resource", fake_fetch)
    failures = verify_production.verify_social_cards("https://hankmarquardt.com", ["/"])
    assert any("expected image/png" in failure for failure in failures)
    assert any("Twitterbot/1.0" in failure and "403" in failure for failure in failures)


def test_social_audit_rejects_missing_or_mismatched_tags(monkeypatch) -> None:
    png = (REPO / "static" / "social" / "home.png").read_bytes()
    html = card_html().replace(b'name="twitter:card"', b'name="not-a-card"').replace(
        b'name="twitter:image" content="https://hankmarquardt.com/social/home.png"',
        b'name="twitter:image" content="https://hankmarquardt.com/social/other.png"',
    )

    def fake_fetch(url, *, user_agent, accept):
        if url.endswith("/robots.txt"):
            return 200, {"content-type": "text/plain"}, ROBOTS_OK
        if url.endswith(".png"):
            return 200, IMG_HEADERS, png
        return 200, {"content-type": "text/html"}, html

    monkeypatch.setattr(verify_production, "fetch_card_resource", fake_fetch)
    failures = verify_production.verify_social_cards("https://hankmarquardt.com", ["/"])
    assert any("missing, empty or duplicate twitter:card" in failure for failure in failures)
    assert any("twitter:image must match og:image" in failure for failure in failures)


def test_social_audit_rejects_same_origin_corp_reused_card_and_robots_disallow(monkeypatch) -> None:
    png = (REPO / "static" / "social" / "home.png").read_bytes()

    def fake_fetch(url, *, user_agent, accept):
        if url.endswith("/robots.txt"):
            return 200, {"content-type": "text/plain"}, b"User-agent: Twitterbot\nDisallow: /social/\nSitemap: https://hankmarquardt.com/sitemap.xml\n"
        if url.endswith(".png"):
            return 200, {"content-type": "image/png", "cross-origin-resource-policy": "same-origin"}, png
        if url.endswith("/work/"):
            return 200, {"content-type": "text/html"}, card_html("/work/", "/social/home.png")
        if url.endswith("/notes/first-note/"):
            return 200, {"content-type": "text/html"}, card_html("/notes/first-note/", "/social/field-notes.png")
        return 200, {"content-type": "text/html"}, card_html()

    monkeypatch.setattr(verify_production, "fetch_card_resource", fake_fetch)
    failures = verify_production.verify_social_cards(
        "https://hankmarquardt.com", ["/", "/work/", "/notes/first-note/"]
    )
    assert any("Cross-Origin-Resource-Policy: cross-origin" in failure for failure in failures)
    assert any("is reused" in failure for failure in failures)
    assert any("must use dedicated social image" in failure for failure in failures)
    assert any("/robots.txt" in failure and "disallows /social/" in failure for failure in failures)


def test_social_image_rejects_wrong_dimensions_and_truncated_png(monkeypatch) -> None:
    png = (REPO / "static" / "social" / "home.png").read_bytes()
    data = png[:16] + b"\x00\x00\x00\x01" + png[20:]

    def fake_fetch(url, *, user_agent, accept):
        return 200, IMG_HEADERS, data

    monkeypatch.setattr(verify_production, "fetch_card_resource", fake_fetch)
    url = "https://hankmarquardt.com/social/home.png"
    assert "dimensions" in verify_production.check_social_image(url, user_agent="Twitterbot/1.0")[0]
    data = png[:-12]
    assert "truncated" in verify_production.check_social_image(url, user_agent="Twitterbot/1.0")[0]
