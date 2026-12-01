"""新国风暗调水墨青金：纯程序化 pygame 美术。

InkBackdrop / draw_cultivator / draw_boss / PortraitCutIn / VfxHelpers / InkParticles。
重型表面一律缓存；每帧只做少量多边形与加色混合。界面不含任何说明性文案，仅有招式名与印文。
"""

import math
import random

import pygame

from . import fonts

# ------------------------------------------------------------------ palette
INK_SKY = (12, 16, 22)
MIST_SLATE = (26, 36, 46)
CYAN = (92, 225, 198)
GOLD = (232, 196, 104)
CINNABAR = (217, 78, 65)
JADE_WATER = (79, 163, 209)
EMBER = (232, 111, 58)
THUNDER = (182, 140, 255)
OFFWHITE = (236, 230, 216)

ROBE_DARK = (18, 26, 34)
ROBE_MID = (30, 44, 56)
SLEEVE = (50, 70, 88)
SKIN = (216, 205, 185)
INK_BLACK = (6, 9, 13)

TAU = math.tau

# ------------------------------------------------------------------ helpers
_layers = {}
_glows = {}
_glyphs = {}


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def ease_out(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return tuple(int(lerp(a[i], b[i], t)) for i in range(3))


def shade(c, k):
    return tuple(int(clamp(v * k, 0, 255)) for v in c[:3])


def _layer(tag, w, h, alpha=True):
    key = (tag, w, h, alpha)
    s = _layers.get(key)
    if s is None:
        s = pygame.Surface((w, h), pygame.SRCALPHA) if alpha else pygame.Surface((w, h))
        _layers[key] = s
    s.fill((0, 0, 0, 0) if alpha else (0, 0, 0))
    return s


def glow(radius, color):
    key = (int(radius), tuple(color))
    s = _glows.get(key)
    if s is None:
        r = max(2, int(radius))
        s = pygame.Surface((r * 2, r * 2))
        for rr in range(r, 0, -2):
            k = (1 - rr / r) ** 2
            pygame.draw.circle(s, tuple(int(c * k) for c in color), (r, r), rr)
        _glows[key] = s
    return s


def add_glow(surface, pos, radius, color, k=1.0):
    if k <= 0.01:
        return
    r = max(4, int(radius))
    g = glow(r, color if k >= 0.99 else shade(color, k))
    surface.blit(g, (int(pos[0]) - r, int(pos[1]) - r), special_flags=pygame.BLEND_RGB_ADD)


def _glyph(ch, size, color):
    key = (ch, size, tuple(color))
    s = _glyphs.get(key)
    if s is None:
        if not pygame.font.get_init():
            pygame.font.init()
        s = fonts.get(size).render(ch, True, color)
        _glyphs[key] = s
    return s


def _taper(pts, wf):
    """沿折线生成宽度渐变的多边形点列；wf(u) 为 0..1 位置上的半宽。"""
    n = len(pts)
    left, right = [], []
    for i, (px, py) in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        w = wf(i / max(1, n - 1))
        left.append((px + nx * w, py + ny * w))
        right.append((px - nx * w, py - ny * w))
    return left + right[::-1]


def _smooth(pts, iters=2, closed=True):
    for _ in range(iters):
        out = []
        n = len(pts)
        for i in range(n if closed else n - 1):
            a, b = pts[i], pts[(i + 1) % n]
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        pts = out if closed else [pts[0]] + out + [pts[-1]]
    return pts


def _stroke(surf, color, pts, wf):
    if len(pts) >= 2:
        pygame.draw.polygon(surf, color, _taper(pts, wf))


def _limb(surf, color, a, b, wa, wb):
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d, dx / d
    pygame.draw.polygon(
        surf, color,
        [(a[0] + nx * wa, a[1] + ny * wa), (b[0] + nx * wb, b[1] + ny * wb),
         (b[0] - nx * wb, b[1] - ny * wb), (a[0] - nx * wa, a[1] - ny * wa)],
    )
    pygame.draw.circle(surf, color, (int(a[0]), int(a[1])), max(1, int(wa)))
    pygame.draw.circle(surf, color, (int(b[0]), int(b[1])), max(1, int(wb)))


def _ik(a, b, l1, l2, bend):
    dx, dy = b[0] - a[0], b[1] - a[1]
    dist = math.hypot(dx, dy) or 1e-3
    d = min(dist, l1 + l2 - 0.01)
    ux, uy = dx / dist, dy / dist
    aa = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, l1 * l1 - aa * aa))
    return (a[0] + ux * aa + bend * h * uy, a[1] + uy * aa - bend * h * ux)


def _ellipse_pts(cx, cy, rx, ry, n=40, a0=0.0, a1=TAU):
    return [(cx + math.cos(lerp(a0, a1, i / n)) * rx, cy + math.sin(lerp(a0, a1, i / n)) * ry) for i in range(n + 1)]


def _vgrad(w, h, top, bottom):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    for yy in range(h):
        k = yy / max(1, h - 1)
        c = tuple(int(lerp(top[i], bottom[i], k)) for i in range(len(top)))
        if len(c) == 3:
            c = c + (255,)
        pygame.draw.line(s, c, (0, yy), (w, yy))
    return s


# ------------------------------------------------------------------ backdrop
class InkBackdrop:
    """视差水墨远山 + 流动薄雾 + 星宿八卦圈 + 暗石演武台。

    draw(surface, cam_x=0.0, t=0.0)：cam_x 为相机世界横坐标，t 为秒。
    """

    FACTORS = (0.06, 0.12, 0.22, 0.38)

    def __init__(self, width, height, ground=520, seed=11):
        self.w, self.h, self.ground = int(width), int(height), int(ground)
        rnd = random.Random(seed)
        self.sky = self._make_sky()
        self.moon = self._make_moon()
        self.bagua = self._make_bagua()
        self.stars = [(rnd.random() * self.w, rnd.random() * self.ground * 0.55, rnd.random()) for _ in range(70)]
        self.constellations = self._make_constellations(rnd)
        self.layers = [self._make_mountains(i, rnd) for i in range(4)]
        self.mists = [self._make_mist(i, rnd) for i in range(3)]
        self.stone = self._make_stone(rnd)
        self.stone_top = self.ground
        self._bagua_cache = (None, None)

    # -- construction
    def _make_sky(self):
        s = _vgrad(self.w, self.ground + 40, INK_SKY, MIST_SLATE)
        return s

    def _make_moon(self):
        r = 54
        s = pygame.Surface((r * 6, r * 6), pygame.SRCALPHA)
        c = (r * 3, r * 3)
        for rr in range(r * 3, r, -3):
            a = int(34 * (1 - (rr - r) / (r * 2)) ** 2)
            pygame.draw.circle(s, GOLD + (a,), c, rr)
        pygame.draw.circle(s, shade(OFFWHITE, 0.92) + (170,), c, r)
        for dx, dy, rr in ((-14, -10, 14), (16, 12, 18), (-4, 22, 9), (20, -20, 8)):
            pygame.draw.circle(s, mix(OFFWHITE, MIST_SLATE, 0.3) + (90,), (c[0] + dx, c[1] + dy), rr)
        pygame.draw.circle(s, shade(GOLD, 1.0) + (110,), c, r, 2)
        return s

    def _make_bagua(self):
        size = 380
        s = pygame.Surface((size, size), pygame.SRCALPHA)
        c = size // 2
        gold = GOLD + (92,)
        cyan = CYAN + (60,)
        pygame.draw.circle(s, gold, (c, c), 178, 2)
        pygame.draw.circle(s, cyan, (c, c), 150, 1)
        pygame.draw.circle(s, gold, (c, c), 96, 1)
        pygame.draw.circle(s, cyan, (c, c), 46, 1)
        for i in range(8):
            ang = i * TAU / 8
            for ring, broken in zip((140, 128, 116), ((0, 1, 0), (1, 1, 1), (1, 0, 1))):
                if broken[i % 3] and i % 2 == 0:
                    pygame.draw.arc(s, gold, pygame.Rect(c - ring, c - ring, ring * 2, ring * 2), -ang - 0.17, -ang + 0.17, 3)
                else:
                    pygame.draw.arc(s, gold, pygame.Rect(c - ring, c - ring, ring * 2, ring * 2), -ang - 0.17, -ang - 0.03, 3)
                    pygame.draw.arc(s, gold, pygame.Rect(c - ring, c - ring, ring * 2, ring * 2), -ang + 0.03, -ang + 0.17, 3)
            pygame.draw.line(s, cyan, (c + math.cos(ang) * 46, c + math.sin(ang) * 46),
                             (c + math.cos(ang) * 96, c + math.sin(ang) * 96), 1)
        for i in range(12):
            ang = i * TAU / 12 + 0.26
            pygame.draw.circle(s, gold, (int(c + math.cos(ang) * 170), int(c + math.sin(ang) * 170)), 3)
        return s

    def _make_constellations(self, rnd):
        out = []
        for _ in range(4):
            cx = rnd.uniform(0.1, 0.9) * self.w
            cy = rnd.uniform(0.05, 0.3) * self.ground
            pts = [(cx + rnd.uniform(-90, 90), cy + rnd.uniform(-40, 40)) for _ in range(rnd.randint(4, 6))]
            pts.sort()
            out.append(pts)
        return out

    def _make_mountains(self, i, rnd):
        L = self.w * 2
        top_y = (0.26, 0.36, 0.50, 0.64)[i]
        amp = (190, 165, 125, 90)[i]
        hl = int(self.ground * (1 - top_y)) + 40
        color = ((50, 70, 86), (38, 55, 70), (27, 40, 52), (17, 26, 34))[i]
        fog = MIST_SLATE
        ks = [(rnd.randint(1, 3) * 2 + j * 3 + 1, rnd.uniform(0.25, 1.0) / (1 + 0.35 * j), rnd.uniform(0, TAU)) for j in range(5)]
        ks += [(rnd.randint(18, 40), 0.045, rnd.uniform(0, TAU)) for _ in range(3)]
        norm = sum(a for _, a, _ in ks)
        pts = []
        for xx in range(0, L + 8, 8):
            v = sum(a * math.sin(TAU * k * xx / L + ph) for k, a, ph in ks) / norm
            v = max(-1.0, min(1.0, v * 1.5))
            h = (0.55 + 0.5 * v) * amp + 12 + (1 - i * 0.2) * 24
            pts.append((xx, hl - 40 - h))
        mask = pygame.Surface((L, hl), pygame.SRCALPHA)
        pygame.draw.polygon(mask, (255, 255, 255, 255), pts + [(L, hl), (0, hl)])
        grad = _vgrad(1, hl, color + (255,), mix(color, fog, 0.8) + (255,))
        grad = pygame.transform.scale(grad, (L, hl))
        mask.blit(grad, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        edge = mix(color, JADE_WATER, 0.35)
        pygame.draw.lines(mask, edge + (150,), False, pts, 1)
        if i >= 1:
            for _ in range(3):
                k = rnd.randrange(len(pts))
                self._pagoda(mask, pts[k][0], pts[k][1] + 2, 14 + i * 5, shade(color, 0.7))
        if i == 3:
            for _ in range(26):
                k = rnd.randrange(len(pts))
                self._pine(mask, pts[k][0], pts[k][1] + 4, rnd.randint(18, 34), shade(color, 0.75))
        mist = _vgrad(1, hl, (0, 0, 0, 0), fog + (70 - i * 14,))
        mist = pygame.transform.scale(mist, (L, hl))
        mask.blit(mist, (0, 0))
        return mask, L, hl

    @staticmethod
    def _pagoda(s, x, y, size, color):
        w = size * 0.7
        for k in range(4):
            yy = y - k * size * 0.62
            rw = w * (1.0 - k * 0.14) + size * 0.5
            pygame.draw.rect(s, color, pygame.Rect(x - w * 0.5 * (1 - k * 0.14), yy - size * 0.5, w * (1 - k * 0.14), size * 0.5))
            pygame.draw.polygon(s, color, [(x - rw - 3, yy - size * 0.52), (x - rw * 0.55, yy - size * 0.5), (x + rw * 0.55, yy - size * 0.5), (x + rw + 3, yy - size * 0.52),
                                           (x + rw * 0.45, yy - size * 0.72), (x - rw * 0.45, yy - size * 0.72)])
        pygame.draw.line(s, color, (x, y - size * 2.7), (x, y - size * 3.3), 2)

    @staticmethod
    def _pine(s, x, y, h, color):
        pygame.draw.line(s, color, (x, y), (x + 2, y - h), 2)
        for k in range(3):
            cy = y - h * (0.45 + k * 0.22)
            rw = h * (0.34 - k * 0.05)
            pygame.draw.ellipse(s, color, pygame.Rect(x - rw + (k % 2) * 4, cy - rw * 0.32, rw * 2, rw * 0.64))

    def _make_mist(self, i, rnd):
        L = self.w * 2
        h = 150
        small = pygame.Surface((L // 2, h // 2), pygame.SRCALPHA)
        for _ in range(26):
            cx = rnd.uniform(0, L / 2)
            cy = rnd.uniform(0.3, 0.7) * h / 2
            rw = rnd.uniform(60, 190)
            rh = rnd.uniform(5, 13)
            for off in (-L // 2, 0, L // 2):
                for k in range(6):
                    u = 1 - k / 6
                    pygame.draw.ellipse(small, (190, 205, 215, 4), pygame.Rect(cx + off - rw * u, cy - rh * u, rw * 2 * u, rh * 2 * u))
        big = pygame.transform.smoothscale(small, (L, h))
        return big, L, h

    def _make_stone(self, rnd):
        tile = 512
        th = self.h - self.ground
        s = pygame.Surface((tile, th), pygame.SRCALPHA)
        base = pygame.transform.scale(_vgrad(1, th, (40, 50, 60, 255), (11, 15, 20, 255)), (tile, th))
        s.blit(base, (0, 0))
        row_h = 48
        for r in range(th // row_h + 1):
            y0 = 22 + r * row_h
            off = 64 if r % 2 else 0
            for cx in range(-1, tile // 128 + 1):
                x0 = cx * 128 + off
                tone = rnd.uniform(0.82, 1.1)
                rect = pygame.Rect(x0 + 2, y0 + 2, 124, row_h - 4)
                col = tuple(int(c * tone) for c in (32, 42, 52))
                fade = 1 - min(1, r / 6.0) * 0.55
                pygame.draw.rect(s, shade(col, fade), rect, border_radius=4)
                pygame.draw.line(s, shade((70, 90, 104), fade), rect.topleft, rect.topright, 1)
                if rnd.random() < 0.3:
                    sx = rect.x + rnd.randint(10, 100)
                    pts = [(sx, rect.y + 4)]
                    for _ in range(4):
                        pts.append((pts[-1][0] + rnd.randint(-8, 8), pts[-1][1] + rnd.randint(6, 12)))
                    pygame.draw.lines(s, (10, 14, 18, 255), False, pts, 1)
        pygame.draw.rect(s, (52, 66, 78, 255), pygame.Rect(0, 0, tile, 20))
        pygame.draw.rect(s, (66, 82, 96, 255), pygame.Rect(0, 0, tile, 4))
        pygame.draw.line(s, CYAN + (255,), (0, 20), (tile, 20), 1)
        for gx in range(32, tile, 128):
            pygame.draw.line(s, shade(CYAN, 0.45) + (255,), (gx, 8), (gx + 40, 8), 1)
        return s

    # -- draw
    def draw(self, surface, cam_x=0.0, t=0.0):
        g = self.ground
        surface.blit(self.sky, (0, 0))
        mr = self.moon.get_rect(center=(int(self.w * 0.24), 150))
        surface.blit(self.moon, mr)
        self._draw_bagua(surface, t)
        for k, (sx, sy, ph) in enumerate(self.stars):
            tw = 0.5 + 0.5 * math.sin(t * (0.8 + ph * 1.6) + ph * 20)
            c = mix((70, 84, 96), OFFWHITE, tw * 0.75)
            if ph > 0.85:
                c = mix(c, GOLD, 0.5)
            surface.set_at((int(sx), int(sy)), c)
            if ph > 0.7:
                surface.set_at((int(sx) + 1, int(sy)), shade(c, 0.6))
        for pts in self.constellations:
            for a, b in zip(pts, pts[1:]):
                pygame.draw.aaline(surface, (46, 70, 84), a, b)
            for p in pts:
                pygame.draw.circle(surface, GOLD, (int(p[0]), int(p[1])), 2)
                add_glow(surface, p, 10, (60, 52, 26))
        for i, (img, L, hl) in enumerate(self.layers):
            off = -((cam_x * self.FACTORS[i]) % L)
            y = g - hl + 14 + i * 6
            surface.blit(img, (off, y))
            surface.blit(img, (off + L, y))
            if i < len(self.mists):
                mimg, ML, mh = self.mists[i]
                drift = (t * (7 + i * 5) + cam_x * (self.FACTORS[i] + 0.04)) % ML
                my = g - hl * 0.55 + i * 38 - 20
                surface.blit(mimg, (-drift, my))
                surface.blit(mimg, (-drift + ML, my))
        mimg, ML, mh = self.mists[0]
        drift = (t * 22 + cam_x * 0.55) % ML
        surface.blit(mimg, (-drift, g - 90))
        surface.blit(mimg, (-drift + ML, g - 90))
        tile = self.stone.get_width()
        off = -(cam_x % tile)
        xx = off
        while xx < self.w:
            surface.blit(self.stone, (xx, g))
            xx += tile
        add_glow(surface, (self.w // 2, g + 18), 260, (8, 24, 22), 1.0)

    def _draw_bagua(self, surface, t):
        ang = (t * 2.0) % 360
        key = int(ang * 2)
        if self._bagua_cache[0] != key:
            rot = pygame.transform.rotate(self.bagua, -ang)
            self._bagua_cache = (key, rot)
        rot = self._bagua_cache[1]
        surface.blit(rot, rot.get_rect(center=(int(self.w * 0.72), 200)))


# ------------------------------------------------------------------ cultivator
def _pose(state, t):
    s = math.sin
    p = {
        "hip": (0, -54), "chest": (1, -92), "head": (2, -113), "ff": (13, 0), "fb": (-12, 0),
        "hf": (20, -70), "hb": (-10, -62), "sword": None, "flow": 0.3, "stream": 0.5, "hem": -24,
        "eyes": "open", "kick": 0.0, "seal": False, "point": False, "kneef": 1,
    }
    if state == "idle":
        b = s(t * 2.2)
        p.update(hip=(0, -54 + b * 0.8), chest=(1, -92 + b * 1.4), head=(2, -113 + b * 1.6),
                 hf=(19, -68 + b * 1.2), hb=(-9, -62 + b))
    elif state == "run":
        ph = t * 11.0
        bob = -abs(s(ph)) * 3.5
        p.update(
            hip=(5, -52 + bob), chest=(11, -90 + bob), head=(14, -110 + bob),
            ff=(6 + s(ph) * 26, -max(0, math.cos(ph)) * 18),
            fb=(6 + s(ph + math.pi) * 26, -max(0, math.cos(ph + math.pi)) * 18),
            hf=(14 + s(ph + math.pi) * 18, -76 + bob + math.cos(ph) * 3),
            hb=(2 + s(ph) * 16, -72 + bob), flow=0.9, stream=1.1, hem=-22,
        )
    elif state == "jump":
        p.update(hip=(1, -60), chest=(5, -98), head=(8, -118), ff=(18, -22), fb=(-6, -12),
                 hf=(26, -112), hb=(-18, -98), flow=1.3, stream=0.9, hem=-34, kneef=1)
    elif state == "weaving":
        sway = s(t * 5.0)
        p.update(hip=(0, -46), chest=(0, -83), head=(1, -104), ff=(27, 0), fb=(-27, 0),
                 hf=(17 + sway * 1.5, -80 + math.cos(t * 5.0) * 1.5), hb=(15, -76 + sway), flow=0.5, stream=0.7,
                 hem=-20, seal=True, eyes="closed")
    elif state == "attack":
        u = clamp(t / 0.28)
        e = ease_out(u)
        p.update(hip=(lerp(0, 9, e), -47), chest=(lerp(0, 20, e), -81), head=(lerp(2, 26, e), -100),
                 ff=(lerp(14, 36, e), 0), fb=(lerp(-12, -26, e), 0),
                 hf=(lerp(6, 56, e), lerp(-104, -82, e)), hb=(-8, -72), flow=1.1, stream=1.2, hem=-22,
                 sword=lerp(-1.9, 0.18, e))
    elif state == "cast_windup":
        w = s(t * 9.0)
        p.update(hip=(0, -52), chest=(-2, -90), head=(-3, -110), ff=(17, 0), fb=(-17, 0),
                 hf=(22, -140 + w * 2), hb=(-24, -80), flow=1.8, stream=1.4, hem=-30, point=True)
    elif state == "hurt":
        sh = s(t * 40) * 1.5
        p.update(hip=(-8 + sh, -52), chest=(-18 + sh, -88), head=(-26 + sh, -104), ff=(6, 0), fb=(-22, 0),
                 hf=(14, -92), hb=(-38, -96), flow=1.0, stream=0.2, hem=-22, eyes="closed")
    return p


def draw_cultivator(surface, x, y, facing=1, state="idle", t=0.0, seal_count=0, armor_ratio=0.0,
                    has_water_shield=False, has_domain=False):
    """(x, y) 为脚底中心。state: idle/run/jump/weaving/attack/cast_windup/hurt。
    t: 秒；attack/cast_windup/hurt 以进入该状态后的时间驱动，其余循环。"""
    f = 1 if facing >= 0 else -1
    pose = _pose(state, t)

    def X(px, py):
        return (x + f * px, y + py)

    def poly(color, pts, outline=None, width=1):
        wp = [X(*p) for p in pts]
        pygame.draw.polygon(surface, color, wp)
        if outline:
            pygame.draw.aalines(surface, outline, True, wp)

    def seg(color, a, b, wa, wb):
        _limb(surface, color, X(*a), X(*b), wa, wb)

    hip, chest, head = pose["hip"], pose["chest"], pose["head"]
    flow, stream = pose["flow"], pose["stream"]

    if has_domain:
        _domain_ring(surface, x, y, t)

    pygame.draw.ellipse(surface, (5, 8, 11), pygame.Rect(x - 34, y - 5, 68, 10))

    # ribbons (behind)
    for k, (col, off, ln) in enumerate(((CINNABAR, (-3, -86), 9), (OFFWHITE, (-4, -62), 7), (CYAN, (-2, -70), 8))):
        base = (chest[0] + off[0], off[1] + (chest[1] + 92)) if k == 0 else (hip[0] + off[0], hip[1] + (off[1] + 54))
        pts = []
        for i in range(ln):
            u = i / (ln - 1)
            wx = base[0] - u * (18 + 22 * stream) - i * 2.0
            wy = base[1] + math.sin(t * (4.2 + k) - i * 0.8 + k) * (3 + i * 1.5 * stream) + u * (4 + 10 * (1 - stream * 0.6))
            pts.append(X(wx, wy))
        _stroke(surface, col, pts, lambda u, k=k: (3.2 - k * 0.7) * (1 - u * 0.85) + 0.4)
    hair = []
    hb0 = (head[0] - 6, head[1] - 4)
    for i in range(10):
        u = i / 9
        hair.append(X(hb0[0] - u * (20 + 24 * stream), hb0[1] + 4 + u * 20 + math.sin(t * 5 - i * 0.7) * (2 + i * 1.3 * stream)))
    _stroke(surface, INK_BLACK, hair, lambda u: 4.2 * (1 - u * 0.9) + 0.3)

    # legs
    legs = []
    for foot, shade_k in ((pose["fb"], 0.8), (pose["ff"], 1.0)):
        knee = _ik(hip, foot, 28, 30, 1)
        legs.append((hip, knee, foot, shade_k))

    def draw_leg(leg):
        h0, k0, f0, sk = leg
        seg(shade(ROBE_DARK, sk * 1.1), (h0[0], h0[1] + 2), k0, 6.5, 5.2)
        seg(shade(ROBE_MID, 0.75 * sk), k0, f0, 5.0, 4.0)
        fx, fy = f0
        poly(INK_BLACK, [(fx - 5, fy - 4), (fx + 11, fy - 3), (fx + 12, fy + 1), (fx - 6, fy + 1)])
        pygame.draw.aaline(surface, OFFWHITE, X(fx - 5, fy - 9), X(fx + 5, fy - 9))

    draw_leg(legs[0])

    # back arm
    sh_b = (chest[0] - 3, chest[1] - 2)
    el_b = _ik(sh_b, pose["hb"], 22, 22, -1)
    seg(shade(SLEEVE, 0.7), sh_b, el_b, 5.5, 6.5)
    seg(shade(SLEEVE, 0.7), el_b, pose["hb"], 6.5, 8.0)
    hbx, hby = pose["hb"]
    poly(shade(SLEEVE, 0.6), [(hbx - 8, hby + 2), (hbx + 9, hby + 2), (hbx + 4, hby + 28 + math.sin(t * 3) * 2), (hbx - 9, hby + 24)])

    # scabbard on back
    sc0, sc1 = (chest[0] - 17, hip[1] + 12), (chest[0] + 11, chest[1] - 28)
    seg((22, 26, 32), sc0, sc1, 3.8, 3.8)
    seg(GOLD, (lerp(sc0[0], sc1[0], 0.62), lerp(sc0[1], sc1[1], 0.62)), (lerp(sc0[0], sc1[0], 0.7), lerp(sc0[1], sc1[1], 0.7)), 4.4, 4.4)
    seg(GOLD, sc0, (sc0[0] + 3, sc0[1] - 6), 4.2, 4.2)
    hl = (sc1[0] + 2, sc1[1] - 6)
    seg(OFFWHITE if pose["sword"] is None else (60, 70, 80), sc1, (hl[0] + 2, hl[1] - 9), 2.6, 2.6)
    cyan_tassel = [X(hl[0] + 2 + math.sin(t * 5 + i) * 1.5 * i * 0.3, hl[1] - 9 + i * 4) for i in range(5)]
    pygame.draw.lines(surface, CYAN, False, cyan_tassel, 2)

    # robe: back cloak + torso + skirt
    lean = chest[0] - hip[0]
    hem = pose["hem"]
    w = 16 + 5 * flow
    back = [(chest[0] - 10, chest[1] - 4)]
    for i in range(8):
        u = i / 7
        back.append((lerp(hip[0] - 13 - w * 0.4, hip[0] + 6, u) - flow * 4 * (1 - u), hem + 2 + math.sin(t * 4 - i * 0.9) * (3 + 3 * flow) + (1 - u) * 6))
    back.append((hip[0] + 6, hip[1]))
    poly(shade(ROBE_DARK, 0.85), back)
    torso = [(chest[0] - 9, chest[1] - 3), (chest[0] + 10, chest[1] - 3), (hip[0] + 9, hip[1] - 4),
             (hip[0] + w, hem - 1)]
    for i in range(9):
        u = i / 8
        torso.append((lerp(hip[0] + w, hip[0] - w - 2, u), hem + math.sin(t * 3.4 + i * 1.2) * (2 + 2.5 * flow) + 2 * math.sin(i * 0.9)))
    torso.append((hip[0] - 9, hip[1] - 4))
    poly(ROBE_DARK, torso)
    pygame.draw.aalines(surface, shade(OFFWHITE, 0.85), False, [X(*p) for p in torso[3:3 + 10]])
    # front panel + collar + sash
    panel = [(chest[0] + 4, chest[1] - 2), (chest[0] + 12, chest[1] - 3), (hip[0] + 13, hem - 2), (hip[0] + 2, hem + 2 + math.sin(t * 3) * 2)]
    poly(ROBE_MID, panel)
    pygame.draw.aaline(surface, OFFWHITE, X(chest[0] - 7, chest[1] - 3), X(hip[0] + 2, hip[1] - 6))
    pygame.draw.aaline(surface, OFFWHITE, X(chest[0] + 8, chest[1] - 3), X(hip[0] + 2, hip[1] - 6))
    sash = [(hip[0] - 10, hip[1] - 9), (hip[0] + 10, hip[1] - 9), (hip[0] + 11, hip[1] - 2), (hip[0] - 11, hip[1] - 2)]
    poly(CINNABAR, sash)
    pygame.draw.circle(surface, GOLD, X(hip[0] + 2, hip[1] - 5), 2)
    for i in range(3):
        gy = chest[1] + 8 + i * 9
        pygame.draw.aaline(surface, (62, 86, 98), X(chest[0] - 6 + i, gy), X(chest[0] + 7, gy - 1))

    draw_leg(legs[1])

    # neck + head
    seg(SKIN, (chest[0], chest[1] - 3), (head[0] - 1, head[1] + 9), 3.6, 3.6)
    pygame.draw.circle(surface, SKIN, X(*head), 10)
    pygame.draw.polygon(surface, INK_BLACK, [X(head[0] - 11, head[1] + 1), X(head[0] - 8, head[1] - 10), X(head[0] + 2, head[1] - 12),
                                             X(head[0] + 10, head[1] - 7), X(head[0] + 6, head[1] - 3), X(head[0] - 3, head[1] - 5),
                                             X(head[0] - 6, head[1] + 4)])
    pygame.draw.circle(surface, INK_BLACK, X(head[0] - 3, head[1] - 14), 5)
    pygame.draw.polygon(surface, GOLD, [X(head[0] - 6, head[1] - 17), X(head[0] + 1, head[1] - 17), X(head[0] + 2, head[1] - 12), X(head[0] - 7, head[1] - 12)])
    pygame.draw.aaline(surface, GOLD, X(head[0] - 8, head[1] - 14), X(head[0] + 6, head[1] - 20))
    band = [X(head[0] - 10, head[1] - 5), X(head[0] + 10, head[1] - 6), X(head[0] + 10, head[1] - 3), X(head[0] - 10, head[1] - 2)]
    pygame.draw.polygon(surface, CINNABAR, band)
    if pose["eyes"] == "open":
        pygame.draw.line(surface, CYAN, X(head[0] + 3, head[1] + 1), X(head[0] + 8, head[1] + 0), 2)
    else:
        pygame.draw.aaline(surface, INK_BLACK, X(head[0] + 3, head[1] + 1), X(head[0] + 8, head[1] + 1))
    pygame.draw.aaline(surface, shade(SKIN, 0.6), X(head[0] + 4, head[1] + 6), X(head[0] + 8, head[1] + 6))

    # front arm / hands / sword
    sh_f = (chest[0] + 4, chest[1] - 2)
    hand = pose["hf"]
    el_f = _ik(sh_f, hand, 23, 23, -1)
    seg(SLEEVE, sh_f, el_f, 6.0, 7.2)
    seg(SLEEVE, el_f, hand, 7.2, 8.8)
    pygame.draw.aalines(surface, OFFWHITE, False, [X(*sh_f), X(*el_f), X(*hand)])
    drape = [(hand[0] - 9, hand[1] + 3), (hand[0] + 9, hand[1] + 3), (hand[0] + 5, hand[1] + 27 + math.sin(t * 3.3) * 2), (hand[0] - 10, hand[1] + 22)]
    poly(shade(SLEEVE, 0.9), drape)
    pygame.draw.circle(surface, SKIN, X(hand[0] + 1, hand[1] + 1), 4)

    if pose["sword"] is not None:
        ang = pose["sword"]
        d = (math.cos(ang), math.sin(ang))
        base = (hand[0] - d[0] * 8, hand[1] - d[1] * 8)
        tip = (hand[0] + d[0] * 74, hand[1] + d[1] * 74)
        nrm = (-d[1], d[0])
        blade = [X(*base), X(base[0] + nrm[0] * 2.4, base[1] + nrm[1] * 2.4)]
        blade = [X(hand[0] + nrm[0] * 3, hand[1] + nrm[1] * 3), X(tip[0], tip[1]), X(hand[0] - nrm[0] * 3, hand[1] - nrm[1] * 3)]
        pygame.draw.polygon(surface, OFFWHITE, blade)
        pygame.draw.aaline(surface, CYAN, X(hand[0], hand[1]), X(*tip))
        pygame.draw.line(surface, GOLD, X(hand[0] + nrm[0] * 7, hand[1] + nrm[1] * 7), X(hand[0] - nrm[0] * 7, hand[1] - nrm[1] * 7), 3)
        pygame.draw.line(surface, CYAN, X(*base), X(hand[0], hand[1]), 3)
        add_glow(surface, X(*tip), 22, CYAN, 0.7)
    if pose["point"]:
        top = (hand[0] + 4, hand[1] - 16)
        pygame.draw.line(surface, SKIN, X(hand[0] + 1, hand[1] - 2), X(*top), 3)
        pygame.draw.line(surface, OFFWHITE, X(hand[0] + 4, hand[1] - 2), X(top[0] + 4, top[1] + 1), 3)
        add_glow(surface, X(*top), 30, GOLD, 0.8)
        k = 0.5 + 0.5 * math.sin(t * 14)
        add_glow(surface, X(top[0], top[1] - 18), 22 + 4 * k, CINNABAR, 0.6)
    if pose["seal"]:
        hc = (hand[0] + 6, hand[1] - 2)
        pygame.draw.circle(surface, SKIN, X(*hc), 4)
        pygame.draw.line(surface, SKIN, X(hc[0], hc[1] - 1), X(hc[0] + 5, hc[1] - 13), 3)
        pygame.draw.line(surface, OFFWHITE, X(hc[0] + 3, hc[1] - 1), X(hc[0] + 8, hc[1] - 12), 3)
        add_glow(surface, X(hc[0] + 6, hc[1] - 12), 22, CYAN, 0.9)

    # overlays: armor sheen, water shield, halo
    if armor_ratio > 0.01:
        _armor_sheen(surface, x, y, f, t, armor_ratio, chest)
    if has_water_shield:
        _water_dome(surface, x, y - 62, t)
    if state == "weaving" or seal_count > 0:
        _mudra_halo(surface, x + f * chest[0], y + chest[1] + 6, t, seal_count)
    if state == "hurt":
        add_glow(surface, X(chest[0], chest[1] + 4), 70, CINNABAR, 0.85)


def _armor_sheen(surface, x, y, f, t, ratio, chest):
    w, h = 130, 190
    lay = _layer("sheen", w, h)
    ox, oy = x - w // 2, y - h + 16
    cx, cy = int(x + f * chest[0] - ox), int(y + chest[1] - oy)
    a = int(clamp(ratio) * 150)
    for r_, wid in ((46, 2), (40, 1)):
        pygame.draw.ellipse(lay, CYAN + (a if wid == 2 else a // 2,), pygame.Rect(cx - r_ * 0.78, cy - r_ * 1.9 + 24, r_ * 1.56, r_ * 3.6), wid)
    sweep = (t * 1.1) % 1.6 - 0.3
    sx = int(cx - 45 + sweep * 90)
    pygame.draw.line(lay, OFFWHITE + (int(a * 0.8),), (sx, cy - 62), (sx + 26, cy + 56), 3)
    surface.blit(lay, (ox, oy))
    add_glow(surface, (x + f * chest[0], y + chest[1]), 78, shade(CYAN, 0.28), clamp(ratio))


def _water_dome(surface, cx, cy, t):
    r = 96
    key = ("dome", r)
    base = _glows.get(key)
    if base is None:
        base = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        c = (r + 2, r + 2)
        for rr in range(r, 0, -2):
            k = (rr / r) ** 4
            pygame.draw.circle(base, JADE_WATER + (int(10 + 70 * k),), c, rr)
        pygame.draw.circle(base, shade(JADE_WATER, 1.3) + (230,), c, r, 2)
        _glows[key] = base
    surface.blit(base, (cx - r - 2, cy - r - 2))
    lay = _layer("domerip", r * 2 + 4, r * 2 + 4)
    for i in range(3):
        u = (t * 0.5 + i / 3) % 1.0
        rr = int(r * (0.35 + 0.62 * u))
        pygame.draw.circle(lay, (190, 235, 255, int(150 * (1 - u))), (r + 2, r + 2), rr, 2)
    surface.blit(lay, (cx - r - 2, cy - r - 2))
    for i in range(6):
        a = t * 0.9 + i * TAU / 6
        px, py = cx + math.cos(a) * r * 0.82, cy + math.sin(a) * r * 0.82
        pygame.draw.circle(surface, (210, 240, 255), (int(px), int(py)), 2)
    add_glow(surface, (cx, cy), r + 10, (10, 28, 40))


def _mudra_halo(surface, cx, cy, t, seal_count):
    R = 74
    size = R * 2 + 36
    lay = _layer("halo", size, size)
    c = size // 2
    rot = t * 1.6
    pygame.draw.circle(lay, CINNABAR + (170,), (c, c), R, 3)
    pygame.draw.circle(lay, GOLD + (150,), (c, c), R - 11, 1)
    pygame.draw.circle(lay, GOLD + (120,), (c, c), R + 10, 1)
    for i in range(24):
        a = -rot * 0.6 + i * TAU / 24
        l0, l1 = R + 10, R + (17 if i % 3 == 0 else 13)
        pygame.draw.line(lay, GOLD + (150,), (c + math.cos(a) * l0, c + math.sin(a) * l0), (c + math.cos(a) * l1, c + math.sin(a) * l1), 1)
    for i in range(8):
        a = rot * 0.8 + i * TAU / 8
        pygame.draw.arc(lay, CINNABAR + (200,), pygame.Rect(c - R + 18, c - R + 18, (R - 18) * 2, (R - 18) * 2), -a - 0.2, -a + 0.2, 3)
    nodes = []
    for i in range(10):
        a = -math.pi / 2 + rot * 0.35 + i * TAU / 10
        p = (c + math.cos(a) * R, c + math.sin(a) * R)
        lit = i < seal_count
        pygame.draw.circle(lay, (GOLD if lit else shade(CINNABAR, 0.6)) + (255,), (int(p[0]), int(p[1])), 6 if lit else 4)
        if lit:
            pygame.draw.circle(lay, OFFWHITE + (255,), (int(p[0]), int(p[1])), 2)
        nodes.append((p, lit))
    surface.blit(lay, (cx - c, cy - c))
    for p, lit in nodes:
        if lit:
            add_glow(surface, (cx - c + p[0], cy - c + p[1]), 22, GOLD, 0.8)
    add_glow(surface, (cx, cy), R + 12, (34, 12, 8), 0.8 if seal_count else 0.5)


def _domain_ring(surface, x, y, t):
    rx, ry = 230, 48
    w, h = rx * 2 + 40, 420
    lay = _layer("domain", w, h)
    cx, cy = w // 2, h - 70
    pygame.draw.ellipse(lay, CYAN + (26,), pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2))
    pygame.draw.ellipse(lay, CYAN + (180,), pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2), 2)
    pygame.draw.ellipse(lay, GOLD + (150,), pygame.Rect(cx - rx + 22, cy - ry + 5, (rx - 22) * 2, (ry - 5) * 2), 1)
    pygame.draw.ellipse(lay, GOLD + (90,), pygame.Rect(cx - rx * 0.55, cy - ry * 0.55, rx * 1.1, ry * 1.1), 1)
    pygame.draw.arc(lay, CYAN + (70,), pygame.Rect(cx - rx, cy - 300, rx * 2, 600), 0.0, math.pi, 1)
    for i in range(8):
        a = t * 0.7 + i * TAU / 8
        px, py = cx + math.cos(a) * (rx - 10), cy + math.sin(a) * (ry - 3)
        pygame.draw.line(lay, GOLD + (220,), (px, py), (px, py - 22 - 8 * math.sin(t * 2 + i)), 2)
        pygame.draw.circle(lay, GOLD + (255,), (int(px), int(py)), 3)
    yy = _yinyang(56)
    rot = pygame.transform.rotate(yy, -t * 40)
    rot = pygame.transform.smoothscale(rot, (rot.get_width(), max(8, int(rot.get_height() * 0.22))))
    lay.blit(rot, rot.get_rect(center=(cx, cy)))
    surface.blit(lay, (x - w // 2, y - cy))
    add_glow(surface, (x, y), 160, (8, 30, 28), 0.7)


def _yinyang(r):
    key = ("yy", r)
    s = _glows.get(key)
    if s is None:
        s = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        c = (r, r)
        pygame.draw.circle(s, OFFWHITE + (210,), c, r)
        pygame.draw.rect(s, INK_BLACK + (220,), pygame.Rect(0, 0, r, r * 2))
        s2 = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        pygame.draw.circle(s2, (255, 255, 255, 255), c, r)
        s.blit(s2, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        pygame.draw.circle(s, OFFWHITE + (220,), (r, r // 2), r // 2)
        pygame.draw.circle(s, INK_BLACK + (230,), (r, r + r // 2), r // 2)
        pygame.draw.circle(s, INK_BLACK + (230,), (r, r // 2), r // 8)
        pygame.draw.circle(s, OFFWHITE + (230,), (r, r + r // 2), r // 8)
        pygame.draw.circle(s, GOLD + (255,), c, r, 2)
        _glows[key] = s
    return s


# ------------------------------------------------------------------ boss
def _boss_pose(state, t):
    s = math.sin
    p = {"lean": 0.0, "hand": (60, -190), "ang": 1.45, "arm2": (-52, -150), "bob": s(t * 1.8) * 2.5,
         "eyes": 1.0, "float": 1.0, "raise2": False, "hunch": 0.0}
    if state == "walk":
        p["lean"] = 7
        p["bob"] = abs(s(t * 5)) * -4
        p["hand"] = (66 + s(t * 5) * 4, -188)
    elif state == "windup":
        u = ease_out(t / 0.6)
        p.update(lean=-14 * u, hand=(lerp(60, 26, u), lerp(-190, -300, u)), ang=lerp(1.45, -2.2, u), arm2=(lerp(-52, -20, u), lerp(-150, -270, u)))
    elif state == "attack":
        u = ease_out(t / 0.22)
        p.update(lean=lerp(-14, 24, u), hand=(lerp(26, 74, u), lerp(-300, -150, u)), ang=lerp(-2.2, 0.62, u),
                 arm2=(lerp(-20, 36, u), lerp(-270, -170, u)))
    elif state == "cast":
        p.update(hand=(40, -290), ang=-1.57, arm2=(-40, -290), raise2=True, lean=-4, bob=s(t * 3) * 4)
    elif state in ("stagger", "hurt"):
        p.update(lean=-18 + s(t * 30) * 3, hand=(34, -120), ang=1.2, arm2=(-62, -120), eyes=0.25, hunch=14, bob=2)
    return p


def draw_boss(surface, x, y, facing=-1, state="idle", t=0.0, phase=1, shield_ratio=0.0, telegraph_ratio=0.0):
    """玄冥剑尊。(x, y) 脚底中心；state: idle/walk/windup/attack/cast/stagger/hurt；
    phase 1..3；shield_ratio 0..1 煞气护盾；telegraph_ratio 0..1 重击预警。"""
    f = 1 if facing >= 0 else -1
    pose = _boss_pose(state, t)
    lean, bob, hunch = pose["lean"], pose["bob"], pose["hunch"]
    phase = max(1, min(3, int(phase)))

    def X(px, py):
        return (x + f * px, y + py)

    def poly(color, pts, outline=None):
        wp = [X(*p) for p in pts]
        pygame.draw.polygon(surface, color, wp)
        if outline:
            pygame.draw.aalines(surface, outline, True, wp)

    if telegraph_ratio > 0.01:
        _boss_telegraph_ground(surface, x, y, t, telegraph_ratio)

    pygame.draw.ellipse(surface, (4, 6, 9), pygame.Rect(x - 120, y - 12, 240, 24))

    shoulder_y = -232 + bob + hunch
    head = (lean * 0.9 + 6, -268 + bob + hunch * 1.2)
    chest = (lean * 0.6, -200 + bob + hunch * 0.6)
    aura = clamp(telegraph_ratio)
    halo_c = (head[0] - 6, head[1] - 6)
    _boss_halo(surface, X(*halo_c), t, phase, aura)

    # tail ribbons behind
    for k in range(5):
        pts = []
        for i in range(12):
            u = i / 11
            pts.append(X(chest[0] - 30 - u * (110 + k * 12) - 10, shoulder_y + 40 + k * 18 + math.sin(t * 2.4 - i * 0.55 + k) * (6 + i * 2.2) + u * 40))
        _stroke(surface, shade(ROBE_DARK, 0.9 + k * 0.05), pts, lambda u: 9 * (1 - u) + 1)
        if k % 2 == 0:
            pygame.draw.aalines(surface, shade(CINNABAR, 0.7), False, pts[:9])

    # cloak
    hem_y = -4
    pts = [(chest[0] - 40, shoulder_y), (chest[0] + 40, shoulder_y)]
    for i in range(14):
        u = i / 13
        pts.append((lerp(chest[0] + 40 + 62, chest[0] - 40 - 74, u) * 1.0, hem_y + math.sin(t * 2.6 + i * 1.3) * 7 + (10 if i % 2 else -4)))
    poly(shade(ROBE_DARK, 0.75), pts)
    inner = [(chest[0] - 26, shoulder_y + 6), (chest[0] + 28, shoulder_y + 6), (chest[0] + 56, hem_y - 12)]
    for i in range(8):
        u = i / 7
        inner.append((lerp(chest[0] + 56, chest[0] - 60, u), hem_y - 12 + math.sin(t * 3 + i) * 5))
    poly(ROBE_DARK, inner)
    for i in range(5):
        gx = chest[0] - 40 + i * 20
        pygame.draw.aaline(surface, shade(CINNABAR, 0.55), X(gx, shoulder_y + 36), X(gx * 1.4 - chest[0] * 0.4, hem_y - 20))
    pygame.draw.aalines(surface, shade(GOLD, 0.6), False, [X(*p) for p in pts[2:]])

    # chest armour + pauldrons
    armour = [(chest[0] - 30, shoulder_y + 4), (chest[0] + 32, shoulder_y + 4), (chest[0] + 24, shoulder_y + 62), (chest[0], shoulder_y + 82), (chest[0] - 24, shoulder_y + 62)]
    poly((22, 30, 38), armour, shade(GOLD, 0.8))
    pygame.draw.aaline(surface, CINNABAR, X(chest[0], shoulder_y + 6), X(chest[0], shoulder_y + 80))
    pygame.draw.circle(surface, GOLD, X(chest[0], shoulder_y + 34), 8, 2)
    pygame.draw.circle(surface, CINNABAR, X(chest[0], shoulder_y + 34), 4)
    for sx in (-1, 1):
        px = chest[0] + sx * 42
        poly((16, 22, 28), [(px - sx * 22, shoulder_y - 4), (px + sx * 20, shoulder_y - 16), (px + sx * 44, shoulder_y - 54 + hunch), (px + sx * 38, shoulder_y + 16), (px - sx * 4, shoulder_y + 26)], shade(GOLD, 0.7))
        poly(CINNABAR, [(px + sx * 14, shoulder_y - 8), (px + sx * 44, shoulder_y - 54 + hunch), (px + sx * 28, shoulder_y - 4)])

    # off arm + big sleeve
    hand2 = pose["arm2"]
    sh2 = (chest[0] - 38, shoulder_y + 8)
    el2 = _ik(sh2, hand2, 50, 50, 1)
    _limb(surface, shade(ROBE_MID, 0.7), X(*sh2), X(*el2), 10, 13)
    _limb(surface, shade(ROBE_MID, 0.7), X(*el2), X(*hand2), 13, 17)
    poly(ROBE_DARK, [(hand2[0] - 17, hand2[1] + 4), (hand2[0] + 17, hand2[1] + 4), (hand2[0] + 12, hand2[1] + 56 + math.sin(t * 2.2) * 4), (hand2[0] - 20, hand2[1] + 46)])
    if pose["raise2"] or state == "windup":
        add_glow(surface, X(hand2[0], hand2[1] - 14), 46, CINNABAR, 0.7)
    pygame.draw.circle(surface, SKIN, X(hand2[0], hand2[1] - 4), 7)

    # head
    _boss_head(surface, X, head, pose["eyes"], aura, t, phase, f)

    # sword arm + great sword
    hand = pose["hand"]
    sh1 = (chest[0] + 38, shoulder_y + 8)
    el1 = _ik(sh1, hand, 52, 52, -1)
    _limb(surface, ROBE_MID, X(*sh1), X(*el1), 10, 13)
    _limb(surface, ROBE_MID, X(*el1), X(*hand), 13, 16)
    poly(shade(ROBE_MID, 1.1), [(hand[0] - 16, hand[1] + 4), (hand[0] + 16, hand[1] + 4), (hand[0] + 10, hand[1] + 54 + math.sin(t * 2.4) * 4), (hand[0] - 18, hand[1] + 44)])
    _great_sword(surface, X, hand, pose["ang"], t, aura, phase)
    pygame.draw.circle(surface, SKIN, X(hand[0], hand[1]), 7)

    if phase >= 3:
        rnd = random.Random(int(t * 12))
        for _ in range(3):
            a = rnd.uniform(0, TAU)
            p0 = X(chest[0], shoulder_y + 40)
            pts = [p0]
            for i in range(5):
                a += rnd.uniform(-0.8, 0.8)
                pts.append((pts[-1][0] + math.cos(a) * 22, pts[-1][1] + math.sin(a) * 22 - 8))
            pygame.draw.lines(surface, THUNDER, False, pts, 2)
        add_glow(surface, X(chest[0], shoulder_y + 40), 120, shade(THUNDER, 0.3), 0.6)
    if aura > 0.01:
        _boss_aura(surface, X, chest, shoulder_y, t, aura)
    if shield_ratio > 0.01:
        _boss_shield(surface, x, y - 150, t, shield_ratio, f)


def _boss_head(surface, X, head, eyes, aura, t, phase, f):
    hx, hy = head

    def poly(color, pts):
        pygame.draw.polygon(surface, color, [X(*p) for p in pts])

    # hair and crown
    poly(INK_BLACK, [(hx - 20, hy + 14), (hx - 24, hy - 14), (hx - 12, hy - 34), (hx + 12, hy - 34), (hx + 24, hy - 12), (hx + 20, hy + 16)])
    for k in range(5):
        pts = [X(hx - 18 - k * 3, hy - 4 + k * 8)]
        for i in range(9):
            u = i / 8
            pts.append(X(hx - 18 - u * (50 + k * 8) - k * 3, hy - 4 + k * 8 + u * 36 + math.sin(t * 2.6 - i * 0.6 + k) * (3 + i * 1.6)))
        _stroke(surface, INK_BLACK, pts, lambda u: 5 * (1 - u) + 0.5)
    poly(GOLD, [(hx - 12, hy - 36), (hx + 12, hy - 36), (hx + 8, hy - 26), (hx - 8, hy - 26)])
    for dx, ln in ((-14, 34), (0, 52), (14, 34)):
        pygame.draw.polygon(surface, OFFWHITE, [X(hx + dx - 2.5, hy - 34), X(hx + dx + 2.5, hy - 34), X(hx + dx * 1.4, hy - 34 - ln)])
        pygame.draw.line(surface, CINNABAR, X(hx + dx * 0.6, hy - 34), X(hx + dx * 1.4, hy - 34 - ln * 0.8), 1)
    # face
    poly(SKIN, [(hx - 14, hy - 12), (hx + 14, hy - 12), (hx + 13, hy + 6), (hx + 4, hy + 18), (hx - 4, hy + 18), (hx - 13, hy + 6)])
    poly((24, 28, 34), [(hx - 14, hy + 3), (hx + 14, hy + 3), (hx + 4, hy + 20), (hx - 4, hy + 20)])
    pygame.draw.aaline(surface, GOLD, X(hx - 14, hy + 3), X(hx + 14, hy + 3))
    poly(INK_BLACK, [(hx - 15, hy - 6), (hx - 3, hy - 3), (hx - 4, hy + 0), (hx - 15, hy - 3)])
    poly(INK_BLACK, [(hx + 15, hy - 6), (hx + 3, hy - 3), (hx + 4, hy + 0), (hx + 15, hy - 3)])
    ec = mix(CINNABAR, OFFWHITE, clamp(aura) * 0.8)
    eg = clamp(eyes)
    for sx in (-1, 1):
        ex = hx + sx * 8
        pygame.draw.polygon(surface, mix(shade(ec, 0.4), ec, eg), [X(ex - 4 * sx, hy - 3), X(ex + 5 * sx, hy - 5.5), X(ex + 4 * sx, hy - 1.5)])
        add_glow(surface, X(ex, hy - 3), 15 + 14 * aura, ec, 0.9 * eg)
    pygame.draw.line(surface, CINNABAR, X(hx, hy - 13), X(hx, hy - 8), 2)
    if phase >= 2:
        pygame.draw.line(surface, THUNDER if phase >= 3 else GOLD, X(hx - 10, hy + 2), X(hx - 6, hy + 11), 1)


def _great_sword(surface, X, hand, ang, t, aura, phase):
    d = (math.cos(ang), math.sin(ang))
    n = (-d[1], d[0])
    L = 200
    base = (hand[0] - d[0] * 24, hand[1] - d[1] * 24)
    tip = (hand[0] + d[0] * L, hand[1] + d[1] * L)
    w = 11
    blade = [(hand[0] + n[0] * w + d[0] * 6, hand[1] + n[1] * w + d[1] * 6),
             (hand[0] + d[0] * (L - 26) + n[0] * w, hand[1] + d[1] * (L - 26) + n[1] * w), tip,
             (hand[0] + d[0] * (L - 26) - n[0] * w, hand[1] + d[1] * (L - 26) - n[1] * w),
             (hand[0] - n[0] * w + d[0] * 6, hand[1] - n[1] * w + d[1] * 6)]
    blade_w = [X(*p) for p in blade]
    pygame.draw.polygon(surface, (46, 58, 70), blade_w)
    half = [blade_w[0], blade_w[1], blade_w[2], X(hand[0] + d[0] * 6, hand[1] + d[1] * 6)]
    pygame.draw.polygon(surface, (118, 132, 144), half)
    edge = mix(CINNABAR, GOLD, 0.4 + 0.4 * aura)
    pygame.draw.aalines(surface, edge, False, blade_w[:3])
    pygame.draw.aaline(surface, OFFWHITE, X(hand[0] + d[0] * 6, hand[1] + d[1] * 6), X(*tip))
    for i in range(5):
        u = 0.18 + i * 0.15
        c = (hand[0] + d[0] * L * u, hand[1] + d[1] * L * u)
        pygame.draw.circle(surface, edge, X(*c), 2)
    pygame.draw.line(surface, GOLD, X(hand[0] + n[0] * 20, hand[1] + n[1] * 20), X(hand[0] - n[0] * 20, hand[1] - n[1] * 20), 5)
    pygame.draw.line(surface, (50, 40, 20), X(*base), X(hand[0], hand[1]), 6)
    pygame.draw.circle(surface, CINNABAR, X(*base), 5)
    add_glow(surface, X(*tip), 28 + 22 * aura, CINNABAR, 0.6 + 0.4 * aura)
    if aura > 0.2 or phase >= 2:
        add_glow(surface, X(hand[0] + d[0] * L * 0.5, hand[1] + d[1] * L * 0.5), 60 + 40 * aura, shade(CINNABAR, 0.4 + 0.4 * aura), 0.8)


def _boss_halo(surface, c, t, phase, aura):
    R = 92
    size = R * 2 + 90
    lay = _layer("bosshalo", size, size)
    m = size // 2
    pygame.draw.circle(lay, CINNABAR + (200,), (m, m), R, 4)
    pygame.draw.circle(lay, GOLD + (230,), (m, m), R - 9, 2)
    pygame.draw.circle(lay, CINNABAR + (110,), (m, m), R - 24, 1)
    for i in range(36):
        a = t * 0.5 + i * TAU / 36
        r0, r1 = R + 3, R + (16 if i % 3 == 0 else 9)
        pygame.draw.line(lay, GOLD + (220,), (m + math.cos(a) * r0, m + math.sin(a) * r0), (m + math.cos(a) * r1, m + math.sin(a) * r1), 2)
    n = 8 + 4 * (phase - 1)
    for i in range(n):
        a = -t * 0.9 + i * TAU / n
        px, py = m + math.cos(a) * (R + 30), m + math.sin(a) * (R + 30)
        d = (math.cos(a), math.sin(a))
        tip = (px + d[0] * 24, py + d[1] * 24)
        nn = (-d[1], d[0])
        pygame.draw.polygon(lay, OFFWHITE + (230,), [tip, (px + nn[0] * 3, py + nn[1] * 3), (px - d[0] * 12, py - d[1] * 12), (px - nn[0] * 3, py - nn[1] * 3)])
        pygame.draw.line(lay, CINNABAR + (230,), (px - d[0] * 12, py - d[1] * 12), (px - d[0] * 20, py - d[1] * 20), 2)
    surface.blit(lay, (c[0] - m, c[1] - m))
    add_glow(surface, c, R + 50, shade(CINNABAR, 0.35 + 0.35 * aura), 1.0)
    add_glow(surface, c, R, shade(GOLD, 0.16), 1.0)


def _boss_telegraph_ground(surface, x, y, t, ratio):
    R = 330
    w, h = R * 2 + 40, 220
    lay = _layer("telegraph", w, h)
    cx, cy = w // 2, h // 2
    ry = int(R * 0.2)
    ratio = clamp(ratio)
    a = int(60 + 150 * ratio)
    pygame.draw.ellipse(lay, CINNABAR + (int(30 + 90 * ratio),), pygame.Rect(cx - R * ratio, cy - ry * ratio, R * 2 * ratio, ry * 2 * ratio))
    pygame.draw.ellipse(lay, CINNABAR + (a,), pygame.Rect(cx - R, cy - ry, R * 2, ry * 2), 4)
    pygame.draw.ellipse(lay, GOLD + (a,), pygame.Rect(cx - R + 14, cy - ry + 3, (R - 14) * 2, (ry - 3) * 2), 1)
    for i in range(24):
        ang = t * 0.8 + i * TAU / 24
        px0, py0 = cx + math.cos(ang) * (R - 6), cy + math.sin(ang) * (ry - 1)
        px1, py1 = cx + math.cos(ang) * (R + 14), cy + math.sin(ang) * (ry + 4)
        pygame.draw.line(lay, GOLD + (a,), (px0, py0), (px1, py1), 2)
    sw = int(ratio * R)
    pygame.draw.ellipse(lay, OFFWHITE + (int(160 * ratio),), pygame.Rect(cx - sw, cy - sw * 0.2, sw * 2, sw * 0.4), 2)
    surface.blit(lay, (x - cx, y - cy))
    add_glow(surface, (x, y), 220, shade(CINNABAR, 0.3), ratio)


def _boss_aura(surface, X, chest, shoulder_y, t, aura):
    n = 11
    base_y = 0
    for i in range(n):
        u = i / (n - 1)
        bx = lerp(-130, 130, u)
        hgt = (110 + 160 * aura) * (0.5 + 0.5 * math.sin(t * 5 + i * 1.9)) * (1 - abs(u - 0.5) * 0.7) + 30
        w = 15 + 10 * aura
        surface.blit(_flame_additive(w, hgt, aura), (X(bx, base_y)[0] - w * 1.5 - (0), X(bx, base_y)[1] - hgt - 4), special_flags=pygame.BLEND_RGB_ADD)
    add_glow(surface, X(chest[0], shoulder_y + 40), 190, shade(CINNABAR, 0.35), aura)


def _flame_additive(w, hgt, aura):
    key = ("flame", int(w), int(hgt // 8), int(aura * 4))
    s = _glows.get(key)
    if s is None:
        W, H = int(w * 3), int(hgt + 8)
        s = pygame.Surface((W, H))
        cx = W // 2
        pts = [(cx - w, H - 2), (cx - w * 0.5, H * 0.5), (cx, 2), (cx + w * 0.5, H * 0.5), (cx + w, H - 2)]
        pygame.draw.polygon(s, shade(CINNABAR, 0.45), pts)
        pts2 = [(cx - w * 0.5, H - 2), (cx, H * 0.3), (cx + w * 0.5, H - 2)]
        pygame.draw.polygon(s, shade(EMBER, 0.6), pts2)
        pygame.draw.polygon(s, shade(GOLD, 0.35), [(cx - w * 0.2, H - 2), (cx, H * 0.6), (cx + w * 0.2, H - 2)])
        _glows[key] = s
    return s


def _boss_shield(surface, cx, cy, t, ratio, f):
    ratio = clamp(ratio)
    rx, ry = 150, 214
    key = ("bshield", rx, ry)
    base = _glows.get(key)
    if base is None:
        base = pygame.Surface((rx * 2 + 8, ry * 2 + 8), pygame.SRCALPHA)
        c = (rx + 4, ry + 4)
        for k in range(24, 0, -1):
            u = k / 24
            a = int(14 + 90 * u ** 4)
            pygame.draw.ellipse(base, (180 + int(40 * (1 - u)), 60, 50, a), pygame.Rect(c[0] - rx * u, c[1] - ry * u, rx * 2 * u, ry * 2 * u))
        _glows[key] = base
    base.set_alpha(int(60 + 195 * ratio))
    surface.blit(base, (cx - rx - 4, cy - ry - 4))
    size = (rx * 2 + 80, ry * 2 + 80)
    lay = _layer("bshieldrune", size[0], size[1])
    m = (size[0] // 2, size[1] // 2)
    a = int(80 + 170 * ratio)
    pygame.draw.ellipse(lay, GOLD + (a,), pygame.Rect(m[0] - rx, m[1] - ry, rx * 2, ry * 2), 3)
    pygame.draw.ellipse(lay, CINNABAR + (a,), pygame.Rect(m[0] - rx + 10, m[1] - ry + 14, (rx - 10) * 2, (ry - 14) * 2), 1)
    for i in range(7):
        ang = t * 0.5 + i * TAU / 7
        pygame.draw.line(lay, GOLD + (int(a * 0.5),), m, (m[0] + math.cos(ang) * rx, m[1] + math.sin(ang) * ry), 1)
    n = 12
    for i in range(n):
        ang = -t * 0.45 + i * TAU / n
        g = _glyph("煞封斩灭"[i % 4], 26, mix(GOLD, OFFWHITE, 0.4))
        gx, gy = m[0] + math.cos(ang) * (rx + 22), m[1] + math.sin(ang) * (ry + 22)
        g2 = g.copy()
        g2.set_alpha(a)
        lay.blit(g2, g2.get_rect(center=(gx, gy)))
    if ratio < 0.4:
        rnd = random.Random(5)
        for _ in range(int((0.4 - ratio) * 24) + 2):
            ang = rnd.uniform(0, TAU)
            p = (m[0] + math.cos(ang) * rx, m[1] + math.sin(ang) * ry)
            pts = [p]
            for i in range(4):
                pts.append((pts[-1][0] - math.cos(ang) * 16 + rnd.uniform(-8, 8), pts[-1][1] - math.sin(ang) * 16 + rnd.uniform(-8, 8)))
            pygame.draw.lines(lay, OFFWHITE + (230,), False, pts, 2)
    surface.blit(lay, (cx - m[0], cy - m[1]))
    add_glow(surface, (cx, cy), 220, shade(CINNABAR, 0.22), ratio)


# ------------------------------------------------------------------ portrait cut-in
SKILL_THEMES = {
    "太乙分光剑阵": {"color": GOLD, "motif": "swords"},
    "九天引雷正法": {"color": THUNDER, "motif": "thunder"},
    "万象归元印": {"color": CYAN, "motif": "taiji"},
}

_UW, _UH = 1040, 800
_SS = 2


class PortraitCutIn:
    """十印技能立绘插入：左侧斜切水墨半屏面板，仅显示招式名。

    start(name, color=None, duration=1.8)；update(dt)；draw(surface)；active 属性。
    """

    def __init__(self, width, height):
        self.w, self.h = int(width), int(height)
        self.pw = int(self.w * 0.74)
        self._panels = {}
        self.name = None
        self.t = 0.0
        self.dur = 0.0
        self.theme = None

    @property
    def active(self):
        return self.name is not None and self.t < self.dur

    def prepare(self, *names):
        for n in names or tuple(SKILL_THEMES):
            self._panel(n, None)

    def start(self, name, color=None, duration=1.8):
        self.name, self.t, self.dur = name, 0.0, duration
        self.theme = self._panel(name, color)

    def skip(self):
        self.name = None

    def update(self, dt):
        if self.name is None:
            return
        self.t += dt
        if self.t >= self.dur:
            self.name = None

    def _panel(self, name, color):
        theme = SKILL_THEMES.get(name, {"color": color or GOLD, "motif": "swords"})
        col = color or theme["color"]
        key = (name, tuple(col))
        p = self._panels.get(key)
        if p is None:
            p = _render_portrait(name, col, theme["motif"], self.pw, self.h)
            self._panels[key] = p
        return p

    def draw(self, surface):
        if self.name is None:
            return
        panel, col = self.theme
        t, d = self.t, self.dur
        tin, tout = 0.22, 0.2
        if t < tin:
            u = ease_out(t / tin)
            ox = -self.pw * (1 - u)
            alpha = 1.0
        elif t > d - tout:
            u = (t - (d - tout)) / tout
            ox = -self.pw * 0.35 * ease_in_out(u)
            alpha = 1 - ease_in_out(u)
        else:
            ox = (t - tin) * 18
            alpha = 1.0
        veil = _layer("cutveil", self.w, self.h)
        veil.fill((4, 6, 10, int(150 * alpha)))
        surface.blit(veil, (0, 0))
        panel.set_alpha(int(255 * alpha))
        surface.blit(panel, (int(ox), 0))
        edge_x = int(ox + self.pw)
        add_glow(surface, (edge_x - 50, self.h // 2), 300, shade(col, 0.1), alpha)
        rnd = random.Random(int(t * 24))
        for _ in range(7):
            y0 = rnd.uniform(0, self.h)
            x0 = rnd.uniform(-100, self.w)
            ln = rnd.uniform(160, 420)
            c = shade(col if rnd.random() < 0.6 else OFFWHITE, 0.55 * alpha)
            pygame.draw.aaline(surface, c, (x0, y0), (x0 + ln, y0 - ln * 0.3))
        if t < 0.3:
            k = 1 - t / 0.3
            flash = _layer("cutflash", self.w, self.h, False)
            flash.fill(shade(col, 0.5 * k))
            surface.blit(flash, (0, 0), special_flags=pygame.BLEND_RGB_ADD)


def _render_portrait(name, col, motif, pw, ph):
    S = _SS
    big = pygame.Surface((_UW * S, _UH * S), pygame.SRCALPHA)

    def P(pts):
        return [(px * S, py * S) for px, py in pts]

    def poly(color, pts):
        pygame.draw.polygon(big, color, P(pts))

    def line(color, a, b, w=1):
        pygame.draw.line(big, color, (a[0] * S, a[1] * S), (b[0] * S, b[1] * S), max(1, int(w * S)))

    def stroke(color, pts, wf):
        _stroke(big, color, P(pts), lambda u: wf(u) * S)

    def addglow(pos, r, c, k=1.0):
        gl = glow(int(r * S), c if k >= 0.99 else shade(c, k))
        big.blit(gl, (pos[0] * S - gl.get_width() // 2, pos[1] * S - gl.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)

    rnd = random.Random(sum(ord(c) for c in name))

    # background
    bg = pygame.transform.scale(_vgrad(1, 64, (5, 8, 12, 255), (20, 28, 36, 255)), (_UW * S, _UH * S))
    big.blit(bg, (0, 0))
    addglow((420, 340), 520, col, 0.38)
    # enso brush ring
    ring = [(420 + math.cos(a) * 330, 360 + math.sin(a) * 330) for a in [-0.4 + i * (TAU * 0.93) / 60 for i in range(61)]]
    stroke(shade(col, 0.55), ring, lambda u: 5 + 22 * math.sin(u * math.pi) ** 0.6 * (1 - u * 0.7))
    stroke(INK_BLACK, [(x + 6, y + 4) for x, y in ring[4:54]], lambda u: 3 + 7 * math.sin(u * math.pi))
    # motif
    if motif == "swords":
        for i in range(9):
            a = -0.55 + i * 0.12
            cx, cy = 620 + (i - 4) * 18, 80 + i * 6
            L = 260 + rnd.randint(0, 120)
            d = (math.cos(a + 1.2), math.sin(a + 1.2))
            nn = (-d[1], d[0])
            poly(shade(col, 0.5 + 0.06 * i), [(cx + nn[0] * 5, cy + nn[1] * 5), (cx + d[0] * L, cy + d[1] * L), (cx - nn[0] * 5, cy - nn[1] * 5)])
    elif motif == "thunder":
        for k in range(4):
            pts = [(rnd.uniform(380, 800), -10)]
            while pts[-1][1] < _UH + 10:
                pts.append((pts[-1][0] + rnd.uniform(-60, 60), pts[-1][1] + rnd.uniform(40, 90)))
            pygame.draw.lines(big, shade(col, 0.55) + (255,), False, P(pts), 3 * S)
            pygame.draw.lines(big, shade(OFFWHITE, 0.6) + (255,), False, P(pts), S)
    else:
        for r in (120, 200, 280, 360):
            pygame.draw.circle(big, shade(col, 0.35) + (255,), (int(560 * S), int(380 * S)), r * S, 2 * S)
        for i in range(8):
            a = i * TAU / 8
            line(shade(col, 0.4), (560 + math.cos(a) * 120, 380 + math.sin(a) * 120), (560 + math.cos(a) * 360, 380 + math.sin(a) * 360), 1)
    # speed slashes
    fx, fy = 450, 400
    for i in range(34):
        a = rnd.uniform(0, TAU)
        r0 = rnd.uniform(240, 420)
        r1 = r0 + rnd.uniform(220, 560)
        p0 = (fx + math.cos(a) * r0, fy + math.sin(a) * r0)
        p1 = (fx + math.cos(a) * r1, fy + math.sin(a) * r1)
        c = shade(rnd.choice((col, OFFWHITE, INK_BLACK, INK_BLACK)), rnd.uniform(0.35, 0.8))
        pygame.draw.polygon(big, c + (255,), P([p0, (p1[0] + math.cos(a + 1.57) * rnd.uniform(1, 5), p1[1] + math.sin(a + 1.57) * 4), (p0[0] + math.cos(a + 1.57) * rnd.uniform(4, 11), p0[1] + math.sin(a + 1.57) * 8)]))
    # hair mass
    poly(INK_BLACK, [(60, 0), (900, 0), (900, 170), (760, 190), (660, 210), (520, 190), (420, 214), (300, 196), (200, 230), (110, 300), (70, 220)])
    for i in range(14):
        sx = 60 + i * 60
        pts = [(sx, 150 + rnd.uniform(-20, 20))]
        for j in range(8):
            pts.append((pts[-1][0] - 36 - rnd.uniform(0, 30), pts[-1][1] + 40 + rnd.uniform(-10, 24)))
        stroke(INK_BLACK, pts, lambda u: 10 * (1 - u) + 1)
        stroke(shade(col, 0.4), [(x + 3, y - 2) for x, y in pts[:5]], lambda u: 1.4 * (1 - u))
    # face band
    face = _smooth([(150, 258), (330, 244), (520, 250), (680, 236), (760, 268), (748, 420), (700, 490), (610, 520), (520, 490), (452, 470), (380, 500), (300, 530), (200, 500), (130, 430)], 3)
    poly(SKIN, face)
    shadow = pygame.Surface((_UW * S, _UH * S), pygame.SRCALPHA)
    pygame.draw.polygon(shadow, (0, 0, 0, 255), P(face))
    fade = pygame.transform.smoothscale(_vgrad(1, 64, (0, 0, 0, 0), (6, 8, 12, 220)), (_UW * S, 230 * S))
    shade_s = pygame.Surface((_UW * S, _UH * S), pygame.SRCALPHA)
    shade_s.blit(fade, (0, 330 * S))
    shade_s.blit(pygame.transform.flip(fade, False, True), (0, 140 * S), special_flags=pygame.BLEND_RGBA_MAX)
    shade_s.blit(shadow, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    big.blit(shade_s, (0, 0))
    # nose bridge
    poly(shade(SKIN, 0.62), [(448, 270), (486, 266), (500, 470), (452, 466)])
    line(shade(SKIN, 0.45), (452, 300), (448, 464), 2)
    # headband
    band = [(120, 236), (760, 214), (770, 264), (130, 300)]
    poly(CINNABAR, band)
    line(GOLD, (130, 244), (770, 222), 3)
    line(shade(CINNABAR, 0.5), (126, 292), (770, 256), 3)
    for k in range(3):
        pts = [(130, 270 + k * 8)]
        for j in range(9):
            pts.append((pts[-1][0] - 28 - rnd.uniform(0, 12), pts[-1][1] + 22 + math.sin(j + k) * 14))
        stroke(CINNABAR if k != 1 else GOLD, pts, lambda u: 8 * (1 - u) + 1)
    # eyes
    for cx, cy, sgn in ((300, 372, 1), (590, 360, -1)):
        lid_top = [(cx - sgn * 100, cy + 6), (cx - sgn * 60, cy - 20), (cx, cy - 30), (cx + sgn * 70, cy - 14), (cx + sgn * 118, cy - 40)]
        lid_bot = [(cx + sgn * 108, cy - 20), (cx + sgn * 56, cy + 14), (cx, cy + 22), (cx - sgn * 60, cy + 20), (cx - sgn * 100, cy + 6)]
        poly((232, 228, 214), lid_top + lid_bot)
        pygame.draw.circle(big, col + (255,), (int((cx + sgn * 6) * S), int((cy - 2) * S)), 30 * S)
        pygame.draw.circle(big, shade(col, 0.35) + (255,), (int((cx + sgn * 6) * S), int((cy - 2) * S)), 30 * S, 4 * S)
        pygame.draw.circle(big, INK_BLACK + (255,), (int((cx + sgn * 6) * S), int((cy - 2) * S)), 14 * S)
        pygame.draw.circle(big, OFFWHITE + (255,), (int((cx + sgn * 6 - 10) * S), int((cy - 14) * S)), 6 * S)
        addglow((cx + sgn * 6, cy - 2), 80, col, 0.55)
        stroke(INK_BLACK, lid_top, lambda u: 3 + 8 * math.sin(u * math.pi * 0.9 + 0.2))
        stroke(INK_BLACK, [(cx + sgn * 110, cy - 28), (cx + sgn * 150, cy - 70)], lambda u: 6 * (1 - u) + 1)
        stroke(shade(SKIN, 0.5), lid_bot, lambda u: 2)
        brow = [(cx - sgn * 110, cy - 54), (cx - sgn * 30, cy - 74), (cx + sgn * 60, cy - 78), (cx + sgn * 150, cy - 116)]
        stroke(INK_BLACK, brow, lambda u: 5 + 17 * math.sin(u * math.pi) ** 0.7)
    # sleeve + hand sword-finger
    sleeve = _smooth([(40, 800), (120, 650), (330, 560), (490, 650), (540, 800)], 2)
    poly((28, 38, 48), sleeve)
    stroke(OFFWHITE, [(140, 640), (330, 560), (470, 640)], lambda u: 3)
    stroke(CINNABAR, [(100, 720), (232, 612), (396, 590)], lambda u: 4 * (1 - u) + 1)
    hand = _smooth([(236, 800), (222, 700), (256, 626), (330, 598), (396, 624), (424, 690), (412, 800)], 3)
    poly(SKIN, hand)
    pygame.draw.polygon(big, shade(SKIN, 0.55) + (255,), P(hand), 2 * S)
    for fx0, fy0, ln, w in ((296, 604, 250, 16), (342, 602, 262, 16)):
        a = -1.24
        tip = (fx0 + math.cos(a) * ln, fy0 + math.sin(a) * ln)
        nn = (-math.sin(a), math.cos(a))
        poly(SKIN, [(fx0 + nn[0] * w, fy0 + nn[1] * w), (tip[0] + nn[0] * (w - 4), tip[1] + nn[1] * (w - 4)), (tip[0] - nn[0] * (w - 4), tip[1] - nn[1] * (w - 4)), (fx0 - nn[0] * w, fy0 - nn[1] * w)])
        pygame.draw.circle(big, SKIN + (255,), (int(tip[0] * S), int(tip[1] * S)), (w - 4) * S)
        line(shade(SKIN, 0.55), (fx0 + nn[0] * w, fy0 + nn[1] * w), (tip[0] + nn[0] * (w - 4), tip[1] + nn[1] * (w - 4)), 2)
        line(shade(SKIN, 0.55), (fx0 - nn[0] * w, fy0 - nn[1] * w), (tip[0] - nn[0] * (w - 4), tip[1] - nn[1] * (w - 4)), 2)
        pygame.draw.circle(big, col + (255,), (int(tip[0] * S), int(tip[1] * S)), 5 * S)
    thumb = _smooth([(330, 700), (372, 664), (418, 650), (432, 676), (396, 716), (340, 730)], 3)
    poly(SKIN, thumb)
    pygame.draw.polygon(big, shade(SKIN, 0.55) + (255,), P(thumb), 2 * S)
    for kx, ky in ((368, 632), (396, 646), (416, 668)):
        line(shade(SKIN, 0.6), (kx - 16, ky + 6), (kx + 12, ky - 6), 2)
    tipx, tipy = 296 + math.cos(-1.24) * 250, 604 + math.sin(-1.24) * 250
    addglow((tipx + 30, tipy), 100, col, 0.85)
    beam = [(tipx + 30, tipy), (tipx + 190, tipy - 190), (_UW + 40, 0)]
    stroke(OFFWHITE, beam[:2], lambda u: 6 * (1 - u) + 1)
    stroke(col, [(tipx + 30, tipy), (tipx + 150, tipy - 150), (tipx + 330, tipy - 330)], lambda u: 10 * (1 - u) + 1)
    # slanted edge + calligraphy
    cut = pygame.Surface((_UW * S, _UH * S), pygame.SRCALPHA)
    pygame.draw.polygon(cut, (255, 255, 255, 255), P([(0, 0), (_UW - 50, 0), (_UW - 130, _UH), (0, _UH)]))
    big.blit(cut, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    pygame.draw.aaline(big, col, ((_UW - 50) * S, 0), ((_UW - 130) * S, _UH * S))
    line(col, (_UW - 58, 0), (_UW - 138, _UH), 3)
    _calligraphy(big, name, col, S, 850, 70, _UH - 140)
    return pygame.transform.smoothscale(big, (pw, ph)), col


def _calligraphy(big, name, col, S, cx, top, avail):
    n = len(name)
    size = int(min(124, avail / n * 0.95))
    fnt_size = size * S
    for i, ch in enumerate(name):
        cy = top + (i + 0.5) * (avail / n)
        rot = math.sin(i * 1.7) * 3.2
        base = fonts.get(fnt_size).render(ch, True, OFFWHITE)
        out = pygame.Surface((base.get_width() + 40 * S, base.get_height() + 40 * S), pygame.SRCALPHA)
        cc = (out.get_width() // 2, out.get_height() // 2)
        dark = fonts.get(fnt_size).render(ch, True, INK_BLACK)
        tint = fonts.get(fnt_size).render(ch, True, col)
        for ang in range(0, 360, 30):
            ox, oy = math.cos(math.radians(ang)) * 5 * S, math.sin(math.radians(ang)) * 5 * S
            out.blit(dark, dark.get_rect(center=(cc[0] + ox, cc[1] + oy)))
        out.blit(tint, tint.get_rect(center=(cc[0] + 7 * S, cc[1] + 7 * S)))
        for ox, oy in ((-1, 0), (1, 0), (0, 1), (0, -1), (0, 0)):
            out.blit(base, base.get_rect(center=(cc[0] + ox * 1.5 * S, cc[1] + oy * 1.5 * S)))
        out = pygame.transform.rotate(out, rot)
        big.blit(out, out.get_rect(center=(cx * S, cy * S)))


# ------------------------------------------------------------------ VFX
class VfxHelpers:
    """程序化技能特效。progress 均为 0..1；t 为秒。"""

    @staticmethod
    def sword_slash(surface, x, y, facing, progress, radius=120, color=CYAN, thickness=44, sweep=2.3):
        """普攻剑弧。以 (x, y) 为圆心，向 facing 方向由上至下扫出月牙。"""
        f = 1 if facing >= 0 else -1
        p = clamp(progress)
        head = lerp(-sweep / 2, sweep / 2, ease_out(p * 1.15))
        tail = max(-sweep / 2, head - sweep * 0.85)
        fade = 1 - ease_in_out(clamp((p - 0.45) / 0.55))
        size = int(radius * 2 + thickness * 2 + 20)
        lay = _layer("slash", size, size, False)
        c = size // 2
        n = 22
        outer, inner = [], []
        for i in range(n + 1):
            u = i / n
            a = lerp(tail, head, u)
            w = thickness * (math.sin(u * math.pi * 0.5) ** 1.3)
            outer.append((c + f * math.cos(a) * (radius + w * 0.35), c + math.sin(a) * (radius + w * 0.35)))
            inner.append((c + f * math.cos(a) * (radius - w * 0.65), c + math.sin(a) * (radius - w * 0.65)))
        pygame.draw.polygon(lay, shade(color, 0.55 * fade), outer + inner[::-1])
        core = []
        core_in = []
        for i in range(n + 1):
            u = i / n
            a = lerp(tail, head, u)
            w = thickness * (math.sin(u * math.pi * 0.5) ** 1.3)
            core.append((c + f * math.cos(a) * (radius + 2), c + math.sin(a) * (radius + 2)))
            core_in.append((c + f * math.cos(a) * (radius - w * 0.25), c + math.sin(a) * (radius - w * 0.25)))
        pygame.draw.polygon(lay, shade(mix(color, OFFWHITE, 0.6), fade), core + core_in[::-1])
        surface.blit(lay, (x - c, y - c), special_flags=pygame.BLEND_RGB_ADD)
        hp = (x + f * math.cos(head) * radius, y + math.sin(head) * radius)
        add_glow(surface, hp, 40, color, fade)

    @staticmethod
    def spirit_sword(surface, x, y, angle, length=64, color=GOLD, t=0.0, trail=0.0):
        """飞剑。angle 为剑尖朝向（弧度，屏幕坐标）；trail 为拖尾长度倍数 0..2。"""
        d = (math.cos(angle), math.sin(angle))
        n = (-d[1], d[0])
        L = length
        if trail > 0.01:
            tl = L * trail
            tpts = [(x - d[0] * L * 0.3, y - d[1] * L * 0.3), (x - d[0] * (L * 0.3 + tl) + n[0] * 5, y - d[1] * (L * 0.3 + tl) + n[1] * 5),
                    (x - d[0] * (L * 0.3 + tl) - n[0] * 5, y - d[1] * (L * 0.3 + tl) - n[1] * 5)]
            sz = int(L * 4)
            lay = _layer("sstrail", sz, sz, False)
            c = sz // 2
            pygame.draw.polygon(lay, shade(color, 0.4), [(c + (px - x) * 1, c + (py - y)) for px, py in tpts])
            surface.blit(lay, (x - c, y - c), special_flags=pygame.BLEND_RGB_ADD)
        pts = [(x + d[0] * L, y + d[1] * L), (x + d[0] * L * 0.2 + n[0] * L * 0.08, y + d[1] * L * 0.2 + n[1] * L * 0.08),
               (x - d[0] * L * 0.08 + n[0] * L * 0.08, y - d[1] * L * 0.08 + n[1] * L * 0.08),
               (x - d[0] * L * 0.08 - n[0] * L * 0.08, y - d[1] * L * 0.08 - n[1] * L * 0.08),
               (x + d[0] * L * 0.2 - n[0] * L * 0.08, y + d[1] * L * 0.2 - n[1] * L * 0.08)]
        pygame.draw.polygon(surface, mix(OFFWHITE, color, 0.35), pts)
        pygame.draw.aaline(surface, OFFWHITE, (x + d[0] * L, y + d[1] * L), (x - d[0] * L * 0.06, y - d[1] * L * 0.06))
        pygame.draw.line(surface, color, (x - d[0] * L * 0.06 + n[0] * L * 0.17, y - d[1] * L * 0.06 + n[1] * L * 0.17),
                         (x - d[0] * L * 0.06 - n[0] * L * 0.17, y - d[1] * L * 0.06 - n[1] * L * 0.17), 3)
        hilt = (x - d[0] * L * 0.28, y - d[1] * L * 0.28)
        pygame.draw.line(surface, shade(color, 0.7), (x - d[0] * L * 0.06, y - d[1] * L * 0.06), hilt, 3)
        for i in range(5):
            pygame.draw.circle(surface, CINNABAR, (int(hilt[0] - d[0] * i * 3 + math.sin(t * 9 + i) * 2), int(hilt[1] - d[1] * i * 3 + i * 1.5)), 2)
        add_glow(surface, (x + d[0] * L * 0.4, y + d[1] * L * 0.4), L * 0.7, color, 0.7)

    @staticmethod
    def shadow_clone(surface, x, y, facing=1, state="idle", t=0.0, alpha=0.5, color=CYAN):
        """分身残影：把剑修剪影染成青色半透明。"""
        w, h = 320, 300
        lay = _layer("clone", w, h)
        draw_cultivator(lay, w // 2, h - 40, facing, state, t)
        lay.fill(shade(color, 0.55) + (0,), special_flags=pygame.BLEND_RGB_ADD)
        lay.set_alpha(int(255 * clamp(alpha)))
        surface.blit(lay, (x - w // 2, y - h + 40))
        add_glow(surface, (x, y - 60), 70, color, 0.35 * alpha)

    @staticmethod
    def vine_bind(surface, x, y, progress, t, radius=110, fade=1.0):
        """缚地朱砂符纹：地面符阵 + 向上缠绕的藤蔓。"""
        p = ease_out(progress)
        fade = clamp(fade)
        rx, ry = radius, radius * 0.28
        w, h = int(rx * 2 + 60), 360
        lay = _layer("vine", w, h)
        cx, cy = w // 2, h - 60
        a = int(220 * fade)
        pygame.draw.ellipse(lay, CINNABAR + (int(40 * fade * p),), pygame.Rect(cx - rx * p, cy - ry * p, rx * 2 * p, ry * 2 * p))
        pygame.draw.ellipse(lay, CINNABAR + (a,), pygame.Rect(cx - rx * p, cy - ry * p, rx * 2 * p, ry * 2 * p), 3)
        pygame.draw.ellipse(lay, GOLD + (int(a * 0.7),), pygame.Rect(cx - rx * p * 0.72, cy - ry * p * 0.72, rx * 1.44 * p, ry * 1.44 * p), 1)
        glyphs = "缚封镇禁"
        for i in range(8):
            ang = t * 0.9 + i * TAU / 8
            gx, gy = cx + math.cos(ang) * rx * p * 0.86, cy + math.sin(ang) * ry * p * 0.86
            g = _glyph(glyphs[i % 4], 18, GOLD).copy()
            g.set_alpha(int(a * p))
            lay.blit(g, g.get_rect(center=(gx, gy)))
        for k in range(3):
            pts = []
            hh = 190 * p
            for i in range(22):
                u = i / 21
                ang = t * 1.4 + k * TAU / 3 + u * 9.5
                r_ = (rx * 0.42) * (1 - u * 0.35)
                pts.append((cx + math.cos(ang) * r_, cy - u * hh + math.sin(ang) * r_ * 0.3))
            front = [pt for i, pt in enumerate(pts)]
            pygame.draw.lines(lay, shade(CINNABAR, 0.7) + (int(255 * fade),), False, front, 5)
            pygame.draw.lines(lay, CINNABAR + (int(255 * fade),), False, front, 3)
            pygame.draw.lines(lay, GOLD + (int(200 * fade),), False, front[::2], 1)
            for i in range(2, 22, 5):
                tx, ty = pts[i]
                pygame.draw.polygon(lay, CINNABAR + (int(255 * fade),), [(tx, ty), (tx + 8 * (1 if (i + k) % 2 else -1), ty - 5), (tx + 2, ty - 10)])
        surface.blit(lay, (x - cx, y - cy))
        add_glow(surface, (x, y), int(rx * 1.2), shade(CINNABAR, 0.3), p * fade)

    @staticmethod
    def fire_lotus(surface, x, y, progress, t, waves=3, radius=160):
        """三重浪业火红莲：由内向外三波花瓣火焰。"""
        waves = max(1, int(waves))
        size_w, size_h = int(radius * 2 + 120), int(radius + 220)
        lay = _layer("lotus", size_w, size_h, False)
        cx, cy = size_w // 2, size_h - 70
        for wv in range(waves):
            start = wv * 0.2
            p = clamp((progress - start) / (1 - start * 0.9))
            if p <= 0:
                continue
            R = radius * (0.38 + 0.62 * (wv + 1) / waves) * ease_out(p)
            fade = (1 - p) ** 0.6 * (0.55 + 0.45 * math.sin(clamp(p * 5) * math.pi / 2))
            petals = 9 + wv * 3
            order = sorted(range(petals), key=lambda i: math.sin(i * TAU / petals + wv))
            for i in order:
                ang = i * TAU / petals + wv * 0.3 + t * 0.2
                bx, by = cx + math.cos(ang) * R, cy + math.sin(ang) * R * 0.3
                hgt = (70 + 38 * (waves - wv)) * (0.55 + 0.45 * math.sin(p * math.pi)) * (0.85 + 0.15 * math.sin(t * 9 + i * 2))
                lean = math.cos(ang) * 14
                wdt = 17 + 5 * wv
                for scale, col, kk in ((1.0, shade(EMBER, 0.55 * fade), 1.0), (0.78, shade(GOLD, 0.7 * fade), 0.9), (0.42, shade(mix(GOLD, OFFWHITE, 0.5), 0.8 * fade), 0.8)):
                    pts_l, pts_r = [], []
                    for j in range(9):
                        u = j / 8
                        cxp = bx + (lean + math.sin(t * 8 + i) * 4) * (u ** 1.6) * kk
                        wid = wdt * scale * (math.sin(math.pi * (u * 0.82 + 0.06)) ** 0.9) * (1 - u * 0.25)
                        yy = by - hgt * scale * u
                        pts_l.append((cxp - wid, yy))
                        pts_r.append((cxp + wid, yy))
                    pygame.draw.polygon(lay, col, pts_l + pts_r[::-1])
            pygame.draw.ellipse(lay, shade(EMBER, 0.7 * fade), pygame.Rect(cx - R, cy - R * 0.3, R * 2, R * 0.6), 3)
        surface.blit(lay, (x - cx, y - cy), special_flags=pygame.BLEND_RGB_ADD)
        add_glow(surface, (x, y - 20), int(radius * 1.4), shade(EMBER, 0.5), clamp(math.sin(clamp(progress) * math.pi)))

    @staticmethod
    def thunder_pillar(surface, x, y, progress, t, width=70, top=-20):
        """破空天雷柱：先落点预警，后雷柱劈落并衰减。"""
        p = clamp(progress)
        warn = 0.28
        gh = max(20, y - top)
        rx, ry = width * 1.3, width * 0.32
        if p < warn:
            k = p / warn
            sz_w, sz_h = int(rx * 2 + 20), int(ry * 2 + 20)
            lay = _layer("tpwarn", sz_w, sz_h)
            pygame.draw.ellipse(lay, THUNDER + (int(80 + 150 * k),), pygame.Rect(10 + rx * (1 - k), 10 + ry * (1 - k), rx * 2 * k, ry * 2 * k), 3)
            pygame.draw.ellipse(lay, OFFWHITE + (int(120 * k),), pygame.Rect(10 + rx * (1 - k) + 6, 10 + ry * (1 - k) + 2, (rx * 2 * k) - 12, (ry * 2 * k) - 4), 1)
            surface.blit(lay, (x - sz_w // 2, y - sz_h // 2))
            pygame.draw.line(surface, shade(THUNDER, 0.3 + 0.7 * k), (x, top), (x, y), 1)
            add_glow(surface, (x, y), 60, THUNDER, k)
            return
        k = (p - warn) / (1 - warn)
        inten = (1 - k) ** 1.4 * (0.75 + 0.25 * math.sin(t * 90))
        w = width * (0.35 + 0.65 * min(1, (k * 6))) * (1 - k * 0.55)
        col_w = int(w * 3)
        col = _glows.get(("pillar", col_w))
        if col is None:
            col = pygame.Surface((col_w, 4))
            for ix in range(col_w):
                v = 1 - abs(ix - col_w / 2) / (col_w / 2)
                pygame.draw.line(col, shade(THUNDER, v ** 2.2), (ix, 0), (ix, 3))
            _glows[("pillar", col_w)] = col
        strip = pygame.transform.scale(col, (col_w, int(gh)))
        surface.blit(strip, (x - col_w // 2, top), special_flags=pygame.BLEND_RGB_ADD)
        rnd = random.Random(int(t * 40) + int(x))
        pts = [(x, top)]
        yy = top
        while yy < y:
            yy += rnd.uniform(26, 52)
            pts.append((x + rnd.uniform(-w * 0.5, w * 0.5), min(yy, y)))
        pts[-1] = (x, y)
        lay_w = int(width * 6)
        lay = _layer("tpcore", lay_w, int(gh) + 10, False)
        ox = x - lay_w // 2
        lp = [(px - ox, py - top) for px, py in pts]
        pygame.draw.lines(lay, shade(THUNDER, inten), False, lp, max(3, int(w * 0.5)))
        pygame.draw.lines(lay, shade(OFFWHITE, inten), False, lp, max(2, int(w * 0.18)))
        for i in range(1, len(lp) - 1):
            if rnd.random() < 0.6:
                a = lp[i]
                b = (a[0] + rnd.uniform(-70, 70), a[1] + rnd.uniform(20, 70))
                pygame.draw.line(lay, shade(THUNDER, inten * 0.8), a, b, 2)
        surface.blit(lay, (ox, top), special_flags=pygame.BLEND_RGB_ADD)
        ring_r = int(width * (1.0 + 2.2 * ease_out(k * 1.6)))
        lay2 = _layer("tpimpact", ring_r * 2 + 20, int(ring_r * 0.5) + 20)
        pygame.draw.ellipse(lay2, THUNDER + (int(230 * inten),), pygame.Rect(10, 10, ring_r * 2, ring_r * 0.5), 4)
        pygame.draw.ellipse(lay2, OFFWHITE + (int(200 * inten),), pygame.Rect(10 + ring_r * 0.3, 10 + ring_r * 0.075, ring_r * 1.4, ring_r * 0.35), 2)
        surface.blit(lay2, (x - ring_r - 10, y - ring_r * 0.25 - 10))
        add_glow(surface, (x, y), int(width * 2.4), THUNDER, inten)

    @staticmethod
    def ink_splatter(surface, x, y, progress, color=INK_BLACK, rim=CYAN, seed=0, radius=48):
        """水墨飞溅印。progress 0..1，后段淡出。"""
        p = clamp(progress)
        rnd = random.Random(seed)
        fade = 1 - ease_in_out(clamp((p - 0.5) / 0.5))
        grow = ease_out(p * 3)
        size = int(radius * 5)
        lay = _layer("splat", size, size)
        c = size // 2
        for _ in range(7):
            ox, oy = rnd.uniform(-1, 1) * radius * 0.35 * grow, rnd.uniform(-1, 1) * radius * 0.35 * grow
            pygame.draw.circle(lay, color + (int(255 * fade),), (int(c + ox), int(c + oy)), int(radius * 0.4 * grow * rnd.uniform(0.6, 1)))
        for _ in range(26):
            a = rnd.uniform(0, TAU)
            d = radius * rnd.uniform(0.5, 2.1) * grow
            r_ = max(1, int(rnd.uniform(1.5, 6) * (1.2 - d / (radius * 2.5))))
            px, py = c + math.cos(a) * d, c + math.sin(a) * d
            if d > radius * 0.9:
                _stroke(lay, color + (int(255 * fade),), [(c + math.cos(a) * d * 0.55, c + math.sin(a) * d * 0.55), (px, py)], lambda u, r_=r_: 0.6 + (r_ * 0.55) * u)
            pygame.draw.circle(lay, color + (int(255 * fade),), (int(px), int(py)), r_)
        pygame.draw.circle(lay, rim + (int(180 * fade),), (c, c), int(radius * 0.46 * grow), 1)
        surface.blit(lay, (x - c, y - c))


class InkParticles:
    """水墨飞溅与火花粒子池。emit_ink / emit_spark / update(dt) / draw(surface)。"""

    def __init__(self, cap=400):
        self.cap = cap
        self.items = []

    def emit_ink(self, x, y, n=14, color=CYAN, speed=240.0):
        for _ in range(n):
            a = random.uniform(-math.pi, 0.4)
            s = random.uniform(0.3, 1.0) * speed
            self._add([x, y, math.cos(a) * s, math.sin(a) * s, random.uniform(0.5, 1.0), random.uniform(0.5, 1.0), color, random.uniform(2, 6), 0])

    def emit_spark(self, x, y, n=16, color=GOLD, speed=360.0):
        for _ in range(n):
            a = random.random() * TAU
            s = random.uniform(0.3, 1.0) * speed
            self._add([x, y, math.cos(a) * s, math.sin(a) * s, random.uniform(0.25, 0.6), 0.6, color, random.uniform(1.0, 2.4), 1])

    def _add(self, p):
        if len(self.items) < self.cap:
            p[4] = p[4]
            p.append(p[4])
            self.items.append(p)

    def update(self, dt):
        out = []
        for p in self.items:
            p[4] -= dt
            if p[4] <= 0:
                continue
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += (620.0 if p[8] == 0 else 260.0) * dt
            p[2] *= 0.985
            out.append(p)
        self.items = out

    def draw(self, surface):
        for x, y, vx, vy, life, _, color, size, kind, life0 in self.items:
            k = clamp(life / life0)
            if kind == 1:
                sp = math.hypot(vx, vy) or 1
                pygame.draw.line(surface, shade(color, k), (x, y), (x - vx / sp * 8 * size * k, y - vy / sp * 8 * size * k), max(1, int(size)))
            else:
                r = max(1, int(size * (0.5 + 0.5 * k)))
                pygame.draw.circle(surface, shade(color, 0.7 * k), (int(x), int(y)), r + 1)
                pygame.draw.circle(surface, INK_BLACK, (int(x), int(y)), r)
