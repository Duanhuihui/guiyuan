"""无显示环境的状态机冒烟测试：python3 tests/smoke_test.py"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mudra.engine import SealEngine
from mudra.seals import KEY_TO_SEAL
from mudra.skills import QINGMING, TAIYI, XUANSHUI


def new():
    eng = SealEngine()
    return eng, eng.bus.log


def names(log):
    return [n for n, _ in log]


def press(eng, seals, dt=0.1):
    for s in seals:
        eng.feed_key(s)
        eng.update(dt)


def committed(log):
    return [kw for n, kw in log if n == "skill_committed"]


def wait(eng, t, step=0.1):
    for _ in range(int(round(t / step))):
        eng.update(step)


def test_full_ultimate():
    eng, log = new()
    press(eng, TAIYI.seals)
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is TAIYI and c[0]["power"] == 1.0 and not c[0]["partial"]
    assert [kw["depth"] for n, kw in log if n == "checkpoint"] == [4, 7]


def test_short_skill_and_cooldown():
    eng, log = new()
    press(eng, XUANSHUI.seals)
    assert committed(log)[-1]["skill"] is XUANSHUI
    wait(eng, 0.5)
    press(eng, XUANSHUI.seals)
    assert len(committed(log)) == 1
    assert "seal_rejected" in names(log)
    wait(eng, 8.0)
    press(eng, XUANSHUI.seals)
    assert len(committed(log)) == 2


def test_prefix_linger_casts_qingming():
    eng, log = new()
    press(eng, QINGMING.seals)
    assert not committed(log)
    wait(eng, 1.1)
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is QINGMING and c[0]["power"] == 1.0


def test_prefix_continue_to_ultimate():
    eng, log = new()
    press(eng, QINGMING.seals)
    press(eng, TAIYI.seals[4:])
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is TAIYI


def test_partial_release_scales_with_seal_count():
    powers = {}
    for n in (3, 6, 7, 9):
        eng, log = new()
        press(eng, TAIYI.seals[:n])
        eng.release()
        c = committed(log)
        assert len(c) == 1 and c[0]["skill"] is TAIYI and c[0]["partial"], n
        powers[n] = c[0]["power"]
    assert powers[3] < powers[6] < powers[7] < powers[9] < 1.0, powers


def test_release_at_four_is_qingming():
    eng, log = new()
    press(eng, TAIYI.seals[:4])
    eng.release()
    assert committed(log)[0]["skill"] is QINGMING


def test_short_release_cancels():
    eng, log = new()
    press(eng, TAIYI.seals[:2])
    eng.release()
    assert not committed(log) and not eng.armed
    assert log[-1][0] == "cancelled"


def test_wrong_key_resets_only_current_segment():
    eng, log = new()
    press(eng, TAIYI.seals[:9])
    assert eng.depth == 9
    eng.feed_key("勾")
    assert eng.depth == 7 and eng.armed
    assert ("rollback", {"depth": 7, "reason": "wrong"}) in log
    press(eng, TAIYI.seals[7:])
    assert committed(log)[0]["skill"] is TAIYI


def test_wrong_key_in_first_segment_goes_to_root_but_stays_armed():
    eng, log = new()
    press(eng, TAIYI.seals[:2])
    eng.feed_key("拳")
    assert eng.depth == 0 and eng.armed


def test_wrong_key_at_boundary_keeps_progress():
    eng, log = new()
    press(eng, TAIYI.seals[:7])
    eng.feed_key("勾")
    assert eng.depth == 7


def test_timeout_rolls_back_to_segment_start_then_cancels():
    eng, log = new()
    press(eng, TAIYI.seals[:5])
    wait(eng, 2.6)
    assert eng.depth == 4 and eng.armed
    wait(eng, 2.6)
    assert eng.depth == 4 and eng.armed
    wait(eng, 2.6)
    assert not eng.armed
    assert not committed(log)


def test_unknown_first_key_ignored():
    eng, log = new()
    eng.feed_key("勾")
    assert not eng.armed and not log


def test_cancel():
    eng, log = new()
    press(eng, TAIYI.seals[:5])
    eng.cancel()
    assert not eng.armed and log[-1][0] == "cancelled"


def test_refractory_blocks_immediate_recast():
    eng, log = new()
    press(eng, QINGMING.seals)
    wait(eng, 1.1)
    eng.feed_key("剑")
    assert not eng.armed


def test_keymap_covers_all_seals():
    from mudra.seals import SEALS

    assert set(KEY_TO_SEAL.values()) == set(SEALS)


def cam_run(eng, seals, fps=30, frames_per=4, gate=True, transition=None):
    dt = 1.0 / fps
    for s in seals:
        for _ in range(frames_per):
            eng.feed_cam(s, 0.95, dt, gate)
            eng.update(dt)
        if transition:
            for _ in range(2):
                eng.feed_cam(transition, 0.95, dt, gate)
                eng.update(dt)


def test_camera_path_same_events_with_noise_frames():
    eng, log = new()
    cam_run(eng, TAIYI.seals, transition="勾")
    c = committed(log)
    assert len(c) == 1 and c[0]["skill"] is TAIYI


def test_camera_ignores_wrong_seals_without_fail():
    eng, log = new()
    cam_run(eng, TAIYI.seals[:5])
    d = eng.depth
    cam_run(eng, ["拳", "勾", "拳"], frames_per=6)
    assert eng.depth == d and "rollback" not in names(log)


def test_camera_gate_blocks_arming():
    eng, log = new()
    cam_run(eng, TAIYI.seals[:3], gate=False)
    assert not eng.armed
    cam_run(eng, TAIYI.seals[:3], gate=True)
    assert eng.armed and eng.depth == 3


def test_camera_low_conf_and_short_flash_rejected():
    eng, log = new()
    for _ in range(10):
        eng.feed_cam("剑", 0.3, 1 / 30, True)
    assert not eng.armed
    eng.feed_cam("剑", 0.9, 1 / 30, True)
    eng.feed_cam(None, 0.0, 1 / 30, True)
    eng.feed_cam("剑", 0.9, 1 / 30, True)
    assert not eng.armed


def test_camera_held_seal_does_not_double_advance():
    eng, log = new()
    cam_run(eng, ["剑"], frames_per=40)
    assert eng.depth == 1


def main():
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_")]
    for name, fn in tests:
        fn()
        print("ok", name)
    print(f"{len(tests)} passed")


if __name__ == "__main__":
    main()
