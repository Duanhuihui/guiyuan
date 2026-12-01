"""技能事件总线：识别层/键盘层 -> 状态机 -> 表现层。

既有事件（参数不变，订阅者签名保持兼容）：
  armed()
  seal_matched(index, seal, node_depth, candidates)
  checkpoint(depth)
  rollback(depth, reason)            reason: wrong | timeout | hit
  wrong_seal(seal)
  cancelled(reason)                  reason: timeout | manual | short_release | no_partial | no_qi | chain_broken
  skill_committed(skill, power, seals, partial)     == SkillCastCommitted，唯一扣灵力的时刻
  cooldown_blocked(skill, remaining)

新增事件：
  cast_resolved(skill, power, partial, depth, qi_spent, momentum, damage_mult,
                shield_break, instant)               紧随 skill_committed，携带结算数据
  qi_changed(qi, delta, reason)                      reason: cast | basic_attack | spend | gain | domain
  qi_insufficient(skill, need, have, stage)          stage: commit（提交时灵力已被外部消耗）
  seal_rejected(reason, seal, depth)                 reason: cooldown | qi；该印不推进、不点亮
  momentum_changed(momentum, poise, armor)           armor 为 poise 的旧名别名
  player_hit(damage, absorbed, taken, heavy, chain_broken)   absorbed 恒为 0，罡气不吸收生命伤害
  chain_broken(damage, depth, candidates)            走火断印：Boss 红光重击
  domain_started(skill, duration)
  domain_ended(skill)
  instant_cast_consumed(skill)

大驼峰别名（见 ALIASES）可用于 on()/emit()，日志统一记录蛇形名。
"""

from collections import defaultdict

ALIASES = {
    "OnArmed": "armed",
    "OnSealMatched": "seal_matched",
    "OnCheckpointReached": "checkpoint",
    "OnSegmentRollback": "rollback",
    "OnSealCancelled": "cancelled",
    "SkillCastCommitted": "skill_committed",
    "OnSkillCommitted": "skill_committed",
    "CastResolved": "cast_resolved",
    "QiChanged": "qi_changed",
    "QiInsufficient": "qi_insufficient",
    "SealRejected": "seal_rejected",
    "ChainBroken": "chain_broken",
    "PlayerHit": "player_hit",
    "DomainStarted": "domain_started",
    "DomainEnded": "domain_ended",
}


def canonical(name):
    return ALIASES.get(name, name)


class EventBus:
    def __init__(self, max_log=5000):
        self._subs = defaultdict(list)
        self.log = []
        self.max_log = max_log

    def on(self, name, fn):
        self._subs[canonical(name)].append(fn)

    def off(self, name, fn):
        subs = self._subs[canonical(name)]
        if fn in subs:
            subs.remove(fn)

    def on_any(self, fn):
        self._subs["*"].append(fn)

    def emit(self, name, **kw):
        name = canonical(name)
        self.log.append((name, kw))
        if len(self.log) > self.max_log:
            del self.log[: len(self.log) - self.max_log]
        for fn in list(self._subs[name]):
            fn(**kw)
        for fn in list(self._subs["*"]):
            fn(name, **kw)

    def events(self, name):
        name = canonical(name)
        return [kw for n, kw in self.log if n == name]
