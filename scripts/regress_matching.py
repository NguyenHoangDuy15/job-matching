"""S8-D03 / S8-D04: kiểm hồi quy matching/AI trước khi mở PR sửa lỗi UAT.

    uv run python scripts/regress_matching.py         # F1 + Guard + unit test (offline, < 1 phút)
    uv run python scripts/regress_matching.py --db    # + nDCG@10 / P@10 (DB chỉ đọc + Workers AI)
    uv run python scripts/regress_matching.py --skip-unit

So từng chỉ số với mốc đã chốt trong docs/eval/final_numbers.json (báo cáo đánh giá cuối):
  f1      F1 gắn kỹ năng tập dev 50 JD và tập test giữ kín 50 JD     tụt quá TOL_F1   → FAIL
  guard   90 câu giải thích bị sửa có chủ ý, Guard phải bắt hết       thiếu 1 câu      → FAIL
  ndcg    nDCG@10 và P@10 hybrid trên nửa test 15 CV (--db)           tụt quá TOL_NDCG → FAIL
  unit    pytest các file test của matcher, ranking, gap, explain     1 test đỏ        → FAIL

Không ghi đè dữ liệu đánh giá chính thức: file trung gian nằm ở data/eval/regress/ (gitignored).
Mã thoát 0 = mọi mục PASS, 1 = có FAIL, 2 = thiếu dữ liệu để chạy.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

BASELINE = ROOT / "docs" / "eval" / "final_numbers.json"  # ranker-v1.3; trước 07/12: v2_numbers
OUT = ROOT / "data" / "eval" / "regress"
TOL_F1 = 0.005  # ~2–3 thẻ trên ~900 thẻ chuẩn: sửa alias có thể đổi vài thẻ, không hơn
TOL_NDCG = 0.01  # nDCG trên 15 CV dao động theo kho tin mở; KTC 95% rộng ±0,04
GUARD_TOTAL = 90
UNIT_TESTS = [
    "tests/unit/test_matcher.py",
    "tests/unit/test_matcher_fast_paths.py",
    "tests/unit/test_levels_cascade.py",
    "tests/unit/test_levels_rules.py",
    "tests/unit/test_bm25_keyword.py",
    "tests/unit/test_semantic_e.py",
    "tests/unit/test_components_m_x_h.py",
    "tests/unit/test_rank_fast.py",
    "tests/unit/test_rank_topn.py",
    "tests/unit/test_single_jd.py",
    "tests/unit/test_gap.py",
    "tests/unit/test_hr_topn.py",
    "tests/unit/test_jd_parse.py",
    "tests/unit/test_explain.py",
    "tests/unit/test_api_explain.py",
    "tests/unit/test_api_match.py",
    "tests/unit/test_cv_profile.py",
    "tests/unit/test_job_family.py",
    "tests/unit/test_seniority.py",
]


@dataclass
class Check:
    name: str
    metric: str
    baseline: float | None
    value: float | None
    tol: float
    ok: bool
    note: str = ""
    extra: dict = field(default_factory=dict)


def judge(name: str, metric: str, baseline: float, value: float, tol: float) -> Check:
    """Tăng hay giữ nguyên là PASS; chỉ FAIL khi tụt quá dung sai."""
    return Check(name, metric, baseline, round(value, 4), tol, value >= baseline - tol - 1e-9)


# ---- F1 -----------------------------------------------------------------------------------
def check_f1(base: dict) -> list[Check]:
    from scripts.eval_extraction_v2 import dev_sets, load_test_jds, test_gold, test_pred
    from scripts.evaluate_extraction import NameResolver, score_sets
    from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler
    from skillkit.taxonomy import load_taxonomy

    labeler = SkillLabeler.default()
    resolver = NameResolver(load_taxonomy(SKILLS_YAML), labeler)
    t = score_sets(test_pred(labeler, load_test_jds()), test_gold(resolver)[0])["skill"]
    d = score_sets(*dev_sets(labeler, resolver))["skill"]
    out = []
    for half, s in (("dev", d), ("test", t)):
        c = judge("f1", f"F1 {half}", base["f1"][half]["f1"], s["f1"], TOL_F1)
        c.extra = {k: s[k] for k in ("precision", "recall", "tp", "pred", "gold")}
        c.note = f"P {s['precision']} · R {s['recall']} · máy {s['pred']} · chuẩn {s['gold']}"
        out.append(c)
    return out


# ---- Guard --------------------------------------------------------------------------------
def check_guard() -> list[Check]:
    import scripts.eval_explain as ev

    for p in (ev.TABLES_JSON, ev.results_path()):
        if not p.exists():
            raise FileNotFoundError(p)
    ev.CONTROL_JSON = OUT / "control.json"  # không ghi đè file đối chứng của S7-D01
    try:
        rc = ev.cmd_control(argparse.Namespace())
    except AssertionError:
        # Lượt giải thích gốc (đã qua Guard lúc chạy) giờ bị Guard chặn: luật Guard đổi.
        return [Check("guard", "Guard bắt câu sửa", GUARD_TOTAL, None, 0, False,
                      "giải thích gốc bị Guard mới chặn: luật Guard đổi nghĩa")]  # fmt: skip
    res = json.loads(ev.CONTROL_JSON.read_text(encoding="utf-8"))
    caught, total = sum(res["caught"].values()), sum(res["total"].values())
    c = Check("guard", "Guard bắt câu sửa", GUARD_TOTAL, caught, 0,
              rc == 0 and caught == total == GUARD_TOTAL)  # fmt: skip
    c.note = f"{caught}/{total}"
    return [c]


# ---- nDCG ---------------------------------------------------------------------------------
def check_ndcg(base: dict) -> list[Check]:
    import scripts.eval_en06 as en

    # File trung gian sang data/eval/regress/: không ghi đè components.json / en06_report.json
    en.COMPONENTS_JSON = OUT / "components.json"
    en.REPORT_JSON = OUT / "en06_report.json"
    en.REPORT_SVG = OUT / "en06_4_he.svg"
    if en.cmd_components(argparse.Namespace()) != 0:
        return [Check("ndcg", "nDCG@10 hybrid test", None, None, 0, False, "components lỗi")]
    en.cmd_report(argparse.Namespace())
    rep = json.loads(en.REPORT_JSON.read_text(encoding="utf-8"))
    now, ref = rep["halves"]["test"]["hybrid"], base["ndcg"]["test"]["hybrid"]
    nd = judge("ndcg", "nDCG@10 hybrid test", ref["ndcg"], now["ndcg"], TOL_NDCG)
    nd.note = f"KTC {now['ndcg_ci']}"
    p = judge("ndcg", "P@10 hybrid test", ref["p"], now["p"], 2 * TOL_NDCG)
    meta = json.loads(en.COMPONENTS_JSON.read_text(encoding="utf-8"))["meta"]
    p.note = f"kho {meta['corpus_size']} tin · {meta['closed_jobs']} tin trong pool đã đóng"
    return [nd, p]


# ---- unit ---------------------------------------------------------------------------------
def check_unit() -> list[Check]:
    files = [f for f in UNIT_TESTS if (ROOT / f).exists()]
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *files],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    lines = r.stdout.strip().splitlines()
    tail = next((ln.strip("= ") for ln in reversed(lines) if " passed" in ln or " failed" in ln),
                lines[-1] if lines else "")  # fmt: skip
    c = Check("unit", f"pytest {len(files)} file", None, None, 0, r.returncode == 0, tail)
    if r.returncode != 0:
        print(r.stdout[-3000:])
    return [c]


# ---- chạy ---------------------------------------------------------------------------------
def fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:.3f}".replace(".", ",") if isinstance(v, float) else str(v)


def rel(p: Path) -> str:
    p = p.resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", action="store_true", help="đo cả nDCG@10 (đọc DB + Workers AI)")
    ap.add_argument("--skip-unit", action="store_true")
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    args = ap.parse_args(argv)
    base = json.loads(args.baseline.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)

    steps = [("f1", lambda: check_f1(base)), ("guard", check_guard)]
    if args.db:
        steps.append(("ndcg", lambda: check_ndcg(base)))
    if not args.skip_unit:
        steps.append(("unit", check_unit))
    checks: list[Check] = []
    for name, fn in steps:
        t0 = time.perf_counter()
        try:
            got = fn()
        except FileNotFoundError as e:
            print(f"[{name}] thiếu dữ liệu: {e}")
            return 2
        print(f"[{name}] {time.perf_counter() - t0:.1f} s")
        checks += got

    print(f"\nMốc: {rel(args.baseline)} (chốt {base.get('as_of')})")
    print(f"{'Chỉ số':<24}{'Mốc':>8}{'Bây giờ':>10}  Kết quả  Ghi chú")
    for c in checks:
        verdict = "PASS" if c.ok else "FAIL"
        print(f"{c.metric:<24}{fmt(c.baseline):>8}{fmt(c.value):>10}  {verdict:<7}  {c.note}")
    if not args.db:
        print("(chưa đo nDCG@10: thêm --db khi sửa xếp hạng hoặc trọng số)")
    ok = all(c.ok for c in checks)
    (OUT / "last.json").write_text(
        json.dumps({"ok": ok, "baseline": base.get("as_of"), "db": args.db,
                    "checks": [asdict(c) for c in checks]}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )  # fmt: skip
    print(f"\n{'PASS' if ok else 'FAIL'} → {rel(OUT / 'last.json')}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
