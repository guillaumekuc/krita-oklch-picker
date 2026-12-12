"""OKLab / OKLCH <-> sRGB, pure Python (Krita ships no numpy).

Matrices from Bjorn Ottosson, "A perceptual color space for image processing",
2020-12-23, https://bottosson.github.io/posts/oklab/
"""
import math

C_MAX = 0.33          # chroma axis of the picker; sRGB peaks near 0.32
EPS = 1e-7            # gamut tolerance on 0..1 channels (rounding only)


def _cbrt(x):
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * c ** (1.0 / 2.4) - 0.055


def linear_srgb_to_oklab(r, g, b):
    l_ = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def oklab_to_linear_srgb(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (+4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def oklch_to_linear(L, C, h):
    rad = math.radians(h)
    return oklab_to_linear_srgb(L, C * math.cos(rad), C * math.sin(rad))


def in_gamut(rgb):
    return all(-EPS <= c <= 1 + EPS for c in rgb)


def oklch_to_srgb(L, C, h):
    """sRGB 0..1, clamped. Check in_gamut(oklch_to_linear(...)) first if it matters."""
    return tuple(min(1.0, max(0.0, linear_to_srgb(min(1.0, max(0.0, c)))))
                 for c in oklch_to_linear(L, C, h))


def srgb_to_oklch(r, g, b, hue_if_grey=0.0):
    """r, g, b in 0..1 -> (L, C, h in degrees). Greys keep hue_if_grey."""
    L, a, bb = linear_srgb_to_oklab(srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b))
    C = math.hypot(a, bb)
    h = math.degrees(math.atan2(bb, a)) % 360.0 if C > 2e-4 else hue_if_grey
    return L, C, h


def max_chroma(L, h, steps=16):
    """Largest chroma inside sRGB at this lightness and hue (binary search)."""
    if L <= 0.0 or L >= 1.0:
        return 0.0
    lo, hi = 0.0, C_MAX
    if in_gamut(oklch_to_linear(L, hi, h)):
        return hi
    for _ in range(steps):
        mid = (lo + hi) / 2
        if in_gamut(oklch_to_linear(L, mid, h)):
            lo = mid
        else:
            hi = mid
    return lo


def cusp(h, iterations=32):
    """(L, C) of the most chromatic sRGB color at this hue (golden-section search on L)."""
    g = (math.sqrt(5) - 1) / 2
    lo, hi = 0.0, 1.0
    a, b = hi - g * (hi - lo), lo + g * (hi - lo)
    fa, fb = max_chroma(a, h), max_chroma(b, h)
    for _ in range(iterations):
        if fa < fb:
            lo, a, fa = a, b, fb
            b = lo + g * (hi - lo)
            fb = max_chroma(b, h)
        else:
            hi, b, fb = b, a, fa
            a = hi - g * (hi - lo)
            fa = max_chroma(a, h)
    L = (lo + hi) / 2
    return L, max_chroma(L, h)


def to_hex(rgb):
    return "#" + "".join("%02x" % round(c * 255) for c in rgb)


def css_oklch(L, C, h):
    return "oklch(%.1f%% %.3f %.1f)" % (L * 100, C, h)


def parse(text, hue_if_grey=0.0):
    """'#rrggbb', 'rrggbb' or 'oklch(L% C h)' / 'oklch(L C h)' -> (L, C, h) or None."""
    t = text.strip().lower()
    if t.startswith("oklch(") and t.endswith(")"):
        parts = t[6:-1].replace(",", " ").replace("/", " ").split()
        if len(parts) < 3:
            return None
        try:
            L = float(parts[0].rstrip("%")) / (100 if parts[0].endswith("%") else 1)
            return max(0.0, min(1.0, L)), max(0.0, float(parts[1])), float(parts[2].rstrip("deg")) % 360
        except ValueError:
            return None
    t = t.lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if len(t) == 6:
        try:
            r, g, b = (int(t[i:i + 2], 16) / 255 for i in (0, 2, 4))
        except ValueError:
            return None
        return srgb_to_oklch(r, g, b, hue_if_grey)
    return None
