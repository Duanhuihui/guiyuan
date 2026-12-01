import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pygame

from mudra import camera as cam_mod
from mudra.game import H, W, Game


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", action="store_true")
    ap.add_argument("--camera-index", type=int, default=0)
    ap.add_argument("--no-gate", action="store_true")
    args = ap.parse_args()

    pygame.init()
    pygame.display.set_caption("结印")
    screen = pygame.display.set_mode((W, H), pygame.SCALED | pygame.RESIZABLE, vsync=1)
    clock = pygame.time.Clock()

    game = Game(
        screen,
        camera_factory=lambda: cam_mod.CameraSource(args.camera_index),
        cam_gate=not args.no_gate,
    )
    if args.camera:
        game.toggle_camera()

    held_keys = {
        pygame.K_a: "a", pygame.K_d: "d", pygame.K_w: "w", pygame.K_s: "s",
    }
    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    running = False
                elif e.key in held_keys:
                    game.held.add(held_keys[e.key])
                    if e.key == pygame.K_w:
                        game.on_key("w")
                else:
                    name = "space" if e.key == pygame.K_SPACE else pygame.key.name(e.key)
                    game.on_key(name)
            elif e.type == pygame.KEYUP and e.key in held_keys:
                game.held.discard(held_keys[e.key])
        shift = bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
        game.update(dt, shift)
        game.draw()
        pygame.display.flip()

    if game.camera:
        game.camera.stop()
    pygame.quit()


if __name__ == "__main__":
    main()
