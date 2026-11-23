"""A dark Material 3 color scheme built from the KDE accent color.

Tones follow Material's dark scheme (tone = CIE L*). Hue comes from the accent; chroma follows Material's
"tonal spot" for colorful accents and stays low for greyish ones, so a grey accent gives a grey UI.
"""
from __future__ import annotations

import configparser
import json
import math
from pathlib import Path

KDEGLOBALS = Path.home() / ".config/kdeglobals"
FALLBACK = (61, 174, 233)      # Breeze blue, when no accent can be read


# --- sRGB <-> CIE Lab (D65) ---------------------------------------------------------------
_WHITE = (0.95047, 1.0, 1.08883)


def _lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return c * 255


def _f(t: float) -> float:
    return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116


def _finv(t: float) -> float:
    return t ** 3 if t ** 3 > 216 / 24389 else (116 * t - 16) / (24389 / 27)


def rgb_to_lch(rgb) -> tuple[float, float, float]:
    r, g, b = (_lin(c) for c in rgb)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b
    fx, fy, fz = _f(x / _WHITE[0]), _f(y / _WHITE[1]), _f(z / _WHITE[2])
    L, a, bb = 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def _lch_to_rgb_raw(L, C, H):
    a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    fy = (L + 16) / 116
    x, y, z = (_finv(fy + a / 500) * _WHITE[0], _finv(fy) * _WHITE[1], _finv(fy - b / 200) * _WHITE[2])
    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    bl = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return r, g, bl


def tone(H: float, C: float, L: float) -> str:
    """The color at lightness L with hue H, reducing chroma until it fits in sRGB. Returns #AARRGGBB."""
    lo, hi = 0.0, C
    best = _lch_to_rgb_raw(L, 0, H)
    if all(-1e-6 <= v <= 1 + 1e-6 for v in _lch_to_rgb_raw(L, C, H)):
        best = _lch_to_rgb_raw(L, C, H)
    else:
        for _ in range(20):
            mid = (lo + hi) / 2
            rgb = _lch_to_rgb_raw(L, mid, H)
            if all(-1e-6 <= v <= 1 + 1e-6 for v in rgb):
                lo, best = mid, rgb
            else:
                hi = mid
    r, g, b = (max(0, min(255, round(_gam(max(0.0, min(1.0, v)))))) for v in best)
    return f"#ff{r:02x}{g:02x}{b:02x}"


# --- scheme ---------------------------------------------------------------------------------
def dark_scheme(accent) -> dict[str, str]:
    _, c, h = rgb_to_lch(accent)
    vivid = min(1.0, c / 20)            # 0 for a grey accent, 1 from a clearly colored one up
    p = (h, 6 + 42 * vivid)             # primary
    s = (h, 4 + 14 * vivid)             # secondary
    t = ((h + 60) % 360, 4 + 26 * vivid)  # tertiary
    n = (h, 2 + 3 * vivid)              # neutral
    nv = (h, 3 + 5 * vivid)             # neutral variant
    e = (30.0, 70.0)                    # error

    def at(pal, L):
        return tone(pal[0], pal[1], L)

    return {
        "primary": at(p, 80), "onPrimary": at(p, 20), "primaryContainer": at(p, 30),
        "onPrimaryContainer": at(p, 90), "inversePrimary": at(p, 40),
        "secondary": at(s, 80), "onSecondary": at(s, 20), "secondaryContainer": at(s, 30),
        "onSecondaryContainer": at(s, 90),
        "tertiary": at(t, 80), "onTertiary": at(t, 20), "tertiaryContainer": at(t, 30),
        "onTertiaryContainer": at(t, 90),
        "error": at(e, 80), "onError": at(e, 20), "errorContainer": at(e, 30), "onErrorContainer": at(e, 90),
        "surface": at(n, 6), "onSurface": at(n, 90), "onSurfaceVariant": at(nv, 80),
        "surfaceContainerLowest": at(n, 4), "surfaceContainerLow": at(n, 10), "surfaceContainer": at(n, 12),
        "surfaceContainerHigh": at(n, 17), "surfaceContainerHighest": at(n, 22),
        "inverseSurface": at(n, 90), "onInverseSurface": at(n, 20),
        "outline": at(nv, 60), "outlineVariant": at(nv, 30),
    }


def kde_accent() -> tuple[int, int, int] | None:
    """KDE's accent color from kdeglobals: [General] AccentColor, else the selection color."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(KDEGLOBALS, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    for section, key in (("General", "AccentColor"), ("Colors:Selection", "BackgroundNormal")):
        raw = cp.get(section, key, fallback="")
        try:
            rgb = tuple(int(v) for v in raw.split(",")[:3])
        except ValueError:
            continue
        if len(rgb) == 3:
            return rgb
    return None


def scheme_json(fallback=None) -> str:
    return json.dumps(dark_scheme(kde_accent() or fallback or FALLBACK))


if __name__ == "__main__":
    print(kde_accent())
    print(json.dumps(dark_scheme(kde_accent() or FALLBACK), indent=1))
