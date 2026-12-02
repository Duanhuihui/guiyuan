"""玄冥剑尊斗法台：输入层把印送入 SealEngine，Boss 由 boss.py 驱动，表现层只订阅事件总线。"""

import math
import random

import pygame

from . import boss as bossmod
from . import fonts
from . import ink_art as art
from .audio import Audio
from .boss import Boss
from .bus import EventBus
from .engine import SealEngine
from .lore import DEFEAT_EPILOGUE, VICTORY_EPILOGUE
from .seals import KEY_NAMES, KEY_TO_SEAL, SEALS
from .skills import FULONG, JIUTIAN, LIHUO, QINGMING, SKILLS, SUODI, WANXIANG, XUANSHUI

W, H = 1280, 800
GROUND = 520
WORLD_W = W

GOLD = art.GOLD
JADE = art.CYAN
CINNABAR = art.CINNABAR
INK = (8, 11, 16)
GRAY = (150, 154, 168)

PLAYER_HP = 100.0
PLAYER_SPEED = 330.0
JUMP_V = -760.0
GRAVITY = 2100.0
HURT_TIME = 0.35
IFRAME_LIGHT = 0.55
IFRAME_HEAVY = 0.9

BASIC_DAMAGE = 14.0
BASIC_RANGE = 175.0
BASIC_COOLDOWN = 0.32
BASIC_ANIM = 0.28

CAST_POSE_TIME = 0.45
CUTIN_TIME = 1.25
CUTIN_SLOW = 0.18
WAVE_H = 58.0
ORB_R = 30.0
LOTUS_WAVE_AT = 0.25
LOTUS_WAVE_GAP = 0.3
LOTUS_DUR = 1.25
LOTUS_RADIUS = 190.0
THUNDER_DUR = 1.3
THUNDER_HIT_P = 0.28
DASH_SPEED = 2300.0
DASH_IFRAME = 0.45
END_STAMP_DELAY = 1.2


class Game:
    def __init__(self, surface=None, camera_factory=None, cam_gate=True, seed=None):
        self.screen = surface
        self.bus = EventBus()
        self.engine = SealEngine(self.bus)
        self.audio = Audio()
        self.camera_factory = camera_factory
        self.camera = None
        self.cam_gate = cam_gate
        self.held = set()
        self.seed = seed
        self.rng = random.Random(seed)

        self.backdrop = art.InkBackdrop(W, H, GROUND)
        self.cutin = art.PortraitCutIn(W, H)
        self.cutin.prepare("太乙分光剑阵", "九天引雷正法", "万象归元印")
        self.particles = art.InkParticles()
        self._world = pygame.Surface((W, H))
        self.boss = Boss(self.bus, random.Random(seed))
        self._wire()
        self._reset_state()
        self.audio.warm()

    # ------------------------------------------------------------ state
    def _reset_state(self):
        self.mode = "play"
        self.end_t = 0.0
        self.time = 0.0
        self.hitstop = 0.0
        self.px, self.py = 260.0, float(GROUND)
        self.pvy = 0.0
        self.facing = 1
        self.hp = PLAYER_HP
        self.shield = 0.0
        self.shield_hp = 0.0
        self.iframes = 0.0
        self.hurt_t = 0.0
        self.attack_t = 99.0
        self.attack_cd = 0.0
        self.cast_t = 99.0
        self.dash_left = 0.0
        self.dash_dir = 1
        self.decoy = None
        self.swords = []
        self.proj = []
        self.fx = []
        self.floaters = []
        self.rings = []
        self.particles.items = []
        self.flash = 0.0
        self.flash_color = (255, 255, 255)
        self.shake = 0.0
        self.banner = None
        self.key_flash = {}
        self.fail_flash = 0.0
        self.reject = None
        self.cutin.skip()
        self.stats = {"shield_breaks": 0, "phases": {1}, "hits_taken": 0, "boss_dead": False}

    def restart(self):
        if self.camera is not None:
            self.camera.stop()
            self.camera = None
        self.engine = SealEngine(self.bus)
        self.boss.reset()
        self._reset_state()
        self.bus.emit("arena_restart")

    # ------------------------------------------------------------ events
    def _wire(self):
        b = self.bus
        b.on("armed", self._on_armed)
        b.on("seal_matched", self._on_seal)
        b.on("seal_rejected", self._on_rejected)
        b.on("checkpoint", self._on_checkpoint)
        b.on("rollback", self._on_rollback)
        b.on("wrong_seal", self._on_wrong)
        b.on("cancelled", self._on_cancel)
        b.on("chain_broken", self._on_chain_broken)
        b.on("skill_committed", self._on_cast)
        b.on("cast_resolved", self._on_resolved)
        b.on("cooldown_blocked", self._on_blocked)
        b.on("boss_phase", self._on_boss_phase)
        b.on("boss_telegraph", self._on_boss_telegraph)
        b.on("boss_attack", self._on_boss_attack)
        b.on("boss_shield_broken", self._on_shield_broken)
        b.on("boss_recover", self._on_boss_recover)
        b.on("boss_dead", self._on_boss_dead)

    def _on_armed(self):
        self.rings.append([self.px, self.py - 40, 0.0, 0.5, JADE, 70])

    def _on_seal(self, index, seal, node_depth, candidates):
        self.audio.seal(index)
        self.particles.emit_spark(self.px, self.py - 50, 8, GOLD, 200)

    def _on_rejected(self, reason, seal, depth):
        self.audio.fail()
        self.reject = [0.5, seal, reason]
        self.key_flash[seal] = (-0.4, GRAY)

    def _on_checkpoint(self, depth):
        self.audio.checkpoint()
        self.rings.append([self.px, self.py - 40, 0.0, 0.7, GOLD, 170])
        self.shake = max(self.shake, 4)
        self.particles.emit_spark(self.px, self.py - 40, 24, GOLD, 420)

    def _on_rollback(self, depth, reason):
        self.audio.fail()
        self.fail_flash = 0.3
        self.shake = max(self.shake, 6)
        self.particles.emit_ink(self.px, self.py - 50, 12, CINNABAR, 220)

    def _on_wrong(self, seal):
        self.key_flash[seal] = (-0.25, (255, 90, 90))

    def _on_cancel(self, reason):
        self.particles.emit_ink(self.px, self.py - 50, 8, (150, 160, 190), 140)

    def _on_chain_broken(self, damage, depth, candidates):
        self.audio.fail()
        self.shake = max(self.shake, 14)
        self.fail_flash = 0.4
        self.particles.emit_ink(self.px, self.py - 60, 22, CINNABAR, 300)

    def _on_blocked(self, skill, remaining):
        self.audio.fail()
        self._show_banner(f"{skill.name} {remaining:0.0f}s", (160, 170, 200), 0.9, 44)

    def _on_cast(self, skill, power, seals, partial):
        self.audio.cast(power)
        self.cast_t = 0.0
        label = skill.name if not partial else f"{skill.name}·{seals}印"
        theme = skill.name in art.SKILL_THEMES and power >= 1.0
        if theme:
            self.cutin.start(skill.name, skill.color, CUTIN_TIME)
        else:
            self._show_banner(label, skill.color, 1.2, 64)
        self.flash = 0.5 if theme else 0.25 + 0.25 * power
        self.flash_color = skill.color
        self.shake = max(self.shake, 14 if theme else 5)
        self.rings.append([self.px, self.py - 40, 0.0, 0.8, skill.color, 260 if theme else 140])
        if theme:
            self.hitstop = 0.12

    def _on_resolved(self, skill, power, partial, depth, qi_spent, momentum, damage_mult, shield_break, instant):
        mult = damage_mult
        fx = self.facing
        if skill is QINGMING:
            self.swords.append(
                {"x": self.px + fx * 50, "y": self.py - 70, "vx": fx * 1000.0, "vy": 0.0, "mode": "straight",
                 "dmg": skill.damage * mult, "shield": 0.0, "pierce": True, "color": skill.color, "t": 0.0,
                 "life": 1.4, "hit": False, "len": 70, "ang": 0.0 if fx > 0 else math.pi}
            )
        elif skill is SUODI:
            self.decoy = {"x": self.px, "facing": self.facing, "t": skill.dash.decoy_duration}
            self.dash_left = skill.dash.distance
            self.dash_dir = self.facing
            self.iframes = max(self.iframes, DASH_IFRAME)
        elif skill is XUANSHUI:
            self.shield = skill.shield.duration
            self.shield_hp = skill.shield.hp
        elif skill is FULONG:
            self._cast_bind(skill, mult)
        elif skill is LIHUO:
            waves = max(1, depth // 3)
            self.fx.append(
                {"kind": "lotus", "x": self.px + fx * 230, "t": 0.0, "waves": waves, "done": 0,
                 "dmg": skill.damage * mult}
            )
        elif skill is JIUTIAN:
            self.fx.append(
                {"kind": "thunder", "t": 0.0, "dmg": skill.damage * mult, "shield": shield_break, "hit": False,
                 "x": self.boss.x}
            )
        elif skill is WANXIANG:
            self.rings.append([self.px, self.py - 40, 0.0, 1.2, skill.color, 320])
        else:
            n = max(2, round(18 * power))
            t0 = self.time + 0.55
            per_shield = shield_break / n
            for i in range(n):
                self.swords.append(
                    {"mode": "orbit", "i": i, "n": n, "launch": t0 + i * 0.035, "dmg": skill.damage * mult,
                     "shield": per_shield, "color": skill.color, "x": self.px, "y": self.py, "vx": 0.0, "vy": 0.0,
                     "pierce": False, "hit": False, "t": 0.0, "life": 2.5, "len": 60, "ang": -math.pi / 2}
                )

    def _cast_bind(self, skill, mult):
        spec = skill.bind
        boss = self.boss
        self.fx.append({"kind": "vine", "t": 0.0, "dur": spec.duration * boss.cfg.bind_scale})
        if boss.alive and abs(boss.x - self.px) <= spec.pull and boss.bind(spec.duration):
            boss.pull_to(self.px + self.facing * 190)
            self._damage_boss(skill.damage * mult, 0.0, skill.color)

    def _on_boss_phase(self, phase, label):
        self.stats["phases"].add(phase)
        if phase > 1:
            self.swords = [s for s in self.swords if s["mode"] != "straight"]
            self.proj = []
            self.flash = 0.7
            self.flash_color = CINNABAR
            self.shake = max(self.shake, 18)
            self.audio.boss_warning()
            self._show_banner(label, CINNABAR, 1.6, 84)
            self.rings.append([self.boss.x, GROUND - 100, 0.0, 1.0, CINNABAR, 340])
            self.particles.emit_ink(self.boss.x, GROUND - 120, 36, CINNABAR, 420)

    def _on_boss_telegraph(self, kind, xs, width, windup, heavy):
        self.audio.boss_warning()

    def _on_boss_attack(self, kind, xs, width, damage, heavy, speed, count, spread, x, facing):
        if kind == "slash":
            self.proj.append(
                {"kind": "wave", "x": x + facing * 90, "y": GROUND - 34, "vx": facing * speed, "vy": 0.0,
                 "dmg": damage, "heavy": heavy, "life": 3.0}
            )
        elif kind == "volley":
            ox, oy = x + facing * 30, GROUND - 150
            base = math.atan2((GROUND - 50) - oy, xs[0] - ox)
            for i in range(count):
                a = base + (i - (count - 1) / 2) * spread / max(1, count - 1)
                self.proj.append(
                    {"kind": "orb", "x": ox, "y": oy, "vx": math.cos(a) * speed, "vy": math.sin(a) * speed,
                     "dmg": damage, "heavy": heavy, "life": 4.0}
                )
        elif kind == "heavy":
            cx = xs[0]
            self.fx.append({"kind": "quake", "x": cx, "t": 0.0, "dur": 0.7, "w": width})
            self.shake = max(self.shake, 12)
            if self.py > GROUND - 60 and abs(self.px - cx) < width / 2:
                self._hit_player(damage, heavy)
        elif kind == "rain":
            for cx in xs:
                self.fx.append({"kind": "pillar", "x": cx, "t": 0.0, "dur": 0.55, "w": width})
                if abs(self.px - cx) < width / 2:
                    self._hit_player(damage, heavy)
            self.shake = max(self.shake, 8)

    def _on_shield_broken(self, phase):
        self.stats["shield_breaks"] += 1
        self.audio.stagger_break()
        self.hitstop = max(self.hitstop, 0.14)
        self.shake = max(self.shake, 16)
        self.flash = 0.6
        self.flash_color = GOLD
        self.particles.emit_spark(self.boss.x, GROUND - 130, 40, GOLD, 520)
        self.rings.append([self.boss.x, GROUND - 120, 0.0, 0.7, GOLD, 240])

    def _on_boss_recover(self, shield):
        self.rings.append([self.boss.x, GROUND - 120, 0.0, 0.5, CINNABAR, 160])

    def _on_boss_dead(self):
        self.stats["boss_dead"] = True
        self.mode = "won"
        self.end_t = 0.0
        self.proj = []
        self.engine.cancel()
        self.audio.finale()
        self.flash = 0.9
        self.flash_color = GOLD
        self.shake = 18
        self.particles.emit_spark(self.boss.x, GROUND - 120, 80, GOLD, 600)
        self.particles.emit_ink(self.boss.x, GROUND - 120, 40, art.INK_BLACK, 400)

    def _show_banner(self, text, color, dur, size):
        self.banner = {"text": text, "color": color, "t": dur, "dur": dur, "size": size}

    def _floater(self, x, y, text, color):
        self.floaters.append([x, y, 0.8, text, color])

    # ------------------------------------------------------------ combat
    def _damage_boss(self, dmg, shield_dmg, color, pos=None):
        boss = self.boss
        res = boss.hit(dmg, shield_dmg)
        x, y = pos or (boss.x, GROUND - 150)
        if res["shield_lost"] > 0:
            self._floater(x + 20, y - 10, f"{res['shield_lost']:0.0f}", JADE)
            self.audio.shield_absorb()
        if res["hp_lost"] > 0.4:
            self._floater(x - 20, y, f"{res['hp_lost']:0.0f}", color)
        self.particles.emit_ink(x, y + 20, 5, color, 220)
        return res

    def _hit_player(self, dmg, heavy):
        if self.mode != "play" or self.iframes > 0:
            return
        self.iframes = IFRAME_HEAVY if heavy else IFRAME_LIGHT
        self.stats["hits_taken"] += 1
        if self.shield > 0:
            absorbed = min(self.shield_hp, dmg)
            self.shield_hp -= absorbed
            dmg -= absorbed
            self.audio.shield_absorb()
            self.particles.emit_spark(self.px, self.py - 50, 12, art.JADE_WATER, 260)
            if self.shield_hp <= 0:
                self.shield = 0.0
            if dmg <= 0 and not heavy:
                return
        self.hp -= dmg
        self.hurt_t = HURT_TIME
        self.fail_flash = max(self.fail_flash, 0.2)
        self.shake = max(self.shake, 6 if not heavy else 10)
        self.particles.emit_ink(self.px, self.py - 60, 10, CINNABAR, 260)
        self._floater(self.px, self.py - 110, f"{dmg:0.0f}", (255, 120, 110))
        self.engine.on_player_hit(dmg, heavy)
        if self.hp <= 0:
            self.hp = 0.0
            self.mode = "dead"
            self.end_t = 0.0
            self.engine.cancel()
            self.proj = []
            self.audio.fail()
            self.shake = 16

    def _basic_attack(self):
        if self.attack_cd > 0 or self.mode != "play":
            return
        boss = self.boss
        if boss.alive:
            self.facing = 1 if boss.x >= self.px else -1
        self.attack_t = 0.0
        self.attack_cd = BASIC_COOLDOWN
        self.audio.basic_attack()
        self.fx.append({"kind": "slash", "t": 0.0, "dur": BASIC_ANIM, "x": self.px, "f": self.facing})
        reach = BASIC_RANGE + bossmod.HIT_HALF_W
        dx = (boss.x - self.px) * self.facing
        if boss.alive and 0 <= dx <= reach and boss.state != "transition":
            self.engine.on_basic_attack(True)
            self._damage_boss(BASIC_DAMAGE, bossmod.BASIC_SHIELD_BREAK, JADE, (boss.x - self.facing * 40, GROUND - 140))
            self.particles.emit_spark(boss.x - self.facing * 40, GROUND - 140, 6, JADE, 260)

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
        if name == "r":
            self.restart()
            return
        if self.mode != "play":
            return
        seal = KEY_TO_SEAL.get(name)
        if seal:
            self.key_flash[seal] = (0.2, GOLD)
            self.engine.feed_key(seal)
        elif name == self.engine.basic_attack_key:
            self._basic_attack()
        elif name == "e":
            self.engine.release()
        elif name == "x":
            self.engine.cancel()
        elif name in ("w", "space") and self.py >= GROUND:
            self.pvy = JUMP_V
        elif name == "c":
            self.toggle_camera()

    def _pump_camera(self, shift_held):
        cam = self.camera
        if cam is None or self.mode != "play":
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
        cut_dt = dt
        if self.hitstop > 0:
            self.hitstop -= dt
            dt *= 0.08
        if self.cutin.active:
            dt *= CUTIN_SLOW
        self.cutin.update(cut_dt)
        self.time += dt
        self._pump_camera(shift_held)
        self.engine.update(dt)

        self._update_player(dt)
        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.attack_t += dt
        self.cast_t += dt
        self.hurt_t = max(0.0, self.hurt_t - dt)
        self.iframes = max(0.0, self.iframes - dt)
        self.shield = max(0.0, self.shield - dt)
        if self.shield <= 0:
            self.shield_hp = 0.0
        if self.decoy:
            self.decoy["t"] -= dt
            if self.decoy["t"] <= 0:
                self.decoy = None
        self.fail_flash = max(0.0, self.fail_flash - dt)
        self.flash = max(0.0, self.flash - dt * 1.4)
        self.shake = max(0.0, self.shake - dt * 30)
        if self.reject:
            self.reject[0] -= cut_dt
            if self.reject[0] <= 0:
                self.reject = None
        if self.banner:
            self.banner["t"] -= cut_dt
            if self.banner["t"] <= 0:
                self.banner = None
        for k in list(self.key_flash):
            v, c = self.key_flash[k]
            v = v - dt if v > 0 else v + dt
            if abs(v) < 0.02:
                del self.key_flash[k]
            else:
                self.key_flash[k] = (v, c)

        self.boss.update(dt, self.px, self.decoy["x"] if self.decoy else None)
        self._update_swords(dt)
        self._update_proj(dt)
        self._update_fx(dt)
        self.particles.update(dt)
        for r in self.rings:
            r[2] += dt
        self.rings = [r for r in self.rings if r[2] < r[3]]
        for f in self.floaters:
            f[1] -= 50 * dt
            f[2] -= dt
        self.floaters = [f for f in self.floaters if f[2] > 0]

        if self.engine.armed and random.random() < 0.5:
            a = random.random() * math.tau
            self.particles.emit_spark(self.px + math.cos(a) * 40, self.py - 50 + math.sin(a) * 50, 1, JADE, 40)
        if self.mode != "play":
            self.end_t += cut_dt

    def _update_player(self, dt):
        if self.mode != "play":
            self.pvy += GRAVITY * dt
            self.py = min(float(GROUND), self.py + self.pvy * dt)
            if self.py >= GROUND:
                self.pvy = 0.0
            return
        if self.dash_left > 0:
            step = min(self.dash_left, DASH_SPEED * dt)
            self.dash_left -= step
            self.px += self.dash_dir * step
            self.particles.emit_ink(self.px, self.py - 50, 2, art.THUNDER, 120)
        else:
            speed = PLAYER_SPEED * self.engine.move_mult
            move = ("d" in self.held) - ("a" in self.held)
            self.px += move * speed * dt
            if move:
                self.facing = 1 if move > 0 else -1
            elif self.boss.alive:
                self.facing = 1 if self.boss.x >= self.px else -1
        self.px = max(bossmod.ARENA_LEFT, min(bossmod.ARENA_RIGHT, self.px))
        self.pvy += GRAVITY * dt
        self.py += self.pvy * dt
        if self.py >= GROUND:
            self.py, self.pvy = float(GROUND), 0.0

    def _boss_box_hit(self, x, y, pad=10.0):
        b = self.boss
        return (
            b.alive and abs(x - b.x) < bossmod.HIT_HALF_W + pad
            and abs(y - (GROUND - bossmod.HIT_HALF_H)) < bossmod.HIT_HALF_H + pad
        )

    def _update_swords(self, dt):
        keep = []
        boss = self.boss
        for s in self.swords:
            s["t"] += dt
            if s["mode"] == "orbit":
                n = s["n"]
                spread = math.pi * 1.5 / max(1, n - 1) if n > 1 else 0.0
                ang = -math.pi / 2 + (s["i"] - (n - 1) / 2) * spread
                s["x"] = self.px + math.cos(ang) * 120
                s["y"] = self.py - 130 + math.sin(ang) * 72
                s["ang"] = ang
                if self.time >= s["launch"]:
                    s["mode"] = "homing"
                    s["t"] = 0.0
                    s["vx"], s["vy"] = math.cos(ang) * 440, math.sin(ang) * 440 - 100
                keep.append(s)
                continue
            if s["mode"] == "homing":
                if boss.alive:
                    tx, ty = boss.x, GROUND - bossmod.HIT_HALF_H
                else:
                    tx, ty = s["x"] + self.facing * 600, s["y"]
                dx, dy = tx - s["x"], ty - s["y"]
                n = math.hypot(dx, dy) or 1
                k = min(1.0, dt * 9)
                s["vx"] += (dx / n * 1150 - s["vx"]) * k
                s["vy"] += (dy / n * 1150 - s["vy"]) * k
            s["x"] += s["vx"] * dt
            s["y"] += s["vy"] * dt
            if s["vx"] or s["vy"]:
                s["ang"] = math.atan2(s["vy"], s["vx"])
            dead = s["t"] > s["life"] or s["x"] < -200 or s["x"] > W + 200
            if not s["hit"] and self._boss_box_hit(s["x"], s["y"]) and boss.state != "transition":
                res = self._damage_boss(s["dmg"], s["shield"], s["color"], (s["x"], s["y"]))
                self.particles.emit_spark(s["x"], s["y"], 8, s["color"], 280)
                if s["pierce"]:
                    s["hit"] = True
                else:
                    dead = True
            if not dead:
                keep.append(s)
        self.swords = keep

    def _update_proj(self, dt):
        keep = []
        for p in self.proj:
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["life"] -= dt
            hit = False
            if self.mode == "play":
                if p["kind"] == "wave":
                    hit = abs(p["x"] - self.px) < 34 and self.py > GROUND - WAVE_H
                else:
                    hit = math.hypot(p["x"] - self.px, p["y"] - (self.py - 50)) < ORB_R
            if hit:
                self._hit_player(p["dmg"], p["heavy"])
                if p["kind"] == "orb":
                    continue
            if p["life"] > 0 and -100 < p["x"] < W + 100 and p["y"] < GROUND + 40:
                keep.append(p)
        self.proj = keep

    def _update_fx(self, dt):
        keep = []
        boss = self.boss
        for f in self.fx:
            f["t"] += dt
            k = f["kind"]
            if k == "lotus":
                while f["done"] < f["waves"] and f["t"] >= LOTUS_WAVE_AT + LOTUS_WAVE_GAP * f["done"]:
                    f["done"] += 1
                    if boss.alive and abs(boss.x - f["x"]) < LOTUS_RADIUS and boss.state != "transition":
                        self._damage_boss(f["dmg"], 0.0, art.EMBER)
                    self.shake = max(self.shake, 4)
                alive = f["t"] < LOTUS_DUR
            elif k == "thunder":
                if not f["hit"] and f["t"] / THUNDER_DUR >= THUNDER_HIT_P:
                    f["hit"] = True
                    if boss.alive:
                        self._damage_boss(f["dmg"], f["shield"], art.THUNDER, (boss.x, GROUND - 160))
                    self.shake = max(self.shake, 16)
                    self.flash = max(self.flash, 0.5)
                    self.flash_color = art.THUNDER
                if not f["hit"] and boss.alive:
                    f["x"] = boss.x
                alive = f["t"] < THUNDER_DUR
            elif k == "vine":
                alive = f["t"] < f["dur"]
            else:
                alive = f["t"] < f["dur"]
            if alive:
                keep.append(f)
        self.fx = keep

    # ------------------------------------------------------------ draw
    def draw(self, surf=None):
        surf = surf or self.screen
        ox = oy = 0
        if self.shake > 0.5:
            ox = random.uniform(-self.shake, self.shake)
            oy = random.uniform(-self.shake, self.shake)
        world = self._world
        self.backdrop.draw(world, 0.0, self.time)
        self._draw_telegraph(world)
        self._draw_boss(world)
        self._draw_decoy(world)
        self._draw_fx(world)
        self._draw_player(world)
        self._draw_swords(world)
        self._draw_proj(world)
        self.particles.draw(world)
        for r in self.rings:
            t = r[2] / r[3]
            rad = int(r[5] * (1 - (1 - t) ** 2))
            c = tuple(int(v * (1 - t)) for v in r[4])
            pygame.draw.circle(world, c, (int(r[0]), int(r[1])), max(2, rad), 3)
        for f in self.floaters:
            img = fonts.get(26).render(f[3], True, f[4])
            world.blit(img, (f[0] - img.get_width() // 2, f[1]))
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
        self.cutin.draw(surf)

    def _draw_boss(self, s):
        b = self.boss
        st = b.anim_state()
        t = b.t if st not in ("idle", "walk") else self.time
        art.draw_boss(s, b.x, GROUND, b.facing, st, t, b.phase, b.shield_ratio, b.telegraph_ratio)

    def _draw_telegraph(self, s):
        b = self.boss
        if b.state != "windup" or b.spec is None:
            return
        spec, ratio = b.spec, b.telegraph_ratio
        pulse = 0.55 + 0.45 * math.sin(self.time * 22)
        red = tuple(min(255, max(0, int(c * (0.35 + 0.65 * ratio) * pulse + 20))) for c in (255, 60, 50))
        if spec.kind == "heavy":
            cx, w = b.xs[0], spec.width
            lay = pygame.Surface((int(w), 54), pygame.SRCALPHA)
            pygame.draw.ellipse(lay, red + (int(70 + 90 * ratio),), lay.get_rect())
            inner = pygame.Rect(0, 0, int(w * ratio), int(54 * ratio))
            inner.center = lay.get_rect().center
            pygame.draw.ellipse(lay, (255, 90, 70, 200), inner)
            pygame.draw.ellipse(lay, (255, 200, 180, 230), lay.get_rect(), 3)
            s.blit(lay, (cx - w / 2, GROUND - 27))
            pygame.draw.line(s, red, (cx, GROUND - 27), (cx, GROUND - 260), 2)
        elif spec.kind == "slash":
            x0 = b.x + b.facing * 100
            x1 = 0 if b.facing < 0 else W
            y = GROUND - 34
            pygame.draw.line(s, red, (x0, y), (x0 + (x1 - x0) * ratio, y), 4)
            pygame.draw.line(s, red, (x0, y - WAVE_H // 2), (x0 + (x1 - x0) * ratio, y - WAVE_H // 2), 1)
        elif spec.kind == "volley":
            ox, oy = b.x + b.facing * 30, GROUND - 150
            base = math.atan2((GROUND - 50) - oy, b.xs[0] - ox)
            for i in range(spec.count):
                a = base + (i - (spec.count - 1) / 2) * spec.spread / max(1, spec.count - 1)
                ln = 460 * ratio
                pygame.draw.line(s, red, (ox, oy), (ox + math.cos(a) * ln, oy + math.sin(a) * ln), 1)
        elif spec.kind == "rain":
            for cx in b.xs:
                art.VfxHelpers.thunder_pillar(s, cx, GROUND, 0.27 * ratio, self.time, spec.width * 0.5, -20)

    def _draw_decoy(self, s):
        d = self.decoy
        if not d:
            return
        a = min(0.5, d["t"] / 1.0 * 0.5)
        art.VfxHelpers.shadow_clone(s, d["x"], GROUND, d["facing"], "idle", self.time, a)

    def _draw_fx(self, s):
        for f in self.fx:
            k, t = f["kind"], f["t"]
            if k == "slash":
                art.VfxHelpers.sword_slash(s, f["x"] + f["f"] * 60, self.py - 90, f["f"], t / f["dur"])
            elif k == "lotus":
                art.VfxHelpers.fire_lotus(s, f["x"], GROUND, t / LOTUS_DUR, t, f["waves"], LOTUS_RADIUS)
            elif k == "thunder":
                art.VfxHelpers.thunder_pillar(s, f["x"], GROUND, t / THUNDER_DUR, self.time, 80, -20)
            elif k == "vine":
                fade = 1.0 if t < f["dur"] - 0.4 else max(0.0, (f["dur"] - t) / 0.4)
                art.VfxHelpers.vine_bind(s, self.boss.x, GROUND, min(1.0, t / 0.4), self.time, 120, fade)
            elif k == "quake":
                art.VfxHelpers.ink_splatter(
                    s, f["x"], GROUND - 20, t / f["dur"], (60, 20, 18), CINNABAR, int(f["x"]), f["w"] * 0.35
                )
            elif k == "pillar":
                art.VfxHelpers.thunder_pillar(
                    s, f["x"], GROUND, 0.28 + 0.72 * (t / f["dur"]), self.time, f["w"] * 0.5, -20
                )

    def _draw_player(self, s):
        eng = self.engine
        x, y = int(self.px), int(self.py)
        if self.hurt_t > 0:
            st, t = "hurt", HURT_TIME - self.hurt_t
        elif self.attack_t < BASIC_ANIM:
            st, t = "attack", self.attack_t
        elif self.cast_t < CAST_POSE_TIME:
            st, t = "cast_windup", self.cast_t
        elif eng.armed:
            st, t = "weaving", self.time
        elif self.py < GROUND - 2:
            st, t = "jump", self.time
        elif ("a" in self.held) != ("d" in self.held):
            st, t = "run", self.time
        else:
            st, t = "idle", self.time
        if self.iframes > 0 and int(self.time * 24) % 2 and self.hurt_t <= 0:
            return
        art.draw_cultivator(
            s, x, y, self.facing, st, t, seal_count=eng.depth if eng.armed else 0,
            armor_ratio=eng.poise / eng.cfg.poise_max if eng.armed else 0.0,
            has_water_shield=self.shield > 0, has_domain=eng.domain_active,
        )
        path = eng.node.path if eng.armed else ()
        for i, g in enumerate(path):
            a = self.time * 1.4 + i * math.tau / max(6, len(path))
            gx, gy = x + math.cos(a) * 72, y - 52 + math.sin(a) * 30
            img = fonts.get(26).render(g, True, GOLD, (0, 0, 0))
            s.blit(img, (gx - img.get_width() // 2, gy - img.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)
        if self.reject:
            self._draw_reject_box(s, x, y - 150)

    def _draw_reject_box(self, s, cx, cy):
        life, seal, _ = self.reject
        a = min(1.0, life / 0.25)
        rect = pygame.Rect(0, 0, 64, 64)
        rect.center = (cx, cy)
        col = tuple(int(c * a) for c in GRAY)
        pygame.draw.rect(s, (28, 30, 38), rect, border_radius=10)
        pygame.draw.rect(s, col, rect, 4, border_radius=10)
        img = fonts.get(32).render(seal, True, col)
        s.blit(img, img.get_rect(center=rect.center))

    def _draw_swords(self, s):
        for sw in self.swords:
            trail = 0.0 if sw["mode"] == "orbit" else 1.0
            art.VfxHelpers.spirit_sword(s, sw["x"], sw["y"], sw["ang"], sw["len"], sw["color"], self.time, trail)

    def _draw_proj(self, s):
        for p in self.proj:
            pos = (int(p["x"]), int(p["y"]))
            if p["kind"] == "wave":
                f = 1 if p["vx"] > 0 else -1
                art.add_glow(s, pos, 56, (140, 40, 40))
                pts = [(pos[0] + f * 30, pos[1]), (pos[0] - f * 8, pos[1] - 34), (pos[0] - f * 2, pos[1]),
                       (pos[0] - f * 8, pos[1] + 34)]
                pygame.draw.polygon(s, (255, 190, 170), pts)
                pygame.draw.polygon(s, CINNABAR, pts, 2)
            else:
                art.add_glow(s, pos, 30, (140, 40, 40))
                pygame.draw.circle(s, (255, 150, 120), pos, 8)
                pygame.draw.circle(s, OFF, pos, 4)

    # ------------------------------------------------------------ HUD
    def _text(self, surf, text, size, color, pos, anchor="topleft", additive=False):
        img = fonts.get(size).render(text, True, color, (0, 0, 0) if additive else None)
        r = img.get_rect(**{anchor: pos})
        surf.blit(img, r, special_flags=pygame.BLEND_RGB_ADD if additive else 0)
        return r

    def _bar(self, surf, rect, frac, color, back=(30, 32, 48)):
        pygame.draw.rect(surf, back, rect)
        pygame.draw.rect(surf, color, (rect.x, rect.y, int(rect.w * max(0.0, min(1.0, frac))), rect.h))

    def _draw_hud(self, surf):
        self._draw_skill_panel(surf)
        self._draw_boss_bars(surf)
        self._draw_player_bars(surf)

        if self.banner:
            b = self.banner
            t = b["t"] / b["dur"]
            a = min(1.0, t * 3) * min(1.0, (1 - t) * 8 + 0.2)
            scale_pop = 1.0 + 0.25 * max(0.0, 1 - (1 - t) * 6)
            img = fonts.get(b["size"]).render(b["text"], True, tuple(int(c * a) for c in b["color"]), (0, 0, 0))
            if scale_pop != 1.0:
                img = img.convert(24)
                img = pygame.transform.smoothscale(
                    img, (int(img.get_width() * scale_pop), int(img.get_height() * scale_pop))
                )
            surf.blit(img, img.get_rect(center=(W // 2, 190)), special_flags=pygame.BLEND_RGB_ADD)

        self._draw_tracks(surf)
        self._draw_keycaps(surf)
        self._draw_hints(surf)
        self._draw_camera(surf)
        if self.mode != "play" and self.end_t > END_STAMP_DELAY:
            self._draw_end(surf)

    def _draw_boss_bars(self, surf):
        b = self.boss
        bw, x, y = 560, (W - 560) // 2, 22
        self._text(surf, bossmod.NAME, 22, (232, 224, 208), (x, y - 4), "topleft")
        self._text(surf, b.cfg.label, 20, CINNABAR, (x + bw, y - 4), "topright")
        hp_col = (255, 214, 120) if b.staggered else (214, 70, 62)
        self._bar(surf, pygame.Rect(x, y + 26, bw, 12), b.hp_ratio, hp_col)
        pygame.draw.rect(surf, (90, 94, 120), (x, y + 26, bw, 12), 1)
        for fl in (0.60, 0.25):
            pygame.draw.line(surf, (200, 200, 220), (x + int(bw * fl), y + 24), (x + int(bw * fl), y + 40), 1)
        self._text(surf, f"{b.hp:0.0f}", 16, (200, 204, 230), (x + bw + 10, y + 24), "topleft")
        self._bar(surf, pygame.Rect(x, y + 44, bw, 7), b.shield_ratio, JADE)
        self._text(surf, f"{b.shield:0.0f}", 16, JADE, (x + bw + 10, y + 40), "topleft")

    def _draw_player_bars(self, surf):
        eng = self.engine
        x, y, bw = 24, 556, 220
        rows = (
            ("命", self.hp / PLAYER_HP, (222, 84, 90), f"{self.hp:0.0f}"),
            ("灵", eng.qi / eng.qi_max, JADE, f"{eng.qi:0.0f}"),
            ("韧", eng.poise / eng.cfg.poise_max, GOLD, f"{eng.poise:0.0f}"),
        )
        for i, (lab, frac, col, num) in enumerate(rows):
            yy = y + i * 30
            self._text(surf, lab, 18, col, (x, yy - 3))
            self._bar(surf, pygame.Rect(x + 30, yy + 2, bw, 12), frac, col)
            if lab == "灵" and eng.qi_reserved > 0:
                r = pygame.Rect(x + 30 + int(bw * (eng.qi - eng.qi_reserved) / eng.qi_max), yy + 2,
                                int(bw * eng.qi_reserved / eng.qi_max), 12)
                pygame.draw.rect(surf, (255, 255, 255), r, 1)
            self._text(surf, num, 16, (210, 214, 236), (x + 30 + bw + 10, yy - 2))
        if self.shield > 0:
            self._text(surf, f"{self.shield_hp:0.0f}", 16, art.JADE_WATER, (x + 30 + bw + 56, y - 2))

    def _draw_skill_panel(self, surf):
        eng = self.engine
        for i, sk in enumerate(SKILLS):
            y = 20 + i * 60
            left = eng.cooldown_left(sk)
            ready = left <= 0
            afford = eng.qi + 1e-9 >= sk.qi_cost
            col = sk.color if ready else tuple(c // 3 for c in sk.color)
            self._text(surf, sk.name, 22, col, (24, y))
            cost_col = (170, 174, 204) if afford else (230, 90, 90)
            self._text(surf, f"{sk.qi_cost:0.0f}", 16, cost_col, (214, y + 4), "topleft")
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
                        if self.reject and self.reject[1] == g:
                            border = GRAY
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
            bg, border, width = (24, 26, 48), (80, 84, 120), 2
            if fl:
                v, c = fl
                k = min(1.0, abs(v) / 0.2)
                if c == GRAY:
                    bg = tuple(int(lerp(24, 70, k)) for _ in range(3))
                    width = 4
                else:
                    bg = tuple(int(lerp(24, c[i], k * 0.7)) for i in range(3))
                border = c
            pygame.draw.rect(surf, bg, rect, border_radius=10)
            pygame.draw.rect(surf, border, rect, width, border_radius=10)
            self._text(surf, g, 30, (230, 230, 245), (rect.centerx, rect.y + 24), "center")
            self._text(surf, KEY_NAMES[g], 16, (140, 146, 190), (rect.centerx, rect.bottom - 14), "center")
            x += cell + gap

    def _draw_hints(self, surf):
        eng = self.engine
        items = (
            (eng.basic_attack_key.upper(), "普攻"),
            ("E", "释放"),
            ("X", "散功"),
            ("R", "重开"),
        )
        x, y = 964, 716
        for i, (k, name) in enumerate(items):
            xx = x + (i % 2) * 150
            yy = y + (i // 2) * 34
            r = pygame.Rect(xx, yy, 30, 28)
            pygame.draw.rect(surf, (24, 26, 48), r, border_radius=6)
            pygame.draw.rect(surf, (80, 84, 120), r, 2, border_radius=6)
            self._text(surf, k, 18, (230, 230, 245), r.center, "center")
            self._text(surf, name, 18, (140, 146, 190), (r.right + 10, r.centery), "midleft")

    def _draw_end(self, surf):
        won = self.mode == "won"
        ep = VICTORY_EPILOGUE if won else DEFEAT_EPILOGUE
        a = min(1.0, (self.end_t - END_STAMP_DELAY) / 0.5)
        col = GOLD if won else CINNABAR
        img = fonts.get(120).render(ep.stamp, True, tuple(int(c * a) for c in col), (0, 0, 0))
        surf.blit(img, img.get_rect(center=(W // 2, 300)), special_flags=pygame.BLEND_RGB_ADD)
        r = pygame.Rect(0, 0, 56, 56)
        r.center = (W // 2, 420)
        pygame.draw.rect(surf, (24, 26, 48), r, border_radius=10)
        pygame.draw.rect(surf, col, r, 3, border_radius=10)
        self._text(surf, "R", 30, (230, 230, 245), r.center, "center")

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


OFF = art.OFFWHITE


def lerp(a, b, t):
    return a + (b - a) * t
