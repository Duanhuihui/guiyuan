"""确定性 .jsonl 回放基准：十印连结（含过渡噪声帧）与 5 分钟负样本流（打字 / 鼠标 / 漂移）。

python3 tests/replay_benchmark.py [--seed N] [--chains N] [--keep DIR] [--json]

流程：合成关键点 -> 写 .jsonl -> JsonlReplaySource 回放 -> SealPipeline(1€ 平滑 + 分类 + 过渡门控)
-> 真实 SealEngine.feed_cam（门控全开，最严苛）。通过标准：
  (a) 十印连结通过率 >= 0.95 且 0 次误触发（过渡帧导致的错前缀 / 错功法 / 降级释放 / 休息期放技能）
  (b) 9000 帧（5 分钟 @ 30fps）负样本流 0 次技能触发
"""

import argparse
import hashlib
import json
import math
import os
import random
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

from classifier_test import (  # noqa: E402
    ASPECT,
    FLEX,
    build_local,
    lerp_orient,
    lerp_spec,
    place,
    seal_spec,
    smoothstep,
)
from mudra.camera import (  # noqa: E402
    CameraSource,
    HandFrame,
    JsonlRecorder,
    JsonlReplaySource,
    SealPipeline,
)
from mudra.classifier import CalibrationProfile  # noqa: E402
from mudra.engine import Config, SealEngine  # noqa: E402
from mudra.skills import SKILLS  # noqa: E402

FPS = 30
DT = 1.0 / FPS

SPEEDS = {
    "fast": {"hold": (6, 8), "trans": (2, 4)},
    "normal": {"hold": (9, 13), "trans": (3, 5)},
    "slow": {"hold": (15, 22), "trans": (4, 7)},
}

REST_SPEC = {"f": [(26.0, 52.0, 30.0)] * 4, "thumb": (0.6, 0.4, 0.0), "spread": 2.0}
REST_ORIENT = (8.0, 24.0, 0.0)


# ------------------------------------------------------------------ 手状态
def make_state(spec, orient, pos, scale, mirror):
    return {"spec": spec, "orient": orient, "pos": pos, "scale": scale, "mirror": mirror}


def lerp_state(a, b, u):
    return {
        "spec": lerp_spec(a["spec"], b["spec"], u),
        "orient": lerp_orient(a["orient"], b["orient"], u),
        "pos": (a["pos"][0] + (b["pos"][0] - a["pos"][0]) * u, a["pos"][1] + (b["pos"][1] - a["pos"][1]) * u),
        "scale": a["scale"] + (b["scale"] - a["scale"]) * u,
        "mirror": b["mirror"],
    }


def render(state, rng, noise=1.0):
    return place(
        build_local(state["spec"]),
        state["orient"],
        state["scale"],
        state["pos"],
        ASPECT,
        mirror=state["mirror"],
        rng=rng,
        sigma=0.003 * noise,
        sigma_z=0.010 * noise,
    )


def seal_states(seal, rng, base_pos, scale, mirror, variant=0):
    """单印 -> 手状态列表（合 为两只手）。"""
    jitter = (rng.uniform(-0.015, 0.015), rng.uniform(-0.012, 0.012))
    pos = (base_pos[0] + jitter[0], base_pos[1] + jitter[1])
    if seal != "合":
        spec, orient = seal_spec(seal, rng, variant)
        return [make_state(spec, orient, pos, scale, mirror)]
    sp = {"f": [tuple(a + rng.uniform(-4, 4) for a in FLEX["E"]) for _ in range(4)], "thumb": (1.0, 0.0, 0.0), "spread": 0.0}
    gap = rng.uniform(0.0, 0.10) * scale
    return [
        make_state(sp, (80 + rng.uniform(-8, 8), rng.uniform(-10, 10), rng.uniform(-8, 8)), (pos[0] - gap, pos[1]), scale, False),
        make_state(sp, (-80 + rng.uniform(-8, 8), rng.uniform(-10, 10), rng.uniform(-8, 8)), (pos[0] + gap, pos[1]), scale, True),
    ]


def rest_state(pos, scale, mirror, drop=0.0):
    return make_state(REST_SPEC, REST_ORIENT, (pos[0], pos[1] + drop), scale, mirror)


def lerp_states(a_list, b_list, u):
    """支持 1 手 <-> 2 手：多出的手从侧面滑入 / 滑出。"""
    n = max(len(a_list), len(b_list))
    out = []
    for i in range(n):
        if i < len(a_list) and i < len(b_list):
            out.append(lerp_state(a_list[i], b_list[i], u))
        elif i >= len(a_list):
            tgt = b_list[i]
            start = dict(tgt)
            start["pos"] = (tgt["pos"][0] + 0.32, tgt["pos"][1] + 0.02)
            out.append(lerp_state(start, tgt, u))
        else:
            src = a_list[i]
            end = dict(src)
            end["pos"] = (src["pos"][0] + 0.32, src["pos"][1] + 0.02)
            out.append(lerp_state(src, end, u))
    return out


# ------------------------------------------------------------------ 连结流
class StreamWriter:
    def __init__(self, path, meta):
        self.rec = JsonlRecorder(path, meta)
        self.n = 0

    def put(self, hands, **extra):
        self.rec.write(HandFrame(t=round(self.n * DT, 6), hands=hands, extra=extra))
        self.n += 1

    def close(self):
        self.rec.close()


def _frame_hands(states, rng, noise, drop_p):
    if drop_p and rng.random() < drop_p:
        return []
    return [render(s, rng, noise) for s in states]


def prefix_ends(skill, all_skills):
    """该功法的哪些印序号处，已经构成另一条功法的完整口诀（停留超过 linger 会提前引爆）。"""
    return {
        len(o.seals) - 1
        for o in all_skills
        if o is not skill and len(o.seals) < len(skill.seals) and tuple(skill.seals[: len(o.seals)]) == tuple(o.seals)
    }


def build_chain_stream(path, seed=2026, chains=60, skills=None, speeds=("fast", "normal", "slow")):
    """生成 chains 条 10 印功法连结；返回逐链真值列表。"""
    rng = random.Random(seed)
    pool = list(skills or SKILLS)
    ten = [s for s in pool if len(s.seals) >= 10]
    w = StreamWriter(path, {"aspect": ASPECT, "fps": float(FPS), "num_hands": 2, "source": "synthetic-chains", "seed": seed})
    truth = []
    for c in range(chains):
        skill = ten[c % len(ten)]
        speed = speeds[(c // len(ten)) % len(speeds)]
        sp = SPEEDS[speed]
        base_pos = (rng.uniform(0.42, 0.58), rng.uniform(0.64, 0.76))
        scale = rng.uniform(0.13, 0.18)
        mirror = rng.random() < 0.5
        variant = c % 2
        for _ in range(rng.randint(24, 40)):
            w.put([], chain=c, phase="rest")
        prev = [rest_state(base_pos, scale, mirror, drop=0.26)]
        pend = prefix_ends(skill, pool)
        start_frame = w.n
        targets = []
        for si, seal in enumerate(skill.seals):
            states = seal_states(seal, rng, base_pos, scale, mirror, variant)
            n_tr = rng.randint(*(sp["trans"] if si else (8, 12)))
            if si - 1 in pend:
                n_tr = min(n_tr, 4)
            hesitate = si > 0 and (si - 1) not in pend and rng.random() < 0.15
            mid_at = n_tr // 2
            for k in range(n_tr):
                u = smoothstep((k + 1) / (n_tr + 1))
                cur = lerp_states(prev, states, u)
                w.put(_frame_hands(cur, rng, 1.8, 0.02), chain=c, phase="enter" if si == 0 else "trans", i=si, seal=seal)
                if hesitate and k == mid_at:
                    for _ in range(rng.randint(3, 5)):
                        w.put(_frame_hands(cur, rng, 1.8, 0.0), chain=c, phase="trans", i=si, seal=seal)
            n_hold = rng.randint(*sp["hold"])
            if si in pend:
                n_hold = min(n_hold, 12)
            targets.append(w.n)
            for _ in range(n_hold):
                w.put(_frame_hands(states, rng, 1.0, 0.01), chain=c, phase="hold", i=si, seal=seal)
            prev = states
        end = rest_state(base_pos, scale, mirror, drop=0.26)
        for k in range(8):
            u = smoothstep((k + 1) / 9)
            w.put(_frame_hands(lerp_states(prev, [end], u), rng, 1.8, 0.0), chain=c, phase="exit")
        for _ in range(rng.randint(30, 45)):
            w.put([], chain=c, phase="rest")
        truth.append(
            {"chain": c, "skill": skill.id, "seals": "".join(skill.seals), "speed": speed, "start": start_frame, "end": w.n}
        )
    w.close()
    return truth


# ------------------------------------------------------------------ 负样本流
def _ou(rng, x, mu, tau, sigma):
    return x + (mu - x) * (DT / tau) + sigma * math.sqrt(DT) * rng.gauss(0, 1)


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def _flex_blend(level, e=FLEX["E"], c=FLEX["C"]):
    return tuple(a + (b - a) * level for a, b in zip(e, c))


class NegativeGen:
    """打字 / 鼠标 / 漂移 / 空闲 / 取水 的拼接，全部确定性（seed）。"""

    def __init__(self, seed):
        self.rng = random.Random(seed)

    def typing(self, w, frames):
        rng = self.rng
        hover = rng.random() < 0.5
        yb = rng.uniform(0.76, 0.86) if hover else rng.uniform(0.92, 1.02)
        xs = (rng.uniform(0.28, 0.36), rng.uniform(0.64, 0.72))
        scale = rng.uniform(0.14, 0.18)
        lev = [[rng.uniform(0.35, 0.6) for _ in range(4)] for _ in range(2)]
        dip = [[0, 0, 0, 0], [0, 0, 0, 0]]
        orient = [[rng.uniform(-10, 10), rng.uniform(68, 88), rng.uniform(-15, 15)] for _ in range(2)]
        pos = [[xs[0], yb], [xs[1], yb]]
        for _ in range(frames):
            hands = []
            for h in range(2):
                for f in range(4):
                    if dip[h][f] > 0:
                        dip[h][f] -= 1
                    elif rng.random() < 0.08:
                        dip[h][f] = rng.randint(3, 6)
                        lev[h][f] = rng.choice((0.15, 0.2, 0.85, 0.95, 0.5))
                    else:
                        lev[h][f] = _clamp(_ou(rng, lev[h][f], 0.5, 0.5, 0.35), 0.1, 1.0)
                spec = {"f": [_flex_blend(l) for l in lev[h]], "thumb": (0.6, 0.4, 0.0), "spread": 2.0}
                pos[h][0] += rng.gauss(0, 0.0012)
                pos[h][1] = _clamp(pos[h][1] + rng.gauss(0, 0.0012), yb - 0.03, yb + 0.03)
                st = make_state(spec, tuple(orient[h]), (pos[h][0], pos[h][1]), scale, bool(h))
                hands.append(render(st, rng, 1.0))
            w.put([] if rng.random() < 0.01 else hands, seg="typing")

    def mouse(self, w, frames):
        rng = self.rng
        pos = [rng.uniform(0.66, 0.78), rng.uniform(0.78, 0.86)]
        scale = rng.uniform(0.14, 0.18)
        orient = (rng.uniform(-12, 12), rng.uniform(72, 86), rng.uniform(-10, 10))
        click = 0
        for _ in range(frames):
            if click > 0:
                click -= 1
            elif rng.random() < 0.02:
                click = rng.randint(3, 6)
            idx = _flex_blend(0.55 if click else 0.28)
            spec = {
                "f": [idx, _flex_blend(0.3), _flex_blend(0.72), _flex_blend(0.78)],
                "thumb": (0.7, 0.3, 0.0),
                "spread": 1.0,
            }
            pos[0] += rng.gauss(0, 0.0015)
            pos[1] += rng.gauss(0, 0.0015)
            st = make_state(spec, orient, tuple(pos), scale, False)
            w.put([] if rng.random() < 0.005 else [render(st, rng, 1.0)], seg="mouse")

    def drift(self, w, frames):
        """随机漂移：手指 / 朝向 / 位置做 OU 随机游走，覆盖整个姿态空间（含巧合形成印型的帧）。"""
        rng = self.rng
        lev = [rng.uniform(0.0, 1.0) for _ in range(4)]
        th = [rng.random(), rng.random()]
        orient = [rng.uniform(-60, 60), rng.uniform(-40, 70), rng.uniform(-40, 40)]
        pos = [rng.uniform(0.3, 0.7), rng.uniform(0.5, 0.8)]
        scale = rng.uniform(0.12, 0.19)
        mirror = rng.random() < 0.5
        tau = rng.uniform(0.35, 1.0)
        visible = True
        for _ in range(frames):
            lev = [_clamp(_ou(rng, l, rng.choice((0.1, 0.9)) if rng.random() < 0.02 else 0.5, tau, 0.9), 0.0, 1.0) for l in lev]
            th = [_clamp(_ou(rng, t, 0.5, tau, 0.8), 0.0, 1.0) for t in th]
            orient = [
                _clamp(_ou(rng, orient[0], 0.0, 1.0, 70), -100, 100),
                _clamp(_ou(rng, orient[1], 20.0, 1.0, 70), -50, 95),
                _clamp(_ou(rng, orient[2], 0.0, 1.0, 50), -60, 60),
            ]
            pos = [_clamp(_ou(rng, pos[0], 0.5, 3.0, 0.25), 0.15, 0.85), _clamp(_ou(rng, pos[1], 0.65, 3.0, 0.2), 0.4, 0.88)]
            spec = {
                "f": [_flex_blend(l) for l in lev],
                "thumb": (th[0], th[1], 0.0) if th[0] + th[1] > 0.05 else (1.0, 0.0, 0.0),
                "spread": rng.uniform(0, 3),
            }
            st = make_state(spec, tuple(orient), tuple(pos), scale, mirror)
            if rng.random() < 0.004:
                visible = not visible
            w.put([render(st, rng, 1.0)] if visible and rng.random() > 0.01 else [], seg="drift")

    def reach(self, w, frames):
        """举手喝水 / 挠头 / 伸手拿东西：手从下方快速升起、停留、放下。"""
        rng = self.rng
        scale = rng.uniform(0.13, 0.19)
        mirror = rng.random() < 0.5
        x = rng.uniform(0.35, 0.65)
        grip = rng.choice((0.8, 0.5, 0.0))
        spec = {"f": [_flex_blend(grip + rng.uniform(-0.1, 0.1)) for _ in range(4)], "thumb": (0.3, 0.7, 0.0), "spread": 4.0}
        a = make_state(REST_SPEC, REST_ORIENT, (x, 1.08), scale, mirror)
        b = make_state(spec, (rng.uniform(-30, 30), rng.uniform(-10, 40), rng.uniform(-30, 30)), (x, rng.uniform(0.35, 0.6)), scale, mirror)
        up = max(6, frames // 4)
        for k in range(frames):
            if k < up:
                u = smoothstep((k + 1) / up)
                st = lerp_state(a, b, u)
            elif k < frames - up:
                st = dict(b)
                st["pos"] = (b["pos"][0] + rng.gauss(0, 0.002), b["pos"][1] + rng.gauss(0, 0.002))
            else:
                u = smoothstep((k - (frames - up) + 1) / up)
                st = lerp_state(b, a, u)
            w.put([render(st, rng, 1.2)], seg="reach")

    def idle(self, w, frames):
        for _ in range(frames):
            w.put([], seg="idle")


def build_negative_stream(path, seed=7, frames=9000):
    gen = NegativeGen(seed)
    w = StreamWriter(path, {"aspect": ASPECT, "fps": float(FPS), "num_hands": 2, "source": "synthetic-negative", "seed": seed})
    rng = gen.rng
    plan = [("typing", 0.30), ("mouse", 0.18), ("drift", 0.34), ("reach", 0.08), ("idle", 0.10)]
    counts = {k: 0 for k, _ in plan}
    while w.n < frames:
        r, acc, kind = rng.random(), 0.0, plan[-1][0]
        for k, p in plan:
            acc += p
            if r < acc:
                kind = k
                break
        n = {"typing": rng.randint(150, 450), "mouse": rng.randint(120, 360), "drift": rng.randint(240, 600),
             "reach": rng.randint(45, 120), "idle": rng.randint(30, 150)}[kind]
        n = min(n, frames - w.n)
        getattr(gen, kind)(w, n)
        counts[kind] += n
    w.close()
    return counts


# ------------------------------------------------------------------ 回放评估
def new_engine():
    return SealEngine(cfg=Config(qi_regen=0.0))


def _events(eng, name):
    return [kw for n, kw in eng.bus.log if n == name]


def replay_pipeline(path, profile=None, gate=True, reset_per_chain=False):
    """回放 jsonl，逐帧返回 (frame, PipelineResult, engine) 并驱动引擎。"""
    profile = profile or CalibrationProfile(aspect=ASPECT)
    eng = new_engine()
    with JsonlReplaySource(path) as src:
        profile = CalibrationProfile(**{**profile.__dict__, "aspect": float(src.meta.get("aspect", profile.aspect))})
        pipe = SealPipeline(profile)
        last_t, last_chain = None, None
        for fr in src.frames():
            dt = DT if last_t is None else max(1e-3, fr.t - last_t)
            last_t = fr.t
            res = pipe.process(fr)
            if reset_per_chain:
                ch = fr.extra.get("chain")
                if ch != last_chain:
                    eng = new_engine()
                    last_chain = ch
            eng.feed_cam(res.seal, res.conf, dt, gate)
            eng.update(dt)
            yield fr, res, eng


def run_chains(path, truth, profile=None):
    by_chain = {t["chain"]: t for t in truth}
    per = {c: {"matched": [], "commits": [], "arms": 0, "other": [], "broken": False} for c in by_chain}
    leak = {"trans_frames": 0, "trans_seal_frames": 0, "trans_leak_frames": 0}
    n_log = 0
    t_first, t_commit = {}, {}
    frames = 0
    trans_prev = {}
    cur = None
    for fr, res, eng in replay_pipeline(path, profile, True, True):
        frames += 1
        if eng is not cur:
            cur, n_log = eng, 0
        c = fr.extra.get("chain")
        log = eng.bus.log
        for name, kw in log[n_log:]:
            if c is None or c not in per:
                continue
            if name == "armed":
                per[c]["arms"] += 1
            elif name == "seal_matched":
                if not per[c]["broken"]:
                    per[c]["matched"].append(kw["seal"])
                t_first.setdefault(c, fr.t)
            elif name == "skill_committed":
                per[c]["commits"].append((kw["skill"].id, kw.get("partial", False)))
                t_commit[c] = fr.t
            elif name in ("cancelled", "rollback"):
                per[c]["other"].append(name)
                per[c]["broken"] = True
        n_log = len(log)
        if len(log) > 4000:
            n_log = 0
            eng.bus.log.clear()
        if fr.extra.get("phase") in ("trans", "enter", "exit"):
            leak["trans_frames"] += 1
            if res.seal is not None:
                leak["trans_seal_frames"] += 1
                want = {fr.extra.get("seal"), trans_prev.get(c)}
                if res.seal not in want:
                    leak["trans_leak_frames"] += 1
        else:
            if fr.extra.get("phase") == "hold":
                trans_prev[c] = fr.extra.get("seal")

    rows = []
    for c, t in by_chain.items():
        p = per[c]
        gt = list(t["seals"])
        prefix_ok = p["matched"] == gt[: len(p["matched"])]
        good = (
            len(p["commits"]) == 1
            and p["commits"][0] == (t["skill"], False)
            and p["matched"] == gt
        )
        mis = (not prefix_ok) or any(cm[0] != t["skill"] or cm[1] for cm in p["commits"]) or len(p["commits"]) > 1
        rows.append(
            {
                "chain": c,
                "skill": t["skill"],
                "speed": t["speed"],
                "ok": good,
                "mis_trigger": mis,
                "matched": len(p["matched"]),
                "arms": p["arms"],
                "duration": (t_commit[c] - t_first[c]) if c in t_commit and c in t_first else None,
            }
        )
    return rows, leak, frames


def summarize_chains(rows):
    n = len(rows)
    ok = sum(r["ok"] for r in rows)
    mis = sum(r["mis_trigger"] for r in rows)
    durs = [r["duration"] for r in rows if r["ok"] and r["duration"] is not None]
    by_speed = {}
    for sp in SPEEDS:
        sub = [r for r in rows if r["speed"] == sp]
        if sub:
            by_speed[sp] = {"n": len(sub), "pass": sum(r["ok"] for r in sub) / len(sub)}
    by_skill = {}
    for r in rows:
        d = by_skill.setdefault(r["skill"], [0, 0])
        d[0] += 1
        d[1] += r["ok"]
    return {
        "chains": n,
        "pass": ok,
        "pass_rate": ok / n if n else 0.0,
        "mis_triggers": mis,
        "mean_duration_s": sum(durs) / len(durs) if durs else None,
        "by_speed": by_speed,
        "by_skill": {k: f"{v[1]}/{v[0]}" for k, v in by_skill.items()},
        "failed": [r["chain"] for r in rows if not r["ok"]],
    }


def run_negative(path, profile=None, gate=True):
    stats = {
        "frames": 0,
        "hand_frames": 0,
        "two_hand_frames": 0,
        "seal_frames": 0,
        "seal_hist": {},
        "armed": 0,
        "matched": 0,
        "commits": 0,
        "commit_ids": [],
        "max_depth": 0,
        "by_seg_seal_frames": {},
    }
    n_log = 0
    for fr, res, eng in replay_pipeline(path, profile, gate, False):
        stats["frames"] += 1
        if fr.hands:
            stats["hand_frames"] += 1
        if len(fr.hands) > 1:
            stats["two_hand_frames"] += 1
        if res.seal is not None:
            stats["seal_frames"] += 1
            stats["seal_hist"][res.seal] = stats["seal_hist"].get(res.seal, 0) + 1
            seg = fr.extra.get("seg", "?")
            stats["by_seg_seal_frames"][seg] = stats["by_seg_seal_frames"].get(seg, 0) + 1
        log = eng.bus.log
        for name, kw in log[n_log:]:
            if name == "armed":
                stats["armed"] += 1
            elif name == "seal_matched":
                stats["matched"] += 1
                stats["max_depth"] = max(stats["max_depth"], kw["index"])
            elif name == "skill_committed":
                stats["commits"] += 1
                stats["commit_ids"].append(kw["skill"].id)
        n_log = len(log)
        if len(log) > 4000:
            n_log = 0
            eng.bus.log.clear()
    return stats


def file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def camera_thread_matches_pipeline(path, n=150):
    """CameraSource(JsonlReplaySource) 的 (t, seal, conf) 与直接流水线一致。"""
    prof = CalibrationProfile(aspect=ASPECT)
    cam = CameraSource(source=JsonlReplaySource(path), profile=prof)
    got = []
    cam.start()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and len(got) < n:
        try:
            got.append(cam.samples.get(timeout=0.5))
        except Exception:
            if cam.status in ("ended", "error"):
                break
    cam.stop()
    cam.join(timeout=5)
    pipe = SealPipeline(prof)
    want = []
    with JsonlReplaySource(path) as src:
        for fr in src.frames():
            r = pipe.process(fr)
            want.append((fr.t, r.seal, r.conf))
            if len(want) >= len(got):
                break
    return got == want[: len(got)] and len(got) >= min(n, 100), len(got)


# ------------------------------------------------------------------ 入口
def run_benchmark(seed=2026, chains=60, neg_frames=9000, keep=None, quiet=False):
    d = keep or tempfile.mkdtemp(prefix="mudra_replay_")
    os.makedirs(d, exist_ok=True)
    chain_path = os.path.join(d, "chains_10seal.jsonl")
    neg_path = os.path.join(d, "negative_5min.jsonl")
    truth = build_chain_stream(chain_path, seed, chains)
    seg_counts = build_negative_stream(neg_path, seed + 1, neg_frames)
    digest = (file_digest(chain_path), file_digest(neg_path))

    t0 = time.time()
    rows, leak, chain_frames = run_chains(chain_path, truth)
    chain_sum = summarize_chains(rows)
    chain_sum["frames"] = chain_frames
    chain_sum["transition_frames"] = leak
    t1 = time.time()
    neg = run_negative(neg_path)
    neg["segment_frames"] = seg_counts
    t2 = time.time()
    neg_closed = run_negative(neg_path, gate=False)

    rows2, _, _ = run_chains(chain_path, truth)
    neg2 = run_negative(neg_path)
    deterministic = rows == rows2 and neg["commits"] == neg2["commits"] and neg["seal_hist"] == neg2["seal_hist"]
    cam_ok, cam_n = camera_thread_matches_pipeline(chain_path)

    result = {
        "seed": seed,
        "files": {"chains": chain_path, "negative": neg_path, "sha256_16": digest},
        "chains": chain_sum,
        "negative": neg,
        "negative_gate_closed": {"armed": neg_closed["armed"], "commits": neg_closed["commits"]},
        "deterministic": deterministic,
        "camera_source_replay_matches": cam_ok,
        "seconds": {"chains": round(t1 - t0, 1), "negative": round(t2 - t1, 1)},
    }
    if not keep:
        result["tmpdir"] = d
    return result


def print_report(r):
    c, n = r["chains"], r["negative"]
    print("== 十印连结（真实 SealEngine，门控全开）==")
    print(f"链数 {c['chains']}  通过 {c['pass']} ({c['pass_rate']:.1%})  误触发 {c['mis_triggers']}  平均耗时 {c['mean_duration_s']:.2f}s")
    print("按速度:", {k: f"{v['pass']:.1%} (n={v['n']})" for k, v in c["by_speed"].items()})
    print("按功法:", c["by_skill"])
    t = c["transition_frames"]
    print(f"过渡帧 {t['trans_frames']}，其中输出印 {t['trans_seal_frames']}，非端点印泄漏 {t['trans_leak_frames']}")
    if c["failed"]:
        print("未通过链:", c["failed"])
    print("== 5 分钟负样本流 ==")
    print(
        f"帧 {n['frames']}  有手 {n['hand_frames']}  双手 {n['two_hand_frames']}  输出印帧 {n['seal_frames']} {n['seal_hist']}"
    )
    print(f"门控全开: 起手 {n['armed']}  推进 {n['matched']}  最大深度 {n['max_depth']}  技能触发 {n['commits']} {n['commit_ids']}")
    print(f"门控关闭: 起手 {r['negative_gate_closed']['armed']}  技能触发 {r['negative_gate_closed']['commits']}")
    print("确定性回放一致:", r["deterministic"], " CameraSource(回放源)与流水线一致:", r["camera_source_replay_matches"])
    print("耗时(s):", r["seconds"], " 文件:", r["files"]["chains"], r["files"]["negative"], r["files"]["sha256_16"])


def check(r):
    c, n = r["chains"], r["negative"]
    assert c["pass_rate"] >= 0.95, ("chain pass rate", c["pass_rate"], c["failed"])
    assert c["mis_triggers"] == 0, ("chain mis-triggers", c["mis_triggers"])
    assert n["frames"] >= 9000, n["frames"]
    assert n["commits"] == 0, ("negative false triggers", n["commit_ids"])
    assert r["negative_gate_closed"]["commits"] == 0
    assert r["deterministic"], "replay is not deterministic"
    assert r["camera_source_replay_matches"], "CameraSource replay mismatch"


_CACHE = {}


def _result():
    if "r" not in _CACHE:
        _CACHE["r"] = run_benchmark()
    return _CACHE["r"]


def test_ten_seal_chains_high_pass_zero_mistrigger():
    c = _result()["chains"]
    assert c["chains"] >= 60
    assert c["pass_rate"] >= 0.95, (c["pass_rate"], c["failed"])
    assert c["mis_triggers"] == 0


def test_negative_stream_5min_zero_false_triggers():
    n = _result()["negative"]
    assert n["frames"] >= 9000
    assert n["commits"] == 0, n["commit_ids"]


def test_replay_is_deterministic_and_camera_thread_equivalent():
    r = _result()
    assert r["deterministic"] and r["camera_source_replay_matches"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--chains", type=int, default=60)
    ap.add_argument("--frames", type=int, default=9000)
    ap.add_argument("--keep", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    r = run_benchmark(args.seed, args.chains, args.frames, args.keep)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print_report(r)
    check(r)
    print("replay benchmark ok")


if __name__ == "__main__":
    main()
