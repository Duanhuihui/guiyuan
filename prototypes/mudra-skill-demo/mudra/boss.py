"""玄冥剑尊：三阶段 Boss 的数值配置与状态机（不依赖 pygame）。

所有阶段数值都在 PHASES / ATTACKS，循环里不写死。事件经总线发出：
  boss_phase(phase, label)                      进入阶段（含 1）
  boss_telegraph(kind, xs, width, windup, heavy) 预警开始
  boss_attack(kind, xs, width, damage, heavy, speed, count, spread, x, facing)   预警结束，招式落下
  boss_shield_broken(phase)
  boss_stagger(duration)
  boss_recover(shield)                           硬直结束
  boss_bound(duration)
  boss_hit(hp, shield, damage, shield_damage)
  boss_dead()
"""

import random
from dataclasses import dataclass
from typing import Tuple

NAME = "玄冥剑尊"
MAX_HP = 2400.0
ARENA_LEFT, ARENA_RIGHT = 60.0, 1220.0
BOSS_MIN_X, BOSS_MAX_X = 640.0, 1120.0
START_X = 1040.0
HIT_HALF_W, HIT_HALF_H = 85.0, 180.0

TRANSITION_TIME = 1.1
ATTACK_ANIM = 0.3


@dataclass(frozen=True)
class AttackSpec:
    kind: str
    windup: float
    damage: float
    heavy: bool = False
    recover: float = 0.5
    width: float = 0.0
    count: int = 1
    speed: float = 0.0
    spread: float = 0.0
    lock_at: float = 0.6
    pose: str = "windup"


@dataclass(frozen=True)
class PhaseSpec:
    index: int
    label: str
    hp_floor: float
    shield: float
    reshield: float
    stagger: float
    vuln: float
    leak: float
    gap: Tuple[float, float]
    walk_speed: float
    keep_dist: Tuple[float, float]
    bind_scale: float
    attacks: Tuple[AttackSpec, ...]


SLASH_1 = AttackSpec("slash", windup=0.95, damage=10, speed=520, recover=0.5)
VOLLEY_1 = AttackSpec("volley", windup=0.85, damage=7, count=5, speed=270, spread=0.55, pose="cast")

SLASH_2 = AttackSpec("slash", windup=0.8, damage=12, speed=600, recover=0.45)
HEAVY_2 = AttackSpec("heavy", windup=1.2, damage=24, heavy=True, width=170, recover=0.7)
VOLLEY_2 = AttackSpec("volley", windup=0.7, damage=8, count=7, speed=300, spread=0.8, pose="cast")

SLASH_3 = AttackSpec("slash", windup=0.7, damage=14, speed=700, recover=0.35)
HEAVY_3 = AttackSpec("heavy", windup=1.05, damage=28, heavy=True, width=190, recover=0.5)
RAIN_3 = AttackSpec("rain", windup=1.0, damage=14, width=96, count=5, recover=0.5, pose="cast")
VOLLEY_3 = AttackSpec("volley", windup=0.6, damage=9, count=9, speed=330, spread=1.1, pose="cast")

PHASES = (
    PhaseSpec(
        index=1, label="一阶", hp_floor=0.60, shield=150.0, reshield=0.0, stagger=3.2, vuln=1.5, leak=0.15,
        gap=(2.4, 3.2), walk_speed=110.0, keep_dist=(420.0, 600.0), bind_scale=1.0,
        attacks=(SLASH_1, VOLLEY_1),
    ),
    PhaseSpec(
        index=2, label="二阶", hp_floor=0.25, shield=210.0, reshield=0.3, stagger=2.8, vuln=1.5, leak=0.15,
        gap=(1.9, 2.6), walk_speed=150.0, keep_dist=(380, 560), bind_scale=1.0,
        attacks=(SLASH_2, HEAVY_2, VOLLEY_2),
    ),
    PhaseSpec(
        index=3, label="三阶", hp_floor=0.0, shield=260.0, reshield=0.4, stagger=2.4, vuln=1.4, leak=0.15,
        gap=(1.2, 1.8), walk_speed=210.0, keep_dist=(320, 520), bind_scale=0.5,
        attacks=(SLASH_3, HEAVY_3, RAIN_3, VOLLEY_3),
    ),
)

BASIC_SHIELD_BREAK = 3.0


class Boss:
    def __init__(self, bus, rng=None):
        self.bus = bus
        self.rng = rng or random.Random()
        self.reset()

    def reset(self):
        self.max_hp = MAX_HP
        self.hp = MAX_HP
        self.x = START_X
        self.facing = -1
        self.phase = 1
        self.shield_max = PHASES[0].shield
        self.shield = self.shield_max
        self.state = "idle"
        self.t = 0.0
        self.gap = 1.6
        self.spec = None
        self.xs = []
        self.hurt_t = 0.0
        self.walking = False
        self.stagger_left = 0.0
        self.last_kind = None
        self.stagger_count = 0
        self.attacks_fired = 0
        self.bus.emit("boss_phase", phase=1, label=PHASES[0].label)

    # ------------------------------------------------------------ 只读
    @property
    def cfg(self):
        return PHASES[self.phase - 1]

    @property
    def alive(self):
        return self.state != "dead"

    @property
    def staggered(self):
        return self.state == "stagger"

    @property
    def vulnerable(self):
        return self.state == "stagger"

    @property
    def shield_ratio(self):
        return self.shield / self.shield_max if self.shield_max > 0 else 0.0

    @property
    def hp_ratio(self):
        return self.hp / self.max_hp

    @property
    def telegraph_ratio(self):
        if self.state != "windup" or self.spec is None:
            return 0.0
        return min(1.0, self.t / self.spec.windup)

    @property
    def center(self):
        return (self.x, 520 - HIT_HALF_H)

    def anim_state(self):
        s = self.state
        if s == "windup":
            return self.spec.pose
        if s == "attack":
            return "attack" if self.spec.pose == "windup" else "cast"
        if s == "stagger":
            return "stagger"
        if s in ("bound", "transition"):
            return "hurt"
        if self.hurt_t > 0 and s == "idle":
            return "hurt"
        if s == "idle" and self.walking:
            return "walk"
        return "idle"

    # ------------------------------------------------------------ 伤害
    def hit(self, damage, shield_damage=0.0):
        """返回 dict：hp_lost / shield_lost / broke / phase_changed / killed。"""
        out = {"hp_lost": 0.0, "shield_lost": 0.0, "broke": False, "phase_changed": False, "killed": False}
        if self.state in ("dead", "transition"):
            return out
        cfg = self.cfg
        if self.shield > 0:
            lost = min(self.shield, max(0.0, shield_damage))
            self.shield -= lost
            out["shield_lost"] = lost
            hp_loss = damage * cfg.leak
            if self.shield <= 1e-6:
                self.shield = 0.0
                out["broke"] = True
        else:
            hp_loss = damage * (cfg.vuln if self.staggered else 1.0)
        floor = cfg.hp_floor * self.max_hp
        new_hp = self.hp - hp_loss
        if self.phase < 3 and new_hp <= floor:
            new_hp = floor
            out["phase_changed"] = True
        out["hp_lost"] = self.hp - new_hp
        self.hp = new_hp
        self.hurt_t = 0.12
        self.bus.emit(
            "boss_hit", hp=self.hp, shield=self.shield, damage=out["hp_lost"], shield_damage=out["shield_lost"]
        )
        if out["phase_changed"]:
            self._enter_phase(self.phase + 1)
        elif self.phase == 3 and self.hp <= 0.0:
            self.hp = 0.0
            self.state = "dead"
            out["killed"] = True
            self.bus.emit("boss_dead")
        elif out["broke"]:
            self._stagger()
        return out

    def bind(self, duration):
        if self.state in ("dead", "transition", "stagger"):
            return False
        d = duration * self.cfg.bind_scale
        self.state, self.t, self.stagger_left = "bound", 0.0, d
        self.spec = None
        self.bus.emit("boss_bound", duration=d)
        return True

    def pull_to(self, x):
        self.x = max(BOSS_MIN_X, min(BOSS_MAX_X, x))

    # ------------------------------------------------------------ 内部
    def _enter_phase(self, phase):
        self.phase = phase
        cfg = self.cfg
        self.shield_max = cfg.shield
        self.shield = cfg.shield
        self.state, self.t = "transition", 0.0
        self.spec = None
        self.gap = rand_gap(self.rng, cfg)
        self.bus.emit("boss_phase", phase=phase, label=cfg.label)

    def _stagger(self):
        cfg = self.cfg
        self.state, self.t = "stagger", 0.0
        self.stagger_left = cfg.stagger
        self.spec = None
        self.stagger_count += 1
        self.bus.emit("boss_shield_broken", phase=self.phase)
        self.bus.emit("boss_stagger", duration=cfg.stagger)

    def _to_idle(self, gap=None):
        self.state, self.t = "idle", 0.0
        self.spec = None
        self.gap = rand_gap(self.rng, self.cfg) if gap is None else gap

    def _pick(self):
        attacks = self.cfg.attacks
        pool = [a for a in attacks if a.kind != self.last_kind] or list(attacks)
        return self.rng.choice(pool)

    def _targets(self, spec, tx):
        if spec.kind == "heavy":
            return [tx]
        if spec.kind == "rain":
            xs = [tx]
            step = spec.width * 1.6
            for i in range(1, spec.count):
                off = ((i + 1) // 2) * step * (1 if i % 2 else -1)
                xs.append(tx + off + self.rng.uniform(-30, 30))
            return [max(ARENA_LEFT, min(ARENA_RIGHT, v)) for v in xs]
        return [tx]

    def _begin(self, tx):
        spec = self._pick()
        self.spec = spec
        self.last_kind = spec.kind
        self.state, self.t = "windup", 0.0
        self.xs = self._targets(spec, tx)
        self.bus.emit(
            "boss_telegraph", kind=spec.kind, xs=tuple(self.xs), width=spec.width, windup=spec.windup, heavy=spec.heavy
        )

    def _fire(self):
        spec = self.spec
        self.attacks_fired += 1
        self.bus.emit(
            "boss_attack", kind=spec.kind, xs=tuple(self.xs), width=spec.width, damage=spec.damage,
            heavy=spec.heavy, speed=spec.speed, count=spec.count, spread=spec.spread, x=self.x,
            facing=self.facing,
        )
        self.state, self.t = "attack", 0.0

    # ------------------------------------------------------------ 推进
    def update(self, dt, px, decoy_x=None):
        if self.state == "dead":
            self.t += dt
            return
        tx = px if decoy_x is None else decoy_x
        self.hurt_t = max(0.0, self.hurt_t - dt)
        self.t += dt
        s = self.state
        self.walking = False
        if s in ("idle", "windup", "attack", "recover", "bound"):
            self.facing = -1 if tx < self.x else 1
        if s == "transition":
            if self.t >= TRANSITION_TIME:
                self._to_idle(self.gap)
        elif s == "stagger":
            if self.t >= self.stagger_left:
                cfg = self.cfg
                if cfg.reshield > 0:
                    self.shield = self.shield_max * cfg.reshield
                self.bus.emit("boss_recover", shield=self.shield)
                self._to_idle(0.9)
        elif s == "bound":
            if self.t >= self.stagger_left:
                self._to_idle(0.8)
        elif s == "idle":
            self._walk(dt, tx)
            self.gap -= dt
            if self.gap <= 0:
                self._begin(tx)
        elif s == "windup":
            spec = self.spec
            if self.t < spec.windup * spec.lock_at:
                if spec.kind == "heavy":
                    self.xs = [tx]
            if self.t >= spec.windup:
                self._fire()
        elif s == "attack":
            if self.t >= ATTACK_ANIM:
                self.state, self.t = "recover", 0.0
        elif s == "recover":
            if self.t >= self.spec.recover:
                self._to_idle()

    def _walk(self, dt, tx):
        cfg = self.cfg
        dist = abs(self.x - tx)
        lo, hi = cfg.keep_dist
        if dist > hi:
            d = -1 if self.x > tx else 1
        elif dist < lo:
            d = 1 if self.x > tx else -1
        else:
            return
        nx = max(BOSS_MIN_X, min(BOSS_MAX_X, self.x + d * cfg.walk_speed * dt))
        if nx != self.x:
            self.walking = True
        self.x = nx


def rand_gap(rng, cfg):
    return rng.uniform(*cfg.gap)
