"""横版演示场景 + HUD + 特效。输入层把印送入 SealEngine，表现层只订阅事件总线。"""

import math
import random

import pygame

from . import fonts
from .audio import Audio
from .bus import EventBus
from .engine import SealEngine
from .seals import KEY_NAMES, KEY_TO_SEAL, SEALS
from .skills import QINGMING, SKILLS, TAIYI, XUANSHUI

W, H = 1280, 800
GROUND = 520
WORLD_W = 3200

GOLD = (255, 224, 140)
JADE = (130, 230, 200)
INK = (14, 16, 32)

_glow_cache = {}


def glow(radius, color):
    key = (radius, color)
    s = _glow_cache.get(key)
    if s is None:
        s = pygame.Surface((radius * 2, radius * 2))
        for r in range(radius, 0, -2):
            k = (1 - r / radius) ** 2
            pygame.draw.circle(s, tuple(int(c * k) for c in color), (radius, radius), r)
        _glow_cache[key] = s
    return s


def add_glow(surf, pos, radius, color):
    g = glow(int(radius), color)
    surf.blit(g, (pos[0] - g.get_width() // 2, pos[1] - g.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)


def lerp(a, b, t):
    return a + (b - a) * t


class Dummy:
    def __init__(self, x):
        self.x = x
        self.max_hp = 360
        self.hp = self.max_hp
        self.hit = 0.0
        self.shoot = random.uniform(1.5, 3.5)
        self.dead_t = 0.0

    @property
    def alive(self):
        return self.hp > 0

    @property
    def center(self):
        return (self.x, GROUND - 60)


class Game:
    def __init__(self, surface=None, camera_factory=None, cam_gate=True):
        self.screen = surface
        self.bus = EventBus()
        self.engine = SealEngine(self.bus)
        self.audio = Audio()
        self.camera_factory = camera_factory
        self.camera = None
        self.cam_gate = cam_gate
        self.held = set()
        self.time = 0.0
        self.scale = 1.0
        self.hitstop = 0.0

        self.px, self.py = 300.0, float(GROUND)
        self.pvx, self.pvy = 0.0, 0.0
        self.facing = 1
        self.hp = 100.0
        self.shield = 0.0
        self.shield_hp = 0.0

        self.dummies = [Dummy(900), Dummy(1500), Dummy(2150), Dummy(2700)]
        self.swords = []
        self.orbs = []
        self.parts = []
        self.rings = []
        self.floaters = []
        self.flash = 0.0
        self.flash_color = (255, 255, 255)
        self.shake = 0.0
        self.banner = None
        self.key_flash = {}
        self.fail_flash = 0.0

        self._bg = self._make_bg()
        self._ridges = self._make_ridges()
        self._stars = [(random.random() * W, random.random() * 330, random.random()) for _ in range(90)]
        self._wire()

    # ------------------------------------------------------------ events
    def _wire(self):
        b = self.bus
        b.on("armed", self._on_armed)
        b.on("seal_matched", self._on_seal)
        b.on("checkpoint", self._on_checkpoint)
        b.on("rollback", self._on_rollback)
        b.on("wrong_seal", self._on_wrong)
        b.on("cancelled", self._on_cancel)
        b.on("skill_committed", self._on_cast)
        b.on("cooldown_blocked", self._on_blocked)

    def _on_armed(self):
        self.rings.append([self.px, self.py - 40, 0.0, 0.5, JADE, 70])

    def _on_seal(self, index, seal, node_depth, candidates):
        self.audio.seal(index)
        self._burst(self.px, self.py - 50, 10, GOLD, 120)

    def _on_checkpoint(self, depth):
        self.audio.checkpoint()
        self.rings.append([self.px, self.py - 40, 0.0, 0.7, GOLD, 170])
        self.shake = max(self.shake, 4)
        self._burst(self.px, self.py - 40, 30, GOLD, 220)

    def _on_rollback(self, depth, reason):
        self.audio.fail()
        self.fail_flash = 0.3
        self.shake = max(self.shake, 6)
        self._burst(self.px, self.py - 50, 14, (255, 90, 90), 160)

    def _on_wrong(self, seal):
        self.key_flash[seal] = (-0.25, (255, 90, 90))

    def _on_cancel(self, reason):
        self._burst(self.px, self.py - 50, 12, (150, 160, 190), 100)

    def _on_blocked(self, skill, remaining):
        self.audio.fail()
        self._show_banner(f"{skill.name} {remaining:0.0f}s", (160, 170, 200), 0.9, 44)

    def _on_cast(self, skill, power, seals, partial):
        self.audio.cast(power)
        label = skill.name if not partial else f"{skill.name}·{seals}印"
        big = power >= 1.0 and skill is TAIYI
        self._show_banner(label, skill.color, 1.8 if big else 1.2, 96 if big else 72)
        self.flash = 0.55 if big else 0.25 + 0.25 * power
        self.flash_color = skill.color
        self.shake = max(self.shake, 14 if big else 5)
        self.rings.append([self.px, self.py - 40, 0.0, 0.8, skill.color, 260 if big else 140])
        if big:
            self.hitstop = 0.14
        fx = self.facing
        if skill is QINGMING:
            self.swords.append(
                {"x": self.px + fx * 50, "y": self.py - 70, "vx": fx * 1000.0, "vy": 0.0,
                 "mode": "straight", "dmg": 55, "pierce": True, "color": skill.color, "t": 0.0,
                 "life": 1.4, "hit": set(), "len": 70}
            )
        elif skill is XUANSHUI:
            self.shield = 6.0
            self.shield_hp = 90.0
        else:
            n = max(2, round(18 * power))
            t0 = self.time + 0.55
            for i in range(n):
                self.swords.append(
                    {"mode": "orbit", "i": i, "n": n, "launch": t0 + i * 0.035, "dmg": 34,
                     "color": skill.color, "x": self.px, "y": self.py, "vx": 0.0, "vy": 0.0,
                     "pierce": False, "hit": set(), "t": 0.0, "life": 2.5, "len": 60}
                )

    def _show_banner(self, text, color, dur, size):
        self.banner = {"text": text, "color": color, "t": dur, "dur": dur, "size": size}

    # ------------------------------------------------------------ fx helpers
    def _burst(self, x, y, n, color, speed):
        for _ in range(n):
            a = random.random() * math.tau
            s = random.uniform(0.3, 1.0) * speed
            self.parts.append(
                [x, y, math.cos(a) * s, math.sin(a) * s - 40, random.uniform(0.3, 0.8), color, random.uniform(2, 4)]
            )

    def _floater(self, x, y, text, color):
        self.floaters.append([x, y, 0.8, text, color])

    # ------------------------------------------------------------ camera
    def toggle_camera(self):
        if self.camera is not None:
            self.camera.stop()
            self.camera = None
            return
        if self.camera_factory:
            self.camera = self.camera_factory()
            self.camera.start()

    # ------------------------------------------------------------ input
    def on_key(self, name):
        seal = KEY_TO_SEAL.get(name)
        if seal:
            self.key_flash[seal] = (0.2, GOLD)
            self.engine.feed_key(seal)
        elif name == "e":
            self.engine.release()
        elif name == "x":
            self.engine.cancel()
        elif name in ("w", "space") and self.py >= GROUND:
            self.pvy = -760.0
        elif name == "c":
            self.toggle_camera()
        elif name == "r":
            for k in self.engine.cooldowns:
                self.engine.cooldowns[k] = 0.0
            for d in self.dummies:
                d.hp = d.max_hp

    def _pump_camera(self, shift_held):
        cam = self.camera
        if cam is None:
            return
        gate = shift_held or not self.cam_gate
        last = None
        while True:
            try:
                t, seal, conf = cam.samples.get_nowait()
            except Exception:
                break
            dt = 1 / 30 if last is None else max(0.0, min(0.1, t - last))
            last = t
            self.engine.feed_cam(seal, conf, dt, gate)
            if seal:
                self.key_flash[seal] = (0.08, JADE)

    # ------------------------------------------------------------ update
    def update(self, dt, shift_held=False):
        if self.hitstop > 0:
            self.hitstop -= dt
            dt *= 0.08
        self.time += dt
        self._pump_camera(shift_held)
        self.engine.update(dt)

        speed = 330.0 * (0.6 if self.engine.armed else 1.0)
        move = (("d" in self.held) - ("a" in self.held))
        self.pvx = move * speed
        if move:
            self.facing = 1 if move > 0 else -1
        self.px = max(40, min(WORLD_W - 40, self.px + self.pvx * dt))
        self.pvy += 2100 * dt
        self.py += self.pvy * dt
        if self.py >= GROUND:
            self.py, self.pvy = float(GROUND), 0.0

        self.shield = max(0.0, self.shield - dt)
        if self.shield <= 0:
            self.shield_hp = 0.0
        self.fail_flash = max(0.0, self.fail_flash - dt)
        self.flash = max(0.0, self.flash - dt * 1.4)
        self.shake = max(0.0, self.shake - dt * 30)
        if self.banner:
            self.banner["t"] -= dt
            if self.banner["t"] <= 0:
                self.banner = None
        for k in list(self.key_flash):
            v, c = self.key_flash[k]
            v = v - dt if v > 0 else v + dt
            if abs(v) < 0.02:
                del self.key_flash[k]
            else:
                self.key_flash[k] = (v, c)

        self._update_dummies(dt)
        self._update_swords(dt)
        self._update_orbs(dt)
        for p in self.parts:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 200 * dt
            p[4] -= dt
        self.parts = [p for p in self.parts if p[4] > 0]
        for r in self.rings:
            r[2] += dt
        self.rings = [r for r in self.rings if r[2] < r[3]]
        for f in self.floaters:
            f[1] -= 50 * dt
            f[2] -= dt
        self.floaters = [f for f in self.floaters if f[2] > 0]

        if self.engine.armed and random.random() < 0.5:
            a = random.random() * math.tau
            self.parts.append(
                [self.px + math.cos(a) * 40, self.py - 50 + math.sin(a) * 50, 0, -40, 0.6, JADE, 2]
            )

    def _update_dummies(self, dt):
        for d in self.dummies:
            d.hit = max(0.0, d.hit - dt)
            if not d.alive:
                d.dead_t += dt
                if d.dead_t > 4.0:
                    d.hp, d.dead_t = d.max_hp, 0.0
                continue
            d.shoot -= dt
            if d.shoot <= 0 and abs(d.x - self.px) < 800:
                d.shoot = random.uniform(2.5, 4.0)
                dx, dy = self.px - d.x, (self.py - 50) - (GROUND - 90)
                n = math.hypot(dx, dy) or 1
                self.orbs.append([d.x, GROUND - 90, dx / n * 300, dy / n * 300, 5.0])

    def _update_swords(self, dt):
        keep = []
        for s in self.swords:
            s["t"] += dt
            if s["mode"] == "orbit":
                ang = -math.pi / 2 + (s["i"] - (s["n"] - 1) / 2) * (math.pi * 1.5 / max(1, s["n"] - 1) if s["n"] > 1 else 0)
                r = 120
                s["x"] = self.px + math.cos(ang) * r
                s["y"] = self.py - 130 + math.sin(ang) * r * 0.6
                s["ang"] = ang
                if self.time >= s["launch"]:
                    s["mode"] = "homing"
                    s["t"] = 0.0
                    sp = 1100.0
                    s["vx"], s["vy"] = math.cos(ang) * sp * 0.4, math.sin(ang) * sp * 0.4 - 100
                keep.append(s)
                continue
            if s["mode"] == "homing":
                tgt = self._nearest_dummy(s["x"], s["y"])
                if tgt:
                    tx, ty = tgt.center
                else:
                    tx, ty = s["x"] + self.facing * 600, s["y"]
                dx, dy = tx - s["x"], ty - s["y"]
                n = math.hypot(dx, dy) or 1
                sp = 1150.0
                k = min(1.0, dt * 9)
                s["vx"] = lerp(s["vx"], dx / n * sp, k)
                s["vy"] = lerp(s["vy"], dy / n * sp, k)
            s["x"] += s["vx"] * dt
            s["y"] += s["vy"] * dt
            if s["vx"] or s["vy"]:
                s["ang"] = math.atan2(s["vy"], s["vx"])
            self.parts.append([s["x"], s["y"], 0, 0, 0.25, s["color"], 3])
            dead = s["t"] > s["life"] or s["x"] < -200 or s["x"] > WORLD_W + 200
            for d in self.dummies:
                if d.alive and id(d) not in s["hit"] and abs(s["x"] - d.x) < 34 and GROUND - 130 < s["y"] < GROUND + 10:
                    s["hit"].add(id(d))
                    d.hp -= s["dmg"]
                    d.hit = 0.15
                    self._burst(s["x"], s["y"], 10, s["color"], 200)
                    self._floater(d.x, GROUND - 140, str(s["dmg"]), s["color"])
                    if not s["pierce"]:
                        dead = True
            if not dead:
                keep.append(s)
        self.swords = keep

    def _nearest_dummy(self, x, y):
        best, bd = None, 1e9
        for d in self.dummies:
            if d.alive:
                dist = abs(d.x - x) + abs(d.center[1] - y) * 0.3
                if dist < bd:
                    best, bd = d, dist
        return best

    def _update_orbs(self, dt):
        keep = []
        for o in self.orbs:
            o[0] += o[2] * dt
            o[1] += o[3] * dt
            o[4] -= dt
            hit_player = math.hypot(o[0] - self.px, o[1] - (self.py - 50)) < 36
            if hit_player:
                if self.shield > 0:
                    self.shield_hp -= 10
                    self._burst(o[0], o[1], 10, (120, 180, 255), 160)
                    if self.shield_hp <= 0:
                        self.shield = 0
                else:
                    self.hp -= 10
                    self.fail_flash = 0.15
                    self._burst(o[0], o[1], 10, (255, 80, 80), 160)
                    if self.hp <= 0:
                        self.hp = 100.0
                continue
            if o[4] > 0:
                keep.append(o)
        self.orbs = keep

    # ------------------------------------------------------------ draw
    def _make_bg(self):
        s = pygame.Surface((W, H))
        top, bot = (10, 12, 34), (58, 44, 86)
        for y in range(H):
            t = min(1.0, y / GROUND)
            pygame.draw.line(s, tuple(int(lerp(a, b, t)) for a, b in zip(top, bot)), (0, y), (W, y))
        return s

    def _make_ridges(self):
        rnd = random.Random(7)
        layers = []
        for i, (base, amp, col, par) in enumerate(
            [(380, 90, (40, 36, 74), 0.08), (430, 70, (28, 28, 58), 0.2), (480, 50, (18, 20, 44), 0.4)]
        ):
            ph = [rnd.random() * 6 for _ in range(3)]
            pts = []
            for x in range(-100, WORLD_W + 200, 30):
                y = base - amp * (0.5 + 0.5 * math.sin(x * 0.004 + ph[0])) * (0.6 + 0.4 * math.sin(x * 0.011 + ph[1]))
                y -= amp * 0.35 * abs(math.sin(x * 0.0023 + ph[2])) ** 3
                pts.append((x, y))
            layers.append((pts, col, par))
        return layers

    def draw(self, surf=None):
        surf = surf or self.screen
        cam_x = max(0, min(WORLD_W - W, self.px - W * 0.42))
        ox = oy = 0
        if self.shake > 0.5:
            ox = random.uniform(-self.shake, self.shake)
            oy = random.uniform(-self.shake, self.shake)
        world = pygame.Surface((W, H))
        world.blit(self._bg, (0, 0))
        self._draw_sky(world, cam_x)
        self._draw_ground(world, cam_x)
        for d in self.dummies:
            self._draw_dummy(world, d, cam_x)
        self._draw_player(world, cam_x)
        self._draw_swords(world, cam_x)
        for o in self.orbs:
            p = (int(o[0] - cam_x), int(o[1]))
            add_glow(world, p, 26, (140, 40, 40))
            pygame.draw.circle(world, (255, 140, 120), p, 7)
        for p in self.parts:
            pos = (int(p[0] - cam_x), int(p[1]))
            a = max(0.0, min(1.0, p[4] * 2))
            c = tuple(int(v * a) for v in p[5])
            pygame.draw.circle(world, c, pos, max(1, int(p[6] * a + 0.5)))
        for r in self.rings:
            t = r[2] / r[3]
            rad = int(r[5] * (1 - (1 - t) ** 2))
            c = tuple(int(v * (1 - t)) for v in r[4])
            pygame.draw.circle(world, c, (int(r[0] - cam_x), int(r[1])), max(2, rad), 3)
        for f in self.floaters:
            img = fonts.get(26).render(f[3], True, f[4])
            world.blit(img, (f[0] - cam_x - img.get_width() // 2, f[1]))
        if self.flash > 0:
            ov = pygame.Surface((W, H))
            ov.fill(tuple(int(c * self.flash * 0.4) for c in self.flash_color))
            world.blit(ov, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        if self.fail_flash > 0:
            ov = pygame.Surface((W, H))
            ov.fill((int(120 * self.fail_flash / 0.3), 0, 0))
            world.blit(ov, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        surf.fill(INK)
        surf.blit(world, (ox, oy))
        self._draw_hud(surf)

    def _draw_sky(self, s, cam_x):
        for x, y, b in self._stars:
            v = int(90 + 120 * b * (0.6 + 0.4 * math.sin(self.time * 1.5 + x)))
            s.set_at((int(x), int(y)), (v, v, min(255, v + 30)))
        add_glow(s, (980, 140), 150, (80, 80, 110))
        pygame.draw.circle(s, (235, 232, 215), (980, 140), 46)
        for pts, col, par in self._ridges:
            poly = [(x - cam_x * par, y) for x, y in pts]
            poly = [(poly[0][0], GROUND + 80)] + poly + [(poly[-1][0], GROUND + 80)]
            pygame.draw.polygon(s, col, poly)

    def _draw_ground(self, s, cam_x):
        pygame.draw.rect(s, (14, 14, 28), (0, GROUND, W, H - GROUND))
        pygame.draw.line(s, (90, 84, 130), (0, GROUND), (W, GROUND), 2)
        start = int(cam_x // 60) * 60
        for x in range(start, start + W + 120, 60):
            sx = x - cam_x
            pygame.draw.line(s, (40, 38, 66), (sx, GROUND + 8), (sx - 20, GROUND + 28), 1)

    def _draw_dummy(self, s, d, cam_x):
        x = int(d.x - cam_x)
        if x < -80 or x > W + 80:
            return
        if not d.alive:
            pygame.draw.rect(s, (60, 50, 44), (x - 28, GROUND - 8, 56, 8))
            return
        col = (255, 220, 200) if d.hit > 0 else (150, 112, 74)
        pygame.draw.rect(s, col, (x - 10, GROUND - 120, 20, 120))
        pygame.draw.rect(s, col, (x - 44, GROUND - 100, 88, 14))
        pygame.draw.circle(s, col, (x, GROUND - 130), 16)
        pygame.draw.rect(s, (30, 30, 40), (x - 30, GROUND - 160, 60, 6))
        pygame.draw.rect(s, (220, 90, 90), (x - 30, GROUND - 160, int(60 * d.hp / d.max_hp), 6))

    def _draw_player(self, s, cam_x):
        x, y = int(self.px - cam_x), int(self.py)
        f = self.facing
        eng = self.engine
        if eng.armed:
            add_glow(s, (x, y - 50), 120, (30, 90, 80))
        if self.shield > 0:
            add_glow(s, (x, y - 50), 90, (30, 60, 130))
            a = self.shield / 6.0
            pygame.draw.circle(s, (int(110 * a + 40), int(170 * a + 40), 255), (x, y - 50), 68, 3)
        pygame.draw.polygon(s, (230, 235, 250), [(x - 18, y), (x + 18, y), (x + 12, y - 62), (x - 12, y - 62)])
        pygame.draw.polygon(s, (90, 120, 190), [(x - 18, y), (x + 18, y), (x + 15, y - 22), (x - 15, y - 22)])
        pygame.draw.circle(s, (240, 214, 190), (x, y - 74), 11)
        pygame.draw.rect(s, (30, 30, 50), (x - 12, y - 88, 24, 8))
        pygame.draw.line(s, (170, 170, 190), (x - f * 6, y - 20), (x - f * 20, y - 85), 3)
        pygame.draw.line(s, (240, 214, 190), (x + f * 8, y - 52), (x + f * 26, y - 62), 4)
        path = eng.node.path if eng.armed else ()
        for i, g in enumerate(path):
            a = self.time * 1.4 + i * math.tau / max(6, len(path))
            gx, gy = x + math.cos(a) * 72, y - 52 + math.sin(a) * 30
            img = fonts.get(26).render(g, True, GOLD, (0, 0, 0))
            s.blit(img, (gx - img.get_width() // 2, gy - img.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)

    def _draw_swords(self, s, cam_x):
        for sw in self.swords:
            x, y = sw["x"] - cam_x, sw["y"]
            ang = sw.get("ang", 0.0 if sw.get("vx", 1) >= 0 else math.pi)
            if sw["mode"] == "orbit":
                ang = sw["ang"] + 0.0
            L = sw["len"]
            dx, dy = math.cos(ang), math.sin(ang)
            add_glow(s, (int(x), int(y)), 34, tuple(c // 2 for c in sw["color"]))
            pygame.draw.line(s, (255, 255, 255), (x - dx * L * 0.5, y - dy * L * 0.5), (x + dx * L * 0.5, y + dy * L * 0.5), 3)
            pygame.draw.line(s, sw["color"], (x - dx * L * 0.5, y - dy * L * 0.5), (x + dx * L * 0.5, y + dy * L * 0.5), 1)

    # ------------------------------------------------------------ HUD
    def _text(self, surf, text, size, color, pos, anchor="topleft", additive=False):
        img = fonts.get(size).render(text, True, color, (0, 0, 0) if additive else None)
        r = img.get_rect(**{anchor: pos})
        surf.blit(img, r, special_flags=pygame.BLEND_RGB_ADD if additive else 0)
        return r

    def _draw_hud(self, surf):
        eng = self.engine
        self._draw_skill_panel(surf)
        pygame.draw.rect(surf, (40, 20, 30), (W // 2 - 120, 20, 240, 8))
        pygame.draw.rect(surf, (230, 90, 100), (W // 2 - 120, 20, int(240 * self.hp / 100), 8))

        if self.banner:
            b = self.banner
            t = b["t"] / b["dur"]
            a = min(1.0, t * 3) * min(1.0, (1 - t) * 8 + 0.2)
            scale_pop = 1.0 + 0.25 * max(0.0, 1 - (1 - t) * 6)
            img = fonts.get(b["size"]).render(b["text"], True, tuple(int(c * a) for c in b["color"]), (0, 0, 0))
            if scale_pop != 1.0:
                img = img.convert(24)
                img = pygame.transform.smoothscale(img, (int(img.get_width() * scale_pop), int(img.get_height() * scale_pop)))
            surf.blit(img, img.get_rect(center=(W // 2, 190)), special_flags=pygame.BLEND_RGB_ADD)

        self._draw_tracks(surf)
        self._draw_keycaps(surf)
        self._draw_camera(surf)

    def _draw_skill_panel(self, surf):
        eng = self.engine
        for i, sk in enumerate(SKILLS):
            y = 20 + i * 60
            left = eng.cooldown_left(sk)
            ready = left <= 0
            col = sk.color if ready else tuple(c // 3 for c in sk.color)
            self._text(surf, sk.name, 22, col, (24, y))
            self._text(surf, "".join(sk.seals), 16, (170, 170, 200) if ready else (80, 80, 110), (24, y + 28))
            pygame.draw.rect(surf, (30, 30, 50), (24, y + 50, 180, 4))
            frac = 1.0 if ready else 1.0 - left / sk.cooldown
            pygame.draw.rect(surf, col, (24, y + 50, int(180 * frac), 4))

    def _draw_tracks(self, surf):
        eng = self.engine
        cands = eng.candidates
        if not cands:
            return
        cell, gap_in, gap_seg = 38, 4, 16
        row_h = 44
        base_y = 696 - len(cands) * row_h
        pulse = 0.6 + 0.4 * math.sin(self.time * 9)
        for ri, sk in enumerate(cands):
            y = base_y + ri * row_h
            n = len(sk.seals)
            widths = n * cell + (n - 1) * gap_in + (len(sk.segments) - 1) * (gap_seg - gap_in)
            name_w = 190
            x0 = (W - widths - name_w) // 2 + name_w
            on_path = True
            self._text(surf, sk.name, 20, sk.color, (x0 - 16, y + cell // 2), "midright")
            x = x0
            checks = set(sk.checkpoints)
            for i, g in enumerate(sk.seals):
                lit = i < eng.depth
                nxt = i == eng.depth
                rect = pygame.Rect(x, y, cell, cell)
                if lit:
                    pygame.draw.rect(surf, tuple(int(c * 0.55) for c in sk.color), rect, border_radius=8)
                    pygame.draw.rect(surf, sk.color, rect, 2, border_radius=8)
                    self._text(surf, g, 22, (20, 20, 30), rect.center, "center")
                else:
                    border = (255, 255, 255) if nxt else (80, 84, 120)
                    if nxt:
                        border = tuple(int(c * (0.55 + 0.45 * pulse)) for c in sk.color)
                        if eng.warning:
                            border = (255, 70, 70) if int(self.time * 12) % 2 else (120, 40, 40)
                    pygame.draw.rect(surf, (22, 24, 44), rect, border_radius=8)
                    pygame.draw.rect(surf, border, rect, 3 if nxt else 1, border_radius=8)
                    self._text(surf, g, 22, border if nxt else (90, 94, 130), rect.center, "center")
                x += cell
                if (i + 1) in checks:
                    reached = eng.depth >= i + 1
                    cx = x + gap_seg // 2
                    pts = [(cx, y + cell // 2 - 7), (cx + 6, y + cell // 2), (cx, y + cell // 2 + 7), (cx - 6, y + cell // 2)]
                    pygame.draw.polygon(surf, sk.color if reached else (60, 62, 96), pts)
                    x += gap_seg
                elif i < n - 1:
                    x += gap_in
            frac = eng.time_left / eng.cfg.step_timeout
            pygame.draw.rect(surf, (30, 30, 50), (x0, y + cell + 2, widths, 3))
            bc = (255, 80, 80) if eng.warning else sk.color
            pygame.draw.rect(surf, bc, (x0, y + cell + 2, int(widths * frac), 3))

    def _draw_keycaps(self, surf):
        cell, gap = 56, 10
        total = len(SEALS) * cell + (len(SEALS) - 1) * gap
        x = (W - total) // 2
        y = 716
        for g in SEALS:
            rect = pygame.Rect(x, y, cell, 64)
            fl = self.key_flash.get(g)
            bg, border = (24, 26, 48), (80, 84, 120)
            if fl:
                v, c = fl
                k = min(1.0, abs(v) / 0.2)
                bg = tuple(int(lerp(24, c[i], k * 0.7)) for i in range(3))
                border = c
            pygame.draw.rect(surf, bg, rect, border_radius=10)
            pygame.draw.rect(surf, border, rect, 2, border_radius=10)
            self._text(surf, g, 30, (230, 230, 245), (rect.centerx, rect.y + 24), "center")
            self._text(surf, KEY_NAMES[g], 16, (140, 146, 190), (rect.centerx, rect.bottom - 14), "center")
            x += cell + gap

    def _draw_camera(self, surf):
        cam = self.camera
        x, y = W - 212, 20
        if cam is None:
            self._text(surf, "C 摄像头", 16, (100, 104, 140), (W - 24, y), "topright")
            return
        if cam.status == "starting":
            self._text(surf, "摄像头 …", 16, (170, 170, 210), (W - 24, y), "topright")
            return
        if cam.status == "error":
            self._text(surf, "摄像头不可用", 16, (255, 120, 120), (W - 24, y), "topright")
            return
        data = cam.get_preview()
        if data:
            img = pygame.image.frombuffer(data, (192, 144), "RGB")
            surf.blit(img, (x, y))
            pygame.draw.rect(surf, (80, 84, 120), (x - 1, y - 1, 194, 146), 1)
        if cam.last_seal:
            self._text(surf, cam.last_seal, 40, JADE, (x + 96, y + 176), "center")
        self._text(surf, f"{cam.fps:0.0f}", 14, (120, 124, 160), (W - 24, y + 150), "topright")
