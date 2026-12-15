"""Smoke-test the deployed site over HTTPS.

Run after a deployment (CI does this automatically):

    uv run python scripts/verify_production.py --commit "$GITHUB_SHA"

It checks the revision, key pages, security headers, canonical redirects, the
404 page, and that draft notes do not exist in production. It exits non-zero on
any failure so a release is never declared successful on trust.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sitegen.config import (  # noqa: E402 - after the path bootstrap above
    ANALYTICS_ORIGIN,
    ANALYTICS_SCRIPT_URL,
    ANALYTICS_SITE_ID,
)

from sitegen.content import discover_notes, load_note  # noqa: E402

SITE = "https://hankmarquardt.com"
APEX_HOST = "hankmarquardt.com"
HEADERS = {"User-Agent": "hankmarquardt-release-check/1.0", "Cache-Control": "no-cache"}
TIMEOUT = 20


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(
    NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context())
)


def fetch(url: str, *, method: str = "GET") -> tuple[int, dict[str, str], str]:
    request = urllib.request.Request(url, method=method, headers=HEADERS)
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            body = response.read(512_000).decode("utf-8", "replace") if method != "HEAD" else ""
            return response.status, {k.lower(): v for k, v in response.headers.items()}, body
    except urllib.error.HTTPError as error:
        body = error.read(512_000).decode("utf-8", "replace") if method != "HEAD" else ""
        return error.code, {k.lower(): v for k, v in error.headers.items()}, body


def draft_slugs(content_dir: Path) -> list[str]:
    slugs: list[str] = []
    notes = content_dir / "notes"
    if not notes.is_dir():
        return slugs
    for path in sorted(notes.glob("*.md")):
        text = "\n" + path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if "\nstatus: draft" in text:
            slugs.append(path.stem)
    return slugs



# Social preview consumers must be able to fetch the actual HTML and image,
# independently of a successful static build. A simulated crawler UA is not
# proof of a request from X's own network, but catches common edge regressions.
SOCIAL_USER_AGENTS = (HEADERS["User-Agent"], "Twitterbot/1.0")
SOCIAL_IMAGE_LIMIT = 5 * 1024 * 1024
PUBLIC_PAGES = ("/", "/work/", "/notes/", "/about/", "/elsewhere/")
SOCIAL_META = (
    "og:type", "og:site_name", "og:title", "og:description", "og:url",
    "og:image", "og:image:width", "og:image:height", "og:image:alt",
    "twitter:card", "twitter:title", "twitter:description", "twitter:image",
    "twitter:image:alt",
)


class SocialHead(HTMLParser):
    """Read metadata in the actual HTML head, retaining duplicate tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_head = False
        self.metas: dict[str, list[str]] = {}
        self.canonicals: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "head":
            self.in_head = True
        if not self.in_head:
            return
        if tag == "meta":
            key = values.get("property") or values.get("name") or ""
            if key in SOCIAL_META:
                self.metas.setdefault(key, []).append(values.get("content") or "")
        if tag == "link" and (values.get("rel") or "").lower() == "canonical":
            self.canonicals.append(values.get("href") or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False


def fetch_card_resource(
    url: str, *, user_agent: str, accept: str
) -> tuple[int, dict[str, str], bytes]:
    headers = {**HEADERS, "User-Agent": user_agent, "Accept": accept}
    request = urllib.request.Request(url, headers=headers)
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            return (
                response.status,
                {key.lower(): value for key, value in response.headers.items()},
                response.read(SOCIAL_IMAGE_LIMIT + 1),
            )
    except urllib.error.HTTPError as error:
        return error.code, {key.lower(): value for key, value in error.headers.items()}, b""


def social_paths(content_dir: Path) -> list[str]:
    """Include published local notes even when their canonical is elsewhere."""
    return [
        *PUBLIC_PAGES,
        *(note.path for note in (
            load_note(path) for path in discover_notes(content_dir / "notes")
        ) if note.published),
    ]


def check_robots_txt(site: str, *, user_agent: str) -> list[str]:
    """Ensure robots.txt is reachable and allows crawlers to fetch pages and social cards."""
    url = f"{site}/robots.txt"
    status, headers, data = fetch_card_resource(
        url, user_agent=user_agent, accept="text/plain,*/*;q=0.1"
    )
    if status != 200:
        return [f"/robots.txt [{user_agent}]: expected HTTP 200, got {status}"]
    content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "text/plain":
        return [f"/robots.txt [{user_agent}]: expected text/plain, got {headers.get('content-type')!r}"]

    text = data.decode("utf-8", "replace")
    groups: list[tuple[list[str], list[str], list[str]]] = []
    current_agents: list[str] = []
    current_allows: list[str] = []
    current_disallows: list[str] = []
    saw_rule = False
    has_sitemap = False

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = (part.strip() for part in line.split(":", 1))
        key = field.lower()
        if key == "sitemap" and value:
            has_sitemap = True
        elif key == "user-agent":
            if saw_rule and current_agents:
                groups.append((current_agents, current_allows, current_disallows))
                current_agents, current_allows, current_disallows = [], [], []
                saw_rule = False
            current_agents.append(value.lower())
        elif key == "allow" and current_agents:
            saw_rule = True
            if value:
                current_allows.append(value)
        elif key == "disallow" and current_agents:
            saw_rule = True
            if value:
                current_disallows.append(value)
    if current_agents:
        groups.append((current_agents, current_allows, current_disallows))

    bot_groups = [g for g in groups if any("twitterbot" in agent for agent in g[0])]
    wild_groups = [g for g in groups if "*" in g[0]]
    applicable = bot_groups if bot_groups else wild_groups

    failures: list[str] = []
    if not has_sitemap:
        failures.append(f"/robots.txt [{user_agent}]: missing Sitemap declaration")
    for test_path in ("/", "/social/", "/notes/"):
        longest_allow = -1
        longest_disallow = -1
        for _, allows, disallows in applicable:
            for rule in allows:
                if test_path.startswith(rule):
                    longest_allow = max(longest_allow, len(rule))
            for rule in disallows:
                if test_path.startswith(rule):
                    longest_disallow = max(longest_disallow, len(rule))
        if longest_disallow > longest_allow:
            failures.append(f"/robots.txt [{user_agent}]: disallows {test_path}")
    return failures


def check_social_image(url: str, *, user_agent: str) -> list[str]:
    status, headers, data = fetch_card_resource(
        url, user_agent=user_agent, accept="image/png,image/*;q=0.9,*/*;q=0.1"
    )
    if status != 200:
        return [f"{url}: expected image HTTP 200, got {status}"]
    if headers.get("content-type", "").split(";", 1)[0].strip().lower() != "image/png":
        return [f"{url}: expected image/png, got {headers.get('content-type')!r}"]
    corp = headers.get("cross-origin-resource-policy", "").strip().lower()
    if corp != "cross-origin":
        return [
            f"{url}: expected Cross-Origin-Resource-Policy: cross-origin, "
            f"got {headers.get('cross-origin-resource-policy')!r}"
        ]
    if len(data) > SOCIAL_IMAGE_LIMIT:
        return [f"{url}: exceeds the 5 MiB social image size limit"]
    if (
        len(data) < 45
        or data[:8] != b"\x89PNG\r\n\x1a\n"
        or data[8:16] != b"\x00\x00\x00\rIHDR"
        or data[-12:] != b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
    ):
        return [f"{url}: invalid or truncated PNG response"]
    if struct.unpack(">II", data[16:24]) != (1200, 630):
        return [f"{url}: PNG dimensions must be 1200x630"]
    return []


def verify_social_cards(site: str, paths: list[str]) -> list[str]:
    failures: list[str] = []
    # Shared fallback cards need only be fetched once per user agent.
    images: dict[tuple[str, str], list[str]] = {}
    site_origin = urlsplit(site)
    for user_agent in SOCIAL_USER_AGENTS:
        try:
            failures.extend(check_robots_txt(site, user_agent=user_agent))
        except (OSError, ValueError, urllib.error.URLError) as error:
            failures.append(f"/robots.txt [{user_agent}]: cannot verify robots.txt: {error}")
        seen_images: dict[str, str] = {}
        for path in paths:
            prefix = f"{path} [{user_agent}]"
            try:
                status, headers, body = fetch_card_resource(
                    f"{site}{path}", user_agent=user_agent, accept="text/html"
                )
                if status != 200 or not headers.get("content-type", "").lower().startswith("text/html"):
                    failures.append(f"{prefix}: expected HTML HTTP 200, got {status} / {headers.get('content-type')}")
                    continue
                if len(body) > SOCIAL_IMAGE_LIMIT:
                    failures.append(f"{prefix}: HTML response exceeds audit size limit")
                    continue
                head = SocialHead()
                head.feed(body.decode("utf-8", "replace"))
                head.close()
                for key in SOCIAL_META:
                    values = head.metas.get(key, [])
                    if len(values) != 1 or not values[0].strip():
                        failures.append(f"{prefix}: missing, empty or duplicate {key}")
                meta = {key: values[0] for key, values in head.metas.items() if values}
                if len(head.canonicals) != 1 or not head.canonicals[0] or meta.get("og:url") != head.canonicals[0]:
                    failures.append(f"{prefix}: og:url must equal the single canonical link")
                if meta.get("twitter:card") != "summary_large_image":
                    failures.append(f"{prefix}: twitter:card must be summary_large_image")
                if (meta.get("og:image:width"), meta.get("og:image:height")) != ("1200", "630"):
                    failures.append(f"{prefix}: social image metadata must declare 1200x630")
                image_url = meta.get("og:image", "")
                if image_url != meta.get("twitter:image"):
                    failures.append(f"{prefix}: twitter:image must match og:image")
                image = urlsplit(image_url)
                if (
                    image.scheme != "https"
                    or image.netloc != site_origin.netloc
                    or image.username is not None
                    or image.fragment
                    or not image.path.startswith("/social/")
                ):
                    failures.append(f"{prefix}: social image must use an absolute HTTPS /social/ URL on the site origin")
                    continue
                previous_path = seen_images.get(image_url)
                if previous_path is not None:
                    failures.append(
                        f"{prefix}: social image {image_url} is reused (already used by {previous_path})"
                    )
                else:
                    seen_images[image_url] = path
                if path.startswith("/notes/") and path != "/notes/":
                    slug = path.removeprefix("/notes/").strip("/")
                    expected_note_image = f"https://{site_origin.netloc}/social/notes/{slug}.png"
                    if image_url != expected_note_image:
                        failures.append(
                            f"{prefix}: published note must use dedicated social image {expected_note_image}"
                        )
                cache_key = (user_agent, image_url)
                if cache_key not in images:
                    images[cache_key] = check_social_image(image_url, user_agent=user_agent)
                failures.extend(f"{prefix}: {problem}" for problem in images[cache_key])
            except (OSError, ValueError, urllib.error.URLError) as error:
                failures.append(f"{prefix}: cannot verify social preview: {error}")
    return failures



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", default=os.environ.get("SITE_URL", SITE))
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--content", type=Path, default=Path("content"))
    parser.add_argument("--social-only", action="store_true", help="Audit live social previews without checking the release revision")
    parser.add_argument("--retries", type=int, default=6)
    parser.add_argument("--retry-delay", type=float, default=5.0)
    args = parser.parse_args(argv)

    site = args.site.rstrip("/")
    expected = args.commit.strip()
    failures: list[str] = []

    if args.social_only:
        failures = verify_social_cards(site, social_paths(args.content))
        if failures:
            for failure in failures:
                print(f"  - {failure}", file=sys.stderr)
            return 1
        print(
            f"Verified social previews at {site} with normal and simulated Twitterbot requests "
            "(simulated UA probes do not prove X's own crawler network is unblocked)."
        )
        return 0

    if not expected:
        print("error: pass --commit or set GITHUB_SHA", file=sys.stderr)
        return 2

    revision = None
    for attempt in range(args.retries):
        try:
            status, _, body = fetch(f"{site}/version.json")
            if status == 200:
                revision = json.loads(body).get("commit")
                if revision == expected:
                    break
        except (urllib.error.URLError, json.JSONDecodeError, OSError) as error:
            if attempt == args.retries - 1:
                print(f"error: cannot reach {site}: {error}", file=sys.stderr)
                return 2
        if attempt < args.retries - 1:
            time.sleep(args.retry_delay)

    if revision != expected:
        failures.append(f"/version.json reports {revision!r}, expected {expected!r}")

    for path in ("/", "/work/", "/notes/", "/about/", "/elsewhere/"):
        status, headers, body = fetch(f"{site}{path}")
        if status != 200:
            failures.append(f"{path}: expected 200, got {status}")
            continue
        csp = headers.get("content-security-policy", "")
        if "frame-ancestors 'none'" not in csp or "default-src 'none'" not in csp:
            failures.append(f"{path}: security headers are missing")
        if headers.get("x-content-type-options") != "nosniff":
            failures.append(f"{path}: missing nosniff")
        if headers.get("strict-transport-security") is None:
            failures.append(f"{path}: missing HSTS")
        expected_scripts = 2 if path in {"/", "/about/"} else 1
        if body.count("<script") != expected_scripts:
            failures.append(
                f"{path}: expected {expected_scripts} <script> tag(s) (one approved analytics tag"
                f"{' plus Person JSON-LD' if expected_scripts == 2 else ''}), found {body.count('<script')}"
            )
        if body.count(f'<script defer src="{ANALYTICS_SCRIPT_URL}" data-site="{ANALYTICS_SITE_ID}"></script>') != 1:
            failures.append(f"{path}: the approved analytics script is missing or duplicated")
        if "application/ld+json" not in body.lower() and path in {"/", "/about/"}:
            failures.append(f"{path}: Person JSON-LD is missing")
        if f"script-src {ANALYTICS_ORIGIN}" not in csp:
            failures.append(f"{path}: CSP does not allow the analytics script origin")
        if f"connect-src {ANALYTICS_ORIGIN}" not in csp:
            failures.append(f"{path}: CSP does not allow the analytics beacon")
        if "unsafe-inline" in csp or "unsafe-eval" in csp or "script-src *" in csp:
            failures.append(f"{path}: CSP was loosened beyond the analytics origin")
        if f'<link rel="canonical" href="{site}{path}"' not in body:
            failures.append(f"{path}: canonical link is missing or wrong")

    for path, needle in (
        ("/robots.txt", "Sitemap: https://hankmarquardt.com/sitemap.xml"),
        ("/sitemap.xml", "<urlset"),
        ("/notes/feed.xml", "<rss"),
        ("/styles.css", "--paper"),
        ("/favicon.svg", "<svg"),
    ):
        status, headers, body = fetch(f"{site}{path}")
        if status != 200:
            failures.append(f"{path}: expected 200, got {status}")
        elif needle not in body:
            failures.append(f"{path}: expected content is missing")
        if path == "/notes/feed.xml" and headers.get("content-type", "").startswith("text/html"):
            failures.append("/notes/feed.xml: served as HTML")

    status, _, body = fetch(f"{site}/this-page-does-not-exist")
    if status != 404:
        failures.append(f"missing page: expected 404, got {status}")
    elif "This page isn't here." not in body:
        failures.append("404 page: custom copy is missing")

    status, headers, _ = fetch(f"https://www.{APEX_HOST}/work/?ref=test")
    expected_location = f"{site}/work/?ref=test"
    if status not in {301, 308} or headers.get("location") != expected_location:
        failures.append(
            f"www redirect: expected 301/308 to {expected_location}, "
            f"got {status} {headers.get('location')!r}"
        )

    status, headers, _ = fetch(f"http://{APEX_HOST}/")
    if status not in {301, 308} or not (headers.get("location") or "").startswith("https://"):
        failures.append(f"http upgrade: got {status} {headers.get('location')!r}")

    status, headers, _ = fetch(f"{site}/youtube")
    if status not in {301, 308} or headers.get("location") != f"{site}/elsewhere/":
        failures.append(f"legacy /youtube: got {status} {headers.get('location')!r}")

    failures.extend(verify_social_cards(site, social_paths(args.content)))

    slugs = draft_slugs(args.content)
    for slug in slugs:
        status, _, _ = fetch(f"{site}/notes/{slug}/")
        if status != 404:
            failures.append(f"draft note {slug!r} is reachable in production ({status})")
        card_status, _, _ = fetch(f"{site}/social/notes/{slug}.png")
        if card_status != 404:
            failures.append(f"draft note social card {slug!r} is reachable in production ({card_status})")

    _, _, source = fetch(f"{site}/")
    for slug in slugs:
        if slug in source:
            failures.append(f"draft slug {slug!r} appears on the homepage")

    if failures:
        print(f"{len(failures)} production check(s) failed at {site}:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    print(f"Verified {site} at commit {expected}: pages, headers, social previews, 404, redirects, drafts absent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
