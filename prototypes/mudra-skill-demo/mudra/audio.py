"""程序化音效：十印五声音阶编钟、青铜钟、剑翼破空、护盾吸收、破防裂响、Boss 警钟、十印终章。

合成函数（synth_*）与 pygame.mixer 解耦，无声卡/无头环境下 Audio 静默降级，合成函数仍可单独调用。
"""

import array
import math
import random

RATE = 22050
PENTA = (0, 2, 4, 7, 9)
BASE = 261.63
TAU = math.tau

_BELL = ((1.0, 1.0, 5.0), (2.0, 0.55, 7.5), (2.76, 0.38, 9.0), (4.07, 0.22, 12.0), (5.4, 0.12, 16.0))
_BRONZE = ((0.5, 0.7, 2.2), (1.0, 1.0, 2.6), (1.19, 0.6, 3.2), (1.56, 0.5, 3.8), (2.0, 0.45, 4.5), (2.51, 0.3, 5.5), (3.2, 0.22, 7.0))
_GONG = ((1.0, 1.0, 1.1), (1.47, 0.6, 1.5), (2.09, 0.5, 1.9), (2.57, 0.38, 2.4), (3.31, 0.26, 3.2), (4.12, 0.16, 4.5))


def _freq(i):
    octave, step = divmod(i, len(PENTA))
    return BASE * 2 ** ((PENTA[step] + 12 * octave) / 12)


def _buf(dur):
    return [0.0] * int(RATE * dur)


def _partials(buf, start, freq, dur, amp, parts, attack=0.004, bend=0.0):
    """叠加一组 (比率, 幅度, 衰减) 的泛音；bend 为起音时的音高下滑比例。"""
    n0 = int(start * RATE)
    n = min(int(dur * RATE), len(buf) - n0)
    if n <= 0:
        return
    exp, sin = math.exp, math.sin
    att = max(1, int(attack * RATE))
    for ratio, a, dec in parts:
        f = freq * ratio
        if f > RATE * 0.45:
            continue
        w = TAU * f / RATE
        ph = 0.0
        for i in range(n):
            t = i / RATE
            g = exp(-dec * t) * a * amp
            if i < att:
                g *= i / att
            if bend:
                ph += w * (1.0 + bend * exp(-30.0 * t))
            else:
                ph = w * i
            buf[n0 + i] += g * sin(ph)


def _noise(buf, start, dur, amp, decay, lp_start=1.0, lp_end=1.0, seed=7, attack=0.002):
    """带可扫频一阶低通的噪声。lp 系数 0..1，越大越亮。"""
    rnd = random.Random(seed)
    n0 = int(start * RATE)
    n = min(int(dur * RATE), len(buf) - n0)
    if n <= 0:
        return
    exp = math.exp
    att = max(1, int(attack * RATE))
    y = 0.0
    for i in range(n):
        k = lp_start + (lp_end - lp_start) * (i / n)
        y += k * (rnd.uniform(-1, 1) - y)
        g = exp(-decay * i / RATE) * amp
        if i < att:
            g *= i / att
        buf[n0 + i] += y * g


def _finish(buf, peak=0.85, fade=0.02):
    m = max(1e-6, max(abs(v) for v in buf))
    scale = peak / m if m > peak else 1.0
    nf = int(fade * RATE)
    out = array.array("h")
    n = len(buf)
    for i, v in enumerate(buf):
        if i > n - nf:
            v *= (n - i) / nf
        out.append(int(max(-1.0, min(1.0, v * scale)) * 32000))
    return out


def synth_seal(index):
    """第 index (1..10) 印：五声音阶逐级升高的编钟，层次随印数加厚。"""
    index = max(1, min(10, index))
    f = _freq(index - 1)
    buf = _buf(0.55)
    _partials(buf, 0.0, f, 0.55, 0.42, _BELL)
    if index >= 6:
        _partials(buf, 0.012, f * 1.5, 0.45, 0.14, _BELL)
    if index == 10:
        _partials(buf, 0.0, f * 0.5, 0.55, 0.2, _BELL)
    return _finish(buf, 0.7)


def synth_checkpoint():
    """青铜钟：低频嗡鸣与长尾共鸣。"""
    buf = _buf(1.5)
    _partials(buf, 0.0, 130.8, 1.5, 0.4, _BRONZE, attack=0.006)
    _noise(buf, 0.0, 0.05, 0.25, 60.0, 0.5, 0.2, seed=3)
    return _finish(buf, 0.8)


def synth_fail():
    buf = _buf(0.3)
    _partials(buf, 0.0, 110.0, 0.3, 0.4, ((1.0, 1.0, 10.0), (1.5, 0.5, 12.0)), bend=-0.3)
    _noise(buf, 0.0, 0.25, 0.35, 12.0, 0.3, 0.1, seed=5)
    return _finish(buf, 0.6)


def synth_cast(power):
    f = 196.0 * (1 + power)
    buf = _buf(0.9)
    _partials(buf, 0.0, f, 0.9, 0.3, ((1.0, 1.0, 3.0), (2.0, 0.4, 3.5), (3.0, 0.2, 5.0)))
    _noise(buf, 0.0, 0.4, 0.2, 5.0, 0.15, 0.6, seed=11)
    return _finish(buf, 0.7)


def synth_basic_attack():
    """剑翼破空：扫频噪声加一缕金属高鸣。"""
    buf = _buf(0.32)
    _noise(buf, 0.0, 0.3, 0.7, 9.0, 0.08, 0.7, seed=21, attack=0.03)
    _partials(buf, 0.0, 1400.0, 0.25, 0.1, ((1.0, 1.0, 14.0), (1.5, 0.4, 18.0)), bend=0.4)
    _partials(buf, 0.04, 2100.0, 0.2, 0.06, ((1.0, 1.0, 20.0),))
    return _finish(buf, 0.65)


def synth_shield_absorb():
    """护盾吸收：清亮玻璃钟与短促低沉回弹。"""
    buf = _buf(0.6)
    _partials(buf, 0.0, 987.8, 0.6, 0.3, _BELL)
    _partials(buf, 0.03, 1318.5, 0.5, 0.18, _BELL)
    _partials(buf, 0.0, 120.0, 0.18, 0.35, ((1.0, 1.0, 20.0),), bend=-0.4)
    return _finish(buf, 0.65)


def synth_stagger_break():
    """破防裂响：碎裂噪声、下坠重击、碎片高频闪。"""
    buf = _buf(0.75)
    _noise(buf, 0.0, 0.12, 0.9, 30.0, 1.0, 0.6, seed=31, attack=0.0005)
    _partials(buf, 0.0, 170.0, 0.5, 0.7, ((1.0, 1.0, 9.0), (2.0, 0.3, 14.0)), bend=-0.65)
    _noise(buf, 0.05, 0.45, 0.35, 8.0, 0.9, 0.25, seed=32)
    for k, f in enumerate((2637.0, 3136.0, 3951.0)):
        _partials(buf, 0.02 + 0.045 * k, f, 0.25, 0.08, ((1.0, 1.0, 18.0),))
    return _finish(buf, 0.85)


def synth_boss_warning():
    """Boss 警钟：沉重的铜锣，起音微降。"""
    buf = _buf(1.9)
    _partials(buf, 0.0, 98.0, 1.9, 0.38, _GONG, attack=0.012, bend=0.08)
    _noise(buf, 0.0, 0.08, 0.25, 40.0, 0.35, 0.15, seed=41)
    return _finish(buf, 0.8)


def synth_finale():
    """十印终章：升阶编钟琶音、满编钟和弦，叠加滚雷与剑鸣。"""
    dur = 2.7
    buf = _buf(dur)
    for i in range(10):
        _partials(buf, i * 0.045, _freq(i + 5), 0.5, 0.12, ((1.0, 1.0, 7.0), (2.76, 0.3, 11.0)))
    t0 = 0.46
    for deg in (0, 2, 4, 7, 9):
        f = _freq(deg + 5)
        _partials(buf, t0, f, dur - t0, 0.16, _BELL[:3], bend=0.0)
    _partials(buf, t0, _freq(0) * 0.5, dur - t0, 0.3, _BRONZE[:4], attack=0.01)
    _noise(buf, t0, 1.8, 0.55, 1.6, 0.03, 0.01, seed=51, attack=0.04)
    _noise(buf, t0, 0.09, 0.8, 35.0, 1.0, 0.5, seed=52, attack=0.0004)
    _partials(buf, t0 + 0.02, 2349.0, 1.6, 0.07, ((1.0, 1.0, 2.2), (1.007, 0.8, 2.4), (2.01, 0.3, 3.5)))
    return _finish(buf, 0.9)


class Audio:
    def __init__(self):
        self.ok = False
        self.cache = {}
        self.pygame = None
        try:
            import pygame

            self.pygame = pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=RATE, size=-16, channels=1)
            self.ok = True
        except Exception:
            self.ok = False

    def _sound(self, key, make):
        snd = self.cache.get(key)
        if snd is None:
            snd = self.pygame.mixer.Sound(buffer=make().tobytes())
            self.cache[key] = snd
        return snd

    def _play(self, key, make, vol=1.0):
        if not self.ok:
            return
        try:
            snd = self._sound(key, make)
            snd.set_volume(vol)
            snd.play()
        except Exception:
            pass

    def warm(self):
        """预合成全部音效，避免首次触发时卡顿。"""
        if not self.ok:
            return
        try:
            for i in range(1, 11):
                self._sound(("seal", i), lambda i=i: synth_seal(i))
            self._sound("checkpoint", synth_checkpoint)
            self._sound("fail", synth_fail)
            self._sound("attack", synth_basic_attack)
            self._sound("absorb", synth_shield_absorb)
            self._sound("stagger", synth_stagger_break)
            self._sound("warning", synth_boss_warning)
            self._sound("finale", synth_finale)
        except Exception:
            pass

    def seal(self, index):
        self._play(("seal", max(1, min(10, index))), lambda: synth_seal(index), 0.8)

    def checkpoint(self):
        self._play("checkpoint", synth_checkpoint, 0.9)

    def fail(self):
        self._play("fail", synth_fail, 0.7)

    def cast(self, power):
        if power >= 1.0:
            self.finale()
        else:
            q = round(power, 1)
            self._play(("cast", q), lambda: synth_cast(q), 0.8)

    def basic_attack(self):
        self._play("attack", synth_basic_attack, 0.7)

    def shield_absorb(self):
        self._play("absorb", synth_shield_absorb, 0.8)

    def stagger_break(self):
        self._play("stagger", synth_stagger_break, 1.0)

    def boss_warning(self):
        self._play("warning", synth_boss_warning, 1.0)

    def finale(self):
        self._play("finale", synth_finale, 1.0)
