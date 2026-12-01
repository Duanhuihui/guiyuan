"""基于 21 点手部关键点的规则式原子印分类（纯 Python，无 numpy 依赖）。

九印：剑 掌 拳 环 立 勾 奇 覆 合（合为双手印）。

入口
  classify(lm)                          单手，向后兼容，返回 (seal | None, conf, features)
  classify_hands(hands, profile=None)   0~2 只手；双手贴合 -> 合；单手取胸前 ROI 内最大者
  CalibrationProfile / load_profile / save_profile / fit_profile   校准阈值

坐标约定：landmarks 为 MediaPipe 归一化坐标 (x, y, z)，x/y 相对图像宽/高，z 与 x 同量纲、
越小越靠近镜头。profile.aspect = 宽/高，用于把 y 换算为与 x 等比例的空间。
手指伸展以 3D 比值（腕到指尖 / 腕到指根）与 PIP/DIP 卷曲角联合判定，
以便在 MacBook 低位镜头（手掌俯仰、指尖朝向镜头）下保持稳定。
"""

import json
import math
import os
from dataclasses import dataclass, field, fields, replace

SEALS = ("剑", "掌", "拳", "环", "立", "勾", "奇", "覆", "合")

WRIST, THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP = 0, 1, 2, 3, 4
INDEX_MCP, INDEX_TIP = 5, 8
MIDDLE_MCP = 9
RING_MCP = 13
PINKY_MCP = 17

FINGERS = {
    "I": (5, 6, 7, 8),
    "M": (9, 10, 11, 12),
    "R": (13, 14, 15, 16),
    "P": (17, 18, 19, 20),
}
FINGER_ORDER = "IMRP"

PATTERNS = {
    "剑": "EECC",
    "拳": "CCCC",
    "勾": "HCCC",
    "奇": "ECCE",
}

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_PROFILE_PATH = os.path.join(PROJECT_ROOT, "mudra_calibration.json")

EPS = 1e-6


@dataclass
class CalibrationProfile:
    ext_ratio: float = 1.6
    hook_ratio: float = 1.25
    ext_curl: float = 55.0
    fist_curl: float = 135.0
    pinch: float = 0.35
    thumb_out: float = 1.05
    li_width: float = 0.5
    horizontal: float = 1.2
    point_cam: float = 0.7
    face_nz: float = 0.55
    fu_bias: float = 1.0
    clasp_wrist: float = 1.0
    clasp_palm: float = 1.0
    clasp_tip: float = 1.3
    z_weight: float = 1.0
    aspect: float = 1.0
    roi: tuple = (0.06, 0.28, 0.94, 0.90)
    min_conf: float = 0.6
    max_pose_speed: float = 3.0
    stable_frames: int = 2
    bridge_frames: int = 1
    one_euro_min_cutoff: float = 1.5
    one_euro_beta: float = 15.0
    calibrated: bool = False
    samples: dict = field(default_factory=dict)
    version: int = 1


DEFAULT_PROFILE = CalibrationProfile()


def _coerce(value, default):
    if isinstance(default, bool):
        return bool(value) if isinstance(value, bool) else default
    if isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        return int(value)
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        v = float(value)
        return v if math.isfinite(v) else default
    if isinstance(default, tuple):
        if isinstance(value, (list, tuple)) and len(value) == len(default):
            try:
                out = tuple(float(x) for x in value)
            except (TypeError, ValueError):
                return default
            return out if all(math.isfinite(x) for x in out) else default
        return default
    if isinstance(default, dict):
        return dict(value) if isinstance(value, dict) else dict(default)
    return value


def profile_from_dict(data):
    base = CalibrationProfile()
    if not isinstance(data, dict):
        return base
    kw = {}
    for f in fields(CalibrationProfile):
        if f.name in data:
            kw[f.name] = _coerce(data[f.name], getattr(base, f.name))
    p = replace(base, **kw)
    if not (0.5 < p.hook_ratio < p.ext_ratio - 0.05 and p.ext_ratio < 3.0):
        p = replace(p, ext_ratio=base.ext_ratio, hook_ratio=base.hook_ratio)
    if not (p.ext_curl < p.fist_curl):
        p = replace(p, ext_curl=base.ext_curl, fist_curl=base.fist_curl)
    if not (0.3 < p.aspect < 4.0):
        p = replace(p, aspect=base.aspect)
    x0, y0, x1, y1 = p.roi
    if not (x0 < x1 and y0 < y1):
        p = replace(p, roi=base.roi)
    return p


def profile_to_dict(profile):
    out = {}
    for f in fields(CalibrationProfile):
        v = getattr(profile, f.name)
        out[f.name] = list(v) if isinstance(v, tuple) else v
    return out


def load_profile(path=None):
    """读取校准 JSON；文件缺失或损坏时返回默认阈值。"""
    path = path or DEFAULT_PROFILE_PATH
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return profile_from_dict(json.load(fh))
    except (OSError, ValueError):
        return CalibrationProfile()


def save_profile(profile, path=None):
    path = path or DEFAULT_PROFILE_PATH
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(profile_to_dict(profile), fh, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return path


def _d3(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _angle(a, b, c):
    ux, uy, uz = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    vx, vy, vz = c[0] - b[0], c[1] - b[1], c[2] - b[2]
    nu = math.sqrt(ux * ux + uy * uy + uz * uz)
    nv = math.sqrt(vx * vx + vy * vy + vz * vz)
    if nu < EPS or nv < EPS:
        return 180.0
    c_ = (ux * vx + uy * vy + uz * vz) / (nu * nv)
    return math.degrees(math.acos(max(-1.0, min(1.0, c_))))


def _iso(lm, p):
    a = p.aspect
    zw = p.z_weight
    out = []
    for pt in lm:
        z = pt[2] if len(pt) > 2 else 0.0
        out.append((float(pt[0]), float(pt[1]) / a, float(z) * zw))
    return out


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit(v):
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    if n < EPS:
        return (0.0, 0.0, 1.0)
    return (v[0] / n, v[1] / n, v[2] / n)


def _clip01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def _palm_scale(P):
    return max(EPS, (_d3(P[0], P[INDEX_MCP]) + _d3(P[0], P[MIDDLE_MCP]) + _d3(P[0], P[RING_MCP])) / 3.0)


PINKY_OFFSET = 0.17


def _ratio_state(r, p, off=0.0):
    if r >= p.ext_ratio - off:
        return "E"
    if r >= p.hook_ratio - off:
        return "H"
    return "C"


def _curl_state(curl, p):
    if curl <= p.ext_curl:
        return "E"
    if curl <= p.fist_curl:
        return "H"
    return "C"


def finger_state(lm, mcp, tip, profile=None):
    """旧接口：只用腕-指根-指尖三点的 2D 比值。返回 (state, ratio)。"""
    p = profile or DEFAULT_PROFILE
    r = _d2(lm[WRIST], lm[tip]) / max(EPS, _d2(lm[WRIST], lm[mcp]))
    return _ratio_state(r, p), r


def _finger(P, spec, p):
    mcp, pip, dip, tip = spec
    r = _d3(P[0], P[tip]) / max(EPS, _d3(P[0], P[mcp]))
    curl = (180.0 - _angle(P[mcp], P[pip], P[dip])) + (180.0 - _angle(P[pip], P[dip], P[tip]))
    off = PINKY_OFFSET if mcp == PINKY_MCP else 0.0
    ext, hook = p.ext_ratio - off, p.hook_ratio - off
    state = _ratio_state(r, p, off)
    gap = {"E": r - ext, "H": min(ext - r, r - hook), "C": hook - r}[state]
    m = _clip01(gap / 0.25)
    m = max(m, 0.35) if _curl_state(curl, p) == state else m * 0.7
    return state, r, curl, m


def features(lm, profile=None):
    """单手特征。lm 为 21 点 (x, y, z[, ...])。"""
    p = profile or DEFAULT_PROFILE
    P = _iso(lm, p)
    scale = _palm_scale(P)
    st, ratios, curls, margins = {}, {}, {}, {}
    for k in FINGER_ORDER:
        st[k], ratios[k], curls[k], margins[k] = _finger(P, FINGERS[k], p)

    thumb_out = _d3(P[THUMB_TIP], P[PINKY_MCP]) / scale
    pinch = _d3(P[THUMB_TIP], P[INDEX_TIP]) / scale
    width = _d2(P[INDEX_MCP], P[PINKY_MCP]) / scale
    width3 = _d3(P[INDEX_MCP], P[PINKY_MCP]) / scale

    mid = (
        P[MIDDLE_MCP][0] - P[0][0],
        P[MIDDLE_MCP][1] - P[0][1],
        P[MIDDLE_MCP][2] - P[0][2],
    )
    mid_len = max(EPS, math.sqrt(mid[0] ** 2 + mid[1] ** 2 + mid[2] ** 2))
    dx, dy, dz = mid
    horizontal_ratio = abs(dx) / max(EPS, abs(dy))
    point = abs(dz) / mid_len

    n = _unit(
        _cross(
            (P[INDEX_MCP][0] - P[0][0], P[INDEX_MCP][1] - P[0][1], P[INDEX_MCP][2] - P[0][2]),
            (P[PINKY_MCP][0] - P[0][0], P[PINKY_MCP][1] - P[0][1], P[PINKY_MCP][2] - P[0][2]),
        )
    )
    xs = [pt[0] for pt in lm]
    ys = [pt[1] for pt in lm]
    return {
        "st": st,
        "ratios": ratios,
        "curls": curls,
        "margins": margins,
        "thumb_out": thumb_out,
        "thumb_ext": thumb_out > p.thumb_out,
        "pinch": pinch,
        "width": width,
        "width3": width3,
        "horizontal": horizontal_ratio > p.horizontal,
        "horizontal_ratio": horizontal_ratio,
        "point": point,
        "normal": (abs(n[0]), abs(n[1]), abs(n[2])),
        "scale": scale,
        "bbox": (min(xs), min(ys), max(xs), max(ys)),
    }


def _orientation(f, p):
    """全伸直手掌的朝向：zhang(掌心对镜) / li(侧立) / fu(压掌)，附带裕度。"""
    nx, ny, nz = f["normal"]
    if f["point"] > p.point_cam:
        m = _clip01(abs(ny - nx) / 0.5)
        return ("fu" if ny >= nx else "li"), m
    if f["horizontal_ratio"] > p.horizontal:
        m = (f["horizontal_ratio"] - p.horizontal) / 0.5
        if ny > nx * p.fu_bias:
            m = max(m, (ny - nx * p.fu_bias) / 0.2)
        return "fu", _clip01(m)
    if f["width"] < p.li_width:
        if ny > nx * p.fu_bias:
            return "fu", _clip01((ny - nx * p.fu_bias) / 0.2)
        return "li", _clip01(max((p.li_width - f["width"]) / 0.2, (nx * p.fu_bias - ny) / 0.2))
    if nz < p.face_nz and ny > nx:
        return "fu", _clip01((p.face_nz - nz) / 0.3)
    return "zhang", min(
        _clip01((f["width"] - p.li_width) / 0.2),
        _clip01((p.horizontal - f["horizontal_ratio"]) / 0.6),
    )


def _classify_features(f, p):
    s = f["st"]
    mg = f["margins"]
    code = "".join(s[k] for k in FINGER_ORDER)
    thumb_m = _clip01(abs(f["thumb_out"] - p.thumb_out) / 0.3)

    if f["pinch"] < p.pinch and code[1:] == "EEE":
        m = [_clip01((p.pinch - f["pinch"]) / 0.15), mg["M"], mg["R"], mg["P"]]
        return "环", m

    if code == "EEEE":
        kind, om = _orientation(f, p)
        m = [mg["I"], mg["M"], mg["R"], mg["P"], om]
        if kind == "fu":
            return "覆", m
        if kind == "li":
            return "立", m
        return "掌", m

    m4 = [mg[k] for k in FINGER_ORDER]
    if code == "EECC" and not f["thumb_ext"]:
        return "剑", m4 + [thumb_m]
    if code == "ECCE" and f["thumb_ext"]:
        return "奇", m4 + [thumb_m]
    if code == "HCCC":
        return "勾", m4
    if code == "CCCC" and not f["thumb_ext"]:
        return "拳", m4 + [thumb_m]
    return None, []


def _classify_single(lm, p):
    f = features(lm, p)
    seal, margins = _classify_features(f, p)
    if seal is None:
        return None, 0.0, f
    conf = min(0.97, 0.5 + 0.47 * _clip01(min(margins) if margins else 1.0))
    return seal, conf, f


def classify(lm, profile=None):
    """单手分类（向后兼容）。"""
    return _classify_single(lm, profile or DEFAULT_PROFILE)


def _bbox_of(lm):
    xs = [pt[0] for pt in lm]
    ys = [pt[1] for pt in lm]
    return min(xs), min(ys), max(xs), max(ys)


def _in_roi(box, roi):
    cx = (box[0] + box[2]) / 2.0
    cy = (box[1] + box[3]) / 2.0
    return roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]


def select_primary(hands, profile=None):
    """胸前 ROI 内 bbox 面积最大的手；返回下标或 None。"""
    p = profile or DEFAULT_PROFILE
    best, best_area = None, -1.0
    for i, lm in enumerate(hands):
        box = _bbox_of(lm)
        if not _in_roi(box, p.roi):
            continue
        area = (box[2] - box[0]) * (box[3] - box[1])
        if area > best_area:
            best, best_area = i, area
    return best


def _palm_center(P):
    idx = (0, INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP)
    return tuple(sum(P[i][k] for i in idx) / len(idx) for k in range(3))


def _tip_center(P):
    idx = (THUMB_TIP, 8, 12, 16, 20)
    return tuple(sum(P[i][k] for i in idx) / len(idx) for k in range(3))


def clasp_metrics(a, b, profile=None):
    """双手贴合度：腕距 / 掌心距 / 指尖质心距（均以手尺度归一）与尺度比。"""
    p = profile or DEFAULT_PROFILE
    A, B = _iso(a, p), _iso(b, p)
    sa, sb = _palm_scale(A), _palm_scale(B)
    s = (sa + sb) / 2.0
    return {
        "wrist": _d3(A[0], B[0]) / s,
        "palm": _d3(_palm_center(A), _palm_center(B)) / s,
        "tip": _d3(_tip_center(A), _tip_center(B)) / s,
        "scale_ratio": max(sa, sb) / max(EPS, min(sa, sb)),
    }


def _classify_clasp(a, b, p):
    box_a, box_b = _bbox_of(a), _bbox_of(b)
    mid = (
        (min(box_a[0], box_b[0]) + max(box_a[2], box_b[2])) / 2.0,
        (min(box_a[1], box_b[1]) + max(box_a[3], box_b[3])) / 2.0,
    )
    if not (p.roi[0] <= mid[0] <= p.roi[2] and p.roi[1] <= mid[1] <= p.roi[3]):
        return None
    m = clasp_metrics(a, b, p)
    if m["scale_ratio"] > 1.7:
        return None
    if m["wrist"] > p.clasp_wrist or m["palm"] > p.clasp_palm or m["tip"] > p.clasp_tip:
        return None
    margin = min(
        1.0 - m["wrist"] / p.clasp_wrist,
        1.0 - m["palm"] / p.clasp_palm,
        1.0 - m["tip"] / p.clasp_tip,
    )
    conf = min(0.99, 0.82 + 0.17 * _clip01(margin / 0.4))
    return conf, m


def classify_hands(hands_landmarks, profile=None):
    """0~2 只手的分类。返回 (seal | None, confidence, features)。

    features["mode"]: none | single | dual；features["hand"]: 主手下标（双手印为 None）。
    """
    p = profile or DEFAULT_PROFILE
    hands = [h for h in (hands_landmarks or []) if h is not None and len(h) >= 21]
    if not hands:
        return None, 0.0, {"mode": "none", "hand": None, "hands": 0}
    if len(hands) >= 2:
        order = sorted(range(len(hands)), key=lambda i: -(_area(hands[i])))
        a, b = hands[order[0]], hands[order[1]]
        res = _classify_clasp(a, b, p)
        if res is not None:
            conf, m = res
            return "合", conf, {"mode": "dual", "hand": None, "hands": len(hands), "clasp": m}
    idx = select_primary(hands, p)
    if idx is None:
        return None, 0.0, {"mode": "none", "hand": None, "hands": len(hands), "reason": "roi"}
    seal, conf, f = _classify_single(hands[idx], p)
    f["mode"] = "single"
    f["hand"] = idx
    f["hands"] = len(hands)
    return seal, conf, f


def _area(lm):
    b = _bbox_of(lm)
    return (b[2] - b[0]) * (b[3] - b[1])


def normalized_pose(lm, profile=None):
    """以腕为原点、按手尺度归一的 3D 姿态（用于运动量估计）。"""
    p = profile or DEFAULT_PROFILE
    P = _iso(lm, p)
    s = _palm_scale(P)
    w = P[0]
    return [((q[0] - w[0]) / s, (q[1] - w[1]) / s, (q[2] - w[2]) / s) for q in P[1:]]


def pose_speed(prev_pose, pose, dt):
    """两帧姿态间关节平均位移（掌长/秒）。"""
    if prev_pose is None or dt <= 0:
        return 0.0
    tot = 0.0
    for a, b in zip(prev_pose, pose):
        tot += math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)
    return tot / len(pose) / dt


class SealStabilizer:
    """连续 N 帧同印且手型未在快速变换时才放行，吞掉过渡帧。

    已放行的印遇到最多 bridge 帧的单帧抖动（识别为空 / 低置信 / 短暂高速）时沿用该印，避免保持中途掉帧。
    """

    def __init__(self, min_frames=2, min_conf=0.6, bridge=1):
        self.min_frames = max(1, int(min_frames))
        self.min_conf = min_conf
        self.bridge = max(0, int(bridge))
        self.reset()

    def reset(self):
        self._seal = None
        self._run = 0
        self._conf = 0.0
        self._out = None
        self._out_conf = 0.0
        self._miss = 0

    def _glitch(self):
        if self._out is not None and self._miss < self.bridge:
            self._miss += 1
            self._seal, self._run = None, 0
            return self._out, self._out_conf
        self.reset()
        return None, 0.0

    def update(self, seal, conf, moving=False):
        if seal is None or conf < self.min_conf or moving:
            return self._glitch()
        if seal == self._seal:
            self._run += 1
            self._conf = min(self._conf, conf) if self._run > 1 else conf
        else:
            self._seal, self._run, self._conf = seal, 1, conf
        if seal == self._out:
            self._miss = 0
            self._out_conf = conf
            return seal, conf
        if self._run >= self.min_frames:
            self._out, self._out_conf, self._miss = seal, conf, 0
            return seal, conf
        if self._out is not None:
            return self._glitch()
        return None, 0.0


def _pct(vals, q):
    s = sorted(vals)
    if not s:
        return None
    k = (len(s) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _mid(a, b, lo, hi):
    if a is None or b is None:
        return None
    return max(lo, min(hi, (a + b) / 2.0))


TRUTH = {
    "剑": "EECC",
    "掌": "EEEE",
    "拳": "CCCC",
    "环": "?EEE",
    "立": "EEEE",
    "勾": "HCCC",
    "奇": "ECCE",
    "覆": "EEEE",
}


def fit_profile(samples_by_seal, base=None):
    """由各印标注样本（features() 输出，合 为 clasp_metrics() 输出）拟合阈值。

    样本不足的阈值保持 base 原值；返回新的 CalibrationProfile（calibrated=True）。
    """
    base = base or CalibrationProfile()
    ratios = {"E": [], "H": [], "C": []}
    curls = {"E": [], "H": [], "C": []}
    pinch_on, pinch_off, thumb_on, thumb_off = [], [], [], []
    li_w, zhang_w = [], []
    for seal, feats in samples_by_seal.items():
        truth = TRUTH.get(seal)
        for f in feats:
            if truth:
                for k, t in zip(FINGER_ORDER, truth):
                    if t in ratios:
                        ratios[t].append(f["ratios"][k])
                        curls[t].append(f["curls"][k])
            if seal == "环":
                pinch_on.append(f["pinch"])
            elif seal in ("掌", "覆", "立"):
                pinch_off.append(f["pinch"])
            if seal in ("掌", "奇"):
                thumb_on.append(f["thumb_out"])
            elif seal in ("拳", "剑", "勾"):
                thumb_off.append(f["thumb_out"])
            if seal == "立":
                li_w.append(f["width"])
            elif seal == "掌":
                zhang_w.append(f["width"])

    kw = {}
    ext = _mid(_pct(ratios["E"], 0.1), _pct(ratios["H"], 0.9), 1.3, 1.95)
    hook = _mid(_pct(ratios["H"], 0.1), _pct(ratios["C"], 0.9), 0.8, 1.6)
    if ext is not None:
        kw["ext_ratio"] = ext
    if hook is not None:
        kw["hook_ratio"] = hook
    ec = _mid(_pct(curls["E"], 0.9), _pct(curls["H"], 0.1), 25.0, 110.0)
    fc = _mid(_pct(curls["H"], 0.9), _pct(curls["C"], 0.1), 80.0, 220.0)
    if ec is not None:
        kw["ext_curl"] = ec
    if fc is not None:
        kw["fist_curl"] = fc
    pn = _mid(_pct(pinch_on, 0.9), _pct(pinch_off, 0.1), 0.15, 0.7)
    if pn is not None:
        kw["pinch"] = pn
    to = _mid(_pct(thumb_on, 0.1), _pct(thumb_off, 0.9), 0.7, 1.4)
    if to is not None:
        kw["thumb_out"] = to
    lw = _mid(_pct(li_w, 0.9), _pct(zhang_w, 0.1), 0.25, 0.7)
    if lw is not None:
        kw["li_width"] = lw
    clasp = samples_by_seal.get("合") or []
    if clasp:
        for key, name, hi in (
            ("wrist", "clasp_wrist", 1.6),
            ("palm", "clasp_palm", 1.4),
            ("tip", "clasp_tip", 1.6),
        ):
            v = max(c[key] for c in clasp) * 1.35
            kw[name] = max(getattr(base, name) * 0.8, min(hi, v))
    counts = {k: len(v) for k, v in samples_by_seal.items()}
    out = replace(base, calibrated=True, samples=counts, **kw)
    return profile_from_dict(profile_to_dict(out))
