"""无头渲染测试：python3 tests/render_art_test.py

系统 python 缺 pygame 时自动在 /tmp/mudra_venv 安装并重新执行。
所有预览 PNG 写入 Project Store 的 internal/art-preview/。
"""

import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VENV = "/tmp/mudra_venv"
OUT = "/cursor/stores/bc-755e93be-9980-419b-bc56-a2722f357cde/internal/art-preview"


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

import pygame  # noqa: E402

from mudra import audio, ink_art as art  # noqa: E402
from mudra.ink_art import (  # noqa: E402
    InkBackdrop, InkParticles, PortraitCutIn, VfxHelpers, draw_boss, draw_cultivator,
)

W, H, GROUND = 1280, 800, 520
saved = []


def save(surface, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    pygame.image.save(surface, path)
    saved.append(path)


def scene(bd, cam=0.0, t=1.0):
    s = pygame.Surface((W, H))
    bd.draw(s, cam, t)
    return s


def sheet(cells, cols, cw, ch, label_fn=None):
    rows = (len(cells) + cols - 1) // cols
    out = pygame.Surface((cols * cw, rows * ch))
    out.fill(art.INK_SKY)
    for i, c in enumerate(cells):
        out.blit(c, ((i % cols) * cw, (i // cols) * ch))
    return out


def crop(surface, cx, cy, w, h):
    r = pygame.Rect(cx - w // 2, cy - h // 2, w, h).clamp(surface.get_rect())
    return surface.subsurface(r).copy()


def label(surface, text):
    f = art.fonts.get(22)
    surface.blit(f.render(text, True, art.OFFWHITE), (10, 8))


def test_backdrop(bd):
    save(scene(bd, 0, 1.0), "01_backdrop.png")
    save(scene(bd, 900, 5.0), "01b_backdrop_scrolled.png")


def test_cultivator(bd):
    base = scene(bd, 0, 1.0)
    states = ["idle", "run", "jump", "weaving", "attack", "cast_windup", "hurt"]
    cells = []
    for i, st in enumerate(states):
        s = base.copy()
        tt = {"attack": 0.3, "hurt": 0.1, "cast_windup": 0.4}.get(st, 0.37)
        draw_cultivator(s, 640, GROUND, 1, st, tt, seal_count=7 if st == "weaving" else 0, armor_ratio=0.8 if st == "weaving" else 0.0)
        c = crop(s, 640, GROUND - 100, 320, 300)
        label(c, st)
        cells.append(c)
    s = base.copy()
    draw_cultivator(s, 640, GROUND, -1, "weaving", 1.2, seal_count=10, armor_ratio=1.0, has_water_shield=True, has_domain=True)
    c = crop(s, 640, GROUND - 100, 520, 300)
    c = pygame.transform.smoothscale(c, (320, int(300 * 320 / 520)))
    cells.append(pygame.transform.scale(c, (320, 300)))
    cells[-1] = crop(s, 640, GROUND - 100, 320, 300)
    label(cells[-1], "weaving 10 + shield + domain")
    save(sheet(cells, 4, 320, 300), "02_cultivator_states.png")
    s = base.copy()
    draw_cultivator(s, 640, GROUND, 1, "weaving", 1.2, seal_count=10, armor_ratio=1.0, has_water_shield=True, has_domain=True)
    save(crop(s, 640, GROUND - 100, 640, 360), "02b_cultivator_full_stack.png")
    s = base.copy()
    draw_cultivator(s, 640, GROUND, 1, "idle", 1.0, seal_count=0, armor_ratio=0.0)
    big = pygame.transform.smoothscale(crop(s, 640, GROUND - 70, 200, 200), (600, 600))
    save(big, "02c_cultivator_closeup.png")


def test_boss(bd):
    base = scene(bd, 0, 1.0)
    specs = [
        ("p1 idle", dict(state="idle", phase=1)),
        ("p1 shield", dict(state="idle", phase=1, shield_ratio=1.0)),
        ("p2 windup + telegraph", dict(state="windup", t=0.5, phase=2, telegraph_ratio=0.6)),
        ("p2 attack", dict(state="attack", t=0.3, phase=2, telegraph_ratio=0.0)),
        ("p3 telegraph full", dict(state="windup", t=0.6, phase=3, telegraph_ratio=1.0, shield_ratio=0.25)),
        ("p3 stagger", dict(state="stagger", t=0.2, phase=3)),
    ]
    cells = []
    for name, kw in specs:
        s = base.copy()
        kw = dict(kw)
        t = kw.pop("t", 1.0)
        draw_boss(s, 640, GROUND, -1, t=t, **kw)
        c = crop(s, 640, GROUND - 190, 640, 520)
        label(c, name)
        cells.append(pygame.transform.smoothscale(c, (480, 390)))
    save(sheet(cells, 3, 480, 390), "03_boss_phases.png")
    s = base.copy()
    draw_boss(s, 840, GROUND, -1, "windup", 0.6, 2, 0.7, 0.85)
    draw_cultivator(s, 380, GROUND, 1, "attack", 0.3)
    save(s, "03b_boss_vs_cultivator.png")


def test_vfx(bd):
    base = scene(bd, 0, 1.0)
    cells = []

    def cell(name, fn, cx=640, cy=GROUND - 120, w=640, h=420):
        s = base.copy()
        fn(s)
        c = crop(s, cx, cy, w, h)
        label(c, name)
        cells.append(pygame.transform.smoothscale(c, (480, int(480 * h / w))))

    cell("sword slash", lambda s: (draw_cultivator(s, 560, GROUND, 1, "attack", 0.3), VfxHelpers.sword_slash(s, 600, GROUND - 90, 1, 0.55)))
    cell("flying spirit swords", lambda s: [VfxHelpers.spirit_sword(s, 480 + i * 70, GROUND - 260 + math.sin(i) * 60 + i * 12, -0.35 + i * 0.12, 64, art.GOLD, 1.0, 1.0) for i in range(8)])
    cell("shadow clone", lambda s: (VfxHelpers.shadow_clone(s, 520, GROUND, 1, "run", 0.37, 0.4), VfxHelpers.shadow_clone(s, 590, GROUND, 1, "run", 0.37, 0.7), draw_cultivator(s, 680, GROUND, 1, "run", 0.37)))
    cell("vine bind", lambda s: (draw_boss(s, 640, GROUND, -1, "stagger", 0.3, 1), VfxHelpers.vine_bind(s, 640, GROUND, 1.0, 1.4)))
    cell("fire lotus", lambda s: (draw_cultivator(s, 640, GROUND, 1, "cast_windup", 0.4), VfxHelpers.fire_lotus(s, 640, GROUND, 0.55, 1.0, 3, 190)), w=720, h=420)
    cell("thunder pillar", lambda s: (draw_boss(s, 640, GROUND, -1, "idle", 1.0, 2), VfxHelpers.thunder_pillar(s, 640, GROUND, 0.42, 1.0, 80, -20)), cy=GROUND - 220, h=560)
    cell("thunder warning", lambda s: VfxHelpers.thunder_pillar(s, 640, GROUND, 0.15, 1.0, 80, -20), cy=GROUND - 220, h=560)

    def particles(s):
        ps = InkParticles()
        ps.emit_ink(640, GROUND - 100, 30, art.CYAN)
        ps.emit_spark(640, GROUND - 100, 30, art.GOLD)
        for _ in range(8):
            ps.update(1 / 60)
        ps.draw(s)
        VfxHelpers.ink_splatter(s, 760, GROUND - 40, 0.35, seed=3)
        VfxHelpers.ink_splatter(s, 520, GROUND - 60, 0.3, color=(60, 20, 18), rim=art.CINNABAR, seed=9)

    cell("ink particles", particles)
    save(sheet(cells, 3, 480, 320 if False else max(c.get_height() for c in cells)), "04_vfx_all.png")
    for i, name in enumerate(("slash", "swords", "clone", "vine", "lotus", "thunder", "thunder_warn", "particles")):
        save(cells[i], f"04_vfx_{name}.png")
    s = base.copy()
    VfxHelpers.fire_lotus(s, 640, GROUND, 0.7, 1.0, 3, 220)
    VfxHelpers.thunder_pillar(s, 900, GROUND, 0.4, 1.0, 80)
    draw_cultivator(s, 380, GROUND, 1, "cast_windup", 0.4, armor_ratio=0.6)
    save(s, "04b_vfx_combo_scene.png")


def test_cutin():
    cut = PortraitCutIn(W, H)
    names = ("太乙分光剑阵", "九天引雷正法", "万象归元印")
    cut.prepare(*names)
    bg = pygame.Surface((W, H))
    bd = InkBackdrop(W, H, GROUND)
    for i, n in enumerate(names):
        cut.start(n, duration=1.8)
        cut.update(0.6)
        s = bd.draw(bg, 0, 1.0) or bg
        s = bg.copy()
        cut.draw(s)
        assert cut.active
        save(s, f"05_cutin_{i + 1}.png")
    cut.update(5.0)
    assert not cut.active


def test_perf(bd):
    import time

    s = pygame.Surface((W, H))
    ps = InkParticles()
    t0 = time.perf_counter()
    n = 40
    for i in range(n):
        t = i / 60
        bd.draw(s, i * 8, t)
        draw_boss(s, 840, GROUND, -1, "windup", t, 2, 0.7, 0.6)
        draw_cultivator(s, 400, GROUND, 1, "weaving", t, 6, 0.8, True, True)
        VfxHelpers.fire_lotus(s, 400, GROUND, 0.5, t)
        VfxHelpers.thunder_pillar(s, 840, GROUND, 0.5, t)
        ps.emit_spark(600, 400, 4)
        ps.update(1 / 60)
        ps.draw(s)
    ms = (time.perf_counter() - t0) / n * 1000
    print(f"worst-case full frame: {ms:.1f} ms")
    return ms


def test_audio():
    for fn, n in ((audio.synth_checkpoint, "checkpoint"), (audio.synth_basic_attack, "attack"),
                  (audio.synth_shield_absorb, "absorb"), (audio.synth_stagger_break, "stagger"),
                  (audio.synth_boss_warning, "warning"), (audio.synth_finale, "finale"), (audio.synth_fail, "fail")):
        buf = fn()
        assert len(buf) > 2000 and max(abs(v) for v in buf) > 1000, n
    prev = None
    for i in range(1, 11):
        buf = audio.synth_seal(i)
        assert len(buf) > 2000
        f = audio._freq(i - 1)
        assert prev is None or f > prev
        prev = f
    a = audio.Audio()
    a.warm()
    for i in range(1, 11):
        a.seal(i)
    a.checkpoint(); a.fail(); a.cast(0.4); a.cast(1.0)
    a.basic_attack(); a.shield_absorb(); a.stagger_break(); a.boss_warning(); a.finale()
    print("audio ok, mixer available:", a.ok)
    a.ok = False
    a.seal(3); a.finale(); a.warm()


import math  # noqa: E402


def main():
    pygame.init()
    pygame.display.set_mode((W, H))
    bd = InkBackdrop(W, H, GROUND)
    test_backdrop(bd)
    test_cultivator(bd)
    test_boss(bd)
    test_vfx(bd)
    test_cutin()
    ms = test_perf(bd)
    test_audio()
    for p in saved:
        assert os.path.exists(p) and os.path.getsize(p) > 2000, p
    print(f"{len(saved)} previews saved to {OUT}")
    for p in saved:
        print("  ", os.path.basename(p), os.path.getsize(p))
    print("PASS")


if __name__ == "__main__":
    main()
