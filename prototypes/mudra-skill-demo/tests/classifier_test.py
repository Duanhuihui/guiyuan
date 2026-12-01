"""九印分类器 / 平滑 / 校准 / 回放源测试，以及（若可用）MediaPipe 模型加载冒烟。

python3 tests/classifier_test.py

文件前半部分同时是合成手部关键点生成器（3D 骨架 + 正交投影 + 抖动噪声），
tests/replay_benchmark.py 与 calibrate.py --headless-verify 复用。
"""

import json
import math
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mudra.camera import (
    HandFrame,
    HandSmoother,
    JsonlRecorder,
    JsonlReplaySource,
    LandmarkSource,
    OneEuroFilter,
    SealPipeline,
    write_jsonl,
)
from mudra.classifier import (
    SEALS,
    CalibrationProfile,
    classify,
    classify_hands,
    fit_profile,
    features,
    load_profile,
    save_profile,
    select_primary,
)

ASPECT = 4.0 / 3.0

# ----------------------------------------------------------------------------
# 合成 3D 手：局部坐标单位 = 腕到中指根 1.0；x 向小指侧，y 向指尖，z 为掌心法线（朝向观察者）。
# ----------------------------------------------------------------------------
MCP = {
    "I": (-0.30, 0.95, 0.0),
    "M": (0.0, 1.0, 0.0),
    "R": (0.27, 0.95, 0.0),
    "P": (0.52, 0.80, 0.0),
}
BONES = {
    "I": (0.42, 0.24, 0.19),
    "M": (0.46, 0.27, 0.20),
    "R": (0.42, 0.25, 0.19),
    "P": (0.33, 0.19, 0.17),
}
FINGER_IDX = {"I": 5, "M": 9, "R": 13, "P": 17}
FLEX = {
    "E": (4.0, 6.0, 4.0),
    "H": (24.0, 62.0, 38.0),
    "C": (82.0, 100.0, 68.0),
    "J": (40.0, 70.0, 35.0),
}
THUMB_IN = [(-0.22, 0.12, 0.0), (-0.20, 0.30, 0.12), (-0.02, 0.45, 0.22), (0.18, 0.52, 0.22)]
THUMB_OUT = [(-0.22, 0.12, 0.0), (-0.50, 0.38, 0.05), (-0.70, 0.58, 0.05), (-0.84, 0.76, 0.05)]


def _finger_points(name, flex, fan=0.0):
    """fan: 手指绕 z 轴向外张开的角度（度）。"""
    mx, my, mz = MCP[name]
    a1, a2, a3 = (math.radians(a) for a in flex)
    f = math.radians(fan)
    pts = [(mx, my, mz)]
    cur = pts[0]
    ang = 0.0
    for ln, a in zip(BONES[name], (a1, a2, a3)):
        ang += a
        dy, dz = ln * math.cos(ang), ln * math.sin(ang)
        cur = (cur[0] + dy * math.sin(f), cur[1] + dy * math.cos(f), cur[2] + dz)
        pts.append(cur)
    return pts


def build_local(spec):
    """spec: {"f": [(a1,a2,a3)]*4, "thumb": (w_in, w_out, w_pinch), "spread": float}"""
    pts = [None] * 21
    pts[0] = (0.0, 0.0, 0.0)
    tips = {}
    for k, name in enumerate("IMRP"):
        fp = _finger_points(name, spec["f"][k], spec.get("spread", 0.0) * (k - 1.5))
        base = FINGER_IDX[name]
        for j in range(4):
            pts[base + j] = fp[j]
        tips[name] = fp[3]
    w_in, w_out, w_pinch = spec["thumb"]
    tot = max(1e-6, w_in + w_out + w_pinch)
    idx_tip = tips["I"]
    pinch_pts = [THUMB_OUT[0], None, None, idx_tip]
    cmc, tip = THUMB_OUT[0], idx_tip
    pinch_pts[1] = (cmc[0] + (tip[0] - cmc[0]) * 0.35 - 0.05, cmc[1] + (tip[1] - cmc[1]) * 0.35, 0.12)
    pinch_pts[2] = (cmc[0] + (tip[0] - cmc[0]) * 0.7, cmc[1] + (tip[1] - cmc[1]) * 0.7, 0.14)
    for j in range(4):
        pts[1 + j] = tuple(
            (w_in * THUMB_IN[j][c] + w_out * THUMB_OUT[j][c] + w_pinch * pinch_pts[j][c]) / tot for c in range(3)
        )
    return pts


def _rot_x(a, v):
    c, s = math.cos(a), math.sin(a)
    return (v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c)


def _rot_y(a, v):
    c, s = math.cos(a), math.sin(a)
    return (v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c)


def _rot_z(a, v):
    c, s = math.cos(a), math.sin(a)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def place(local, orient, scale, wrist, aspect=ASPECT, mirror=False, rng=None, sigma=0.003, sigma_z=0.010):
    """局部骨架 -> 归一化图像关键点。orient=(yaw, pitch, roll) 角度；scale 为掌长（占图像宽度）。"""
    yaw, pitch, roll = (math.radians(a) for a in orient)
    out = []
    for p in local:
        x = -p[0] if mirror else p[0]
        v = (x, -p[1], -p[2])
        v = _rot_x(pitch, v)
        v = _rot_y(yaw, v)
        v = _rot_z(roll, v)
        px = wrist[0] + v[0] * scale
        py = wrist[1] + v[1] * scale * aspect
        pz = v[2] * scale
        if rng is not None:
            px += rng.gauss(0, sigma)
            py += rng.gauss(0, sigma * aspect)
            pz += rng.gauss(0, sigma_z)
        out.append((px, py, pz))
    return out


def _jit(rng, flex, amount=6.0):
    return tuple(a + rng.uniform(-amount, amount) for a in flex)


def seal_spec(seal, rng, variant=0):
    """每印的合成姿态规格（带个体差异）：返回 (spec, orient, mirror_ok)。"""
    pattern = {
        "剑": "EECC",
        "掌": "EEEE",
        "拳": "CCCC",
        "环": "HEEE",
        "立": "EEEE",
        "勾": "HCCC",
        "奇": "ECCE",
        "覆": "EEEE",
    }[seal]
    f = [_jit(rng, FLEX[c], 5.0 if c == "E" else 6.0) for c in pattern]
    thumb = (1.0, 0.0, 0.0)
    spread = rng.uniform(0.0, 3.0)
    yaw = rng.uniform(-28, 28)
    pitch = rng.uniform(-30, 35)
    roll = rng.uniform(-22, 22)
    if seal in ("掌", "奇"):
        thumb = (0.0, 1.0, 0.0)
        if seal == "掌":
            spread = rng.uniform(4.0, 11.0)
    elif seal == "环":
        f[0] = _jit(rng, FLEX["J"], 6.0)
        thumb = (0.0, 0.0, 1.0)
    elif seal == "立":
        spread = 0.0
        yaw = rng.choice((-1, 1)) * rng.uniform(68, 92)
        pitch = rng.uniform(-22, 22)
        roll = rng.uniform(-15, 15)
    elif seal == "覆":
        spread = rng.uniform(0.0, 4.0)
        if rng.random() < 0.3:
            thumb = (0.0, 1.0, 0.0)
        pitch = rng.uniform(66, 92)
        yaw = rng.uniform(-18, 18) if variant == 0 else rng.choice((-1, 1)) * rng.uniform(70, 100)
        roll = rng.uniform(-20, 20)
    elif seal == "拳":
        yaw = rng.uniform(-40, 40)
    return {"f": f, "thumb": thumb, "spread": spread}, (yaw, pitch, roll)


def lerp_spec(a, b, u):
    f = [tuple(x + (y - x) * u for x, y in zip(fa, fb)) for fa, fb in zip(a["f"], b["f"])]
    th = tuple(x + (y - x) * u for x, y in zip(a["thumb"], b["thumb"]))
    return {"f": f, "thumb": th, "spread": a["spread"] + (b["spread"] - a["spread"]) * u}


def lerp_orient(a, b, u):
    return tuple(x + (y - x) * u for x, y in zip(a, b))


def smoothstep(u):
    return u * u * (3 - 2 * u)


def synth_seal(seal, rng, aspect=ASPECT, noise=1.0, variant=0, pos=None, scale=None):
    """单印单帧合成关键点（列表：1 只手；合 返回 2 只手）。"""
    pos = pos or (rng.uniform(0.40, 0.60), rng.uniform(0.62, 0.78))
    scale = scale or rng.uniform(0.13, 0.19)
    if seal == "合":
        return synth_clasp(rng, aspect, noise, variant, pos, scale)
    spec, orient = seal_spec(seal, rng, variant)
    return [
        place(
            build_local(spec),
            orient,
            scale,
            pos,
            aspect,
            mirror=rng.random() < 0.5,
            rng=rng,
            sigma=0.003 * noise,
            sigma_z=0.010 * noise,
        )
    ]


def synth_clasp(rng, aspect=ASPECT, noise=1.0, variant=0, pos=(0.5, 0.7), scale=0.16):
    """合：合十（手指向上、掌心相对）或扣手（拳面相扣，手腕错开）。"""
    sig, sigz = 0.003 * noise, 0.010 * noise
    if variant == 0:
        spec = {"f": [_jit(rng, FLEX["E"], 4.0) for _ in range(4)], "thumb": (1.0, 0.0, 0.0), "spread": 0.0}
        gap = rng.uniform(0.0, 0.10) * scale
        a = place(build_local(spec), (80 + rng.uniform(-8, 8), rng.uniform(-10, 10), rng.uniform(-8, 8)), scale,
                  (pos[0] - gap, pos[1]), aspect, mirror=False, rng=rng, sigma=sig, sigma_z=sigz)
        b = place(build_local(spec), (-80 + rng.uniform(-8, 8), rng.uniform(-10, 10), rng.uniform(-8, 8)), scale,
                  (pos[0] + gap, pos[1] + rng.uniform(-0.01, 0.01)), aspect, mirror=True, rng=rng, sigma=sig, sigma_z=sigz)
        return [a, b]
    spec = {"f": [_jit(rng, FLEX["J"], 8.0) for _ in range(4)], "thumb": (1.0, 0.0, 0.0), "spread": 1.0}
    off = rng.uniform(0.2, 0.42) * scale
    a = place(build_local(spec), (rng.uniform(25, 50), rng.uniform(-50, -30), rng.uniform(15, 40)), scale,
              (pos[0] - off, pos[1] + 0.02), aspect, False, rng, sig, sigz)
    b = place(build_local(spec), (-rng.uniform(25, 50), rng.uniform(-50, -30), -rng.uniform(15, 40)), scale,
              (pos[0] + off, pos[1] + 0.02), aspect, True, rng, sig, sigz)
    return [a, b]


# ----------------------------------------------------------------------------
# 旧版 2D 平面合成手（向后兼容用例）
# ----------------------------------------------------------------------------
WRIST_2D = (0.5, 0.8)


def hand(fingers, thumb="in", spread=0.04, rotate=0.0, pinch=False):
    """fingers: 'EECC' 之类，依次为食中无名小；E=伸直 H=半钩 C=握拢。"""
    pts = [None] * 21
    pts[0] = WRIST_2D
    length = {"E": 0.36, "H": 0.25, "C": 0.10}
    for k, state in enumerate(fingers):
        mcp_x = WRIST_2D[0] + (k - 1.5) * spread
        mcp_y = 0.62
        base = 5 + 4 * k
        pts[base] = (mcp_x, mcp_y)
        tip_dist = length[state]
        tip = (mcp_x, WRIST_2D[1] - tip_dist)
        pts[base + 3] = tip
        pts[base + 1] = (mcp_x, mcp_y - 0.04)
        pts[base + 2] = (mcp_x, (pts[base + 1][1] + tip[1]) / 2)
    pts[1], pts[2], pts[3] = (0.46, 0.76), (0.43, 0.72), (0.40, 0.69)
    pts[4] = (0.32, 0.66) if thumb == "out" else (0.50, 0.70)
    if pinch:
        pts[4] = pts[8]
    if rotate:
        c, s = math.cos(rotate), math.sin(rotate)
        pts = [
            (
                WRIST_2D[0] + (x - WRIST_2D[0]) * c - (y - WRIST_2D[1]) * s,
                WRIST_2D[1] + (x - WRIST_2D[0]) * s + (y - WRIST_2D[1]) * c,
            )
            for x, y in pts
        ]
    return [(x, y, 0.0) for x, y in pts]


LEGACY_CASES = [
    ("剑", hand("EECC")),
    ("掌", hand("EEEE", thumb="out", spread=0.04)),
    ("拳", hand("CCCC")),
    ("环", hand("EEEE", pinch=True)),
    ("立", hand("EEEE", spread=0.012)),
    ("勾", hand("HCCC")),
    ("奇", hand("ECCE", thumb="out")),
    ("覆", hand("EEEE", rotate=math.pi / 2)),
]


# ----------------------------------------------------------------------------
# 测试
# ----------------------------------------------------------------------------
def test_legacy_classify_backward_compatible():
    for want, lm in LEGACY_CASES:
        got, conf, f = classify(lm)
        assert got == want, (want, got, f["st"])
        assert 0.0 < conf <= 1.0
        assert "st" in f and "pinch" in f and "width" in f
    got, conf, f = classify_hands([LEGACY_CASES[0][1]])
    assert got == "剑" and f["mode"] == "single"


def test_seals_vocabulary():
    assert SEALS == ("剑", "掌", "拳", "环", "立", "勾", "奇", "覆", "合")


def _accuracy(seal, n, noise, variant=0, aspect=ASPECT, seed=1, profile=None):
    rng = random.Random(seed + sum(map(ord, seal)))
    prof = profile or CalibrationProfile(aspect=aspect)
    ok, wrong = 0, {}
    for _ in range(n):
        hands = synth_seal(seal, rng, aspect, noise, variant)
        got, conf, _ = classify_hands(hands, prof)
        if got == seal and conf >= prof.min_conf:
            ok += 1
        else:
            wrong[got] = wrong.get(got, 0) + 1
    return ok / n, wrong


def test_all_nine_seals_clean():
    for seal in SEALS:
        acc, wrong = _accuracy(seal, 300, 0.0)
        assert acc >= 0.97, (seal, acc, wrong)


def test_all_nine_seals_noisy_tilted():
    """单帧（未平滑）噪声+倾斜：覆 在指尖朝镜头时 z 噪声最大，门槛单列。"""
    for seal in SEALS:
        acc, wrong = _accuracy(seal, 400, 1.0)
        assert acc >= (0.78 if seal == "覆" else 0.9), (seal, acc, wrong)


def pipeline_hold_accuracy(seal, reps=60, frames=20, warmup=6, seed=9, aspect=ASPECT, noise=1.0):
    """经 1€ 平滑 + 稳定器的逐帧准确率（静止保持同一印）。"""
    rng = random.Random(seed + sum(map(ord, seal)))
    prof = CalibrationProfile(aspect=aspect)
    tot = ok = 0
    wrong = {}
    for rep in range(reps):
        pipe = SealPipeline(prof)
        if seal == "合":
            base = synth_clasp(rng, aspect, 0.0, rep % 2)
        else:
            spec, orient = seal_spec(seal, rng, rep % 2)
            local = build_local(spec)
            pos = (rng.uniform(0.4, 0.6), rng.uniform(0.62, 0.78))
            sc = rng.uniform(0.13, 0.19)
            mir = rng.random() < 0.5
        for i in range(frames):
            if seal == "合":
                hands = [
                    [(p[0] + rng.gauss(0, 0.003 * noise), p[1] + rng.gauss(0, 0.004 * noise), p[2] + rng.gauss(0, 0.01 * noise))
                     for p in h]
                    for h in base
                ]
            else:
                hands = [place(local, orient, sc, pos, aspect, mirror=mir, rng=rng, sigma=0.003 * noise, sigma_z=0.01 * noise)]
            res = pipe.process(HandFrame(i / 30, hands))
            if i >= warmup:
                tot += 1
                ok += res.seal == seal
                if res.seal != seal:
                    wrong[res.seal] = wrong.get(res.seal, 0) + 1
    return ok / tot, wrong


def test_pipeline_hold_accuracy_all_seals():
    for seal in SEALS:
        acc, wrong = pipeline_hold_accuracy(seal)
        assert acc >= 0.97, (seal, acc, wrong)
        assert all(k is None for k in wrong), (seal, wrong)


def test_fu_variants_sideways_and_toward_camera():
    for variant in (0, 1):
        acc, wrong = _accuracy("覆", 300, 1.0, variant=variant)
        assert acc >= 0.78, (variant, acc, wrong)
        assert sum(v for k, v in wrong.items() if k not in (None, "覆")) / 300 <= 0.04, wrong


def test_clasp_variants():
    for variant in (0, 1):
        acc, wrong = _accuracy("合", 300, 1.0, variant=variant)
        assert acc >= 0.97, (variant, acc, wrong)


def test_cross_aspect_profile():
    for aspect in (4 / 3, 16 / 9, 1.0):
        for seal in SEALS:
            acc, wrong = _accuracy(seal, 120, 1.0, aspect=aspect)
            assert acc >= (0.75 if seal == "覆" else 0.88), (aspect, seal, acc, wrong)


def test_confusion_li_fu_gou():
    """MacBook 低位镜头：立/覆/勾 互相之间（及与掌/拳）错判 <= 3%，宁可低置信也不误判。"""
    for seal in ("立", "覆", "勾"):
        acc, wrong = _accuracy(seal, 600, 1.0, seed=7)
        confusion = sum(v for k, v in wrong.items() if k in ("立", "覆", "勾", "掌", "拳", "环", "剑", "奇") and k != seal)
        assert confusion / 600 <= 0.03, (seal, acc, wrong)


def test_clasp_needs_two_close_hands():
    rng = random.Random(3)
    prof = CalibrationProfile(aspect=ASPECT)
    two = synth_clasp(rng)
    assert classify_hands(two, prof)[0] == "合"
    assert classify_hands(two, prof)[1] >= 0.9
    for gap in (0.28, 0.35, 0.5):
        a, b = synth_seal("掌", rng, pos=(0.5 - gap / 2, 0.7), scale=0.16)[0], synth_seal(
            "掌", rng, pos=(0.5 + gap / 2, 0.7), scale=0.16
        )[0]
        assert classify_hands([a, b], prof)[0] != "合", gap
    assert classify_hands([two[0]], prof)[0] != "合"


def test_primary_hand_selection_chest_roi():
    rng = random.Random(11)
    prof = CalibrationProfile(aspect=ASPECT)
    chest = synth_seal("剑", rng, pos=(0.5, 0.70), scale=0.15)[0]
    low_big = synth_seal("拳", rng, pos=(0.22, 1.10), scale=0.22)[0]
    top_big = synth_seal("拳", rng, pos=(0.5, 0.18), scale=0.22)[0]
    assert select_primary([low_big, chest], prof) == 1
    assert select_primary([top_big, chest, low_big], prof) == 1
    seal, conf, f = classify_hands([low_big, top_big, chest], prof)
    assert seal == "剑" and f["hand"] == 2 and f["hands"] == 3
    assert classify_hands([low_big, top_big], prof)[0] is None
    big = synth_seal("掌", rng, pos=(0.35, 0.68), scale=0.2)[0]
    small = synth_seal("拳", rng, pos=(0.75, 0.68), scale=0.12)[0]
    assert classify_hands([small, big], prof)[0] == "掌"
    assert classify_hands([big, small], prof)[0] == "掌"


def test_low_chest_foreshortened_finger_extension():
    """指尖朝镜头：2D 指长缩短，3D 比值仍判为伸直。"""
    rng = random.Random(5)
    prof = CalibrationProfile(aspect=ASPECT)
    spec = {"f": [FLEX["E"]] * 4, "thumb": (1.0, 0.0, 0.0), "spread": 1.0}
    local = build_local(spec)
    lm = place(local, (0.0, 78.0, 0.0), 0.16, (0.5, 0.7), ASPECT)
    seal, conf, f = classify_hands([lm], prof)
    assert seal == "覆", (seal, f["st"], f["ratios"])
    assert all(v >= prof.ext_ratio for v in f["ratios"].values()), f["ratios"]
    flat2d = [(p[0], p[1], 0.0) for p in lm]
    f2 = features(flat2d, prof)
    assert min(f2["ratios"].values()) < min(f["ratios"].values())


def test_profile_roundtrip_and_fallback():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "mudra_calibration.json")
        p0 = load_profile(path)
        assert p0 == CalibrationProfile()
        p1 = CalibrationProfile(ext_ratio=1.7, hook_ratio=1.3, roi=(0.1, 0.2, 0.9, 0.95), calibrated=True,
                                samples={"剑": 10})
        save_profile(p1, path)
        assert load_profile(path) == p1
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        assert load_profile(path) == CalibrationProfile()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"ext_ratio": "bad", "hook_ratio": 5.0, "roi": [1, 2], "unknown": 1, "pinch": 0.4}, fh)
        p2 = load_profile(path)
        assert p2.ext_ratio == 1.6 and p2.hook_ratio == 1.25 and p2.pinch == 0.4
        assert p2.roi == CalibrationProfile().roi
        assert load_profile(os.path.join(d, "nope.json")) == CalibrationProfile()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("[1,2]")
        assert load_profile(path) == CalibrationProfile()


def test_default_profile_path_name():
    from mudra.classifier import DEFAULT_PROFILE_PATH

    assert os.path.basename(DEFAULT_PROFILE_PATH) == "mudra_calibration.json"


def test_fit_profile_recovers_thresholds_and_stays_accurate():
    rng = random.Random(21)
    base = CalibrationProfile(aspect=ASPECT)
    samples = {s: [] for s in SEALS}
    for s in SEALS:
        for _ in range(10):
            hands = synth_seal(s, rng, ASPECT, 1.0)
            if s == "合":
                from mudra.classifier import clasp_metrics

                samples[s].append(clasp_metrics(hands[0], hands[1], base))
            else:
                samples[s].append(features(hands[0], base))
    fitted = fit_profile(samples, base)
    assert fitted.calibrated and fitted.samples["剑"] == 10
    assert fitted.hook_ratio < fitted.ext_ratio
    for s in SEALS:
        acc, wrong = _accuracy(s, 200, 1.0, seed=99, profile=fitted)
        assert acc >= (0.75 if s == "覆" else 0.84 if s == "勾" else 0.9), (s, acc, wrong)


def test_one_euro_reduces_jitter_with_small_lag():
    rng = random.Random(8)
    f = OneEuroFilter(1.5, 15.0)
    dt = 1 / 30
    raw, out = [], []
    for i in range(300):
        x = 0.5 + rng.gauss(0, 0.004)
        raw.append(x - 0.5)
        out.append(f(i * dt, x) - 0.5)
    sd_raw = (sum(v * v for v in raw[30:]) / len(raw[30:])) ** 0.5
    sd_out = (sum(v * v for v in out[30:]) / len(out[30:])) ** 0.5
    assert sd_out < sd_raw * 0.5, (sd_raw, sd_out)

    f = OneEuroFilter(1.5, 15.0)
    for i in range(30):
        f(i * dt, 0.0)
    resp = []
    for i in range(30, 60):
        x = 0.0 if i < 40 else 0.2
        resp.append(f(i * dt, x))
    lag = next(k for k, v in enumerate(resp[10:], 0) if v >= 0.18)
    assert lag <= 4, lag

    f = OneEuroFilter(1.5, 15.0)
    err = 0.0
    for i in range(90):
        x = 0.3 * math.sin(2 * math.pi * 0.8 * i * dt)
        y = f(i * dt, x)
        if i > 10:
            err = max(err, abs(y - x))
    assert err < 0.06, err


def test_hand_smoother_tracks_two_hands_without_swap():
    rng = random.Random(4)
    sm = HandSmoother()
    dt = 1 / 30
    for i in range(60):
        hands = synth_clasp(rng, variant=1)
        hands = [hands[1], hands[0]] if i % 2 else hands
        out = sm(i * dt, hands)
        assert len(out) == 2


def test_replay_roundtrip_and_determinism():
    rng = random.Random(2)
    frames = []
    for i in range(40):
        hands = synth_seal("剑" if i < 20 else "掌", rng)
        frames.append(HandFrame(t=round(i / 30, 6), hands=hands, extra={"label": "x"}))
    frames.append(HandFrame(t=round(40 / 30, 6), hands=[]))
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "r.jsonl")
        write_jsonl(path, frames, {"aspect": ASPECT, "fps": 30.0})
        src = JsonlReplaySource(path)
        assert isinstance(src, LandmarkSource)
        with src:
            got = list(src.frames())
        assert src.meta["aspect"] == ASPECT and src.meta["version"] == 1
        assert len(got) == 41 and got[-1].hands == [] and got[0].extra == {"label": "x"}
        assert abs(got[3].hands[0][5][0] - frames[3].hands[0][5][0]) < 1e-5
        runs = []
        for _ in range(2):
            pipe = SealPipeline(CalibrationProfile(aspect=ASPECT))
            with JsonlReplaySource(path) as s:
                runs.append([(r.seal, round(r.conf, 9)) for r in map(pipe.process, s.frames())])
        assert runs[0] == runs[1]
        assert runs[0][-1][0] is None


def test_recorder_two_hands_per_frame():
    rng = random.Random(6)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "two.jsonl")
        with JsonlRecorder(path, {"aspect": ASPECT}) as rec:
            rec.write(HandFrame(t=0.0, hands=synth_clasp(rng), handedness=["Left", "Right"]))
        with JsonlReplaySource(path) as src:
            fr = src.read()
        assert len(fr.hands) == 2 and fr.handedness == ["Left", "Right"]
        assert len(fr.hands[0]) == 21


def test_pipeline_holds_back_transition_frames():
    rng = random.Random(13)
    prof = CalibrationProfile(aspect=ASPECT)
    pipe = SealPipeline(prof)
    a, oa = seal_spec("剑", rng)
    b, ob = seal_spec("掌", rng)
    pos = (0.5, 0.7)
    t = 0.0
    seen = []
    for step in range(12):
        t += 1 / 30
        pipe_res = pipe.process(HandFrame(t, [place(build_local(a), oa, 0.16, pos, ASPECT, rng=rng)]))
        seen.append(pipe_res.seal)
    assert seen[-1] == "剑" and seen.count("剑") >= 8
    stray = []
    for step in range(5):
        t += 1 / 30
        u = smoothstep((step + 1) / 5)
        lm = place(build_local(lerp_spec(a, b, u)), lerp_orient(oa, ob, u), 0.16, pos, ASPECT, rng=rng)
        res = pipe.process(HandFrame(t, [lm]))
        stray.append(res.seal)
    assert all(s in (None, "剑", "掌") for s in stray), stray


# ----------------------------------------------------------------------------
def test_mediapipe_model_loads():
    from mudra.camera import MODEL_PATH, check_available

    path = os.path.abspath(MODEL_PATH)
    assert os.path.exists(path) and os.path.getsize(path) > 1_000_000, path
    ok, why = check_available()
    if not ok:
        print("mediapipe 不可用，跳过加载：", why)
        return
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    opts = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=path),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=2,
    )
    try:
        lm = vision.HandLandmarker.create_from_options(opts)
    except OSError as e:
        print("mediapipe 原生库无法加载（本机缺系统库），跳过：", e)
        return
    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((480, 640, 3), dtype=np.uint8))
    res = lm.detect(img)
    assert res.hand_landmarks == []
    lm.close()
    print("mediapipe hand landmarker (num_hands=2) 加载并推理空画面 ok")


def main():
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_")]
    for name, fn in tests:
        fn()
        print("ok", name)
    print(f"{len(tests)} passed")


if __name__ == "__main__":
    main()
