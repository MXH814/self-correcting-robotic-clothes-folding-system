"""A mixed diagnostic export cannot contribute a single formally scored run."""
import unittest

from a3.core.pilot_audit import audit
from a3.core.study import pilot_draft, summarize


def fixture():
    schedule = [("A", 17, "normal", "fixed"), ("B", 17, "left_release", "fixed"),
                ("C", 17, "missing", "fixed")]
    schedule.extend((b["block_id"], b["seed"], b["condition"], m)
                    for b in pilot_draft()["blocks"] for m in b["order"])
    rows = []
    for index, (block, seed, condition, method) in enumerate(schedule):
        start = index * 100
        local = condition == "left_release" and method == "fixed"
        help_now = condition != "normal" and not local
        duration = 8 if local else 5
        windows = [{"phase": "hold", "reference": "HELD", "observable": "BLOCK"}]
        if local:
            windows.append({"phase": "verify", "reference": "HELD", "observable": "UNKNOWN"})
        rows.append({
            "trial_id": f"trial-{index}", "block_id": block, "seed": seed, "method": method,
            "condition": condition, "source": "simulation", "scope": "first_sleeve_diagnostic",
            "quality": "NOT_ASSESSED", "eligible": False, "start_wall_s": start,
            "ready": {"wall_s": start + 2, "sim_s": 2}, "end": {"wall_s": start + duration, "sim_s": 4},
            "reset_settle_s": 2, "wall_duration_s": duration, "sim_duration_s": 2,
            "outcome": "RECHECK_REQUIRES_REVIEW" if local else "HELP" if help_now else "SEGMENT_ONLY",
            "dispatch_count_at_check": 2, "dispatch_count": 2 if help_now else 3,
            "after_check": 0 if help_now else 1, "windows": windows,
        })
    return rows


class PilotAuditTests(unittest.TestCase):
    def test_actual_clock_order_excludes_demos_and_preserves_uncertainty(self):
        before = summarize("pilot")
        summary = audit(fixture()[::-1])
        self.assertEqual(summary["excluded_diagnostics"], ["trial-0", "trial-1", "trial-2"])
        cells = summary["cells"]["left_release"]
        self.assertEqual(cells["none"]["outcomes"], {"HELP": 3})
        self.assertEqual(cells["fixed"]["verify_reference"], {"HELD": 3})
        self.assertEqual(cells["fixed"]["verify_observable"], {"UNKNOWN": 3})
        self.assertEqual(summary["release_wall_median_gap_s"], 3)
        self.assertFalse(summary["evaluation_eligible"])
        self.assertEqual(summary["verified_pairs"], 0)
        for key in ("whole_task_success", "final_help_rate", "user_wait_s"):
            self.assertIsNone(summary[key])
        self.assertEqual(summarize("pilot"), before)

    def test_no_silent_exclusions_or_promotions(self):
        with self.assertRaises(ValueError):
            audit(fixture()[:-1])
        for key, value in (("trial_id", "trial-1"), ("block_id", "B"), ("method", "fixed"),
                           ("condition", "left_release"), ("seed", 41), ("eligible", 0),
                           ("quality", "PASS"), ("scope", "complete"), ("source", "synthetic"),
                           ("outcome", "COMPLETED"), ("windows", []), ("dispatch_count", True),
                           ("after_check", 8), ("sim_duration_s", float("inf")), ("reset_settle_s", 4),
                           ("wall_duration_s", 17)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rows = fixture()
                rows[3][key] = value
                audit(rows)

    def test_reject_unjustified_motion_overlap_and_missing_verification(self):
        rows = fixture()
        rows[6].update(dispatch_count=3, after_check=1)
        with self.assertRaisesRegex(ValueError, "dispatch after help"):
            audit(rows)
        rows = fixture()
        rows[5]["windows"].pop()
        with self.assertRaisesRegex(ValueError, "inconsistent verify"):
            audit(rows)
        rows = fixture()
        rows[3]["end"]["wall_s"] += 100
        rows[3]["wall_duration_s"] += 100
        with self.assertRaisesRegex(ValueError, "overlapping trials"):
            audit(rows)
