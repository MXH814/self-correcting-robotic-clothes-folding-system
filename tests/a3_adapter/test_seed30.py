"""Offline checks for the fixed six-batch experiment and rejected garment."""
import csv
import unittest

from tools.simulation.a3.batch_line import placement
from tools.simulation.a3.verify_seed30 import DATA, check_rows, load, verify, verify_all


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
        for group, piece in ((0, 1), (7, 1), (1, 0), (1, 11)):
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
        self.rows[0].update(质检="PASS", 出料最大滑移_mm="30")
        with self.assertRaisesRegex(ValueError, "over-limit"):
            check_rows(self.rows, self.plan)


    def test_extended_receipts(self):
        with (DATA.with_name("seed60") / "items.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(verify_all(), (58, 57, 56))
        self.assertEqual(rows[52]["结果"], "合格送达，交接复核失败")
        self.assertEqual(rows[51]["质检"], "PASS")
        self.assertEqual(rows[51]["送达"], "否")
        self.assertGreater(float(rows[51]["出料最大滑移_mm"]), 35)
        rows[51].update(送达="是", 移出记录="否")
        with self.assertRaisesRegex(ValueError, "disposition"):
            check_rows(rows, load(DATA.with_name("seed60") / "plan.json")["items"], 60)
