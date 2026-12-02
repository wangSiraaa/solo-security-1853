from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from subtitle_studio import FontStudio  # noqa: E402
from subtitle_studio.labels import (  # noqa: E402
    Grid,
    LabelWorkshop,
    make_scan,
    recognize_scan,
    run_demo,
    rotation_collision,
    verify_case,
)
from subtitle_studio.labels.desk import ReceivingDesk  # noqa: E402


class ExhibitionLabelCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="exhibition-label-test-")
        cls.root = Path(cls.tmp.name) / "case"
        cls.report = run_demo(cls.root, verbose=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_demo_completes_all_acceptance_checks(self) -> None:
        self.assertTrue(self.report["ok"])
        self.assertGreaterEqual(self.report["check_count"], 40)
        self.assertTrue(all(check["ok"] for check in self.report["checks"]))

    def test_geometry_rotation_relation_detects_collision(self) -> None:
        base = Grid.from_rows(["#..", "#..", "##."])
        turned = base.rotate_q(1)
        relation = rotation_collision(base, turned)
        self.assertIsNotNone(relation)
        self.assertEqual(relation["a_to_b_angle"], 90)
        self.assertEqual(base.rotate_q(1), turned)
        # The approved L stamp has four distinct orientations.
        self.assertEqual(len({base.rotate_q(q).fingerprint() for q in range(4)}), 4)

    def test_normal_labels_are_unique_in_every_rotation(self) -> None:
        matrix_rows = self.report["cases"]["normal_all_rotation_discrimination"]
        self.assertEqual(len(matrix_rows), 8)
        for row in matrix_rows:
            self.assertEqual(row["decision"], "unique", row)
            self.assertEqual(row["selected_label_id"], row["label_id"], row)
            self.assertEqual(len(row["author_candidates"]), 1, row)

    def test_stamp_case_really_enters_cabinet(self) -> None:
        decision = self.report["cases"]["case_01_legal_rotation_with_stamp"]
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["recognition"]["route"], "direction_stamp_plus_full_grid")
        self.assertEqual(decision["recognition"]["orientation_q"], 1)
        self.assertEqual(decision["receipt"]["author"]["author_id"], "jia")
        slot_dir = self.root / decision["cabinet_dir"]
        for filename in ("intake-receipt.json", "label.credential.json", "label.svg"):
            self.assertTrue((slot_dir / filename).exists(), filename)

        desk = ReceivingDesk(self.root, LabelWorkshop(self.root))
        cabinet = desk.verify_cabinet("round-normal-modern")
        self.assertTrue(cabinet["ok"])
        self.assertEqual(len(cabinet["slots"]), 1)

    def test_unreadable_corner_stamp_uses_exhaustive_grid(self) -> None:
        decision = self.report["cases"]["case_03_corner_stamp_unreadable"]
        self.assertTrue(decision["accepted"])
        recognition = decision["recognition"]
        self.assertEqual(recognition["route"], "exhaustive_rotations")
        self.assertEqual(recognition["orientation_q"], 3)
        self.assertFalse(recognition["stamp_readable"])
        self.assertEqual(decision["screen"]["screen_id"], "SCR-OLD-CORNER-MASK")

    def test_version_switch_keeps_original_label_lineage(self) -> None:
        decision = self.report["cases"]["version_lineage_original_label"]
        self.assertTrue(decision["accepted"])
        receipt = decision["receipt"]
        self.assertEqual(receipt["label_id"], "LABEL-JIA-0001")
        self.assertEqual(receipt["plate"]["plate_id"], "PLATE-JIA-V1")
        self.assertEqual(receipt["plate"]["plate_version"], "v1")
        self.assertFalse(receipt["newly_issued_card"])

        workshop = LabelWorkshop(self.root)
        self.assertEqual(workshop.current_plate_by_author["jia"], "PLATE-JIA-V2")
        self.assertIn("PLATE-JIA-V1", workshop.plates)
        self.assertTrue((workshop.plates_dir / "PLATE-JIA-V1.json").exists())

        # The original FontStudio import, lock, and canvas view remain usable.
        studio = FontStudio(store_dir=self.root / "font-studio-store")
        lock = studio.get_lock("plate-jia-v1")
        readback = studio.read_canvas("plate-jia-v1")
        self.assertEqual(lock["package_id"], "exh-jia-v1")
        self.assertEqual(readback.matrix, Grid.from_dict(workshop.plates["PLATE-JIA-V1"]["grid"]).to_matrix())

    def test_venue_denial_is_authorization_not_ambiguity(self) -> None:
        payload = self.report["cases"]["policy_denies_jia"]
        recognition = payload["recognition"]
        decision = payload["intake_decision"]
        self.assertEqual(recognition["decision"], "unique")
        self.assertEqual(recognition["selected_label_id"], "LABEL-JIA-0001")
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["stage"], "venue_permission")
        self.assertEqual(decision["reason_code"], "AUTHOR_NOT_ACCEPTED_FOR_VENUE")
        desk = ReceivingDesk(self.root, LabelWorkshop(self.root))
        self.assertEqual(desk.cabinet_entries("round-policy-no-jia"), [])
        rejection = self.root / "receiving/rounds/round-policy-no-jia/rejections/SCAN-JIA-VENUE-DENIED.rejection.json"
        self.assertTrue(rejection.exists())

    def test_mutual_rotation_ambiguity_then_stamp_resolution(self) -> None:
        no_stamp = self.report["cases"]["case_02_mutual_rotation_without_stamp"]
        recognition = no_stamp["recognition"]
        self.assertEqual(recognition["decision"], "ambiguous")
        self.assertEqual(recognition["reason_code"], "ROTATIONAL_ATTRIBUTION_COLLISION")
        self.assertEqual({c["author_id"] for c in recognition["author_candidates"]}, {"bing", "ding"})
        self.assertEqual(no_stamp["intake_decision"]["stage"], "identity_resolution")
        self.assertNotIn("AUTHOR_NOT_ACCEPTED", no_stamp["intake_decision"]["reason_code"])

        stamp_decision = self.report["cases"]["case_02_mutual_rotation_stamp_resolves_bing"]
        self.assertTrue(stamp_decision["accepted"])
        self.assertEqual(stamp_decision["receipt"]["author"]["author_id"], "bing")
        ding_decision = self.report["cases"]["case_02_ding_label_enters"]
        self.assertTrue(ding_decision["accepted"])
        self.assertEqual(ding_decision["receipt"]["author"]["author_id"], "ding")

        desk = ReceivingDesk(self.root, LabelWorkshop(self.root))
        slots = desk.cabinet_entries("round-collision-stamp")
        self.assertEqual({slot["author_id"] for slot in slots}, {"bing", "ding"})

    def test_reissue_distinct_plate_accepted_without_stamp(self) -> None:
        decision = self.report["cases"]["reissued_distinct_plate_accepted_without_stamp"]
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["recognition"]["route"], "exhaustive_rotations")
        self.assertEqual(decision["receipt"]["label_id"], "LABEL-BING-R1-0001")

    def test_stamp_cannot_override_body_verification(self) -> None:
        workshop = LabelWorkshop(self.root)
        label = workshop.labels["LABEL-JIA-0001"]
        scan = make_scan(label, 0, scan_id="TEST-BAD-BODY", captured_at="2026-12-01T17:00:00+08:00")
        scan["body_grid"]["dots"].append([6, 7])
        result = recognize_scan(scan, workshop)
        self.assertEqual(result["decision"], "no_match")
        self.assertEqual(result["reason_code"], "BODY_GRID_MISMATCH_AFTER_STAMP_ORIENTATION")

        forged_stamp = make_scan(label, 0, scan_id="TEST-BAD-STAMP", captured_at="2026-12-01T17:01:00+08:00")
        forged_stamp["stamp"]["observed_grid"] = Grid(width=3, height=3, dots=frozenset()).to_dict()
        result = recognize_scan(forged_stamp, workshop)
        self.assertEqual(result["decision"], "stamp_unrecognized")
        self.assertEqual(result["reason_code"], "DIRECTION_STAMP_PATTERN_NOT_APPROVED")

    def test_third_party_verification_from_persisted_root(self) -> None:
        report = verify_case(self.root)
        self.assertTrue(report["ok"], json.dumps(report, ensure_ascii=False, indent=2)[:4000])
        self.assertTrue(report["trust_anchor_present"])
        self.assertTrue(report["printing_ledger"]["ok"])
        self.assertTrue(report["receiving_ledger"]["ok"])
        self.assertTrue(all(round_["cabinet_ok"] for round_ in report["rounds"]))

    def test_generated_svg_contains_exact_data_dots(self) -> None:
        svg_path = self.root / "printing/labels/LABEL-JIA-0001.svg"
        text = svg_path.read_text(encoding="utf-8")
        self.assertIn('data-layer="author_body"', text)
        self.assertIn('data-layer="direction_stamp"', text)
        # The demo root is also the CLI-facing artifact directory.
        self.assertTrue((self.root / "case-report.json").exists())


if __name__ == "__main__":
    unittest.main()
