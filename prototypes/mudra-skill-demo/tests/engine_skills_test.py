"""八大功法 / Trie / 灵力 / 印势与护体罡气 / 摄像头 dt 折算：python3 tests/engine_skills_test.py"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mudra.bus import EventBus
from mudra.engine import Config, SealEngine, audit_trie, build_trie
from mudra.seals import DUAL_HAND_SEALS, KEY_NAMES, KEY_TO_SEAL, SEALS, SINGLE_HAND_SEALS
from mudra.skills import (
    FULONG,
    JIUTIAN,
    LIHUO,
    QINGMING,
    SKILL_BY_ID,
    SKILLS,
    SUODI,
    TAIYI,
    TIER_FAN,
    TIER_LING,
    TIER_XIAN,
    WANXIANG,
    XUANSHUI,
)


def new(**cfg):
    cfg.setdefault("qi_regen", 0.0)
    eng = SealEngine(cfg=Config(**cfg))
    return eng, eng.bus.log


def press(eng, seals, dt=0.1):
    for s in seals:
        eng.feed_key(s)
        eng.update(dt)


def wait(eng, t, step=0.1):
    for _ in range(int(round(t / step))):
        eng.update(step)


def committed(log):
    return [kw for n, kw in log if n == "skill_committed"]


def events(log, name):
    return [kw for n, kw in log if n == name]


def cast_full(eng, skill):
    press(eng, skill.seals)
    if eng.armed:
        wait(eng, 1.1)


def cam_frames(eng, seal, n, fps, conf=0.95):
    for _ in range(n):
        eng.feed_cam(seal, conf, 1.0 / fps, True)
        eng.update(1.0 / fps)


# ---------------------------------------------------------------- 印表
def test_nine_seals_and_keys():
    assert len(SEALS) == 9 and SEALS[-1] == "合"
    assert KEY_NAMES["合"] == "H" and KEY_TO_SEAL["h"] == "合"
    assert DUAL_HAND_SEALS == ("合",)
    assert "".join(SINGLE_HAND_SEALS) == "剑掌拳环立勾奇覆"
    legacy = dict(zip("剑掌拳环立勾奇覆", "JKLUIONM"))
    for seal, key in legacy.items():
        assert KEY_NAMES[seal] == key and KEY_TO_SEAL[key.lower()] == seal
    assert set(KEY_TO_SEAL.values()) == set(SEALS)


# ---------------------------------------------------------------- 功法表
SPEC = {
    "qingming": ("剑立掌剑", (4,), TIER_FAN),
    "suodi": ("奇立覆奇", (4,), TIER_FAN),
    "xuanshui": ("掌环覆拳掌", (3, 2), TIER_FAN),
    "fulong": ("覆勾掌环立拳勾覆", (4, 4), TIER_LING),
    "lihuo": ("奇掌拳环立奇勾拳掌", (3, 3, 3), TIER_LING),
    "taiyi": ("剑立掌剑环奇立拳掌剑", (4, 3, 3), TIER_XIAN),
    "jiutian": ("奇勾立拳掌奇覆环剑合", (4, 4, 2), TIER_XIAN),
    "wanxiang": ("环掌覆立勾环拳掌立环", (3, 4, 3), TIER_XIAN),
}


def test_eight_skills_match_plan():
    assert len(SKILLS) == 8 and set(SKILL_BY_ID) == set(SPEC)
    for sid, (seals, segs, tier) in SPEC.items():
        sk = SKILL_BY_ID[sid]
        assert "".join(sk.seals) == seals, sid
        assert sk.segments == segs and sk.tier == tier, sid
        assert all(a != b for a, b in zip(sk.seals, sk.seals[1:])), sid
        assert all(s in SEALS for s in sk.seals), sid
        assert sk.qi_cost > 0 and sk.cooldown > 0, sid
    assert [len(s.seals) for s in SKILLS] == [4, 4, 5, 8, 9, 10, 10, 10]


def test_checkpoints_and_metadata():
    assert SKILL_BY_ID["xuanshui"].checkpoints == (3,)
    assert FULONG.checkpoints == (4,)
    assert LIHUO.checkpoints == (3, 6)
    assert TAIYI.checkpoints == (4, 7)
    assert JIUTIAN.checkpoints == (4, 8)
    assert WANXIANG.checkpoints == (3, 7)
    assert SUODI.dash and SUODI.dash.pass_through and SUODI.dash.decoy_duration > 0
    assert FULONG.bind and FULONG.bind.duration > 0
    assert XUANSHUI.shield and XUANSHUI.shield.poise > 0
    assert WANXIANG.domain and WANXIANG.domain.next_cast_instant and WANXIANG.domain.qi_regen > 0
    assert JIUTIAN.shield_break > TAIYI.shield_break > 0
    assert QINGMING.shield_break == 0
    assert TAIYI.seals[:4] == QINGMING.seals


def test_tier_cost_ordering():
    fan = [s.qi_cost for s in SKILLS if s.tier == TIER_FAN]
    ling = [s.qi_cost for s in SKILLS if s.tier == TIER_LING]
    xian = [s.qi_cost for s in SKILLS if s.tier == TIER_XIAN]
    assert max(fan) < min(ling) and max(ling) < min(xian)
    assert max(xian) <= Config().qi_max


def test_partial_flags():
    assert LIHUO.partial_cast and LIHUO.partial_points == (3, 6)
    assert TAIYI.partial_cast and TAIYI.partial_points == ()
    for sk in (QINGMING, SUODI, XUANSHUI, FULONG, JIUTIAN, WANXIANG):
        assert not sk.partial_cast and not any(sk.can_partial_at(d) for d in range(1, len(sk.seals)))
    assert [d for d in range(1, 10) if LIHUO.can_partial_at(d)] == [3, 6]
    assert [d for d in range(1, 10) if TAIYI.can_partial_at(d)] == list(range(1, 10))


# ---------------------------------------------------------------- Trie
def test_trie_audit_only_qingming_is_prefix_terminal():
    root = build_trie(SKILLS)
    rep = audit_trie(root)
    assert rep["prefix_terminals"] == [("qingming", "剑立掌剑")]
    assert rep["leaves"] == 7 and rep["max_depth"] == 10


def test_trie_prefix_terminal_requires_declaration():
    from dataclasses import replace

    try:
        build_trie((replace(QINGMING, prefix_pause_cast=False), TAIYI))
    except AssertionError:
        return
    raise AssertionError("未声明 prefix_pause_cast 的前缀终点应被拒绝")


def test_trie_branching_at_roots():
    root = build_trie(SKILLS)
    assert set(root.children) == {"剑", "奇", "掌", "覆", "环"}
    qi = root.children["奇"]
    assert {c.id for c in qi.candidates} == {"suodi", "lihuo", "jiutian"}
    assert set(qi.children) == {"立", "掌", "勾"}
    assert [c.id for c in root.children["剑"].candidates] == ["taiyi", "qingming"]


def test_every_skill_casts_via_keyboard():
    for sk in SKILLS:
        eng, log = new()
        cast_full(eng, sk)
        c = committed(log)
        assert len(c) == 1 and c[0]["skill"] is sk and not c[0]["partial"] and c[0]["power"] == 1.0, sk.id
        assert not eng.armed


def test_every_skill_casts_via_camera():
    for sk in SKILLS:
        eng, log = new()
        for s in sk.seals:
            cam_frames(eng, s, 4, 30)
        if eng.armed:
            wait(eng, 1.1)
        c = committed(log)
        assert len(c) == 1 and c[0]["skill"] is sk, sk.id


def test_terminal_depth_never_triggers_other_skill():
    for sk in SKILLS:
        if sk is QINGMING:
            continue
        eng, log = new()
        press(eng, sk.seals[:-1])
        assert not committed(log), sk.id
        assert eng.candidates and eng.candidates[0] is sk


def test_checkpoint_events_per_skill():
    for sk in SKILLS:
        eng, log = new()
        cast_full(eng, sk)
        expect = (4,) if sk is QINGMING else sk.checkpoints
        assert tuple(kw["depth"] for kw in events(log, "checkpoint")) == expect, sk.id


def test_qingming_prefix_pause_autocast_and_timing():
    eng, log = new()
    press(eng, QINGMING.seals)
    wait(eng, 0.8)
    assert not committed(log)
    wait(eng, 0.4)
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is QINGMING


def test_rollback_to_prefix_terminal_does_not_autocast():
    eng, log = new()
    press(eng, TAIYI.seals[:6])
    eng.feed_key("拳")
    assert eng.depth == 4
    wait(eng, 2.0)
    assert not committed(log) and eng.armed
    eng.release()
    assert committed(log)[0]["skill"] is QINGMING


def test_continue_from_qingming_prefix_to_taiyi():
    eng, log = new()
    press(eng, QINGMING.seals)
    wait(eng, 0.5)
    press(eng, TAIYI.seals[4:])
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is TAIYI


def test_segment_rollback_per_skill():
    for sk in (FULONG, LIHUO, JIUTIAN, WANXIANG):
        cp = sk.checkpoints[-1]
        eng, log = new()
        press(eng, sk.seals[: cp + 1])
        wrong = next(s for s in SEALS if s not in (sk.seals[cp + 1],))
        eng.feed_key(wrong)
        assert eng.depth == cp, sk.id
        press(eng, sk.seals[cp:][0:0])
        press(eng, sk.seals[cp:])
        assert committed(log)[-1]["skill"] is sk, sk.id


def test_jiutian_requires_dual_hand_final_seal():
    eng, log = new()
    press(eng, JIUTIAN.seals[:9])
    assert not committed(log) and eng.depth == 9
    eng.feed_key("剑")
    assert eng.depth == 8 and not committed(log)
    eng.feed_key("剑")
    eng.feed_key("合")
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is JIUTIAN


# ---------------------------------------------------------------- 灵力
def test_arming_and_seals_do_not_spend_qi():
    eng, log = new()
    press(eng, TAIYI.seals[:9])
    assert eng.qi == eng.qi_max
    assert eng.qi_reserved == TAIYI.qi_cost
    assert not events(log, "qi_changed")


def test_full_cast_spends_exactly_once():
    eng, log = new()
    cast_full(eng, TAIYI)
    assert abs(eng.qi - (eng.qi_max - TAIYI.qi_cost)) < 1e-9
    ch = events(log, "qi_changed")
    assert len(ch) == 1 and ch[0]["delta"] == -TAIYI.qi_cost and ch[0]["reason"] == "cast"
    assert eng.last_cast["qi_spent"] == TAIYI.qi_cost


def test_partial_cast_spends_scaled_qi():
    spent = {}
    for n in (3, 5, 7, 9):
        eng, log = new()
        press(eng, TAIYI.seals[:n])
        before = eng.qi
        eng.release()
        c = committed(log)[0]
        assert c["partial"] and c["skill"] is TAIYI
        spent[n] = before - eng.qi
        assert abs(spent[n] - TAIYI.qi_cost * n / 10) < 1e-9
    assert spent[3] < spent[5] < spent[7] < spent[9] < TAIYI.qi_cost


def test_lihuo_partial_only_at_3_and_6():
    for n in (3, 6):
        eng, log = new()
        press(eng, LIHUO.seals[:n])
        eng.release()
        c = committed(log)
        assert len(c) == 1 and c[0]["skill"] is LIHUO and c[0]["partial"], n
        assert abs(eng.qi_max - eng.qi - LIHUO.qi_cost * n / 9) < 1e-9
    for n in (4, 5, 7, 8):
        eng, log = new()
        press(eng, LIHUO.seals[:n])
        eng.release()
        assert not committed(log) and not eng.armed, n
        assert log[-1] == ("cancelled", {"reason": "no_partial"})
        assert eng.qi == eng.qi_max


def test_non_partial_skills_cancel_on_release():
    for sk in (FULONG, JIUTIAN, WANXIANG):
        eng, log = new()
        press(eng, sk.seals[:6])
        eng.release()
        assert not committed(log) and eng.qi == eng.qi_max, sk.id


def test_cancel_and_timeout_and_short_release_spend_nothing():
    eng, log = new()
    press(eng, TAIYI.seals[:8])
    eng.cancel()
    assert eng.qi == eng.qi_max and log[-1] == ("cancelled", {"reason": "manual"})

    eng, log = new()
    press(eng, JIUTIAN.seals[:6])
    wait(eng, 2.6 * 6)
    assert not eng.armed and not committed(log) and eng.qi == eng.qi_max

    eng, log = new()
    press(eng, TAIYI.seals[:2])
    eng.release()
    assert eng.qi == eng.qi_max and log[-1] == ("cancelled", {"reason": "short_release"})
    assert not events(log, "qi_changed")


def test_arm_blocked_when_qi_too_low():
    eng, log = new(qi_start=20.0)
    eng.feed_key("环")
    assert not eng.armed
    ev = events(log, "seal_rejected")
    assert ev == [{"reason": "qi", "seal": "环", "depth": 0}]
    assert eng.qi == 20.0
    eng.feed_key("剑")
    assert eng.armed


def test_arm_allowed_by_cheapest_candidate():
    eng, log = new(qi_start=13.0)
    eng.feed_key("剑")
    assert eng.armed
    press(eng, QINGMING.seals[1:])
    wait(eng, 1.1)
    assert committed(log)[0]["skill"] is QINGMING
    assert abs(eng.qi - 1.0) < 1e-9


def test_commit_blocked_when_qi_drained_midchain():
    eng, log = new()
    press(eng, TAIYI.seals[:9])
    assert eng.qi_spend(60.0, "dodge")
    eng.release()
    assert not committed(log)
    ev = events(log, "qi_insufficient")
    assert ev[-1]["stage"] == "commit" and ev[-1]["need"] == TAIYI.partial_qi_cost(9)
    assert log[-1] == ("cancelled", {"reason": "no_qi"})
    assert eng.qi == 40.0
    assert eng.cooldown_left(TAIYI) == 0.0


def test_cooldown_block_does_not_spend_qi():
    eng, log = new()
    cast_full(eng, XUANSHUI)
    wait(eng, 0.5)
    qi = eng.qi
    eng.feed_key(XUANSHUI.seals[0])
    assert len(committed(log)) == 1 and not eng.armed
    assert events(log, "seal_rejected")[0]["reason"] == "cooldown"
    assert eng.qi == qi


def test_qi_helpers():
    eng, log = new(qi_start=50.0)
    assert eng.qi_check(QINGMING) and not eng.qi_check(TAIYI)
    assert eng.qi_check(TAIYI, partial_depth=3)
    assert eng.qi_cost_of(TAIYI, 5) == 30.0 and eng.qi_cost_of(TAIYI) == 60.0
    assert eng.qi_spend(60.0) is False and eng.qi == 50.0
    assert eng.qi_spend(10.0) is True and eng.qi == 40.0
    assert eng.qi_gain(500.0) == 60.0 and eng.qi == eng.qi_max
    assert eng.qi_gain(5.0) == 0.0
    eng.qi_spend(30.0)
    assert eng.on_basic_attack(hit=False) == 0.0
    assert eng.on_basic_attack() == eng.cfg.basic_attack_qi
    assert eng.qi == 70.0 + eng.cfg.basic_attack_qi
    assert events(log, "qi_changed")[-1]["reason"] == "basic_attack"


def test_passive_regen_capped():
    eng, _ = new(qi_regen=10.0, qi_start=50.0)
    wait(eng, 2.0)
    assert abs(eng.qi - 70.0) < 1e-6
    wait(eng, 10.0)
    assert eng.qi == eng.qi_max


# ---------------------------------------------------------------- 印势 / 韧性
def poise_at(eng, depth):
    c = eng.cfg
    node = eng.root
    for sl in TAIYI.seals[:depth]:
        node = node.children[sl]
    return eng.poise_for(node), c


def test_momentum_and_poise_grow_per_seal_and_checkpoint():
    eng, log = new()
    assert eng.momentum == 0 and eng.momentum_mult == 1.0 and eng.poise == 0
    c = eng.cfg
    for i, s in enumerate(TAIYI.seals[:7], 1):
        press(eng, [s])
        cps = sum(1 for cp in TAIYI.checkpoints if cp <= i)
        assert eng.momentum == i
        assert abs(eng.poise - (i * c.poise_per_seal + cps * c.poise_per_checkpoint)) < 1e-9, i
        assert eng.armor == eng.poise
    assert abs(eng.momentum_mult - (1 + 7 * c.momentum_damage)) < 1e-9
    eng.cancel()
    assert eng.momentum == 0 and eng.poise == 0
    assert events(log, "momentum_changed")[-1] == {"momentum": 0, "poise": 0.0, "armor": 0.0}


def test_poise_for_matches_incremental_gain():
    eng, _ = new()
    for i, s in enumerate(TAIYI.seals, 1):
        if i == len(TAIYI.seals):
            break
        press(eng, [s])
        assert abs(eng.poise - eng.poise_for(eng.node)) < 1e-9, i


def test_momentum_follows_rollback_and_poise_is_capped_to_segment():
    eng, _ = new()
    press(eng, TAIYI.seals[:6])
    full = eng.poise
    eng.feed_key("勾")
    assert eng.depth == 4 and eng.momentum == 4
    assert eng.poise == eng.poise_for(eng.node) < full


def test_momentum_scales_cast_damage_and_shield_break():
    eng, log = new()
    cast_full(eng, JIUTIAN)
    lc = eng.last_cast
    assert lc["momentum"] == 10
    assert abs(lc["damage_mult"] - 1.4) < 1e-9
    assert abs(lc["shield_break"] - JIUTIAN.shield_break * 1.4) < 1e-9
    res = events(log, "cast_resolved")
    assert len(res) == 1 and res[0]["skill"] is JIUTIAN and res[0]["qi_spent"] == JIUTIAN.qi_cost
    names = [n for n, _ in log]
    assert names.index("skill_committed") < names.index("cast_resolved")

    eng2, _ = new()
    cast_full(eng2, QINGMING)
    assert eng2.last_cast["damage_mult"] < lc["damage_mult"]


def test_partial_cast_shield_break_scaled():
    eng, _ = new()
    press(eng, TAIYI.seals[:6])
    eng.release()
    lc = eng.last_cast
    assert lc["partial"] and 0 < lc["shield_break"] < TAIYI.shield_break * 1.4


def test_light_hit_never_absorbs_life_damage():
    eng, log = new()
    press(eng, TAIYI.seals[:5])
    r = eng.on_player_hit(10.0)
    assert r.damage == 10.0 and r.taken == 10.0 and r.absorbed == 0.0
    assert not r.heavy and not r.chain_broken
    r2 = eng.on_player_hit(10.0)
    assert r2.taken == 10.0
    assert events(log, "player_hit")[-1]["absorbed"] == 0.0


def test_hit_result_compat_fields():
    eng, _ = new()
    press(eng, TAIYI.seals[:5])
    r = eng.on_player_hit(10.0)
    assert (r.damage, r.absorbed, r.taken, r.heavy, r.chain_broken) == (10.0, 0.0, 10.0, False, False)
    assert r.armor_left == eng.poise == r.poise_left
    assert r.rolled_back is False


def test_light_hit_drains_poise_and_keeps_chain_after_checkpoint():
    eng, log = new()
    press(eng, TAIYI.seals[:5])
    p0 = eng.poise
    assert p0 == 5 * 6 + 12
    r = eng.on_player_hit(10.0)
    assert not r.rolled_back and eng.armed and eng.depth == 5
    assert abs(eng.poise - (p0 - eng.cfg.light_poise_damage)) < 1e-9
    assert not events(log, "chain_broken") and not events(log, "rollback")
    press(eng, TAIYI.seals[5:])
    assert committed(log)[0]["skill"] is TAIYI


def test_first_segment_light_hit_interrupts_to_root():
    eng, log = new()
    press(eng, TAIYI.seals[:2])
    assert eng.poise == 12 < eng.cfg.light_poise_damage
    r = eng.on_player_hit(5.0)
    assert r.rolled_back and not r.chain_broken
    assert eng.armed and eng.depth == 0 and eng.momentum == 0
    assert ("rollback", {"depth": 0, "reason": "hit"}) in log
    assert not events(log, "chain_broken")
    press(eng, TAIYI.seals)
    assert committed(log)[0]["skill"] is TAIYI


def test_poise_exhaustion_rolls_back_to_segment_start_only():
    eng, log = new()
    press(eng, TAIYI.seals[:6])
    hits = 0
    while eng.depth == 6:
        r = eng.on_player_hit(5.0)
        hits += 1
        assert hits < 20
    assert r.rolled_back and eng.depth == 4 and eng.armed
    assert hits == 4
    assert ("rollback", {"depth": 4, "reason": "hit"}) in log
    assert eng.poise == eng.poise_for(eng.node) == 4 * 6 + 12
    press(eng, TAIYI.seals[4:])
    assert committed(log)[0]["skill"] is TAIYI


def test_poise_exhausted_at_checkpoint_falls_back_to_previous_segment():
    eng, log = new()
    press(eng, TAIYI.seals[:7])
    assert eng.depth == 7
    n = 0
    while eng.depth == 7:
        eng.on_player_hit(5.0)
        n += 1
        assert n < 20
    assert eng.depth == 4 and n >= 3

    eng, log = new()
    press(eng, TAIYI.seals[:4])
    n = 0
    while eng.depth == 4 and n < 20:
        eng.on_player_hit(5.0)
        n += 1
    assert eng.depth == 0 and eng.armed


def test_rollback_by_hit_does_not_use_chain_break():
    eng, log = new()
    press(eng, JIUTIAN.seals[:6])
    for _ in range(10):
        eng.on_player_hit(5.0)
    assert not events(log, "chain_broken")
    assert not any(kw.get("reason") == "chain_broken" for kw in events(log, "cancelled"))
    assert eng.armed


def test_more_checkpoints_more_poise():
    a, _ = new()
    b, _ = new()
    press(a, TAIYI.seals[:3])
    press(b, TAIYI.seals[:5])
    assert b.poise > a.poise
    assert b.poise - a.poise == 2 * 6 + 12


def test_heavy_hit_breaks_chain():
    eng, log = new()
    press(eng, TAIYI.seals[:8])
    r = eng.on_player_hit(60.0, is_heavy=True)
    assert r.chain_broken and r.heavy and r.taken == 60.0 and r.absorbed == 0.0
    assert not eng.armed and eng.depth == 0 and eng.momentum == 0 and eng.poise == 0
    cb = events(log, "chain_broken")
    assert len(cb) == 1 and cb[0]["depth"] == 8 and cb[0]["damage"] == 60.0
    assert cb[0]["candidates"][0] is TAIYI
    assert log[-2] == ("cancelled", {"reason": "chain_broken"})
    assert log[-1][0] == "player_hit" and log[-1][1]["chain_broken"] is True
    assert eng.qi == eng.qi_max and not committed(log)


def test_heavy_hit_staggers_input():
    eng, log = new()
    press(eng, TAIYI.seals[:3])
    eng.on_player_hit(30.0, is_heavy=True)
    eng.feed_key("剑")
    assert not eng.armed
    wait(eng, eng.cfg.stagger + 0.2)
    eng.feed_key("剑")
    assert eng.armed and eng.depth == 1


def test_hits_when_not_armed_are_plain():
    eng, log = new()
    r = eng.on_player_hit(20.0)
    assert r.taken == 20.0 and r.absorbed == 0 and not r.chain_broken and not r.rolled_back
    r = eng.on_player_hit(50.0, is_heavy=True)
    assert r.taken == 50.0 and not r.chain_broken
    assert not events(log, "chain_broken")
    assert len(events(log, "player_hit")) == 2


def test_chain_break_blocks_camera_continuation():
    eng, log = new()
    for s in TAIYI.seals[:5]:
        cam_frames(eng, s, 4, 30)
    assert eng.depth == 5
    eng.on_player_hit(40.0, is_heavy=True)
    assert not eng.armed
    cam_frames(eng, TAIYI.seals[5], 4, 30)
    assert not eng.armed and eng.depth == 0


# ---------------------------------------------------------------- 灵力来源 / 普攻键
def test_default_qi_regen_and_basic_attack_config():
    c = Config()
    assert c.qi_regen == 1.5 and c.basic_attack_qi == 6.0
    eng = SealEngine()
    assert eng.basic_attack_key == "q"
    assert eng.basic_attack_key not in KEY_TO_SEAL
    eng2 = SealEngine(cfg=Config(basic_attack_key="Z"))
    assert eng2.basic_attack_key == "z"


def test_default_regen_rate_in_play():
    eng = SealEngine(cfg=Config(qi_start=10.0))
    for _ in range(100):
        eng.update(0.1)
    assert abs(eng.qi - 25.0) < 1e-6
    eng.on_basic_attack()
    assert abs(eng.qi - 31.0) < 1e-6


# ---------------------------------------------------------------- 提前拒印
def test_seal_rejected_when_all_reachable_on_cooldown():
    eng, log = new()
    cast_full(eng, XUANSHUI)
    wait(eng, 0.5)
    log.clear()
    for _ in range(3):
        eng.feed_key(XUANSHUI.seals[0])
        eng.update(0.1)
    assert not eng.armed and eng.depth == 0
    rej = events(log, "seal_rejected")
    assert len(rej) == 3 and all(r["reason"] == "cooldown" for r in rej)
    assert not events(log, "seal_matched") and not events(log, "armed")
    assert not events(log, "rollback") and not events(log, "wrong_seal")


def test_seal_rejected_midchain_when_branch_goes_dead():
    eng, log = new()
    cast_full(eng, TAIYI)
    wait(eng, 1.0)
    log.clear()
    press(eng, QINGMING.seals)
    assert eng.armed and eng.depth == 4
    eng.feed_key("环")
    assert eng.depth == 4
    assert events(log, "seal_rejected")[-1] == {"reason": "cooldown", "seal": "环", "depth": 4}
    assert not events(log, "wrong_seal") and not events(log, "rollback")
    eng.release()
    assert committed(log)[0]["skill"] is QINGMING


def test_shared_prefix_allowed_while_one_skill_castable():
    eng, log = new()
    cast_full(eng, TAIYI)
    wait(eng, 1.0)
    log.clear()
    press(eng, TAIYI.seals[:3])
    assert eng.depth == 3 and not events(log, "seal_rejected")


def test_linger_autocast_skipped_when_qingming_on_cooldown():
    eng, log = new()
    eng.cooldowns[QINGMING.id] = 5.0
    press(eng, QINGMING.seals)
    assert eng.depth == 4
    wait(eng, 1.5)
    assert not committed(log) and eng.armed
    press(eng, TAIYI.seals[4:])
    assert committed(log)[-1]["skill"] is TAIYI


def test_seal_rejected_for_low_qi_only_when_no_cast_possible():
    eng, log = new(qi_start=30.0)
    press(eng, TAIYI.seals[:3])
    assert eng.depth == 3
    eng.feed_key("剑")
    assert eng.depth == 4
    eng.feed_key("环")
    assert eng.depth == 5 and not events(log, "seal_rejected")

    eng, log = new(qi_start=13.0)
    press(eng, QINGMING.seals)
    assert eng.depth == 4 and not events(log, "seal_rejected")
    eng.feed_key("环")
    assert eng.depth == 4
    assert events(log, "seal_rejected")[-1] == {"reason": "qi", "seal": "环", "depth": 4}


def test_seal_rejected_qi_when_drained_midchain_then_recovers():
    eng, log = new()
    press(eng, TAIYI.seals[:9])
    eng.qi_spend(70.0, "dodge")
    eng.feed_key(TAIYI.seals[9])
    assert eng.depth == 9 and not committed(log)
    assert events(log, "seal_rejected")[-1] == {"reason": "qi", "seal": "剑", "depth": 9}
    eng.qi_gain(30.0)
    eng.feed_key(TAIYI.seals[9])
    assert committed(log)[0]["skill"] is TAIYI


def test_camera_rejected_seal_reports_once_and_does_not_advance():
    eng, log = new()
    cast_full(eng, XUANSHUI)
    wait(eng, 0.5)
    log.clear()
    cam_frames(eng, "掌", 15, 30)
    assert not eng.armed
    assert len(events(log, "seal_rejected")) == 1


def test_rejection_never_spends_or_changes_state():
    eng, log = new()
    cast_full(eng, XUANSHUI)
    wait(eng, 0.5)
    qi, cds = eng.qi, dict(eng.cooldowns)
    eng.feed_key("掌")
    assert eng.qi == qi and not eng.armed and eng.momentum == 0 and eng.poise == 0


# ---------------------------------------------------------------- 万象归元印 · 领域
def test_wanxiang_domain_regen_and_instant_cast():
    eng, log = new(qi_regen=0.0)
    cast_full(eng, WANXIANG)
    assert eng.domain_active and WANXIANG.domain.duration - 0.25 <= eng.domain_left <= WANXIANG.domain.duration
    assert eng.instant_ready
    assert events(log, "domain_started")[0]["skill"] is WANXIANG
    qi = eng.qi
    wait(eng, 1.0)
    assert abs(eng.qi - (qi + WANXIANG.domain.qi_regen)) < 1e-6
    wait(eng, 0.5)
    cast_full(eng, FULONG)
    assert eng.last_cast["instant"] and not eng.instant_ready
    assert events(log, "instant_cast_consumed")[0]["skill"] is FULONG
    wait(eng, 0.5)
    cast_full(eng, QINGMING)
    assert eng.last_cast["instant"] is False


def test_domain_instant_not_for_xian_tier_and_expires():
    eng, log = new(qi_start=100.0)
    cast_full(eng, WANXIANG)
    wait(eng, 0.5)
    cast_full(eng, TAIYI)
    assert eng.last_cast["instant"] is False and eng.instant_ready

    eng, log = new()
    cast_full(eng, WANXIANG)
    wait(eng, WANXIANG.domain.duration + 0.2)
    assert not eng.domain_active and not eng.instant_ready
    assert events(log, "domain_ended")[0]["skill"] is WANXIANG
    cast_full(eng, SUODI)
    assert eng.last_cast["instant"] is False


def test_non_domain_cast_never_instant():
    eng, _ = new()
    cast_full(eng, XUANSHUI)
    assert eng.last_cast["instant"] is False and not eng.domain_active


# ---------------------------------------------------------------- 摄像头 dt 折算
def test_confirm_frames_scale_with_fps():
    eng, _ = new()
    expect = {60: 6, 30: 3, 24: 3, 20: 2, 15: 2, 10: 2}
    for fps, n in expect.items():
        assert eng.confirm_frames(1.0 / fps) == n, fps
    assert eng.confirm_frames(0.0) == 3
    eng2, _ = new(cam_hold=0.2)
    assert eng2.confirm_frames(1 / 30) == 6


def test_camera_hold_duration_is_fps_independent():
    for fps in (60, 30, 20, 15):
        eng, _ = new()
        need = eng.confirm_frames(1.0 / fps)
        cam_frames(eng, "剑", need - 1, fps)
        assert not eng.armed, fps
        cam_frames(eng, "剑", 1, fps)
        assert eng.armed and eng.depth == 1, fps


def test_camera_low_fps_two_frame_minimum_rejects_single_flash():
    eng, _ = new()
    eng.feed_cam("剑", 0.95, 0.1, True)
    assert not eng.armed
    eng.feed_cam("剑", 0.95, 0.1, True)
    assert eng.armed


def test_camera_full_cast_at_low_fps_with_noise():
    eng, log = new()
    for s in TAIYI.seals:
        cam_frames(eng, s, 3, 15)
        cam_frames(eng, "勾", 1, 15)
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is TAIYI


def test_camera_dt_ema_adapts():
    eng, _ = new()
    for _ in range(20):
        eng.feed_cam(None, 0.0, 1 / 60, True)
    assert eng.confirm_frames() == 6
    for _ in range(40):
        eng.feed_cam(None, 0.0, 1 / 15, True)
    assert eng.confirm_frames() == 2


def test_keyboard_behavior_ignores_dt_scaling():
    eng, log = new()
    eng.feed_cam(None, 0.0, 1 / 10, True)
    eng.feed_key("剑")
    assert eng.armed and eng.depth == 1
    press(eng, TAIYI.seals[1:])
    assert committed(log)[0]["skill"] is TAIYI


def test_camera_arm_blocked_by_qi_reports_once():
    eng, log = new(qi_start=10.0)
    cam_frames(eng, "环", 12, 30)
    assert not eng.armed
    assert events(log, "seal_rejected") == [{"reason": "qi", "seal": "环", "depth": 0}]


def test_camera_dual_seal_finisher():
    eng, log = new()
    for s in JIUTIAN.seals:
        cam_frames(eng, s, 4, 30)
    assert committed(log)[0]["skill"] is JIUTIAN


# ---------------------------------------------------------------- 总线
def test_bus_aliases_and_helpers():
    bus = EventBus()
    got = []
    bus.on("SkillCastCommitted", lambda **kw: got.append(kw))
    eng = SealEngine(bus, cfg=Config(qi_regen=0.0))
    cast_full(eng, SUODI)
    assert len(got) == 1 and got[0]["skill"] is SUODI
    assert bus.events("skill_committed") == bus.events("SkillCastCommitted")
    fn = lambda **kw: got.append(1)
    bus.on("armed", fn)
    bus.off("armed", fn)
    n = len(got)
    bus.emit("armed")
    assert len(got) == n


def test_bus_log_is_bounded():
    bus = EventBus(max_log=10)
    for i in range(50):
        bus.emit("armed")
    assert len(bus.log) == 10


def test_legacy_subscriber_signatures_still_work():
    bus = EventBus()
    seen = []
    bus.on("armed", lambda: seen.append("armed"))
    bus.on("seal_matched", lambda index, seal, node_depth, candidates: seen.append(index))
    bus.on("checkpoint", lambda depth: seen.append(("cp", depth)))
    bus.on("rollback", lambda depth, reason: seen.append(("rb", depth)))
    bus.on("wrong_seal", lambda seal: None)
    bus.on("cancelled", lambda reason: seen.append(reason))
    bus.on("skill_committed", lambda skill, power, seals, partial: seen.append(skill.id))
    bus.on("cooldown_blocked", lambda skill, remaining: None)
    eng = SealEngine(bus, cfg=Config(qi_regen=0.0))
    cast_full(eng, TAIYI)
    press(eng, TAIYI.seals[:5])
    eng.on_player_hit(10, True)
    assert "taiyi" in seen and "chain_broken" in seen


def test_snapshot_shape():
    eng, _ = new()
    press(eng, TAIYI.seals[:5])
    s = eng.snapshot()
    assert s["armed"] and s["depth"] == 5 and s["momentum"] == 5 and s["qi"] == eng.qi_max
    assert s["candidates"][0] is TAIYI and s["qi_reserved"] == TAIYI.qi_cost
    assert abs(eng.move_mult - eng.cfg.cast_move_mult) < 1e-9


def main():
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_")]
    for name, fn in tests:
        fn()
        print("ok", name)
    print(f"{len(tests)} passed")


if __name__ == "__main__":
    main()
