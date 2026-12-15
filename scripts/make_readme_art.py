"""Draws the pictures used by README.md into docs/readme/. Run it again after changing the colours.

The colours are the app's own, from ui/src/index.css: bottle green for action, marigold for attention.
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "readme"
FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"

PAPER, SURFACE, LINE, INK, SOFT = "#edf1ef", "#ffffff", "#d5ddd9", "#16302a", "#52665f"
BRAND, DEEP, TINT = "#0d5c4a", "#0a4639", "#dcebe5"
MARIGOLD, MARIGOLD_INK, MARIGOLD_TINT = "#f2b134", "#7a4b00", "#fcefcf"
SKY, SKY_TINT, BRICK, BRICK_TINT = "#265a8f", "#dde9f5", "#a83426", "#f9e1dc"
NIGHT, NIGHT_SURFACE, NIGHT_LINE = "#0b1f1a", "#12302a", "#24463d"

THEMES = {
    "light": {"bg": PAPER, "card": SURFACE, "line": LINE, "ink": INK, "soft": SOFT, "accent": BRAND, "pill": TINT, "pill_ink": DEEP},
    "dark": {"bg": NIGHT, "card": NIGHT_SURFACE, "line": NIGHT_LINE, "ink": "#e8f1ed", "soft": "#a9bdb5", "accent": "#5fc2a5", "pill": "#173d34", "pill_ink": "#cfe9df"},
}


def logo(x: float, y: float, size: float) -> str:
    """The app icon from assets/logo.svg, placed at x, y."""
    s = size / 48
    return f"""<g transform="translate({x} {y}) scale({s})">
  <rect width="48" height="48" rx="11" fill="{DEEP}"/>
  <path d="M17 16v-2.5a3.5 3.5 0 0 1 3.5-3.5h5a3.5 3.5 0 0 1 3.5 3.5V16" stroke="{MARIGOLD}" stroke-width="3.5" fill="none"/>
  <rect x="7" y="15.5" width="32" height="23" rx="5" fill="{MARIGOLD}"/>
  <path d="m15.5 26 7.5 7.5L41.5 14" stroke="{DEEP}" stroke-width="10" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
  <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#fff" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
</g>"""


STEPS = [
    ("Search", "New jobs on Naukri", TINT, DEEP),
    ("Match", "Scored on your resume", SKY_TINT, SKY),
    ("Answer", "Questions, honestly", MARIGOLD_TINT, MARIGOLD_INK),
    ("Apply", "Within your daily cap", TINT, DEEP),
    ("Track", "Applied to offer", BRAND, "#ffffff"),
]


def hero(theme: str) -> str:
    t = THEMES[theme]
    rows = []
    for i, (name, note, fill, ink) in enumerate(STEPS):
        y = 70 + i * 64
        sub = "#cfe9df" if fill == BRAND else ink
        rows.append(f"""<g transform="translate(760 {y})">
  <rect width="360" height="52" rx="16" fill="{fill}"/>
  <circle cx="30" cy="26" r="13" fill="{'#ffffff' if fill != BRAND else MARIGOLD}" opacity="{0.9 if fill != BRAND else 1}"/>
  <text x="30" y="31" text-anchor="middle" font-family="{FONT}" font-size="14" font-weight="700" fill="{ink if fill != BRAND else DEEP}">{i + 1}</text>
  <text x="56" y="32" font-family="{FONT}" font-size="19" font-weight="700" fill="{ink}">{name}</text>
  <text x="340" y="32" text-anchor="end" font-family="{FONT}" font-size="14" fill="{sub}" opacity="0.85">{note}</text>
</g>""")
        if i < len(STEPS) - 1:
            rows.append(f'<path d="M790 {y + 52}v12" stroke="{t["line"]}" stroke-width="3" stroke-linecap="round"/>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="420" viewBox="0 0 1200 420">
<title>Naukri Job Assistant</title>
<clipPath id="c"><rect width="1200" height="420" rx="40"/></clipPath>
<rect width="1200" height="420" rx="40" fill="{t['bg']}"/>
<g clip-path="url(#c)">
  <circle cx="1130" cy="-30" r="190" fill="{MARIGOLD}" opacity="{0.22 if theme == 'light' else 0.14}"/>
  <circle cx="40" cy="430" r="150" fill="{BRAND}" opacity="{0.10 if theme == 'light' else 0.35}"/>
  <path d="M0 330 C 220 290 420 380 700 330" stroke="{t['line']}" stroke-width="2" fill="none" stroke-dasharray="2 10" stroke-linecap="round"/>
</g>
{logo(72, 72, 76)}
<text x="72" y="210" font-family="{FONT}" font-size="54" font-weight="800" fill="{t['ink']}" letter-spacing="-1">Naukri Job Assistant</text>
<text x="74" y="256" font-family="{FONT}" font-size="22" fill="{t['soft']}">Finds jobs on Naukri, checks them against your resume,</text>
<text x="74" y="286" font-family="{FONT}" font-size="22" fill="{t['soft']}">answers the screening questions and applies for you.</text>
<g transform="translate(74 318)">
  <rect width="196" height="40" rx="20" fill="{MARIGOLD}"/>
  <text x="98" y="26" text-anchor="middle" font-family="{FONT}" font-size="16" font-weight="700" fill="{DEEP}">Windows desktop app</text>
  <rect x="208" width="188" height="40" rx="20" fill="{t['pill']}"/>
  <text x="302" y="26" text-anchor="middle" font-family="{FONT}" font-size="16" font-weight="600" fill="{t['pill_ink']}">Runs on your own PC</text>
</g>
{''.join(rows)}
</svg>
"""


CHIPS = ["Windows 10 and 11", "ChromeOS", "Python 3.13", "React + Tailwind", "Google Gemini", "Dry run first", "No passwords stored"]


def chips(theme: str) -> str:
    t = THEMES[theme]
    x, parts = 0.0, []
    for i, label in enumerate(CHIPS):
        w = 30 + len(label) * 8.6
        fill, ink = (MARIGOLD, DEEP) if i == 0 else (t["pill"], t["pill_ink"])
        parts.append(f'<rect x="{x:.0f}" y="2" width="{w:.0f}" height="36" rx="18" fill="{fill}"/>'
                     f'<text x="{x + w / 2:.0f}" y="25" text-anchor="middle" font-family="{FONT}" font-size="15" font-weight="600" fill="{ink}">{label}</text>')
        x += w + 10
    width = int(x - 10)
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="40" viewBox="0 0 {width} 40"><title>{", ".join(CHIPS)}</title>{"".join(parts)}</svg>\n'


def divider(theme: str) -> str:
    t = THEMES[theme]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="24" viewBox="0 0 1200 24">
<path d="M0 12H560M640 12H1200" stroke="{t['line']}" stroke-width="2" stroke-linecap="round"/>
<circle cx="580" cy="12" r="4" fill="{BRAND}"/><circle cx="600" cy="12" r="6" fill="{MARIGOLD}"/><circle cx="620" cy="12" r="4" fill="{BRAND}"/>
</svg>
"""


def download_button(theme: str, system: str, note: str) -> str:
    """A big download button at the top of the README."""
    ring = DEEP if theme == "light" else MARIGOLD
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="72" viewBox="0 0 360 72">
<title>Download for {system}</title>
<rect x="1" y="1" width="358" height="70" rx="22" fill="{MARIGOLD}" stroke="{ring}" stroke-opacity="0.25" stroke-width="2"/>
<g transform="translate(26 20)" fill="none" stroke="{DEEP}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
  <path d="M16 3v20M8 15l8 8 8-8M4 29h24"/>
</g>
<text x="72" y="34" font-family="{FONT}" font-size="21" font-weight="800" fill="{DEEP}">Download for {system}</text>
<text x="72" y="54" font-family="{FONT}" font-size="13.5" font-weight="600" fill="{MARIGOLD_INK}">{note}</text>
</svg>
"""


def marker(n: int) -> str:
    """A small numbered tile for section headings; reads on light and dark pages."""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="26" height="26" viewBox="0 0 26 26">
<rect width="26" height="26" rx="8" fill="{BRAND}"/><rect x="3" y="3" width="20" height="20" rx="6" fill="none" stroke="{MARIGOLD}" stroke-width="1.5" opacity="0.7"/>
<text x="13" y="18" text-anchor="middle" font-family="{FONT}" font-size="13" font-weight="800" fill="#ffffff">{n}</text>
</svg>
"""


# Feature icons: stroke drawings on a 24 grid, set on a tinted tile.
ICONS = {
    "resume": (TINT, DEEP, '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>'),
    "answers": (SKY_TINT, SKY, '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 21l1.9-5.4A8 8 0 1 1 21 12z"/><path d="m9 12 2 2 4-4"/>'),
    "honest": (MARIGOLD_TINT, MARIGOLD_INK, '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m9 12 2 2 4-4"/>'),
    "limit": (BRICK_TINT, BRICK, '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17.5v.01"/>'),
    "interview": (TINT, DEEP, '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/><path d="m9 15 2 2 4-4"/>'),
    "dryrun": (SKY_TINT, SKY, '<circle cx="12" cy="12" r="9"/><path d="m10 8.5 5 3.5-5 3.5z"/>'),
    "private": (MARIGOLD_TINT, MARIGOLD_INK, '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/><path d="M12 15v2"/>'),
    "track": (TINT, DEEP, '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 12 10 5 10-5M2 17l10 5 10-5"/>'),
}


def icon(fill: str, ink: str, body: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
<rect width="64" height="64" rx="18" fill="{fill}"/>
<g transform="translate(16 16) scale(1.333)" fill="none" stroke="{ink}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</g>
</svg>
"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {}
    for theme in THEMES:
        files[f"hero-{theme}.svg"] = hero(theme)
        files[f"chips-{theme}.svg"] = chips(theme)
        files[f"divider-{theme}.svg"] = divider(theme)
        files[f"download-{theme}.svg"] = download_button(theme, "Windows", "Free installer · Windows 10 and 11")
        files[f"download-chromeos-{theme}.svg"] = download_button(theme, "ChromeOS", "Free · Intel, AMD and ARM Chromebooks")
    for n in range(1, 11):
        files[f"step-{n}.svg"] = marker(n)
    for name, (fill, ink, body) in ICONS.items():
        files[f"feature-{name}.svg"] = icon(fill, ink, body)
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"Wrote {len(files)} files to {OUT}")


if __name__ == "__main__":
    main()
