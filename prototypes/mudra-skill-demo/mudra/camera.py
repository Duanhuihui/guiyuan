"""摄像头输入层：关键点源抽象、1€ 平滑、识别流水线、可选后台采集线程。

LandmarkSource            关键点源接口（每帧最多 2 只手）
  MediaPipeCameraSource   OpenCV + MediaPipe Hand Landmarker (num_hands=2)
  JsonlReplaySource       读取 .jsonl 录制，确定性回放
  RecordingSource         包装任意源，边读边录 .jsonl
SealPipeline              1€ 平滑 -> classify_hands -> 过渡帧门控 -> (seal, conf)
CameraSource              与 game.py 兼容的后台线程，samples 队列输出 (t, seal, conf)

缺依赖或失败时只报状态，不影响键盘。
"""

import json
import math
import os
import queue
import threading
import time
import urllib.request
from dataclasses import dataclass, field, replace
from typing import List, Optional

from .classifier import (
    SealStabilizer,
    classify_hands,
    load_profile,
    normalized_pose,
    pose_speed,
    select_primary,
)

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "models", "hand_landmarker.task")

PREVIEW_W, PREVIEW_H = 192, 144
JSONL_VERSION = 1


def check_available():
    try:
        import cv2  # noqa: F401
        import mediapipe  # noqa: F401
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return True, ""


def ensure_model(path=None):
    path = os.path.abspath(path or MODEL_PATH)
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    urllib.request.urlretrieve(MODEL_URL, path)
    return path


# --------------------------------------------------------------------- frames
@dataclass
class HandFrame:
    """一帧关键点。hands[i] 为 21 个 (x, y, z)；t 为秒。"""

    t: float
    hands: List[list] = field(default_factory=list)
    handedness: Optional[List[str]] = None
    preview: Optional[bytes] = None
    extra: dict = field(default_factory=dict)


class LandmarkSource:
    """关键点源接口。read() 返回 HandFrame，流结束返回 None；无手时 hands 为空。"""

    meta: dict

    def __init__(self):
        self.meta = {"aspect": 1.0, "fps": 30.0, "num_hands": 2}

    def open(self):
        return self

    def read(self) -> Optional[HandFrame]:
        raise NotImplementedError

    def close(self):
        pass

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    def frames(self):
        while True:
            fr = self.read()
            if fr is None:
                return
            yield fr


class MediaPipeCameraSource(LandmarkSource):
    def __init__(self, index=0, width=640, height=480, fps=30, num_hands=2, mirror=True, model_path=None):
        super().__init__()
        self.index = index
        self.width, self.height, self.fps = width, height, fps
        self.num_hands = num_hands
        self.mirror = mirror
        self.model_path = model_path
        self._cap = None
        self._landmarker = None
        self._cv2 = None
        self._mp = None
        self._t0 = None

    def open(self):
        ok, why = check_available()
        if not ok:
            raise RuntimeError(why)
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._cv2, self._mp = cv2, mp
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=ensure_model(self.model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=self.num_hands,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        cap = cv2.VideoCapture(self.index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        if not cap.isOpened():
            self._landmarker.close()
            self._landmarker = None
            raise RuntimeError("camera")
        self._cap = cap
        w = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or self.width
        h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or self.height
        self.meta.update(aspect=w / h, fps=float(self.fps), num_hands=self.num_hands, source="mediapipe")
        self._t0 = time.monotonic()
        return self

    def read(self):
        cv2, mp = self._cv2, self._mp
        ok, frame = self._cap.read()
        if not ok:
            time.sleep(0.01)
            return HandFrame(t=time.monotonic() - self._t0)
        if self.mirror:
            frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        now = time.monotonic()
        t = now - self._t0
        res = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(t * 1000)
        )
        hands, handed = [], []
        for i, lms in enumerate(res.hand_landmarks or []):
            hands.append([(p.x, p.y, p.z) for p in lms])
            label = ""
            if res.handedness and i < len(res.handedness) and res.handedness[i]:
                label = res.handedness[i][0].category_name
            handed.append(label)
        small = cv2.resize(rgb, (PREVIEW_W, PREVIEW_H)).tobytes()
        return HandFrame(t=t, hands=hands, handedness=handed, preview=small)

    def close(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


def _round_hand(hand):
    return [[round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]) if len(p) > 2 else 0.0, 5)] for p in hand]


class JsonlRecorder:
    """每行一帧的 .jsonl 录制：首行 meta，其后 {"t","hands",["handed"],["extra"]}。"""

    def __init__(self, path, meta=None):
        self.path = path
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        self._fh = open(path, "w", encoding="utf-8")
        head = {"type": "meta", "version": JSONL_VERSION}
        head.update(meta or {})
        self._fh.write(json.dumps(head, ensure_ascii=False, sort_keys=True) + "\n")
        self.count = 0

    def write(self, frame):
        rec = {"t": round(float(frame.t), 6), "hands": [_round_hand(h) for h in frame.hands]}
        if frame.handedness:
            rec["handed"] = list(frame.handedness)
        if frame.extra:
            rec["extra"] = frame.extra
        self._fh.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.count += 1

    def close(self):
        if self._fh:
            self._fh.close()
            self._fh = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def write_jsonl(path, frames, meta=None):
    with JsonlRecorder(path, meta) as rec:
        for fr in frames:
            rec.write(fr)
    return path


class JsonlReplaySource(LandmarkSource):
    """确定性回放：按文件顺序逐帧返回，realtime=True 时按时间戳节流。"""

    def __init__(self, path, realtime=False, loop=False):
        super().__init__()
        self.path = path
        self.realtime = realtime
        self.loop = loop
        self._fh = None
        self._wall0 = None
        self._t0 = None

    def open(self):
        self._fh = open(self.path, "r", encoding="utf-8")
        self._read_meta()
        return self

    def _read_meta(self):
        first = self._fh.readline()
        rec = json.loads(first) if first.strip() else {}
        if rec.get("type") == "meta":
            self.meta.update({k: v for k, v in rec.items() if k != "type"})
            self._data_pos = self._fh.tell()
        else:
            self._data_pos = 0
            self._fh.seek(0)

    def read(self):
        if self._fh is None:
            self.open()
        line = self._fh.readline()
        while line and not line.strip():
            line = self._fh.readline()
        if not line:
            if self.loop:
                self._fh.seek(self._data_pos)
                self._wall0 = None
                return self.read()
            return None
        rec = json.loads(line)
        fr = HandFrame(
            t=float(rec["t"]),
            hands=[[tuple(p) for p in h] for h in rec.get("hands", [])],
            handedness=rec.get("handed"),
            extra=rec.get("extra") or {},
        )
        if self.realtime:
            now = time.monotonic()
            if self._wall0 is None:
                self._wall0, self._t0 = now, fr.t
            delay = (fr.t - self._t0) - (now - self._wall0)
            if delay > 0:
                time.sleep(delay)
        return fr

    def close(self):
        if self._fh is not None:
            self._fh.close()
            self._fh = None


class RecordingSource(LandmarkSource):
    """包装任意源，把读到的每一帧写入 .jsonl。"""

    def __init__(self, source, path):
        super().__init__()
        self.source = source
        self.path = path
        self._rec = None

    def open(self):
        self.source.open()
        self.meta = dict(self.source.meta)
        self._rec = JsonlRecorder(self.path, self.meta)
        return self

    def read(self):
        fr = self.source.read()
        if fr is not None:
            self._rec.write(fr)
        return fr

    def close(self):
        self.source.close()
        if self._rec:
            self._rec.close()
            self._rec = None


# ------------------------------------------------------------------ smoothing
class OneEuroFilter:
    """1€ 滤波（Casiez 2012）：静止时强平滑去抖，快速运动时放宽截止频率以减小滞后。"""

    def __init__(self, min_cutoff=1.5, beta=15.0, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self):
        self._t = None
        self._x = 0.0
        self._dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, t, x):
        if self._t is None or t <= self._t:
            if self._t is None:
                self._t, self._x, self._dx = t, x, 0.0
            return self._x
        dt = t - self._t
        raw_dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx += a_d * (raw_dx - self._dx)
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        a = self._alpha(cutoff, dt)
        self._x += a * (x - self._x)
        self._t = t
        return self._x


class LandmarkFilter:
    """21 点 x 3 轴各一个 1€ 滤波器；z 噪声更大，截止频率减半。"""

    def __init__(self, min_cutoff=1.5, beta=15.0, d_cutoff=1.0, n=21):
        self.n = n
        self._f = [
            OneEuroFilter(min_cutoff * (0.5 if k == 2 else 1.0), beta, d_cutoff)
            for _ in range(n)
            for k in range(3)
        ]

    def reset(self):
        for f in self._f:
            f.reset()

    def __call__(self, t, lm):
        out = []
        f = self._f
        for i in range(self.n):
            p = lm[i]
            z = p[2] if len(p) > 2 else 0.0
            out.append((f[3 * i](t, p[0]), f[3 * i + 1](t, p[1]), f[3 * i + 2](t, z)))
        return out


class HandSmoother:
    """多手跟踪平滑：按腕点最近邻把当前帧的手配到上一帧轨迹，丢失过久则重置。"""

    def __init__(self, min_cutoff=1.5, beta=15.0, max_gap=0.25, match_dist=0.3):
        self.min_cutoff, self.beta = min_cutoff, beta
        self.max_gap = max_gap
        self.match_dist = match_dist
        self._tracks = []

    def reset(self):
        self._tracks = []

    def __call__(self, t, hands):
        prev = [tr for tr in self._tracks if t - tr["t"] <= self.max_gap]
        used = set()
        new_tracks, out = [], []
        for lm in hands:
            best, best_d = None, self.match_dist
            for j, tr in enumerate(prev):
                if j in used:
                    continue
                d = math.hypot(lm[0][0] - tr["wrist"][0], lm[0][1] - tr["wrist"][1])
                if d < best_d:
                    best, best_d = j, d
            if best is None:
                filt = LandmarkFilter(self.min_cutoff, self.beta)
            else:
                used.add(best)
                filt = prev[best]["filter"]
            sm = filt(t, lm)
            new_tracks.append({"t": t, "wrist": sm[0], "filter": filt})
            out.append(sm)
        self._tracks = new_tracks
        return out


# ------------------------------------------------------------------- pipeline
@dataclass
class PipelineResult:
    t: float
    seal: Optional[str]
    conf: float
    raw_seal: Optional[str]
    raw_conf: float
    moving: bool
    hands: list
    primary: Optional[int]
    features: dict


class SealPipeline:
    """HandFrame -> 平滑 -> 分类 -> 过渡帧门控。无 numpy、确定性。"""

    def __init__(self, profile=None, smooth=True):
        self.profile = profile if profile is not None else load_profile()
        p = self.profile
        self.smoother = HandSmoother(p.one_euro_min_cutoff, p.one_euro_beta) if smooth else None
        self.stabilizer = SealStabilizer(p.stable_frames, p.min_conf, p.bridge_frames)
        self._prev_pose = None
        self._prev_t = None

    def reset(self):
        if self.smoother:
            self.smoother.reset()
        self.stabilizer.reset()
        self._prev_pose = None
        self._prev_t = None

    def process(self, frame):
        p = self.profile
        hands = frame.hands
        if self.smoother is not None:
            hands = self.smoother(frame.t, hands)
        seal, conf, feats = classify_hands(hands, p)
        primary = feats.get("hand")
        if primary is None and hands:
            primary = select_primary(hands, p)

        moving = False
        if hands and primary is not None:
            pose = normalized_pose(hands[primary], p)
            if self._prev_pose is not None:
                moving = pose_speed(self._prev_pose, pose, frame.t - self._prev_t) > p.max_pose_speed
            self._prev_pose, self._prev_t = pose, frame.t
        else:
            self._prev_pose = None
            self._prev_t = None
        if feats.get("mode") == "dual":
            moving = False
            self._prev_pose = None

        out_seal, out_conf = self.stabilizer.update(seal, conf, moving)
        return PipelineResult(frame.t, out_seal, out_conf, seal, conf, moving, hands, primary, feats)


def draw_preview(preview, hands, primary=None):
    """在 RGB192x144 预览上画关键点；preview 为 None 时用暗底。纯 Python，不依赖 cv2。"""
    buf = bytearray(preview) if preview else bytearray(b"\x10\x12\x1c" * (PREVIEW_W * PREVIEW_H))
    for hi, lm in enumerate(hands):
        color = (255, 220, 120) if hi == primary else (120, 170, 255)
        for p in lm:
            cx, cy = int(p[0] * PREVIEW_W), int(p[1] * PREVIEW_H)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < PREVIEW_W and 0 <= y < PREVIEW_H:
                        o = (y * PREVIEW_W + x) * 3
                        buf[o : o + 3] = bytes(color)
    return bytes(buf)


# --------------------------------------------------------------- game thread
class CameraSource(threading.Thread):
    """后台线程：关键点源 -> 流水线 -> 样本队列 (t, seal, conf)。

    默认使用 MediaPipeCameraSource；传入 source 可改用回放等任意 LandmarkSource。
    record_path 非空时同步录制 .jsonl。
    """

    def __init__(self, index=0, source=None, profile=None, record_path=None, smooth=True):
        super().__init__(daemon=True)
        self.index = index
        self.source = source
        self.profile = profile
        self.record_path = record_path
        self.smooth = smooth
        self.samples = queue.Queue(maxsize=256)
        self.status = "starting"
        self.message = ""
        self.last_seal = None
        self.last_conf = 0.0
        self.last_features = {}
        self.hand_count = 0
        self.fps = 0.0
        self.preview = None
        self.preview_lock = threading.Lock()
        self._halt = threading.Event()

    def stop(self):
        self._halt.set()

    def _fail(self, msg):
        self.status = "error"
        self.message = msg
        print(f"[camera] {msg}")

    def run(self):
        src = self.source
        try:
            if src is None:
                src = MediaPipeCameraSource(self.index)
            if self.record_path:
                src = RecordingSource(src, self.record_path)
            src.open()
        except Exception as e:
            return self._fail(f"{type(e).__name__}: {e}")

        profile = self.profile if self.profile is not None else load_profile()
        aspect = src.meta.get("aspect")
        if aspect and abs(aspect - profile.aspect) > 1e-3:
            profile = replace(profile, aspect=float(aspect))
        pipe = SealPipeline(profile, smooth=self.smooth)

        self.status = "ok"
        n, tick = 0, time.monotonic()
        try:
            while not self._halt.is_set():
                fr = src.read()
                if fr is None:
                    self.status = "ended"
                    break
                res = pipe.process(fr)
                self.last_seal, self.last_conf = res.seal, res.conf
                self.last_features = res.features
                self.hand_count = len(fr.hands)
                try:
                    self.samples.put_nowait((fr.t, res.seal, res.conf))
                except queue.Full:
                    pass
                self._publish_preview(fr, res)
                n += 1
                now = time.monotonic()
                if now - tick >= 1.0:
                    self.fps = n / (now - tick)
                    n, tick = 0, now
        except Exception as e:
            self._fail(f"{type(e).__name__}: {e}")
        finally:
            src.close()

    def _publish_preview(self, fr, res):
        img = draw_preview(fr.preview, fr.hands, res.primary)
        with self.preview_lock:
            self.preview = img

    def get_preview(self):
        with self.preview_lock:
            return self.preview
