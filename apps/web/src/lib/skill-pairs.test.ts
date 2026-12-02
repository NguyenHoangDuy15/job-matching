// Chạy: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { liftText, pairSentence, topPairs, type SkillPairRow } from "./skill-pairs.ts";

const pair = (partner: string, lift: number, n_ab: number): SkillPairRow => ({
  period_start: "2026-12-01",
  skill_id: "python",
  skill: "Python",
  partner_id: partner.toLowerCase(),
  partner,
  n_ab,
  n_skill: 299,
  n_partner: n_ab,
  n_total: 1586,
  lift,
  share_given_skill: n_ab / 299,
});

test("top 5 theo lift; lift bằng nhau (chạm trần) thì nhiều tin chung trước — số thật của Python 01/12", () => {
  const rows = [
    pair("R", 5.304, 11),
    pair("FastAPI", 5.304, 16),
    pair("PyTorch", 5.304, 23),
    pair("TensorFlow", 5.304, 17),
    pair("Deep Learning", 4.925, 13),
    pair("MLOps", 4.925, 13),
    pair("Giao tiếp", 0.98, 140),
  ];
  assert.deepEqual(topPairs(rows).map((p) => p.partner), ["PyTorch", "TensorFlow", "FastAPI", "R", "Deep Learning"]);
  assert.equal(topPairs(rows, 2).length, 2);
  assert.deepEqual(topPairs([]), []);
});

test("lift và câu giải thích ra chữ", () => {
  assert.equal(liftText(5.304), "×5,3");
  assert.equal(liftText(6.25), "×6,3");
  assert.equal(liftText(1), "×1,0");
  assert.equal(pairSentence({ skill: "Python", partner: "PyTorch", share_given_skill: 23 / 299, n_ab: 23 }), "7,7% tin Python cũng yêu cầu PyTorch (23 tin)");
});
