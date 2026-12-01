"""无头截图：python3 tests/boss_arena_shots.py [输出目录]

默认输出到 tests/out/boss-arena/。
"""

import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VENV = "/tmp/mudra_venv"


def _ensure_pygame():
    try:
        import pygame  # noqa: F401
        return
    except ImportError:
        pass
    if os.environ.get("MUDRA_ART_REEXEC"):
        raise SystemExit("pygame 不可用")
    py = os.path.join(VENV, "bin", "python")
    if not os.path.exists(py):
        subprocess.check_call([sys.executable, "-m", "venv", VENV])
        subprocess.check_call([py, "-m", "pip", "install", "-q", "pygame"])
    os.environ["MUDRA_ART_REEXEC"] = "1"
    os.execv(py, [py] + sys.argv)


_ensure_pygame()
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, ROOT)

import pygame  # noqa: E402

from mudra.game import H, W, Game  # noqa: E402
from mudra.seals import KEY_NAMES  # noqa: E402
from mudra.skills import JIUTIAN, TAIYI  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "tests", "out", "boss-arena")
DT = 1 / 60


def main():
    os.makedirs(OUT, exist_ok=True)
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    g = Game(screen, seed=3)
    paths = []

    def step(secs):
        for _ in range(int(round(secs / DT))):
            g.update(DT)
            g.draw()

    def shot(name):
        path = os.path.join(OUT, name + ".png")
        pygame.image.save(screen, path)
        paths.append(path)

    def keys(seals, gap=0.1):
        for s in seals:
            g.on_key(KEY_NAMES[s].lower())
            step(gap)

    def wait_windup(kind, frac, limit=40.0):
        g.boss.gap = 0.0
        t = 0.0
        while t < limit:
            g.update(DT)
            g.draw()
            t += DT
            b = g.boss
            if b.state == "windup" and b.spec.kind == kind and b.telegraph_ratio >= frac:
                return
            if b.state == "idle":
                b.gap = 0.0
            g.hp = 100.0
        raise SystemExit(f"{kind} 前摇未出现")

    def hold(px):
        g.px = px
        g.hp = 100.0

    g.boss.gap = 999.0
    hold(620)
    step(0.4)
    keys(TAIYI.seals[:6])
    shot("01_cultivator_casting")
    g.on_key("x")
    step(0.5)

    g.boss.gap = 0.0
    hold(520)
    wait_windup("slash", 0.7)
    shot("02_boss_phase1_telegraph")

    g.boss._enter_phase(2)
    g.boss.state = "idle"
    g.boss.gap = 0.0
    hold(520)
    wait_windup("heavy", 0.75)
    shot("03_boss_phase2_heavy")

    g.boss._enter_phase(3)
    g.boss.state = "idle"
    g.boss.gap = 0.0
    hold(520)
    wait_windup("rain", 0.75)
    shot("04_boss_phase3_rain")

    g.restart()
    g.boss.gap = 999.0
    hold(680)
    g.engine.qi = g.engine.qi_max
    g.engine.cooldowns["jiutian"] = 0.0
    g.boss.hit(0.0, 9999.0)
    step(0.5)
    shot("05_shield_break_stagger")

    g.restart()
    g.boss.gap = 999.0
    hold(620)
    g.engine.qi = g.engine.qi_max
    for k in g.engine.cooldowns:
        g.engine.cooldowns[k] = 0.0
    step(0.3)
    keys(JIUTIAN.seals, gap=0.08)
    step(0.35)
    shot("06_ten_seal_cutin")
    step(2.5)

    g.on_key("x")
    g.engine.qi = 0.0
    step(0.1)
    g.on_key("j")
    step(0.15)
    shot("07_rejected_seal")

    for p in paths:
        assert os.path.exists(p), p
        print(p)


if __name__ == "__main__":
    main()
