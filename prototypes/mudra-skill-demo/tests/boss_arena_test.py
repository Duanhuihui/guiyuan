"""玄冥剑尊斗法台无头测试：python3 tests/boss_arena_test.py

系统 python 缺 pygame 时自动在 /tmp/mudra_venv 安装并重新执行。
"""

import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VENV = "/tmp/mudra_venv"


def ensure_pygame():
    try:
        import pygame  # noqa: F401
        return
    except ImportError:
        pass
    py = os.path.join(VENV, "bin", "python")
    site = os.path.join(VENV, "lib", "python%d.%d" % sys.version_info[:2], "site-packages")
    if not os.path.exists(py):
        try:
            subprocess.check_call([sys.executable, "-m", "venv", VENV])
        except subprocess.CalledProcessError:
            subprocess.check_call([sys.executable, "-m", "venv", "--without-pip", VENV])
    probe = subprocess.run([py, "-c", "import pygame"], capture_output=True)
    if probe.returncode != 0:
        pip = [sys.executable, "-m", "pip", "install", "-q", "--target", site, "pygame"]
        if os.path.exists(os.path.join(VENV, "bin", "pip")):
            pip = [os.path.join(VENV, "bin", "pip"), "install", "-q", "pygame"]
        subprocess.check_call(pip)
    os.environ["MUDRA_ART_REEXEC"] = "1"
    os.execv(py, [py] + sys.argv)


if __name__ == "__main__" and not os.environ.get("MUDRA_ART_REEXEC"):
    ensure_pygame()

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, ROOT)

import random  # noqa: E402

import pygame  # noqa: E402

from mudra import boss as bossmod  # noqa: E402
from mudra.boss import PHASES, Boss  # noqa: E402
from mudra.bus import EventBus  # noqa: E402
from mudra.engine import Config, SealEngine  # noqa: E402
from mudra.game import GROUND, H, W, Game  # noqa: E402
from mudra.seals import KEY_NAMES, SEALS  # noqa: E402
from mudra.skills import (  # noqa: E402
    FULONG, JIUTIAN, LIHUO, QINGMING, SKILL_BY_ID, SUODI, TAIYI, WANXIANG, XUANSHUI,
)

DT = 1 / 60
screen = None


def new_game(seed=0, surface=None):
    return Game(surface, seed=seed)


def step(g, secs, draw=False):
    for _ in range(int(round(secs / DT))):
        g.update(DT)
        if draw:
            g.draw()


def press(g, seals, gap=0.1):
    for s in seals:
        g.on_key(KEY_NAMES[s].lower())
        step(g, gap)


def quiet_boss(g):
    g.boss.gap = 999.0


def full_qi(g):
    g.engine.qi = g.engine.qi_max
    for k in g.engine.cooldowns:
        g.engine.cooldowns[k] = 0.0


# ------------------------------------------------------------------ 数值配置
def test_phase_config():
    assert len(PHASES) == 3 and [p.index for p in PHASES] == [1, 2, 3]
    assert bossmod.NAME == "玄冥剑尊"
    assert PHASES[0].shield < PHASES[1].shield < PHASES[2].shield
    floors = [p.hp_floor for p in PHASES]
    assert floors == sorted(floors, reverse=True) and floors[-1] == 0.0
    assert not any(a.heavy for a in PHASES[0].attacks)
    assert any(a.heavy for a in PHASES[1].attacks) and any(a.heavy for a in PHASES[2].attacks)
    assert any(a.kind == "rain" for a in PHASES[2].attacks)
    for p in PHASES:
        assert p.attacks and p.stagger > 0 and p.vuln > 1.0 and 0 < p.leak < 1
        for a in p.attacks:
            assert a.windup >= 0.6, (p.index, a.kind)
            if a.heavy:
                assert a.windup >= 1.0 and a.width > 0
    assert PHASES[2].gap[1] < PHASES[0].gap[0]


# ------------------------------------------------------------------ Boss 状态机
def boss_events(bus):
    return [(n, kw) for n, kw in bus.log if n.startswith("boss_")]


def test_phase_transitions_by_damage():
    bus = EventBus()
    b = Boss(bus, random.Random(1))
    assert b.phase == 1 and b.shield == PHASES[0].shield
    floor1 = PHASES[0].hp_floor * b.max_hp
    b.shield = 0.0
    r = b.hit(b.max_hp)
    assert r["phase_changed"] and b.phase == 2 and b.hp == floor1
    assert b.state == "transition" and b.shield == PHASES[1].shield
    r = b.hit(500, 500)
    assert r["hp_lost"] == 0.0 and b.shield == PHASES[1].shield
    b.update(bossmod.TRANSITION_TIME + 0.01, 300.0)
    assert b.state == "idle"
    b.shield = 0.0
    r = b.hit(b.max_hp)
    assert r["phase_changed"] and b.phase == 3 and b.hp == PHASES[1].hp_floor * b.max_hp
    b.update(bossmod.TRANSITION_TIME + 0.01, 300.0)
    b.shield = 0.0
    r = b.hit(b.max_hp)
    assert r["killed"] and not b.alive and b.hp == 0.0
    phases = [kw["phase"] for n, kw in boss_events(bus) if n == "boss_phase"]
    assert phases == [1, 2, 3], phases
    assert any(n == "boss_dead" for n, _ in boss_events(bus))


def test_shield_break_staggers():
    bus = EventBus()
    b = Boss(bus, random.Random(2))
    cfg = b.cfg
    hp0 = b.hp
    r = b.hit(100.0, 10.0)
    assert not r["broke"] and b.shield == cfg.shield - 10.0
    assert abs(b.hp - (hp0 - 100.0 * cfg.leak)) < 1e-6
    r = b.hit(0.0, b.shield + 50)
    assert r["broke"] and b.shield == 0.0 and b.staggered and b.state == "stagger"
    names = [n for n, _ in boss_events(bus)]
    assert "boss_shield_broken" in names and "boss_stagger" in names
    hp1 = b.hp
    b.hit(100.0)
    assert abs((hp1 - b.hp) - 100.0 * cfg.vuln) < 1e-6
    b.update(0.5, 300.0)
    assert b.state == "stagger" and b.anim_state() == "stagger"
    t = 0.5
    while b.state == "stagger" and t < 10:
        b.update(DT, 300.0)
        t += DT
    assert abs(t - cfg.stagger) < 0.1, t
    assert b.state == "idle" and any(n == "boss_recover" for n, _ in boss_events(bus))


def test_stagger_blocks_attacks():
    bus = EventBus()
    b = Boss(bus, random.Random(3))
    b.hit(0.0, b.shield + 1)
    attacks = []
    bus.on("boss_attack", lambda **kw: attacks.append(kw))
    for _ in range(int(b.cfg.stagger / DT) - 5):
        b.update(DT, 300.0)
    assert not attacks and b.staggered


def test_telegraph_precedes_every_attack():
    for phase in (1, 2, 3):
        bus = EventBus()
        b = Boss(bus, random.Random(10 + phase))
        if phase > 1:
            for _ in range(phase - 1):
                b.shield = 0.0
                b.hit(b.max_hp)
                b.update(bossmod.TRANSITION_TIME + 0.01, 300.0)
        assert b.phase == phase
        log = []
        bus.on("boss_telegraph", lambda **kw: log.append(("tele", clock[0], kw)))
        bus.on("boss_attack", lambda **kw: log.append(("hit", clock[0], kw)))
        clock = [0.0]
        for _ in range(int(90 / DT)):
            clock[0] += DT
            b.update(DT, 300.0)
        kinds = set()
        pending = None
        n_attacks = 0
        for kind, t, kw in log:
            if kind == "tele":
                assert pending is None
                pending = (t, kw)
            else:
                assert pending is not None, "攻击前没有预警"
                t0, tk = pending
                assert tk["kind"] == kw["kind"]
                assert t - t0 >= tk["windup"] - 0.03, (phase, kw["kind"], t - t0)
                kinds.add(kw["kind"])
                n_attacks += 1
                pending = None
        allowed = {a.kind for a in PHASES[phase - 1].attacks}
        assert kinds == allowed, (phase, kinds, allowed)
        assert n_attacks >= 15
        heavies = [kw for k, _, kw in log if k == "hit" and kw["heavy"]]
        assert bool(heavies) == (phase >= 2)


def test_bind_scaled_in_final_phase():
    bus = EventBus()
    b = Boss(bus, random.Random(4))
    assert b.bind(2.5) and b.state == "bound" and abs(b.stagger_left - 2.5) < 1e-9
    b2 = Boss(EventBus(), random.Random(4))
    for _ in range(2):
        b2.shield = 0.0
        b2.hit(b2.max_hp)
        b2.update(bossmod.TRANSITION_TIME + 0.01, 300.0)
    assert b2.bind(2.5) and abs(b2.stagger_left - 2.5 * PHASES[2].bind_scale) < 1e-9
    b2.hit(0.0, b2.shield + 1)
    assert not b2.bind(2.5)


# ------------------------------------------------------------------ Game 接入
def test_rejected_seal_feedback():
    g = new_game(surface=screen)
    quiet_boss(g)
    g.engine.qi = 0.0
    for k in g.engine.cooldowns:
        g.engine.cooldowns[k] = 0.0
    g.engine.cfg.qi_regen = 0.0
    g.on_key("j")
    assert not g.engine.armed and g.engine.depth == 0
    ev = g.bus.events("seal_rejected")
    assert ev and ev[-1]["reason"] == "qi" and ev[-1]["seal"] == "剑"
    assert g.reject and g.reject[1] == "剑"
    v, col = g.key_flash["剑"]
    assert v < 0 and col == (150, 154, 168)
    g.draw()
    step(g, 0.6)
    assert g.reject is None
    g.engine.qi = 100.0
    g.engine.cooldowns["qingming"] = 5.0
    g.engine.cooldowns["taiyi"] = 5.0
    g.on_key("j")
    assert not g.engine.armed
    assert g.bus.events("seal_rejected")[-1]["reason"] == "cooldown"


def test_basic_attack_restores_qi_and_chips_shield():
    g = new_game(surface=screen)
    quiet_boss(g)
    g.engine.cfg.qi_regen = 0.0
    g.px = g.boss.x - 250
    g.engine.qi = 10.0
    sh = g.boss.shield
    g.on_key("q")
    assert abs(g.engine.qi - (10.0 + g.engine.cfg.basic_attack_qi)) < 1e-9
    assert abs(sh - g.boss.shield - bossmod.BASIC_SHIELD_BREAK) < 1e-9
    assert g.bus.events("qi_changed")[-1]["reason"] == "basic_attack"
    g.on_key("q")
    assert g.engine.qi < 16.1
    step(g, 0.4)
    g.px = g.boss.x - 250
    g.on_key("q")
    assert abs(g.engine.qi - 22.0) < 1e-9
    g.px = 100.0
    step(g, 0.4)
    q = g.engine.qi
    g.on_key("q")
    assert g.engine.qi == q

    g2 = new_game(surface=screen)
    quiet_boss(g2)
    g2.engine.cfg.basic_attack_key = "f"
    g2.engine.cfg.qi_regen = 0.0
    g2.px = g2.boss.x - 250
    g2.engine.qi = 0.0
    g2.on_key("q")
    assert g2.engine.qi == 0.0
    g2.on_key("f")
    assert g2.engine.qi == 6.0


def test_player_hit_poise_and_chain_break():
    g = new_game(surface=screen)
    quiet_boss(g)
    full_qi(g)
    press(g, TAIYI.seals[:6])
    assert g.engine.armed and g.engine.depth == 6
    p0 = g.engine.poise
    g.iframes = 0.0
    g._hit_player(10.0, False)
    assert g.hp == 90.0 and g.engine.armed
    assert g.engine.depth == 3 or g.engine.poise < p0
    ev = g.bus.events("player_hit")[-1]
    assert ev["taken"] == 10.0 and ev["absorbed"] == 0.0 and not ev["heavy"]
    g.iframes = 0.0
    g._hit_player(24.0, True)
    assert g.hp == 66.0 and not g.engine.armed
    assert g.bus.events("chain_broken")
    g.iframes = 0.0
    g.hurt_t = 0.0
    g.engine.refractory = 0.0
    full_qi(g)
    press(g, XUANSHUI.seals)
    assert g.shield > 0
    g.iframes = 0.0
    hp = g.hp
    g._hit_player(10.0, False)
    assert g.hp == hp and g.shield_hp == XUANSHUI.shield.hp - 10.0
    g.iframes = 0.0
    g._hit_player(1000.0, True)
    assert g.hp < hp


def test_all_skills_have_effect():
    for sk in (QINGMING, SUODI, XUANSHUI, FULONG, LIHUO, TAIYI, JIUTIAN, WANXIANG):
        g = new_game(surface=screen)
        quiet_boss(g)
        full_qi(g)
        g.engine.cfg.qi_regen = 0.0
        g.px = g.boss.x - 260
        g.facing = 1
        hp0, sh0 = g.boss.hp, g.boss.shield
        px0 = g.px
        press(g, sk.seals)
        step(g, 1.3 if sk is QINGMING else 0.2)
        assert g.bus.events("skill_committed")[-1]["skill"] is sk, sk.id
        if sk is SUODI:
            assert g.decoy is not None and g.px > px0 + 100
        elif sk is XUANSHUI:
            assert g.shield > 5.0 and g.shield_hp == sk.shield.hp
        elif sk is FULONG:
            assert g.boss.state == "bound" and g.boss.hp < hp0
        elif sk is WANXIANG:
            assert g.engine.domain_active
        else:
            step(g, 2.4, draw=True)
            assert g.boss.hp < hp0 or g.boss.shield < sh0, sk.id
        if sk is JIUTIAN:
            assert g.stats["shield_breaks"] == 1 and g.boss.hp < hp0
        g.draw()


def test_cutin_on_ultimate_and_seal_art():
    g = new_game(surface=screen)
    quiet_boss(g)
    full_qi(g)
    for sk in (TAIYI, JIUTIAN, WANXIANG):
        full_qi(g)
        g.engine.refractory = 0.0
        press(g, sk.seals)
        assert g.cutin.active and g.cutin.name == sk.name, sk.id
        g.draw()
        step(g, 5.0)
        assert not g.cutin.active
    full_qi(g)
    g.engine.refractory = 0.0
    press(g, QINGMING.seals)
    step(g, 0.1)
    assert not g.cutin.active


def test_light_vs_heavy_telegraph_dodge():
    g = new_game(surface=screen)
    b = g.boss
    for _ in range(2):
        b.shield = 0.0
        b.hit(b.max_hp)
        b.update(bossmod.TRANSITION_TIME + 0.01, g.px)
    g.px = 400.0
    b.x = 800.0
    spec = PHASES[2].attacks[1]
    assert spec.heavy
    b.spec, b.state, b.t, b.xs = spec, "windup", 0.0, [g.px]
    b.last_kind = "heavy"
    hp0 = g.hp
    g.held.add("a")
    for _ in range(int(spec.windup / DT) + 5):
        g.update(DT)
        g.draw()
    g.held.clear()
    assert g.hp == hp0 and g.px < 400.0 - spec.width / 2 or g.hp == hp0
    g2 = new_game(surface=screen)
    b2 = g2.boss
    for _ in range(2):
        b2.shield = 0.0
        b2.hit(b2.max_hp)
        b2.update(bossmod.TRANSITION_TIME + 0.01, g2.px)
    g2.px = 400.0
    b2.x = 800.0
    b2.spec, b2.state, b2.t, b2.xs = spec, "windup", 0.0, [400.0]
    b2.last_kind = "heavy"
    for _ in range(int(spec.windup / DT) + 5):
        g2.update(DT)
    assert g2.hp == 100.0 - spec.damage
    assert g2.bus.events("player_hit")[-1]["heavy"]


# ------------------------------------------------------------------ 整局
class Bot:
    """键盘兜底玩家：读预警走位与跳跃，破盾期放 九天引雷 / 太乙分光，空档普攻。"""

    def __init__(self, g):
        self.g = g
        self.queue = []
        self.clock = 0.0

    def casting(self):
        return bool(self.queue) or self.g.engine.armed

    def pick(self):
        g = self.g
        e, b = g.engine, g.boss
        cd = e.cooldowns
        safe = b.state in ("stagger", "recover", "bound", "transition") or (b.state == "idle" and b.gap > 2.0)
        if not safe or self.casting() or e.refractory > 0:
            return None
        if b.shield > 0:
            if cd["jiutian"] <= 0 and e.qi >= JIUTIAN.qi_cost:
                return JIUTIAN
            if cd["taiyi"] <= 0 and e.qi >= TAIYI.qi_cost:
                return TAIYI
        else:
            if cd["taiyi"] <= 0 and e.qi >= TAIYI.qi_cost:
                return TAIYI
            if cd["qingming"] <= 0 and e.qi >= QINGMING.qi_cost:
                return QINGMING
        return None

    def step(self, dt):
        g, b = self.g, self.g.boss
        self.clock += dt
        if g.mode != "play":
            return
        due = [q for q in self.queue if q[0] <= self.clock]
        self.queue = [q for q in self.queue if q[0] > self.clock]
        for _, k in due:
            g.on_key(k)
        sk = self.pick()
        if sk:
            self.queue = [(self.clock + 0.02 + i * 0.12, KEY_NAMES[s].lower()) for i, s in enumerate(sk.seals)]
        px = g.px
        move = 0
        danger = None
        if b.state == "windup":
            sp = b.spec
            if sp.kind == "heavy" and abs(px - b.xs[0]) < sp.width / 2 + 50:
                danger = 1 if px >= b.xs[0] else -1
            if sp.kind == "rain":
                near = [x for x in b.xs if abs(px - x) < sp.width / 2 + 40]
                if near:
                    danger = 1 if px >= near[0] else -1
        if danger:
            move = danger
        else:
            dist = b.x - px
            if abs(dist) > 175:
                move = 1 if dist > 0 else -1
            elif abs(dist) < 110:
                move = -1 if dist > 0 else 1
        g.held.discard("a")
        g.held.discard("d")
        if move:
            g.held.add("d" if move > 0 else "a")
        for p in g.proj:
            near = abs(p["x"] - px) < 170
            if p["kind"] == "wave" and near and (p["vx"] > 0) == (px > p["x"]) and g.py >= GROUND:
                g.on_key("w")
            if p["kind"] == "orb" and near and abs(p["y"] - (g.py - 50)) < 140 and g.py >= GROUND:
                g.on_key("w")
        if abs(b.x - px) < 175 + bossmod.HIT_HALF_W:
            g.on_key(g.engine.basic_attack_key)


def play(g, bot, max_t=300.0):
    t = 0.0
    while t < max_t and g.mode == "play":
        bot.step(DT)
        g.update(DT)
        t += DT
    return t


def test_full_keyboard_clear():
    won = None
    for seed in range(6):
        g = new_game(seed)
        matched, staggers, order = set(), [], []
        g.bus.on("seal_matched", lambda index, seal, node_depth, candidates: matched.add(seal))
        g.bus.on("boss_stagger", lambda duration: staggers.append(duration))
        g.bus.on("boss_phase", lambda phase, label: order.append(phase))
        play(g, Bot(g))
        if g.mode == "won":
            won = (g, matched, staggers, order)
            break
    assert won, "6 个种子里没有打通"
    g, matched, staggers, order = won
    assert order == [2, 3], order
    assert g.stats["phases"] == {1, 2, 3}
    assert g.stats["boss_dead"] and g.boss.hp == 0.0 and not g.boss.alive
    assert g.stats["shield_breaks"] >= 3 and len(staggers) >= 1
    assert matched >= set(SEALS), set(SEALS) - matched
    assert g.hp > 0
    g.screen = screen
    g.draw()
    step(g, 2.0, draw=True)
    g.on_key("r")
    assert g.mode == "play" and g.boss.phase == 1 and g.hp == 100.0


def test_shield_break_in_play_causes_stagger():
    g = new_game(0)
    quiet_boss(g)
    full_qi(g)
    g.px = g.boss.x - 260
    seen = []
    g.bus.on("boss_stagger", lambda duration: seen.append(g.boss.state))
    press(g, JIUTIAN.seals)
    step(g, 1.4)
    assert g.boss.shield == 0.0 and g.boss.state == "stagger" and seen == ["stagger"]
    assert g.boss.anim_state() == "stagger"
    hp = g.boss.hp
    g.px = g.boss.x - 220
    g.on_key("q")
    assert hp - g.boss.hp >= 14.0 * PHASES[0].vuln - 1e-6


def test_death_then_restart():
    g = new_game(1)
    g.screen = screen
    step(g, 90.0)
    assert g.mode == "dead" and g.hp == 0.0
    g.on_key("j")
    assert not g.engine.armed
    step(g, 2.0, draw=True)
    g.on_key("r")
    assert g.mode == "play" and g.hp == 100.0
    assert g.boss.phase == 1 and g.boss.hp == g.boss.max_hp and g.boss.shield == PHASES[0].shield
    assert g.engine.qi == g.engine.qi_max and not any(g.engine.cooldowns.values())
    assert not g.proj and not g.swords
    quiet_boss(g)
    press(g, QINGMING.seals)
    step(g, 1.3)
    assert g.bus.events("skill_committed")[-1]["skill"] is QINGMING
    g.on_key("q")
    assert g.attack_cd > 0


def test_draw_all_modes():
    g = new_game(2, screen)
    for _ in range(30):
        g.update(DT)
        g.draw()
    g.engine.cooldowns["xuanshui"] = 4.0
    g.on_key("k")
    g.draw()
    step(g, 60.0)
    g.draw()
    step(g, 2.0, draw=True)
    assert g.mode in ("dead", "won")


def main():
    global screen
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    order = [
        test_phase_config, test_phase_transitions_by_damage, test_shield_break_staggers, test_stagger_blocks_attacks,
        test_telegraph_precedes_every_attack, test_bind_scaled_in_final_phase, test_rejected_seal_feedback,
        test_basic_attack_restores_qi_and_chips_shield, test_player_hit_poise_and_chain_break,
        test_all_skills_have_effect, test_cutin_on_ultimate_and_seal_art, test_light_vs_heavy_telegraph_dodge,
        test_shield_break_in_play_causes_stagger, test_full_keyboard_clear, test_death_then_restart,
        test_draw_all_modes,
    ]
    assert set(order) == set(tests)
    for t in order:
        t()
        print("ok", t.__name__)
    print(f"{len(order)} passed")


if __name__ == "__main__":
    main()
