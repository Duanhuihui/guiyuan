"""无显示渲染测试：用真实 Game 场景模拟按键，输出截图到 tests/out/。

python3 tests/headless_demo.py
"""

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pygame

from mudra.game import H, W, Game
from mudra.seals import KEY_NAMES
from mudra.skills import TAIYI, XUANSHUI

OUT = os.path.join(os.path.dirname(__file__), "out")
os.makedirs(OUT, exist_ok=True)

pygame.init()
screen = pygame.display.set_mode((W, H))
game = Game(screen)
casts = []
game.bus.on("skill_committed", lambda skill, power, seals, partial: casts.append((skill.id, round(power, 2), partial)))


def step(n=1, dt=1 / 60):
    for _ in range(n):
        game.update(dt)
        game.draw()


def shot(name):
    pygame.image.save(screen, os.path.join(OUT, name))


def keys(seals, gap=0.1):
    for s in seals:
        game.on_key(KEY_NAMES[s].lower())
        step(int(gap * 60))


game.held.add("d")
step(60)
game.held.clear()
keys(TAIYI.seals[:5])
step(3)
shot("01_mid_segment2.png")
game.on_key("o")
step(3)
assert game.engine.depth == 3, game.engine.depth
shot("02_wrong_key_rollback.png")
keys(TAIYI.seals[3:])
step(10)
shot("03_ultimate_cast.png")
step(90)
shot("04_ultimate_swords.png")
game.engine.cooldowns["taiyi"] = 0
keys(TAIYI.seals[:7])
game.on_key("e")
step(30)
shot("05_partial_cast.png")
keys(XUANSHUI.seals)
step(60)
shot("06_shield.png")

from mudra import camera as cam_mod

game.camera_factory = lambda: cam_mod.CameraSource(0)
game.toggle_camera()
for _ in range(100):
    if game.camera.status != "starting":
        break
    import time

    time.sleep(0.1)
print("camera status:", game.camera.status, game.camera.message)
step(5)
shot("07_camera_status.png")
game.engine.cooldowns["qingming"] = 0
game.engine.refractory = 0
keys("剑立掌剑")
step(80)
assert casts[-1][0] == "qingming", casts
game.toggle_camera()

print(casts)
assert casts[0] == ("taiyi", 1.0, False), casts
assert casts[1][0] == "taiyi" and casts[1][2] and casts[1][1] < 1.0, casts
assert casts[2][0] == "xuanshui", casts
assert game.boss.hp < game.boss.max_hp or game.boss.shield < game.boss.cfg.shield, "没有造成伤害"
print("headless ok")
