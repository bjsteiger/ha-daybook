"""Draw the Daybook band over a painting.

Pure Pillow + numpy, no Home Assistant imports, so it can be tested on its own.
All layout numbers are in design pixels (a 1920x1080 board) and scaled by S.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 3840, 2160
S = W / 1920

FONT_DIR = Path(__file__).parent / "fonts"
ICON_DIR = Path(__file__).parent / "icons"
ICON_BOX = 46        # design px; Meteocons art fills about two thirds of its box

# Contrast floors the band must meet (WCAG ratio, against the brightest 5% of the band)
INK_MIN = 4.5
MUTED_MIN = 3.5
SCRIM_MAX = 0.92

MARGIN = 36          # outer margin on top, right and bottom
MAX_W = 420          # widest any line may be
GROUP_GAP = 64       # space between Now, Next and Later
INNER_GAP = 6        # title to time
LABEL_GAP = 8        # label to title
BAND_PAD = 64        # solid band past the widest line
FADE = 260           # soft edge of the band
LATER_MAX = 3

STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "for", "with", "in", "on", "at", "by", "from", "&"}



@dataclass
class Item:
    title: str
    when: str


@dataclass
class Board:
    weekday: str
    date: str
    weather: str | None
    now: Item | None
    next: Item | None
    next_label: str = "Next"
    later: list[tuple[str, str]] = field(default_factory=list)
    weather_icon: str | None = None   # a Meteocons name, like partly-cloudy-day
    now_label: str = "Now"             # empty: no label over the first block


@dataclass
class Result:
    image: Image.Image
    scrim: float
    ink_contrast: float
    muted_contrast: float
    ink: tuple
    muted: tuple
    band_width: int


# ---------- color math ----------

def _hex(s: str) -> tuple:
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _lin(v: float) -> float:
    v /= 255
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def lum(c) -> float:
    return 0.2126 * _lin(c[0]) + 0.7152 * _lin(c[1]) + 0.0722 * _lin(c[2])


def contrast(a, b) -> float:
    x, y = lum(a), lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def mix(a, b, t: float) -> tuple:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _to_lum(c, target: float, darker: bool) -> tuple:
    end = (0, 0, 0) if darker else (255, 255, 255)
    t, o = 0.0, c
    while t < 1 and (lum(o) > target if darker else lum(o) < target):
        t += 0.02
        o = mix(c, end, t)
    return o


def palette_colors(colors: list[str]):
    pal = sorted((_hex(c) for c in colors), key=lum) or [(40, 40, 40), (220, 220, 220)]
    darkest = _to_lum(mix(pal[0], (0, 0, 0), 0.35), 0.025, True)
    lightest = pal[-1]
    ink = _to_lum(mix(lightest, (255, 255, 255), 0.7), 0.78, False)
    muted = _to_lum(mix(lightest, (255, 255, 255), 0.35), 0.52, False)
    return darkest, ink, muted


# ---------- type ----------

class Fonts:
    def __init__(self) -> None:
        f = lambda name, px: ImageFont.truetype(str(FONT_DIR / name), round(px * S))
        self.day = f("Fraunces-Regular-104.ttf", 52)
        self.date = f("Fraunces-Light-76.ttf", 38)
        self.now = f("Fraunces-Regular-104.ttf", 52)
        self.next = f("Fraunces-Regular-80.ttf", 40)
        self.body = f("Figtree-Light.ttf", 24)
        self.weather = f("Figtree-Light.ttf", 23)
        self.more = f("Figtree-Light.ttf", 18)
        self.label = f("Figtree-Medium.ttf", 18)


def _width(font, text: str, track: float = 0) -> float:
    return font.getlength(text) + track * max(0, len(text) - 1)


def _fit(font, text: str, max_w: float, track: float = 0) -> str:
    """Shorten to whole words with an ellipsis; never end on a small word."""
    if _width(font, text, track) <= max_w:
        return text
    words = text.rstrip("…").split(" ")
    clean = lambda ws: re.sub(r"[,;:·\-–]+$", "", " ".join(ws))
    while len(words) > 1 and _width(font, clean(words) + "…", track) > max_w:
        words.pop()
    while len(words) > 1 and words[-1].strip(",;:").lower() in STOPWORDS:
        words.pop()
    s = clean(words)
    while len(s) > 1 and _width(font, s + "…", track) > max_w:
        s = s[:-1]
    return s + "…"


def _wrap(font, text: str, max_w: float, max_lines: int = 2, track: float = 0) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = f"{cur} {w}" if cur else w
        if cur and _width(font, t, track) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        used = len(" ".join(lines[:max_lines - 1]).split()) if max_lines > 1 else 0
        lines = lines[:max_lines - 1] + [" ".join(words[used:]) + "…"]
    return [_fit(font, ln, max_w, track) for ln in lines]


# ---------- drawing ----------

@dataclass
class _Op:
    kind: str            # text | label | icon
    text: str
    font: object
    color: str           # ink | muted
    baseline: float
    track: float = 0
    right: float = 0


def _layout(board: Board, fonts: Fonts) -> list[_Op]:
    R = W - MARGIN * S
    mw = MAX_W * S
    ops: list[_Op] = []

    # top: weekday, date, weather
    asc = -fonts.day.getbbox(board.weekday, anchor="ls")[1]
    y = MARGIN * S + asc - 43 * S
    ops.append(_Op("text", board.weekday, fonts.day, "ink", y + 43 * S, right=R))
    y += 54.6 * S
    ops.append(_Op("text", board.date, fonts.date, "muted", y + 32 * S, right=R))
    y += 54.6 * S + 18 * S
    if board.weather:
        ops.append(_Op("text", board.weather, fonts.weather, "muted", y + 22 * S, right=R))
        ww = _width(fonts.weather, board.weather)
        if board.weather_icon:
            ops.append(_Op("icon", board.weather_icon, None, "muted", y + 22 * S - 8 * S, right=R - ww - 8 * S))

    # bottom-up: Later, Next, Now
    label_track = 3.6 * S
    blocks = []
    if board.now:
        blocks.append((board.now_label, board.now, fonts.now, 55.1, 44, -0.78 * S))
    if board.next:
        blocks.append((board.next_label, board.next, fonts.next, 46, 35, 0))

    later = list(board.later)
    if len(later) > LATER_MAX:
        later = later[:LATER_MAX - 1] + [("", f"+{len(board.later) - (LATER_MAX - 1)} more")]

    floor = H - MARGIN * S          # the lowest ink may go
    top = None
    if later:
        lh, gap = 30 * S, 4 * S
        last = later[-1][1]
        target = floor - fonts.body.getbbox(last, anchor="ls")[3]
        ly = target - (len(later) - 1) * (lh + gap) - 23 * S
        for i, (t, n) in enumerate(later):
            b = ly + i * (lh + gap) + 23 * S
            if not t:
                ops.append(_Op("text", n, fonts.more, "muted", b - 3 * S, right=R))
            else:
                ops.append(_Op("text", _fit(fonts.body, f"{t}  {n}", mw), fonts.body, "ink", b, right=R))
        top = ly - LABEL_GAP * S - 21.6 * S
        ops.append(_Op("label", "LATER", fonts.label, "muted", top + 16 * S, label_track, R + label_track))

    for label, item, font, lh, base, track in reversed(blocks):
        if not item.title and not item.when:  # a label on its own, like NOTHING ELSE TODAY
            text = label.upper()
            if top is None:
                lb = floor - fonts.label.getbbox(text, anchor="ls")[3]
            else:
                lb = top - GROUP_GAP * S - 21.6 * S + 16 * S
            ops.append(_Op("label", text, fonts.label, "muted", lb, label_track, R + label_track))
            top = lb - 16 * S
            continue
        lines = _wrap(font, item.title, mw, 2, track)
        if item.when:
            when = _fit(fonts.body, item.when, mw)
            if top is None:
                wb = floor - fonts.body.getbbox(when, anchor="ls")[3]
            else:
                wb = top - GROUP_GAP * S - 28.8 * S + 22 * S
            ops.append(_Op("text", when, fonts.body, "ink", wb, right=R))
            tt = wb - 22 * S - INNER_GAP * S - len(lines) * lh * S
        elif top is None:  # the title is the bottom line
            lb = floor - font.getbbox(lines[-1], anchor="ls")[3]
            tt = lb - (len(lines) - 1) * lh * S - base * S
        else:
            tt = top - GROUP_GAP * S - len(lines) * lh * S
        for i, ln in enumerate(lines):
            ops.append(_Op("text", ln, font, "ink", tt + i * lh * S + base * S, track, R))
        if label:
            top = tt - LABEL_GAP * S - 21.6 * S
            ops.append(_Op("label", label.upper(), fonts.label, "muted", top + 16 * S, label_track, R + label_track))
        else:
            top = tt
    return ops


def _left_edge(ops: list[_Op]) -> float:
    xs = []
    for o in ops:
        if o.kind == "icon":
            xs.append(o.right - ICON_BOX * S * 0.85)
        else:
            xs.append(o.right - _width(o.font, o.text, o.track))
    return min(xs) if xs else W - MARGIN * S


def _draw_text(d: ImageDraw.ImageDraw, o: _Op, fill) -> None:
    if not o.track:
        d.text((o.right, o.baseline), o.text, font=o.font, fill=fill, anchor="rs")
        return
    x0 = o.right - _width(o.font, o.text, o.track)
    for i, ch in enumerate(o.text):
        x = x0 + o.font.getlength(o.text[:i]) + o.track * i
        d.text((x, o.baseline), ch, font=o.font, fill=fill, anchor="ls")


_ICONS: dict = {}


def _icon(name: str):
    if name not in _ICONS:
        path = ICON_DIR / f"{name}.png"
        if not path.exists():
            path = ICON_DIR / "not-available.png"
        try:
            box = round(ICON_BOX * S)
            _ICONS[name] = Image.open(path).convert("RGBA").resize((box, box), Image.LANCZOS)
        except OSError:
            _ICONS[name] = None
    return _ICONS[name]


def _cover(img: Image.Image) -> Image.Image:
    r = max(W / img.width, H / img.height)
    iw, ih = round(img.width * r), round(img.height * r)
    img = img.convert("RGB").resize((iw, ih), Image.LANCZOS)
    x, y = (iw - W) // 2, (ih - H) // 2
    return img.crop((x, y, x + W, y + H))


def render(painting: Image.Image, colors: list[str], board: Board) -> Result:
    fonts = Fonts()
    base = _cover(painting)
    darkest, ink, muted = palette_colors(colors)

    ops = _layout(board, fonts)
    solid = max(0, _left_edge(ops) - BAND_PAD * S)
    x0 = max(0, solid - FADE * S)

    # blurred copy (blur at quarter size for speed, then scale back)
    small = base.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(18 * S / 4))
    blurred = small.resize((W, H), Image.BICUBIC)

    # brightest 5% of the band behind the text decides how dark it must be
    arr = np.asarray(small, dtype=np.float32)[:, int(solid / 4):]
    lin = np.where(arr / 255 <= 0.03928, arr / 255 / 12.92, ((arr / 255 + 0.055) / 1.055) ** 2.4)
    y = (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).ravel()
    flat = arr.reshape(-1, 3)
    p95 = tuple(int(v) for v in flat[np.argsort(y)[int(len(y) * 0.95)]]) if len(y) else (128, 128, 128)

    a = 0.0
    while a < SCRIM_MAX and (contrast(ink, mix(p95, darkest, a)) < INK_MIN
                             or contrast(muted, mix(p95, darkest, a)) < MUTED_MIN):
        a += 0.02
    bg = mix(p95, darkest, a)

    # tint, darker toward the bottom
    alpha_top, alpha_bot = a * 0.88, min(0.95, a * 1.08)
    grad = np.linspace(alpha_top, alpha_bot, H, dtype=np.float32)[:, None, None]
    band = np.asarray(blurred, dtype=np.float32) * (1 - grad) + np.array(darkest, np.float32) * grad

    # soft left edge
    stops = [(0, 0), (70, .15), (130, .45), (200, .8), (260, 1)]
    xs = np.arange(W, dtype=np.float32)
    px = [x0 + p / 260 * (solid - x0) for p, _ in stops]
    mask = np.interp(xs, px, [v for _, v in stops], left=0, right=1)[None, :, None]
    out = np.asarray(base, dtype=np.float32) * (1 - mask) + band * mask
    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")

    # text with a thin shadow down and to the right
    colors_ = {"ink": ink + (255,), "muted": muted + (255,)}
    text = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(text)
    for o in ops:
        fill = colors_[o.color]
        if o.kind == "icon":
            icon = _icon(o.text)
            if icon is not None:
                # one color, like the rest of the weather line: keep the icon's shape, use the soft text color
                tinted = Image.new("RGBA", icon.size, fill[:3] + (0,))
                tinted.putalpha(icon.getchannel("A"))
                icon = tinted
                # art is centred in its box with ~14% padding; line up its right edge and middle
                box = round(ICON_BOX * S)
                x = round(o.right - box * 0.86)
                text.alpha_composite(icon, (x, round(o.baseline - box / 2)))
        else:
            _draw_text(td, o, fill)
    shadow_col = mix(darkest, (0, 0, 0), 0.4)
    alpha = text.getchannel("A")
    sh = Image.new("RGBA", (W, H), shadow_col + (0,))
    sh.putalpha(alpha.point(lambda v: round(v * 0.55)))
    sh = sh.transform((W, H), Image.AFFINE, (1, 0, -1.5 * S, 0, 1, -1.5 * S)).filter(ImageFilter.GaussianBlur(1.5 * S / 2))
    img = img.convert("RGBA")
    img.alpha_composite(sh)
    img.alpha_composite(text)

    return Result(img.convert("RGB"), round(a, 2), round(contrast(ink, bg), 2), round(contrast(muted, bg), 2),
                  ink, muted, round((W - x0) / S))
