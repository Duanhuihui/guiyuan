"""CJK 字体探测：优先 macOS 自带字体，其次常见 Linux 字体。"""

import os

import pygame

NAMES = (
    "pingfangsc",
    "pingfang sc",
    "pingfang",
    "hiraginosansgb",
    "stheitimedium",
    "stheiti",
    "heitisc",
    "arialunicodems",
    "notosanscjksc",
    "notosanscjk",
    "wenquanyimicrohei",
    "droidsansfallback",
)

PATHS = (
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
)

_cache = {}


def _has_cjk(path):
    try:
        f = pygame.font.Font(path, 24)
        m = f.metrics("剑掌印")
        return all(x is not None for x in m)
    except Exception:
        return False


def find_font_path():
    if "path" in _cache:
        return _cache["path"]
    found = None
    for p in PATHS:
        if os.path.exists(p) and _has_cjk(p):
            found = p
            break
    if found is None:
        for n in NAMES:
            p = pygame.font.match_font(n)
            if p and _has_cjk(p):
                found = p
                break
    _cache["path"] = found
    return found


def get(size):
    key = ("f", size)
    if key not in _cache:
        path = find_font_path()
        _cache[key] = pygame.font.Font(path, size)
    return _cache[key]
