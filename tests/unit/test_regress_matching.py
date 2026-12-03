"""scripts/regress_matching.py: luật PASS/FAIL so với mốc v2."""

from scripts.regress_matching import ROOT, TOL_F1, UNIT_TESTS, judge


def test_drop_within_tolerance_passes():
    assert judge("f1", "F1 test", 0.821, 0.821 - TOL_F1, TOL_F1).ok
    assert judge("f1", "F1 test", 0.821, 0.85, TOL_F1).ok  # tăng là PASS


def test_drop_beyond_tolerance_fails():
    assert not judge("f1", "F1 test", 0.821, 0.821 - TOL_F1 - 0.001, TOL_F1).ok


def test_unit_list_points_to_real_files():
    present = [f for f in UNIT_TESTS if (ROOT / f).exists()]
    assert len(present) >= len(UNIT_TESTS) - 1  # test_matcher_fast_paths.py vào main cùng #771
