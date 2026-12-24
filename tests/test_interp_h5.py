"""速度つきのキーフレーム（五次のエルミート）の補間。"""
import math

from talkscript import interp


def _num_vel(track, t, h=1e-5):
    return (interp.eval_track(track, t + h) - interp.eval_track(track, t - h)) / (2 * h)


def test_two_element_tracks_are_unchanged_smooth():
    tr = [[0.0, 0.0], [0.5, 20.0], [1.2, -5.0]]
    assert interp.eval_track(tr, 0.25) == 10.0
    assert interp.segment_peaks(tr)[0][4:] == (60.0, 480.0)


def test_velocity_points_pass_through_without_stopping():
    tr = [[0.0, 0.0], [1.0, 30.0, 40.0], [1.6, 50.0, 0.0], [2.5, 10.0]]
    assert math.isclose(interp.eval_track(tr, 1.0), 30.0)
    assert math.isclose(interp.eval_track_vel(tr, 1.0 - 1e-7), 40.0, rel_tol=1e-4)
    assert math.isclose(interp.eval_track_vel(tr, 1.0 + 1e-7), 40.0, rel_tol=1e-4)
    for t in (0.3, 0.9, 1.2, 1.55, 2.0):
        assert math.isclose(interp.eval_track_vel(tr, t), _num_vel(tr, t), rel_tol=1e-5, abs_tol=1e-5)


def test_zero_velocity_is_minimum_jerk():
    pk_v, pk_a = interp.track_peaks([[0.0, 0.0, 0.0], [1.0, 10.0, 0.0]])
    assert math.isclose(pk_v, 18.75, rel_tol=1e-3)            # 1.875 Δ/T
    assert math.isclose(pk_a, 57.735, rel_tol=1e-2)           # 10/√3 Δ/T²


def test_overshoot_inside_segment_is_a_range_violation():
    bad = interp.limit_violations([[0.0, 0.0], [1.0, 30.0, 200.0], [1.3, 30.0]], lo=-90, hi=40)
    assert any(b["kind"] == "range" and b["value"] > 40 for b in bad)


def test_nonfinite_is_rejected():
    bad = interp.limit_violations([[0.0, float("nan")], [1.0, 3.0]])
    assert bad and bad[0]["kind"] == "nonfinite"


def test_accepted_names():
    assert interp.INTERP in interp.ACCEPTED and "smooth" in interp.ACCEPTED
