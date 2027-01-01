"""Offline checks for the fixed three-batch experiment and rejected garment."""
import csv
import unittest

from tools.simulation.a3.batch_line import placement
from tools.simulation.a3.verify_seed30 import DATA, check_rows, load, verify


class Seed30Test(unittest.TestCase):
    def setUp(self):
        self.plan = load(DATA / "plan.json")["items"]
        with (DATA / "items.csv").open(encoding="utf-8-sig", newline="") as f:
            self.rows = list(csv.DictReader(f))

    def test_final_three_batches(self):
        self.assertEqual(verify(), 29)
        self.assertEqual([r["总序号"] for r in self.rows if r["质检"] == "FAIL"], ["1"])
        self.assertTrue(all(r["送达"] == "是" for r in self.rows[6:]))

    def test_indices_do_not_wrap(self):
        for group, piece in ((0, 1), (4, 1), (1, 0), (1, 11)):
            with self.assertRaises(ValueError):
                placement(group, piece)

    def test_duplicate_seed_wrong_pose_or_unconfirmed_stop(self):
        for key, value in (("种子", self.rows[1]["种子"]), ("回读横向_mm", "0"), ("停稳", "STOPPING")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_rows([{**self.rows[0], key: value}] + self.rows[1:], self.plan)

    def test_reject_cannot_count_as_delivery(self):
        self.rows[0].update(送达="是", 移出记录="否")
        with self.assertRaisesRegex(ValueError, "disposition"):
            check_rows(self.rows, self.plan)
        self.rows[0]["质检"] = "PASS"
        with self.assertRaisesRegex(ValueError, "over-limit"):
            check_rows(self.rows, self.plan)
