"""Generate deterministic 1200x630 PNG social cards matching hankmarquardt.com.

Usage:
    uv run --with pillow python scripts/generate_social_cards.py
    uv run --with pillow python scripts/generate_social_cards.py --force

By default existing card files are preserved untouched so already-reviewed
artwork is never overwritten unintentionally.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sitegen.config import CONTENT_DIR, STATIC_DIR  # noqa: E402
from sitegen.content import discover_notes, load_note  # noqa: E402

WIDTH = 1200
HEIGHT = 630

PAPER = (248, 244, 236)       # #f8f4ec
INK = (26, 23, 19)            # #1a1713
INK_SOFT = (75, 70, 62)       # #4b463e
RULE = (220, 210, 192)        # #dcd2c0
ACCENT = (154, 61, 33)        # #9a3d21
MOSS = (69, 96, 74)           # #45604a

SERIF_CANDIDATES = (
    ("/System/Library/Fonts/Supplemental/Iowan Old Style.ttc", 0),
    ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", 0),
)
MONO_BOLD_CANDIDATES = (
    ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 0),
    ("/System/Library/Fonts/Supplemental/Courier New.ttf", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 0),
)
MONO_CANDIDATES = (
    ("/System/Library/Fonts/Supplemental/Courier New.ttf", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
)


@dataclass(frozen=True)
class CardSpec:
    output: Path
    kicker: str
    title: str
    kicker_color: tuple[int, int, int] = ACCENT


MAJOR_PAGE_CARDS: tuple[CardSpec, ...] = (
    CardSpec(
        output=STATIC_DIR / "social" / "home.png",
        kicker="SOFTWARE, AI & THE NATURAL WORLD",
        title="Still building. Just with better tools.",
        kicker_color=MOSS,
    ),
    CardSpec(
        output=STATIC_DIR / "social" / "work.png",
        kicker="WORK",
        title="Selected Software & Experiments",
        kicker_color=ACCENT,
    ),
    CardSpec(
        output=STATIC_DIR / "social" / "field-notes.png",
        kicker="OCCASIONAL ESSAYS",
        title="Field Notes",
        kicker_color=ACCENT,
    ),
    CardSpec(
        output=STATIC_DIR / "social" / "about.png",
        kicker="ABOUT",
        title="Still building, after all this time.",
        kicker_color=MOSS,
    ),
    CardSpec(
        output=STATIC_DIR / "social" / "elsewhere.png",
        kicker="ELSEWHERE",
        title="Music, writing, and the occasional detour.",
        kicker_color=ACCENT,
    ),
    CardSpec(
        output=STATIC_DIR / "social" / "site.png",
        kicker="SOFTWARE & THE NATURAL WORLD",
        title="Hank Marquardt",
        kicker_color=MOSS,
    ),
)


def _load_font(candidates: tuple[tuple[str, int], ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path_str, index in candidates:
        path = Path(path_str)
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size, index=index)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _draw_badge(canvas: Image.Image) -> None:
    """Render the 60x60 rounded site mark from static/favicon.svg at 4x supersampling."""
    scale = 4
    box = 60 * scale
    badge = Image.new("RGBA", (box, box), (*PAPER, 0))
    draw = ImageDraw.Draw(badge)
    radius = round(13 / 64 * box)
    draw.rounded_rectangle((0, 0, box - 1, box - 1), radius=radius, fill=(*INK, 255))

    def sx(value: float) -> float:
        return value / 64 * box

    # Bottom accent stroke: M14 41h36, stroke-width 4
    y_bot = sx(41)
    sw_bot = sx(4)
    r_bot = sw_bot / 2
    draw.line((sx(14), y_bot, sx(50), y_bot), fill=(*ACCENT, 255), width=round(sw_bot))
    draw.ellipse((sx(14) - r_bot, y_bot - r_bot, sx(14) + r_bot, y_bot + r_bot), fill=(*ACCENT, 255))
    draw.ellipse((sx(50) - r_bot, y_bot - r_bot, sx(50) + r_bot, y_bot + r_bot), fill=(*ACCENT, 255))

    # Middle light stroke: M19 31h26, stroke-width 3, opacity 0.5
    y_mid = sx(31)
    sw_mid = sx(3)
    r_mid = sw_mid / 2
    mid_fill = (*PAPER, 128)
    overlay = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.line((sx(19), y_mid, sx(45), y_mid), fill=mid_fill, width=round(sw_mid))
    odraw.ellipse((sx(19) - r_mid, y_mid - r_mid, sx(19) + r_mid, y_mid + r_mid), fill=mid_fill)
    odraw.ellipse((sx(45) - r_mid, y_mid - r_mid, sx(45) + r_mid, y_mid + r_mid), fill=mid_fill)
    badge = Image.alpha_composite(badge, overlay)

    # Top-right accent dot: cx=45, cy=20, r=4
    draw = ImageDraw.Draw(badge)
    cx, cy, r_dot = sx(45), sx(20), sx(4)
    draw.ellipse((cx - r_dot, cy - r_dot, cx + r_dot, cy + r_dot), fill=(*ACCENT, 255))

    small = badge.resize((60, 60), Image.Resampling.LANCZOS)
    canvas.paste(small.convert("RGB"), (84, 66), small.split()[3])


def _wrap_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if not current or (bbox[2] - bbox[0]) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit_title(
    draw: ImageDraw.ImageDraw,
    title: str,
    *,
    max_width: int = 1028,
    max_height: int = 260,
    max_lines: int = 3,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str], int]:
    for size in range(96, 54, -2):
        font = _load_font(SERIF_CANDIDATES, size)
        lines = _wrap_lines(draw, title, font, max_width)
        if len(lines) > max_lines:
            continue
        line_step = round(size * 1.16)
        sample_bb = draw.textbbox((0, 0), "Ag", font=font)
        glyph_h = sample_bb[3] - sample_bb[1]
        total_h = glyph_h + (len(lines) - 1) * line_step
        if total_h <= max_height:
            return font, lines, line_step
    font = _load_font(SERIF_CANDIDATES, 54)
    lines = _wrap_lines(draw, title, font, max_width)[:max_lines]
    return font, lines, round(54 * 1.16)


def _draw_letterspaced_right(
    draw: ImageDraw.ImageDraw,
    *,
    right_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    spacing: float,
) -> None:
    widths = [draw.textlength(ch, font=font) for ch in text]
    total_w = sum(widths) + spacing * max(0, len(text) - 1)
    x = right_x - total_w
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + spacing


def render_card(spec: CardSpec) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)

    _draw_badge(image)

    kicker_font = _load_font(MONO_BOLD_CANDIDATES, 22)
    _draw_letterspaced_right(
        draw,
        right_x=1112,
        y=82,
        text=spec.kicker.upper(),
        font=kicker_font,
        fill=spec.kicker_color,
        spacing=2.6,
    )

    draw.rectangle((84, 156, 1115, 157), fill=RULE)
    draw.rectangle((84, 499, 1115, 500), fill=RULE)

    title_font, lines, line_step = _fit_title(draw, spec.title)
    # Measure exact vertical ink span of the wrapped lines to center cleanly between y=158 and y=498.
    line_boxes = [draw.textbbox((0, 0), line, font=title_font) for line in lines]
    top_offset = line_boxes[0][1]
    bottom_extent = (len(lines) - 1) * line_step + line_boxes[-1][3]
    ink_height = bottom_extent - top_offset
    band_center = (158 + 498) / 2
    base_y = round(band_center - ink_height / 2 - top_offset)

    for index, line in enumerate(lines):
        draw.text((84, base_y + index * line_step), line, font=title_font, fill=INK)

    footer_left_font = _load_font(SERIF_CANDIDATES, 34)
    draw.text((84, 522), "Hank Marquardt", font=footer_left_font, fill=INK)

    footer_right_font = _load_font(MONO_CANDIDATES, 22)
    domain_text = "hankmarquardt.com"
    domain_w = draw.textlength(domain_text, font=footer_right_font)
    draw.text((1116 - domain_w, 531), domain_text, font=footer_right_font, fill=INK_SOFT)

    return image


def expected_cards(content_dir: Path = CONTENT_DIR) -> list[CardSpec]:
    specs = list(MAJOR_PAGE_CARDS)
    notes_dir = content_dir / "notes"
    if notes_dir.is_dir():
        for path in discover_notes(notes_dir):
            note = load_note(path)
            if not note.published:
                continue
            specs.append(
                CardSpec(
                    output=content_dir / "cards" / f"{note.slug}.png",
                    kicker="FIELD NOTES",
                    title=note.title,
                    kicker_color=ACCENT,
                )
            )
    return specs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Overwrite existing PNG cards")
    parser.add_argument("--content", type=Path, default=CONTENT_DIR)
    args = parser.parse_args(argv)

    created: list[Path] = []
    skipped: list[Path] = []
    for spec in expected_cards(args.content):
        if spec.output.exists() and not args.force:
            skipped.append(spec.output)
            continue
        spec.output.parent.mkdir(parents=True, exist_ok=True)
        render_card(spec).save(spec.output, format="PNG", optimize=True)
        created.append(spec.output)

    for path in created:
        print(f"generated: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    for path in skipped:
        print(f"preserved: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
