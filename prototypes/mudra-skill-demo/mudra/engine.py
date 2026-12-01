"""结印状态机：Trie + 分段存档点 + 前缀降级释放 + 冷却 + 灵力 + 印势/护体罡气（韧性）。

键盘与摄像头共用同一入口。灵力规则：结印中只预留，唯有 skill_committed
（SkillCastCommitted）才真正扣除；取消/超时/断印/拒印一律不扣。
每一印推进前先检查可达功法的冷却与灵力，全部不可放则拒印（seal_rejected）。
护体罡气是韧性条，不吸收生命伤害：轻击扣韧性，扣光回退到当前小节起点，重击走火断印。
"""

import math
from dataclasses import dataclass

from .bus import EventBus
from .skills import SKILLS, TIER_RANK


@dataclass
class Config:
    step_timeout: float = 2.5
    warn_window: float = 0.5
    linger: float = 1.0
    refractory: float = 0.35
    partial_min: int = 3
    partial_max_power: float = 0.8
    cam_hold: float = 0.09
    cam_conf: float = 0.6
    cam_min_frames: int = 2
    cam_dt_alpha: float = 0.25
    qi_max: float = 100.0
    qi_start: float = None
    qi_regen: float = 1.5
    basic_attack_qi: float = 6.0
    basic_attack_key: str = "q"
    momentum_damage: float = 0.04
    poise_per_seal: float = 6.0
    poise_per_checkpoint: float = 12.0
    poise_max: float = 100.0
    light_poise_damage: float = 15.0
    cast_move_mult: float = 0.8
    stagger: float = 0.6


@dataclass(frozen=True)
class HitResult:
    damage: float
    absorbed: float
    taken: float
    heavy: bool
    chain_broken: bool
    armor_left: float
    rolled_back: bool = False

    @property
    def poise_left(self):
        return self.armor_left


class Node:
    __slots__ = ("seal", "depth", "parent", "children", "skill", "candidates", "checkpoint")

    def __init__(self, seal=None, parent=None):
        self.seal = seal
        self.parent = parent
        self.depth = 0 if parent is None else parent.depth + 1
        self.children = {}
        self.skill = None
        self.candidates = []
        self.checkpoint = False

    @property
    def path(self):
        out, n = [], self
        while n.parent is not None:
            out.append(n.seal)
            n = n.parent
        return tuple(reversed(out))


def build_trie(skills):
    root = Node()
    for sk in skills:
        node = root
        for i, seal in enumerate(sk.seals, 1):
            if seal not in node.children:
                node.children[seal] = Node(seal, node)
            node = node.children[seal]
            node.candidates.append(sk)
            if i in sk.checkpoints:
                node.checkpoint = True
        assert node.skill is None, f"{sk.id}: 与其他功法口诀完全相同"
        node.skill = sk
    stack = [root]
    while stack:
        n = stack.pop()
        n.candidates.sort(key=lambda s: -len(s.seals))
        if n.skill is not None and n.children:
            assert n.skill.prefix_pause_cast, f"{n.skill.id}: 是其他功法前缀，须声明 prefix_pause_cast"
        stack.extend(n.children.values())
    return root


def audit_trie(root):
    """返回 Trie 体检：终点同时是前缀的节点路径、叶子数、最大深度。"""
    prefix_terminals, leaves, max_depth = [], 0, 0
    stack = [root]
    while stack:
        n = stack.pop()
        max_depth = max(max_depth, n.depth)
        if n.skill is not None and n.children:
            prefix_terminals.append((n.skill.id, "".join(n.path)))
        if n.skill is not None and not n.children:
            leaves += 1
        stack.extend(n.children.values())
    return {"prefix_terminals": prefix_terminals, "leaves": leaves, "max_depth": max_depth}


class SealEngine:
    def __init__(self, bus=None, skills=SKILLS, cfg=None):
        self.bus = bus or EventBus()
        self.cfg = cfg or Config()
        self.skills = skills
        self.root = build_trie(skills)
        self.node = self.root
        self.armed = False
        self.step_timer = 0.0
        self.refractory = 0.0
        self.grace_used = False
        self.cooldowns = {s.id: 0.0 for s in skills}
        self._no_linger = False
        self._cam_locked = None
        self._cam_hold = {}
        self._dt_ema = None

        self.qi_max = self.cfg.qi_max
        self.qi = self.qi_max if self.cfg.qi_start is None else self.cfg.qi_start
        self.momentum = 0
        self.poise = 0.0
        self.domain_skill = None
        self.domain_left = 0.0
        self.instant_ready = False
        self.last_cast = None

    # ------------------------------------------------------------ 只读状态
    @property
    def depth(self):
        return self.node.depth

    @property
    def candidates(self):
        return self.node.candidates if self.armed else []

    @property
    def time_left(self):
        return max(0.0, self.cfg.step_timeout - self.step_timer)

    @property
    def warning(self):
        return self.armed and self.time_left <= self.cfg.warn_window

    @property
    def armor(self):
        return self.poise

    @property
    def basic_attack_key(self):
        return self.cfg.basic_attack_key.lower()

    @property
    def momentum_mult(self):
        return 1.0 + self.cfg.momentum_damage * self.momentum

    @property
    def move_mult(self):
        return self.cfg.cast_move_mult if self.armed else 1.0

    @property
    def qi_reserved(self):
        """当前结印预留的灵力（仅展示用，不影响 qi）。"""
        if not self.armed or not self.node.candidates:
            return 0.0
        return min(self.qi, self.node.candidates[0].qi_cost)

    @property
    def domain_active(self):
        return self.domain_skill is not None

    def cooldown_left(self, skill):
        return self.cooldowns[skill.id]

    def snapshot(self):
        return {
            "armed": self.armed,
            "depth": self.depth,
            "path": self.node.path if self.armed else (),
            "candidates": tuple(self.candidates),
            "qi": self.qi,
            "qi_max": self.qi_max,
            "qi_reserved": self.qi_reserved,
            "momentum": self.momentum,
            "momentum_mult": self.momentum_mult,
            "poise": self.poise,
            "armor": self.poise,
            "domain": self.domain_skill,
            "domain_left": self.domain_left,
            "instant_ready": self.instant_ready,
            "time_left": self.time_left,
            "warning": self.warning,
        }

    # ------------------------------------------------------------ 灵力
    def qi_cost_of(self, skill, partial_depth=None):
        if partial_depth is None:
            return skill.qi_cost
        return skill.partial_qi_cost(partial_depth)

    def qi_check(self, skill, partial_depth=None):
        return self.qi + 1e-9 >= self.qi_cost_of(skill, partial_depth)

    def qi_spend(self, amount, reason="spend"):
        """外部消耗（如闪避）；不足则不扣并返回 False。"""
        if amount <= 0:
            return True
        if self.qi + 1e-9 < amount:
            return False
        self.qi = max(0.0, self.qi - amount)
        self.bus.emit("qi_changed", qi=self.qi, delta=-amount, reason=reason)
        return True

    def qi_gain(self, amount, reason="gain"):
        gained = min(max(0.0, amount), self.qi_max - self.qi)
        if gained > 0:
            self.qi += gained
            self.bus.emit("qi_changed", qi=self.qi, delta=gained, reason=reason)
        return gained

    def on_basic_attack(self, hit=True):
        """御剑平 A：命中回复灵力，返回实际回复量。"""
        if not hit:
            return 0.0
        return self.qi_gain(self.cfg.basic_attack_qi, "basic_attack")

    def _min_cast_cost(self, skill, depth=0):
        """自 depth 印起，该功法最低可放的灵力（含降级释放）。"""
        cost = skill.qi_cost
        if skill.partial_cast:
            for p in range(max(depth, self.cfg.partial_min), len(skill.seals)):
                if skill.can_partial_at(p):
                    cost = min(cost, skill.partial_qi_cost(p))
        return cost

    def _blocked_reason(self, skill, depth):
        if self.cooldowns[skill.id] > 0:
            return "cooldown"
        if self.qi + 1e-9 < self._min_cast_cost(skill, depth):
            return "qi"
        return None

    def _reject_reason(self, child):
        """child 之后所有可达功法都不能放则返回原因，否则 None。"""
        reasons = [self._blocked_reason(sk, child.depth) for sk in child.candidates]
        if any(r is None for r in reasons):
            return None
        return "qi" if "qi" in reasons else "cooldown"

    def _try_advance_gate(self, seal):
        child = (self.node if self.armed else self.root).children[seal]
        reason = self._reject_reason(child)
        if reason is None:
            return True
        self.bus.emit("seal_rejected", reason=reason, seal=seal, depth=self.depth)
        return False

    # ------------------------------------------------------------ 受击
    def on_player_hit(self, damage, is_heavy=False):
        """结印中：轻击只扣韧性，扣光回退当前小节起点；Boss 红光重击走火断印。
        罡气不吸收生命伤害，taken 恒等于 damage。"""
        damage = max(0.0, float(damage))
        broken = rolled = False
        if self.armed and is_heavy:
            broken = True
            depth, cands = self.depth, tuple(self.candidates)
            self._disarm()
            self.refractory = max(self.refractory, self.cfg.stagger)
            self.bus.emit("chain_broken", damage=damage, depth=depth, candidates=cands)
            self.bus.emit("cancelled", reason="chain_broken")
        elif self.armed:
            self.poise = max(0.0, self.poise - self.cfg.light_poise_damage)
            if self.poise <= 0.0:
                target = self._hit_rollback_target()
                if target is not None:
                    rolled = True
                    self._rollback(target, "hit", refill=True)
            if not rolled:
                self._emit_momentum()
        self.bus.emit(
            "player_hit", damage=damage, absorbed=0.0, taken=damage, heavy=is_heavy, chain_broken=broken
        )
        return HitResult(damage, 0.0, damage, is_heavy, broken, self.poise, rolled)

    def _hit_rollback_target(self):
        t = self._segment_start()
        if t is self.node and self.node.parent is not None:
            t = self._segment_start(self.node.parent)
        return None if t is self.node else t

    def poise_for(self, node):
        n, total = node, 0.0
        while n.parent is not None:
            total += self.cfg.poise_per_seal
            if n.checkpoint:
                total += self.cfg.poise_per_checkpoint
            n = n.parent
        return min(self.cfg.poise_max, total)

    def _emit_momentum(self):
        self.bus.emit("momentum_changed", momentum=self.momentum, poise=self.poise, armor=self.poise)

    # ------------------------------------------------------------ 时间推进
    def update(self, dt):
        for k in self.cooldowns:
            if self.cooldowns[k] > 0:
                self.cooldowns[k] = max(0.0, self.cooldowns[k] - dt)
        self._tick_qi(dt)
        if self.refractory > 0:
            self.refractory = max(0.0, self.refractory - dt)
            return
        if not self.armed:
            return
        self.step_timer += dt
        n = self.node
        if (
            n.skill is not None
            and n.children
            and not self._no_linger
            and self.step_timer >= self.cfg.linger
            and self._blocked_reason(n.skill, n.depth) is None
        ):
            self._commit(n.skill, 1.0, False, n.depth)
        elif self.step_timer >= self.cfg.step_timeout:
            self._fail("timeout")

    def _tick_qi(self, dt):
        rate = self.cfg.qi_regen
        if self.domain_skill is not None:
            rate += self.domain_skill.domain.qi_regen
            self.domain_left = max(0.0, self.domain_left - dt)
        if rate > 0 and self.qi < self.qi_max:
            self.qi = min(self.qi_max, self.qi + rate * dt)
        if self.domain_skill is not None and self.domain_left <= 0.0:
            sk = self.domain_skill
            self.domain_skill = None
            self.instant_ready = False
            self.bus.emit("domain_ended", skill=sk)

    # ------------------------------------------------------------ 键盘输入
    def feed_key(self, seal):
        """键盘：非目标印视为失误，只回退当前小节。"""
        if self.refractory > 0:
            return
        if not self.armed:
            if seal in self.root.children and self._try_advance_gate(seal):
                self._arm()
                self._advance(seal)
            return
        if seal in self.node.children:
            if self._try_advance_gate(seal):
                self._advance(seal)
        else:
            self.bus.emit("wrong_seal", seal=seal)
            self._fail("wrong")

    # ------------------------------------------------------------ 摄像头输入
    def confirm_frames(self, dt=None):
        """按实际采样间隔折算确认帧数：ceil(cam_hold / dt)，至少 cam_min_frames。"""
        if dt is None:
            dt = self._dt_ema
        if not dt or dt <= 0:
            dt = 1 / 30
        return max(self.cfg.cam_min_frames, math.ceil(self.cfg.cam_hold / dt - 1e-9))

    def _observe_dt(self, dt):
        if dt <= 0:
            return
        if self._dt_ema is None:
            self._dt_ema = dt
        else:
            a = self.cfg.cam_dt_alpha
            self._dt_ema = (1 - a) * self._dt_ema + a * dt

    def feed_cam(self, seal, conf, dt, gate_open=True):
        """摄像头：只统计目标印的连续稳定帧，其余过渡帧一律忽略。"""
        self._observe_dt(dt)
        if self.refractory > 0:
            self._cam_hold.clear()
            return
        if seal is None or conf < self.cfg.cam_conf:
            self._cam_locked = None
            self._decay(None)
            return
        if seal == self._cam_locked:
            return
        self._cam_locked = None
        expected = self.node.children if self.armed else (self.root.children if gate_open else {})
        if seal not in expected:
            self._decay(None)
            return
        self._decay(seal)
        self._cam_hold[seal] = self._cam_hold.get(seal, 0) + 1
        if self._cam_hold[seal] >= self.confirm_frames():
            self._cam_hold.clear()
            self._cam_locked = seal
            if not self._try_advance_gate(seal):
                return
            if not self.armed:
                self._arm()
            self._advance(seal)

    def _decay(self, keep):
        for k in list(self._cam_hold):
            if k != keep:
                self._cam_hold[k] -= 1
                if self._cam_hold[k] <= 0:
                    del self._cam_hold[k]

    # ------------------------------------------------------------ 释放 / 取消
    def release(self):
        """提前引爆：按已结印数降级释放。"""
        if not self.armed or self.refractory > 0:
            return
        n = self.node
        if n.skill is not None:
            self._commit(n.skill, 1.0, False, n.depth)
            return
        for sk in n.candidates:
            if n.depth >= self.cfg.partial_min and sk.can_partial_at(n.depth):
                power = self.cfg.partial_max_power * n.depth / len(sk.seals)
                self._commit(sk, power, True, n.depth)
                return
        self._cancel("short_release" if n.depth < self.cfg.partial_min else "no_partial")

    def cancel(self):
        if self.armed:
            self._cancel("manual")

    # ------------------------------------------------------------ 内部
    def _arm(self):
        self.armed = True
        self.node = self.root
        self.step_timer = 0.0
        self.grace_used = False
        self._no_linger = False
        self.momentum = 0
        self.poise = 0.0
        self.bus.emit("armed")

    def _advance(self, seal):
        self.node = self.node.children[seal]
        self.step_timer = 0.0
        self.grace_used = False
        self._no_linger = False
        n = self.node
        self.momentum += 1
        self.poise += self.cfg.poise_per_seal
        if n.checkpoint:
            self.poise += self.cfg.poise_per_checkpoint
        self.poise = min(self.poise, self.cfg.poise_max)
        self.bus.emit(
            "seal_matched",
            index=n.depth,
            seal=seal,
            node_depth=n.depth,
            candidates=tuple(n.candidates),
        )
        self._emit_momentum()
        if n.checkpoint:
            self.bus.emit("checkpoint", depth=n.depth)
        if n.skill is not None and not n.children:
            self._commit(n.skill, 1.0, False, n.depth)

    def _segment_start(self, n=None):
        n = n or self.node
        while n.parent is not None and not n.checkpoint:
            n = n.parent
        return n

    def _fail(self, reason):
        target = self._segment_start()
        if target is not self.node:
            self._rollback(target, reason)
            return
        if reason == "wrong":
            self.step_timer = 0.0
            return
        if target.depth > 0 and not self.grace_used:
            self.grace_used = True
            self.step_timer = 0.0
            self.bus.emit("rollback", depth=target.depth, reason=reason)
            return
        self._cancel("timeout")

    def _rollback(self, target, reason, refill=False):
        self.node = target
        self.step_timer = 0.0
        self.grace_used = False
        self._no_linger = True
        self.momentum = target.depth
        base = self.poise_for(target)
        self.poise = base if refill else min(self.poise, base)
        self.bus.emit("rollback", depth=target.depth, reason=reason)
        self._emit_momentum()

    def _cancel(self, reason):
        self._disarm()
        self.bus.emit("cancelled", reason=reason)

    def _disarm(self):
        self.armed = False
        self.node = self.root
        self.step_timer = 0.0
        self.grace_used = False
        self._no_linger = False
        self.refractory = self.cfg.refractory
        self._cam_hold.clear()
        if self.momentum or self.poise:
            self.momentum = 0
            self.poise = 0.0
            self._emit_momentum()

    def _commit(self, skill, power, partial, nseals):
        left = self.cooldowns[skill.id]
        momentum = self.momentum
        self._disarm()
        if left > 0:
            self.bus.emit("cooldown_blocked", skill=skill, remaining=left)
            return
        cost = self.qi_cost_of(skill, nseals if partial else None)
        if not self.qi_check(skill, nseals if partial else None):
            self.bus.emit("qi_insufficient", skill=skill, need=cost, have=self.qi, stage="commit")
            self.bus.emit("cancelled", reason="no_qi")
            return
        self.cooldowns[skill.id] = skill.cooldown * (power if partial else 1.0)
        if cost > 0:
            self.qi = max(0.0, self.qi - cost)
            self.bus.emit("qi_changed", qi=self.qi, delta=-cost, reason="cast")
        mult = 1.0 + self.cfg.momentum_damage * momentum
        instant = self._consume_instant(skill)
        scale = power if partial else 1.0
        self.last_cast = {
            "skill": skill,
            "power": power,
            "partial": partial,
            "depth": nseals,
            "qi_spent": cost,
            "momentum": momentum,
            "damage_mult": mult,
            "shield_break": skill.shield_break * scale * mult,
            "instant": instant,
        }
        self.bus.emit("skill_committed", skill=skill, power=power, seals=nseals, partial=partial)
        self.bus.emit("cast_resolved", **self.last_cast)
        if skill.domain is not None and not partial:
            self._start_domain(skill)

    def _consume_instant(self, skill):
        if not self.instant_ready or self.domain_skill is None:
            return False
        if skill.tier_rank > TIER_RANK[self.domain_skill.domain.instant_max_tier]:
            return False
        self.instant_ready = False
        self.bus.emit("instant_cast_consumed", skill=skill)
        return True

    def _start_domain(self, skill):
        self.domain_skill = skill
        self.domain_left = skill.domain.duration
        self.instant_ready = skill.domain.next_cast_instant
        self.bus.emit("domain_started", skill=skill, duration=skill.domain.duration)
