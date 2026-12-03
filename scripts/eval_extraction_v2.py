"""S7-D05 (US-10): F1 trích kỹ năng lần 2 trên 100 JD = 50 JD cũ (tập dev, S2-D07) + 50 JD mới
lấy từ tin đang mở trên production (tập test giữ kín).

    uv run python scripts/eval_extraction_v2.py score [--name eval_extraction_s7d05] [--tier3]

Tập test:
  data/eval/f1_lan2/jd_test.jsonl         50 tin (mục Mô tả / Yêu cầu / Ưu tiên), gitignored
  tests/fixtures/jd_gold/skills_gold_test.csv  nhãn chuẩn: jd_id, tên kỹ năng, mức (KHÔNG có câu JD)
Nhãn tập test ghi bằng TÊN kỹ năng (không phải mã) và được commit TRƯỚC khi sửa từ điển: tên ngoài
từ điển hôm nay có thể thành kỹ năng có mã sau khi bổ sung alias, nhưng nhãn không đổi.

Thẻ máy tập test: `SkillLabeler.label_columns` theo từng mục, đúng đường crawl dùng trên production.
Thẻ máy tập dev: như S2-D07 (`label_text`, scripts/evaluate_extraction.py).
Đơn vị chấm: cặp (JD, kỹ năng) có mức required / preferred.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.evaluate_extraction import (  # noqa: E402
    CARD,
    NameResolver,
    _key,
    build_gold,
    gold_from_mentions,
    load_jds,
    machine_cards,
    macro_f1,
    read_bo_sot,
    score_sets,
)
from skillkit.levels.pipeline import SKILLS_YAML, SkillLabeler  # noqa: E402
from skillkit.taxonomy import load_taxonomy  # noqa: E402

TEST_JDS = ROOT / "data" / "eval" / "f1_lan2" / "jd_test.jsonl"
TEST_GOLD = ROOT / "tests" / "fixtures" / "jd_gold" / "skills_gold_test.csv"
ERRORS = ROOT / "data" / "eval" / "f1_lan2" / "errors_test.csv"
REPORTS = ROOT / "reports"
FAMILY = {
    1: "Backend",
    2: "Frontend",
    3: "Fullstack",
    4: "Mobile",
    5: "Data & AI",
    6: "DevOps & Cloud",
    7: "QA / Tester",
    8: "Product / BA / Khác",
}
RANK = {"required": 2, "preferred": 1}


def load_test_jds(path: Path = TEST_JDS) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8")]


def test_pred(labeler: SkillLabeler, jds: list[dict]) -> dict[tuple[str, str], str]:
    out = {}
    for jd in jds:
        for row in labeler.label_columns(jd["id"], jd["columns"]):
            if row.level in CARD:
                out[(jd["id"], row.skill_id)] = row.level
    return out


def test_gold(resolver: NameResolver, path: Path = TEST_GOLD) -> tuple[dict, dict]:
    """(jd, skill_id | new:<tên>) → mức cao nhất; kèm tên người gán ghi cho từng khóa."""
    gold, names = {}, {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sid, _ = resolver.resolve(r["ky_nang"])
            key = (r["jd_id"], sid or f"new:{_key(r['ky_nang'])}")
            if RANK[r["muc"]] > RANK.get(gold.get(key, ""), 0):
                gold[key] = r["muc"]
            names.setdefault(key, r["ky_nang"])
    return gold, names


def dev_sets(labeler: SkillLabeler, resolver: NameResolver) -> tuple[dict, dict]:
    jds = load_jds()
    pred = machine_cards(labeler, jds)
    gold, _, _ = build_gold(gold_from_mentions(), read_bo_sot(), resolver, pred)
    return pred, gold


def errors_of(pred: dict, gold: dict, names: dict) -> dict:
    fn = sorted(k for k in gold if k not in pred)
    fp = sorted(k for k in pred if k not in gold)
    return {
        "bo_sot_theo_nguyen_nhan": dict(
            Counter(
                "ngoai_tu_dien" if k[1].startswith("new:") else "co_trong_tu_dien_khong_bat_duoc"
                for k in fn
            )
        ),
        "ngoai_tu_dien_hay_gap": Counter(
            names.get(k, k[1][4:]) for k in fn if k[1].startswith("new:")
        ).most_common(40),
        "co_trong_tu_dien_ma_khong_bat": Counter(
            f"{names.get(k, k[1])} → {k[1]}" for k in fn if not k[1].startswith("new:")
        ).most_common(40),
        "the_sai": [list(k) for k in fp],
        "fn": fn,
    }


def cmd_score(args) -> int:
    labeler = SkillLabeler.default()
    if args.tier3:
        from ingestion.crawl import load_env_file
        from skillkit.llm.gateway import from_env

        load_env_file(("LLM_API_KEY",))
        labeler.tier3 = from_env(labeler.taxonomy, "batch")
        if labeler.tier3 is None:
            print("thiếu LLM_API_KEY")
            return 2
    tax = load_taxonomy(SKILLS_YAML)
    resolver = NameResolver(tax, labeler)
    jds = load_test_jds()
    t_pred = test_pred(labeler, jds)
    t_gold, names = test_gold(resolver)
    d_pred, d_gold = dev_sets(labeler, resolver)
    family_of = {jd["id"]: jd["family"] for jd in jds}
    source_of = {jd["id"]: jd["source"] for jd in jds}

    def part(ids_of: dict, value) -> dict:
        ids = {j for j, v in ids_of.items() if v == value}
        return score_sets(
            {k: v for k, v in t_pred.items() if k[0] in ids},
            {k: v for k, v in t_gold.items() if k[0] in ids},
        )["skill"]

    both_pred = {**d_pred, **t_pred}
    both_gold = {**d_gold, **t_gold}
    err = errors_of(t_pred, t_gold, names)
    report = {
        "model_version": labeler.model_version,
        "tier3": bool(args.tier3),
        "dev_50": {
            "micro": score_sets(d_pred, d_gold),
            "macro_f1_theo_jd": macro_f1(d_pred, d_gold, [j["id"] for j in load_jds()]),
        },
        "test_50": {
            "micro": score_sets(t_pred, t_gold),
            "macro_f1_theo_jd": macro_f1(t_pred, t_gold, [j["id"] for j in jds]),
            "the_may": len(t_pred),
            "the_chuan": len(t_gold),
        },
        "gop_100": {"micro": score_sets(both_pred, both_gold)},
        "test_theo_nhom_nghe": {
            FAMILY[f]: part(family_of, f) for f in sorted(set(family_of.values()))
        },
        "test_theo_nguon": {s: part(source_of, s) for s in sorted(set(source_of.values()))},
        "loi_test": {k: v for k, v in err.items() if k != "fn"},
    }
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"{args.name}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    ERRORS.parent.mkdir(parents=True, exist_ok=True)
    with ERRORS.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["loai", "jd_id", "skill", "ten", "may", "chuan"])
        for k in err["fn"]:
            w.writerow(["bo_sot", k[0], k[1], names.get(k, ""), "", t_gold[k]])
        for k in err["the_sai"]:
            w.writerow(["the_sai", k[0], k[1], "", t_pred[tuple(k)], ""])
    print(f"model_version: {labeler.model_version} · Tầng 3: {'bật' if args.tier3 else 'tắt'}")
    for name in ("dev_50", "test_50", "gop_100"):
        s = report[name]["micro"]["skill"]
        print(
            f"  {name:<8} P {s['precision']}  R {s['recall']}  F1 {s['f1']}  "
            f"(đúng {s['tp']} · máy {s['pred']} · chuẩn {s['gold']})"
        )
    print(f"  bỏ sót tập test: {err['bo_sot_theo_nguyen_nhan']}")
    print(f"→ {out}\n→ {ERRORS}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["score"])
    ap.add_argument("--name", default="eval_extraction_s7d05")
    ap.add_argument("--tier3", action="store_true", help="bật Tầng 3 (Gemini, chế độ batch)")
    args = ap.parse_args(argv)
    return cmd_score(args)


if __name__ == "__main__":
    sys.exit(main())
