"""Check both sources of the P3 counts without the private mapping or the release ZIPs."""
from collections import Counter
import unittest

from tools.simulation.a3.reconcile import BASE, RECHECK, REVIEW, expected_summary, recheck_summary, review_notes
from tools.simulation.a3.verify_rest import load


class P3Comparison(unittest.TestCase):
    def test_author_recheck_preserves_all_initial_judgments(self):
        initial = load(BASE / "reconciled-1217.json")
        updated = load(BASE / "rechecked-1217.json")
        self.assertEqual((updated["initial_review"], updated["review"]), (REVIEW, RECHECK))
        self.assertEqual(updated["initial_counts"], initial["expected_hold"]["body_counts"])
        self.assertEqual(updated["reviewed_counts"], {"持有": 28, "未持有": 11, "不确定": 6})
        self.assertEqual(updated["changed"], ["W008", "W020", "W022"])
        self.assertEqual(updated["denominator"], 45)
        self.assertEqual(len(updated["planned_release"]), 7)
        self.assertEqual(Counter(updated["reviewed"].values()), updated["reviewed_counts"])
        lines = ["### 逐窗复算"]
        for row in initial["p3"]:
            code, first = row["window"], row["first"]
            action = "计划松手" if row["planned_release"] else "应当持有"
            final = updated["reviewed"].get(code, "单列")
            if code in updated["changed"]:
                self.assertEqual((first, final), ("持有", "不确定"))
            else:
                self.assertEqual(final, "单列" if row["planned_release"] else first)
            lines.append(f"| [{code}](#{code.lower()}) | {action} | {first} | {final} |")
        self.assertEqual(recheck_summary("\n".join(lines), initial),
                         {k:v for k,v in updated.items() if k != "review_sha256"})
        for bad in (lines[:-1], lines+[lines[1]], [s.replace("应当持有", "计划松手") for s in lines]):
            with self.assertRaises(ValueError):
                recheck_summary("\n".join(bad), initial)

    def test_published_counts_keep_body_and_closing_notes_separate(self):
        data = load(BASE / "reconciled-1217.json")
        self.assertEqual(data["review"], REVIEW)
        self.assertIn(REVIEW[:7], data["first_source"])
        rows = data["p3"]
        self.assertEqual(len(rows), 52)
        self.assertEqual(data["first_counts"], Counter(r["first"] for r in rows))
        self.assertEqual(sum(r["planned_release"] for r in rows), 7)
        summary = expected_summary(rows)
        self.assertEqual(data["expected_hold"], summary)
        self.assertEqual(summary["denominator"], 45)
        self.assertEqual(summary["body_counts"], {"持有": 31, "未持有": 11, "不确定": 3})
        self.assertEqual(summary["closing_uncertain"],
                         ["W008", "W020", "W022", "W026", "W029", "W041"])
        changed = summary["body_held_closing_uncertain"]
        self.assertEqual(changed, ["W008", "W020", "W022"])
        self.assertEqual({r["window"]: r["obscured"] for r in rows if r["window"] in changed},
                         {"W008": "无", "W020": "无", "W022": "1–8"})

    def test_notes_require_a_unique_row_in_the_closing_table(self):
        row = "| [W008](#w008) | abc | 应当持有 | 0.0007 | 不确定，衣层挡住了接触点。 |\n"
        document = row + "\n## 核对记录\n" + row
        self.assertEqual(review_notes(document), {"W008": ("abc", False, "不确定，衣层挡住了接触点。")})
        with self.assertRaisesRegex(ValueError, "invalid cross-check W008"):
            review_notes(document + row)
        with self.assertRaisesRegex(ValueError, "missing P3"):
            review_notes(row)

    def test_planned_release_excluded_from_both_sources(self):
        rows = [dict(window="W003", first="持有", closing_note="不确定", planned_release=True),
                dict(window="W008", first="持有", closing_note="不确定", planned_release=False)]
        summary = expected_summary(rows)
        self.assertEqual(summary["body_counts"], {"持有": 1})
        self.assertEqual(summary["closing_uncertain"], ["W008"])
        self.assertEqual(rows[1]["first"], "持有")
