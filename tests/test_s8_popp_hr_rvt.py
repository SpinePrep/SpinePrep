"""S8 heart-rate and RVT regressors: popp's real file names and two-column format.

Up to 26.1.0 S8 looked for popp.hr / popp.rvt, but FSL 6 popp writes popp_hr.txt and
popp_rvt.txt (time in s, value), so the two columns were silently missing from every run
(found in the 26.1.0 clean-room output, which had popp_hr.txt on disk and no heart_rate column).
"""
from __future__ import annotations

import numpy as np

from spineprep.steps.s8.process import _popp_slow_files, _read_popp_slow_regressor


def test_finds_fsl6_popp_names(tmp_path):
    (tmp_path / "popp_hr.txt").write_text("0.5 60\n")
    (tmp_path / "popp_rvt.txt").write_text("0.5 1e-6\n")
    hr, rvt = _popp_slow_files(tmp_path / "popp")
    assert hr.exists() and hr.name == "popp_hr.txt"
    assert rvt.exists() and rvt.name == "popp_rvt.txt"


def test_dotted_names_still_accepted(tmp_path):
    (tmp_path / "popp.hr").write_text("0.5 60\n")
    hr, _ = _popp_slow_files(tmp_path / "popp")
    assert hr.name == "popp.hr"


def test_time_value_pairs_interpolated_at_volume_mid_times(tmp_path):
    # one row per beat: heart rate ramps 60 -> 120 bpm over 0..10 s
    t = np.linspace(0.0, 10.0, 11)
    np.savetxt(tmp_path / "popp_hr.txt", np.c_[t, 60 + 6 * t])
    out = _read_popp_slow_regressor(tmp_path / "popp_hr.txt", 100.0, 2.0, 5)
    # volume mid-times 1, 3, 5, 7, 9 s
    assert out.dtype == np.float32 and out.shape == (5,)
    assert np.allclose(out, [66, 78, 90, 102, 114])


def test_beyond_last_beat_holds_edge_value(tmp_path):
    np.savetxt(tmp_path / "popp_hr.txt", np.c_[[0.0, 2.0], [60.0, 70.0]])
    out = _read_popp_slow_regressor(tmp_path / "popp_hr.txt", 100.0, 2.0, 4)
    assert out[-1] == 70.0
