"""補間と上限の計算。

PC（組み立て・検査）と Pi（talkscript-agent の受け取り時の検査と再生）で同じものを使う。
Pi でも動くように、標準ライブラリだけで書く（Python 3.10 以上）。

軌道は関節ごとの点の列。点は [秒, 度] か [秒, 度, 速度 °/s]（時刻の昇順）。隣り合う点の間（区間）は:
  - 両端とも速度を持たない（2 要素）区間: `smooth`。θ(s) = θ0 + Δθ(3s² − 2s³)、s = (t − t0) / T（両端で速度 0）。
    最大の角速度は 1.5|Δθ|/T、最大の角加速度は 6|Δθ|/T²（s = 1/2 と s = 0, 1 で生じる）。
  - どちらかの端が速度を持つ（3 要素）区間: 五次のエルミート曲線。両端の角度と速度を合わせ、両端の角加速度を 0 にする
    （速度を持たない端は速度 0）。キーフレームを止まらずに通り抜けられ、通り抜ける点で角加速度も連続（0）になる。
    両端の速度が 0 なら最小ジャークの軌道（10s³ − 15s⁴ + 6s⁵。最大の角速度 1.875|Δθ|/T、最大の角加速度 5.77|Δθ|/T²）。
    速度があると区間の中で両端の角度の外へ出ることがあるので、範囲・速度・角加速度は区間の中を細かく調べて求める。
2 要素だけの軌道は、以前の版（補間 `smooth`）とまったく同じ動きになる。
"""
from __future__ import annotations

import bisect
import math

INTERP = "smooth_h5"                 # 軌道ファイルに書く補間の名前（速度つきの点を含みうる）
ACCEPTED = ("smooth", "smooth_h5")   # 受け取る側（agent）が扱える名前。smooth は 2 要素の点だけの以前の形
_N_SCAN = 64                         # 五次の区間の中の最大値を求めるときの分割数


def _seg(track, t):
    """t を含む区間の添字 k（track[k] ≤ t < track[k+1]）。範囲外は -1 か len-1。"""
    times = [p[0] for p in track]
    return bisect.bisect_right(times, t) - 1


def _vel(p) -> float | None:
    return float(p[2]) if len(p) > 2 and p[2] is not None else None


def _segment(p0, p1):
    """区間の式の係数。戻り値 (種類, t0, T, 係数)。smooth: (a, Δ)、quintic: (a, b, Tv0, Tv1)。"""
    t0, a = p0[0], float(p0[1])
    t1, b = p1[0], float(p1[1])
    T = t1 - t0
    v0, v1 = _vel(p0), _vel(p1)
    if v0 is None and v1 is None:
        return "smooth", t0, T, (a, b - a)
    return "quintic", t0, T, (a, b, T * (v0 or 0.0), T * (v1 or 0.0))


def _eval(seg, t, order=0):
    """区間の式の、時刻 t での角度（order=0）・角速度（1）・角加速度（2）。"""
    kind, t0, T, c = seg          # T > 0 のときだけ呼ぶ
    s = (t - t0) / T
    if kind == "smooth":
        a, d = c
        if order == 0:
            return a + d * (3 * s * s - 2 * s ** 3)
        if order == 1:
            return d * (6 * s - 6 * s * s) / T
        return d * (6 - 12 * s) / (T * T)
    a, b, m0, m1 = c
    s2, s3, s4, s5 = s * s, s ** 3, s ** 4, s ** 5
    if order == 0:
        h0 = 1 - 10 * s3 + 15 * s4 - 6 * s5
        h1 = 10 * s3 - 15 * s4 + 6 * s5
        h2 = s - 6 * s3 + 8 * s4 - 3 * s5
        h3 = -4 * s3 + 7 * s4 - 3 * s5
        return a * h0 + b * h1 + m0 * h2 + m1 * h3
    if order == 1:
        d1 = -30 * s2 + 60 * s3 - 30 * s4            # h0' （h1' = −h0'）
        return ((a - b) * d1 + m0 * (1 - 18 * s2 + 32 * s3 - 15 * s4) + m1 * (-12 * s2 + 28 * s3 - 15 * s4)) / T
    d2 = -60 * s + 180 * s2 - 120 * s3                # h0''（h1'' = −h0''）
    return ((a - b) * d2 + m0 * (-36 * s + 96 * s2 - 60 * s3) + m1 * (-24 * s + 84 * s2 - 60 * s3)) / (T * T)


def eval_track(track, t: float) -> float:
    """時刻 t の角度。最初の点より前は最初の角度、最後の点より後は最後の角度を保つ。"""
    if not track:
        raise ValueError("空の軌道")
    if t <= track[0][0]:
        return float(track[0][1])
    if t >= track[-1][0]:
        return float(track[-1][1])
    k = _seg(track, t)
    if track[k + 1][0] - track[k][0] <= 0:
        return float(track[k + 1][1])
    return _eval(_segment(track[k], track[k + 1]), t)


def eval_track_vel(track, t: float) -> float:
    """時刻 t の角速度 [度/秒]。"""
    if not track or t <= track[0][0] or t >= track[-1][0]:
        return 0.0
    k = _seg(track, t)
    if track[k + 1][0] - track[k][0] <= 0:
        return 0.0
    return _eval(_segment(track[k], track[k + 1]), t, 1)


def eval_tracks(tracks: dict, t: float) -> dict:
    return {j: eval_track(tr, t) for j, tr in tracks.items()}


def _quintic_extrema(seg):
    """五次の区間の (最小角度, 最大角度, 最大|角速度|, 最大|角加速度|)。区間を _N_SCAN に分けて調べる。"""
    _, t0, T, _ = seg
    lo = hi = None
    vm = am = 0.0
    for i in range(_N_SCAN + 1):
        t = t0 + T * i / _N_SCAN
        x = _eval(seg, t)
        lo = x if lo is None else min(lo, x)
        hi = x if hi is None else max(hi, x)
        vm = max(vm, abs(_eval(seg, t, 1)))
        am = max(am, abs(_eval(seg, t, 2)))
    return lo, hi, vm, am


def segment_peaks(track):
    """区間ごとの (t0, t1, 角度0, 角度1, 最大角速度 [度/s], 最大角加速度 [度/s²])。T = 0 で角度が違えば inf。"""
    out = []
    for p0, p1 in zip(track, track[1:]):
        t0, a, t1, b = p0[0], p0[1], p1[0], p1[1]
        d = abs(b - a)
        T = t1 - t0
        seg = _segment(p0, p1)
        if T <= 0:
            v = acc = (math.inf if d else 0.0)
        elif seg[0] == "smooth":
            v, acc = (1.5 * d / T, 6.0 * d / (T * T)) if d else (0.0, 0.0)
        else:
            _, _, v, acc = _quintic_extrema(seg)
        out.append((t0, t1, a, b, v, acc))
    return out


def track_peaks(track) -> tuple[float, float]:
    segs = segment_peaks(track)
    if not segs:
        return 0.0, 0.0
    return max(s[4] for s in segs), max(s[5] for s in segs)


def limit_violations(track, *, lo=None, hi=None, vmax=None, amax=None):
    """上限を超えた箇所の一覧（文字列でなく dict）。smooth の区間は両端の角度を超えないので点だけ、
    五次の区間は区間の中の最小・最大の角度も見る。有限でない数（NaN・inf）は先に止める（NaN との比較は常に偽のため）。"""
    bad = [{"kind": "nonfinite", "t": p[0], "value": p[1], "limit": "有限な数"}
           for p in track if not all(math.isfinite(float(x)) for x in p if x is not None)]
    if bad:
        return bad
    for p in track:
        t, d = p[0], p[1]
        if (lo is not None and d < lo) or (hi is not None and d > hi):
            bad.append({"kind": "range", "t": t, "value": d, "limit": [lo, hi]})
    for p0, p1 in zip(track, track[1:]):
        seg = _segment(p0, p1)
        if seg[0] == "quintic" and p1[0] - p0[0] > 0:
            mn, mx, _, _ = _quintic_extrema(seg)
            if lo is not None and mn < lo - 1e-9:
                bad.append({"kind": "range", "t": p0[0], "t_end": p1[0], "value": mn, "limit": [lo, hi]})
            if hi is not None and mx > hi + 1e-9:
                bad.append({"kind": "range", "t": p0[0], "t_end": p1[0], "value": mx, "limit": [lo, hi]})
    for t0, t1, a, b, v, acc in segment_peaks(track):
        if vmax is not None and v > vmax:
            bad.append({"kind": "velocity", "t": t0, "t_end": t1, "value": v, "limit": vmax})
        if amax is not None and acc > amax:
            bad.append({"kind": "acceleration", "t": t0, "t_end": t1, "value": acc, "limit": amax})
    return bad


def sample_track(track, dt: float, t_end: float, t_start: float = 0.0):
    """t_start + dt, t_start + 2dt, …, t_end 以上の最初の点までの (時刻, 角度)。Sota 向けの変換で使う。"""
    n = max(1, math.ceil((t_end - t_start) / dt - 1e-9))
    return [(t_start + k * dt, eval_track(track, t_start + k * dt)) for k in range(1, n + 1)]


def move_track(a: dict, b: dict, duration_s: float, t0: float = 0.0) -> dict:
    """姿勢 a から b へ duration_s かけて移る軌道（休止姿勢への移動などに使う）。"""
    return {j: [[t0, a.get(j, b[j])], [t0 + duration_s, b[j]]] for j in b}
