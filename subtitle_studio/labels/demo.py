"""End-to-end executable acceptance narrative for the label case.

Chosen method: **approved asymmetric corner direction stamp + exact whole-grid
rotation check**.  The stamp only restores plate orientation; the author body
grid and signature/venue authorization are always checked independently.
When the corner cannot be read, the desk falls back to exhaustive quarter-turn
whole-grid matching; a cross-author rotational collision is held as an identity
problem, never recorded as an unauthorized-author rejection.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from .artwork import render_scan_svg, write_svg
from .audit import audit_rotation_collisions
from .desk import ReceivingDesk
from .fixtures import (
    bing_reissue_sheet,
    collision_sheet,
    jia_revision_sheet,
    normal_sheet,
)
from .inspector import verify_case
from .recognition import make_scan, recognize_scan
from .seals import write_json, write_trust_anchor
from .workshop import LabelWorkshop

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = WORKSPACE_ROOT / "build" / "exhibition-label-case"
RUN_AT = "2026-12-01T16:30:00+08:00"


class DemoAssertion(AssertionError):
    pass


def _entry(sheet: dict[str, Any], approval_id: str) -> dict[str, Any]:
    for entry in sheet["authors"]:
        if entry["approval_id"] == approval_id:
            return entry
    raise KeyError(approval_id)


def _write_scan_image(desk: ReceivingDesk, round_id: str, label: dict[str, Any], scan: dict[str, Any]) -> Path:
    q = int(scan["paper_rotation_q_actual"])
    svg = render_scan_svg(label, q, stamp_visible=bool(scan.get("stamp")))
    path = desk.round_dir(round_id) / "scans" / f"{scan['scan_id']}.svg"
    return write_svg(path, svg)


def run_demo(output_dir: str | Path | None = None, *, reset: bool = True, verbose: bool = True) -> dict[str, Any]:
    root = Path(output_dir) if output_dir is not None else DEFAULT_OUTPUT
    if reset and root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    write_trust_anchor(root)

    workshop = LabelWorkshop(root, now_provider=lambda: RUN_AT)
    desk = ReceivingDesk(root, workshop, now_provider=lambda: RUN_AT)

    checks: list[dict[str, Any]] = []
    cases: dict[str, Any] = {}

    def check(name: str, condition: bool, detail: Any = None) -> bool:
        record = {"name": name, "ok": bool(condition), "detail": detail}
        checks.append(record)
        if verbose:
            print(f"[{'PASS' if condition else 'FAIL'}] {name}")
            if detail is not None and not condition:
                print(f"       detail: {detail}")
        if not condition:
            raise DemoAssertion(f"check failed: {name}: {detail}")
        return True

    def say(message: str) -> None:
        if verbose:
            print(message)

    # ------------------------------------------------------------------
    # 1. Signed approval sheets and true locked plates -> issued labels.
    # ------------------------------------------------------------------
    say("\n== 1. 导入署名认可单，真锁字模版，生成标签图与凭据 ==")
    sheets = {sheet["sheet_id"]: workshop.register_approval_sheet(sheet) for sheet in [
        normal_sheet(), jia_revision_sheet(), collision_sheet(), bing_reissue_sheet()
    ]}
    normal = sheets["APPR-SHEET-NORMAL-20261201"]
    jia_v2_sheet = sheets["APPR-SHEET-JIA-V2-20261201"]
    rotation_sheet = sheets["APPR-SHEET-ROTATION-LAB-20261201"]
    reissue_sheet = sheets["APPR-SHEET-BING-REISSUE-20261201"]

    jia_entry = _entry(normal, "APPR-JIA-20261201")
    yi_entry = _entry(normal, "APPR-YI-20261201")
    plate_jia = workshop.lock_plate(normal, jia_entry, at="2026-12-01T09:05:00+08:00")
    plate_yi = workshop.lock_plate(normal, yi_entry, at="2026-12-01T09:06:00+08:00")
    label_jia = workshop.issue_label(
        normal, jia_entry, plate_jia, label_id="LABEL-JIA-0001", issued_at="2026-12-01T09:10:00+08:00"
    )
    label_yi = workshop.issue_label(
        normal, yi_entry, plate_yi, label_id="LABEL-YI-0001", issued_at="2026-12-01T09:11:00+08:00"
    )
    check("jia_label_has_exact_ink_dots", len(label_jia["ink_dots"]) == len(plate_jia["grid"]["dots"]) + 4,
          {"ink": len(label_jia["ink_dots"]), "body": len(plate_jia["grid"]["dots"]), "stamp": 4})
    check("jia_allowed_turns_all_quarter", label_jia["allowed_rotations"] == [0, 90, 180, 270])
    check("jia_audit_trail_complete", {event["event"] for event in label_jia["audit_trail"]}
          == {"mold_imported", "plate_locked", "signature_approval_verified", "label_issued"})
    check("label_svg_and_credential_written",
          (root / label_jia["image"]["path"]).exists() and (workshop.labels_dir / "LABEL-JIA-0001.credential.json").exists())

    # ------------------------------------------------------------------
    # 2. Normal pair: every allowed turn must stay unique and non-confusing.
    # ------------------------------------------------------------------
    say("\n== 2. 正常两件：任意允许转向下按整组格点核对，均不混淆 ==")
    discrimination: list[dict[str, Any]] = []
    for label, expected_author in [(label_jia, "jia"), (label_yi, "yi")]:
        for q in range(4):
            scan = make_scan(
                label, q, scan_id=f"DISC-{label['label_id']}-Q{q}", captured_at=RUN_AT, stamp_readable=False
            )
            result = recognize_scan(scan, workshop)
            row = {
                "label_id": label["label_id"],
                "expected_author": expected_author,
                "q": q,
                "decision": result["decision"],
                "reason_code": result["reason_code"],
                "selected_label_id": result.get("selected_label_id"),
                "author_candidates": result.get("author_candidates"),
            }
            discrimination.append(row)
            check(
                f"normal_rotation_unique_{expected_author}_q{q}",
                result["decision"] == "unique"
                and result.get("selected_label_id") == label["label_id"]
                and len(result.get("author_candidates", [])) == 1,
                row,
            )
    cases["normal_all_rotation_discrimination"] = discrimination

    # ------------------------------------------------------------------
    # 3. Site case A: collision-free legal 90-degree turn with readable stamp.
    # ------------------------------------------------------------------
    say("\n== 3. 现场案一：无碰撞合法改向 + 可读方向章 ==")
    modern_policy = {
        "round_id": "round-normal-modern",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "accepted_author_ids": ["jia"],
        "accepted_card_numbers": ["CARD-A-001"],
        "allowed_source_locations": ["甲工作室·兰溪"],
        "positioning_mark_screen": {
            "screen_id": "SCR-MODERN-27",
            "can_read_direction_stamp": True,
            "covers_corners": False,
            "note": "拍摄无遮挡，边角方向章可读",
        },
    }
    desk.open_round(modern_policy)
    scan_a_q1 = make_scan(
        label_jia, 1, scan_id="SCAN-A-90-STAMP", captured_at=RUN_AT,
        stamp_readable=True, screen_id="SCR-MODERN-27",
    )
    _write_scan_image(desk, "round-normal-modern", label_jia, scan_a_q1)
    decision_a_stamp = desk.receive_sample("round-normal-modern", scan_a_q1, at=RUN_AT)
    cases["case_01_legal_rotation_with_stamp"] = decision_a_stamp
    check("case1_accepted_in_cabinet", decision_a_stamp.get("accepted") is True, decision_a_stamp.get("reason_code"))
    check("case1_uses_stamp_then_full_grid",
          decision_a_stamp["recognition"]["route"] == "direction_stamp_plus_full_grid"
          and decision_a_stamp["recognition"]["orientation_q"] == 1)
    check("case1_attribution_is_jia",
          decision_a_stamp["receipt"]["author"]["author_id"] == "jia"
          and decision_a_stamp["receipt"]["label_id"] == "LABEL-JIA-0001")
    check("case1_cabinet_files_real",
          (root / decision_a_stamp["cabinet_dir"] / "intake-receipt.json").exists()
          and (root / decision_a_stamp["cabinet_dir"] / "label.credential.json").exists()
          and (root / decision_a_stamp["cabinet_dir"] / "label.svg").exists())

    # The second normal label is also checked at 180 degrees with its stamp,
    # but this round's intake permission is only for 甲 as specified.
    scan_yi_q2 = make_scan(label_yi, 2, scan_id="SCAN-YI-180-STAMP", captured_at=RUN_AT, stamp_readable=True)
    rec_yi = recognize_scan(scan_yi_q2, workshop)
    check("normal_yi_stamp_rotation_recognized", rec_yi["decision"] == "unique" and rec_yi["selected_label_id"] == "LABEL-YI-0001",
          rec_yi.get("reason_code"))
    cases["normal_yi_stamp_check"] = rec_yi

    # ------------------------------------------------------------------
    # 4. Site case C: old screen cannot read the corner stamp.
    # ------------------------------------------------------------------
    say("\n== 4. 现场案三：旧检查屏遮住边角，扫不到方向章 ==")
    old_screen_policy = {
        "round_id": "round-old-screen-no-stamp",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "accepted_author_ids": ["jia"],
        "accepted_card_numbers": ["CARD-A-001"],
        "allowed_source_locations": ["甲工作室·兰溪"],
        "positioning_mark_screen": {
            "screen_id": "SCR-OLD-CORNER-MASK",
            "can_read_direction_stamp": False,
            "covers_corners": True,
            "note": "旧检查屏边框/套罩遮住边角，定位标识不可读",
        },
    }
    desk.open_round(old_screen_policy)
    scan_a_q3_no_stamp = make_scan(
        label_jia, 3, scan_id="SCAN-A-270-NO-CORNER-STAMP", captured_at=RUN_AT,
        stamp_readable=False, screen_id="SCR-OLD-CORNER-MASK",
    )
    _write_scan_image(desk, "round-old-screen-no-stamp", label_jia, scan_a_q3_no_stamp)
    decision_no_stamp = desk.receive_sample("round-old-screen-no-stamp", scan_a_q3_no_stamp, at=RUN_AT)
    cases["case_03_corner_stamp_unreadable"] = decision_no_stamp
    check("case3_accepted_by_exhaustive_grid", decision_no_stamp.get("accepted") is True,
          decision_no_stamp.get("reason_code"))
    check("case3_route_exhaustive_q3",
          decision_no_stamp["recognition"]["route"] == "exhaustive_rotations"
          and decision_no_stamp["recognition"]["orientation_q"] == 3
          and decision_no_stamp["recognition"]["stamp_readable"] is False)
    check("case3_screen_recorded_unreadable",
          decision_no_stamp["screen"]["screen_id"] == "SCR-OLD-CORNER-MASK"
          and decision_no_stamp["screen"]["can_read_direction_stamp"] is False)
    check("case3_cabinet_files_real",
          (root / decision_no_stamp["cabinet_dir"] / "intake-receipt.json").exists())

    # ------------------------------------------------------------------
    # 5. Printing-table version switch: scan remains the original label.
    # ------------------------------------------------------------------
    say("\n== 5. 印务台换锁甲版 v2；扫描仍来自原 v1 标签 ==")
    jia_v2_entry = _entry(jia_v2_sheet, "APPR-JIA-V2-20261201")
    plate_jia_v2 = workshop.lock_plate(jia_v2_sheet, jia_v2_entry, at="2026-12-01T09:25:00+08:00")
    workshop.mark_current("jia", "PLATE-JIA-V2")
    check("old_jia_v1_plate_retained",
          "PLATE-JIA-V1" in workshop.plates and (workshop.plates_dir / "PLATE-JIA-V1.json").exists())
    check("current_jia_plate_is_v2", workshop.current_plate_by_author["jia"] == "PLATE-JIA-V2")
    label_count_before_scan = len(workshop.labels)

    lineage_policy = {
        "round_id": "round-version-lineage",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "accepted_author_ids": ["jia"],
        "accepted_card_numbers": ["CARD-A-001"],
        "allowed_source_locations": ["甲工作室·兰溪"],
        "positioning_mark_screen": {"screen_id": "SCR-MODERN-27", "can_read_direction_stamp": True},
    }
    desk.open_round(lineage_policy)
    scan_original_after_switch = make_scan(
        label_jia, 0, scan_id="SCAN-ORIGINAL-JIA-AFTER-V2-LOCK", captured_at=RUN_AT, stamp_readable=True
    )
    decision_lineage = desk.receive_sample("round-version-lineage", scan_original_after_switch, at=RUN_AT)
    cases["version_lineage_original_label"] = decision_lineage
    check("lineage_accepted", decision_lineage.get("accepted") is True, decision_lineage.get("reason_code"))
    receipt_lineage = decision_lineage["receipt"]
    check("lineage_matches_original_v1_label_not_new_card",
          receipt_lineage["label_id"] == "LABEL-JIA-0001"
          and receipt_lineage["plate"]["plate_id"] == "PLATE-JIA-V1"
          and receipt_lineage["plate"]["plate_version"] == "v1"
          and receipt_lineage["newly_issued_card"] is False)
    check("lineage_did_not_create_new_label", len(workshop.labels) == label_count_before_scan)
    check("lineage_credential_links_old_lock",
          receipt_lineage["plate"]["lock_id"] == "plate-jia-v1"
          and receipt_lineage["plate"]["lock_hash"] == plate_jia["lock_hash"])

    # Same retained old material, but the venue now refuses author 甲.
    deny_policy = {
        "round_id": "round-policy-no-jia",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "accepted_author_ids": ["yi"],
        "accepted_card_numbers": ["CARD-B-001"],
        "allowed_source_locations": ["乙印坊·临海"],
        "positioning_mark_screen": {"screen_id": "SCR-MODERN-27", "can_read_direction_stamp": True},
    }
    desk.open_round(deny_policy)
    scan_denied = make_scan(
        label_jia, 0, scan_id="SCAN-JIA-VENUE-DENIED", captured_at=RUN_AT, stamp_readable=True
    )
    recognition_denied = recognize_scan(scan_denied, workshop)
    decision_denied = desk.receive_sample("round-policy-no-jia", scan_denied, at=RUN_AT)
    cases["policy_denies_jia"] = {
        "recognition": recognition_denied,
        "intake_decision": decision_denied,
    }
    check("denied_scan_still_unique_jia_body",
          recognition_denied["decision"] == "unique" and recognition_denied["selected_label_id"] == "LABEL-JIA-0001")
    check("venue_policy_rejects_jia",
          decision_denied.get("accepted") is False
          and decision_denied.get("stage") == "venue_permission"
          and decision_denied.get("reason_code") == "AUTHOR_NOT_ACCEPTED_FOR_VENUE",
          decision_denied.get("reason_code"))
    check("denied_round_has_no_cabinet_slot", desk.cabinet_entries("round-policy-no-jia") == [])
    check("denial_record_written",
          (desk.round_dir("round-policy-no-jia") / "rejections" / "SCAN-JIA-VENUE-DENIED.rejection.json").exists())

    # ------------------------------------------------------------------
    # 6. Independent right-angle collision session.
    # ------------------------------------------------------------------
    say("\n== 6. 独立直角场次：丙/丁本体互为 90° 转向 ==")
    bing_entry = _entry(rotation_sheet, "APPR-BING-20261201")
    ding_entry = _entry(rotation_sheet, "APPR-DING-20261201")
    plate_bing = workshop.lock_plate(rotation_sheet, bing_entry, at="2026-12-01T14:05:00+08:00")
    plate_ding = workshop.lock_plate(rotation_sheet, ding_entry, at="2026-12-01T14:06:00+08:00")
    label_bing = workshop.issue_label(
        rotation_sheet, bing_entry, plate_bing, label_id="LABEL-BING-0001", issued_at="2026-12-01T14:10:00+08:00"
    )
    label_ding = workshop.issue_label(
        rotation_sheet, ding_entry, plate_ding, label_id="LABEL-DING-0001", issued_at="2026-12-01T14:11:00+08:00"
    )
    collision_audit_before = audit_rotation_collisions(workshop)
    cases["collision_audit_before_reissue"] = collision_audit_before
    check("collision_audit_finds_bing_ding_90",
          collision_audit_before["collision_count"] == 1
          and collision_audit_before["collisions"][0]["plate_a"]["author_id"] in {"bing", "ding"}
          and collision_audit_before["collisions"][0]["plate_b"]["author_id"] in {"bing", "ding"}
          and collision_audit_before["collisions"][0]["relation"]["a_to_b_angle"] == 90,
          collision_audit_before)

    collision_policy = {
        "round_id": "round-collision-stamp",
        "venue_id": "museum-rotation-lab",
        "venue_name": "直角混淆实验场",
        "accepted_author_ids": ["bing", "ding"],
        "accepted_card_numbers": ["CARD-C-001", "CARD-D-001"],
        "allowed_source_locations": ["丙版画室·绍兴", "丁印坊·宁波"],
        "positioning_mark_screen": {"screen_id": "SCR-ROT-LAB-01", "can_read_direction_stamp": True},
    }
    desk.open_round(collision_policy)

    # Same Bing body turned 90 degrees; without the stamp it can match Ding's
    # canonical rotation-related plate.  The desk must not name either author.
    scan_c_collision_no_stamp = make_scan(
        label_bing, 1, scan_id="SCAN-C-Q90-MUTUAL-ROTATION-NOSTAMP", captured_at=RUN_AT, stamp_readable=False
    )
    rec_collision = recognize_scan(scan_c_collision_no_stamp, workshop)
    decision_collision_hold = desk.receive_sample("round-collision-stamp", scan_c_collision_no_stamp, at=RUN_AT)
    cases["case_02_mutual_rotation_without_stamp"] = {
        "recognition": rec_collision,
        "intake_decision": decision_collision_hold,
    }
    candidate_authors = {c["author_id"] for c in rec_collision.get("author_candidates", [])}
    check("mutual_rotation_is_ambiguous_between_two_authors",
          rec_collision["decision"] == "ambiguous"
          and rec_collision["reason_code"] == "ROTATIONAL_ATTRIBUTION_COLLISION"
          and candidate_authors == {"bing", "ding"},
          rec_collision)
    check("ambiguity_hold_is_not_authorization_rejection",
          decision_collision_hold.get("accepted") is False
          and decision_collision_hold.get("stage") == "identity_resolution"
          and decision_collision_hold.get("reason_code") == "ROTATIONAL_ATTRIBUTION_COLLISION"
          and "AUTHOR_NOT_ACCEPTED" not in decision_collision_hold.get("reason_code", "")
          and desk.cabinet_entries("round-collision-stamp") == [])

    # With the approved asymmetric stamp, orientation is recovered; full body
    # verification then selects Bing, not Ding.
    scan_c_with_stamp = make_scan(
        label_bing, 1, scan_id="SCAN-C-Q90-WITH-DIRECTION-STAMP", captured_at=RUN_AT, stamp_readable=True
    )
    _write_scan_image(desk, "round-collision-stamp", label_bing, scan_c_with_stamp)
    decision_c_stamp = desk.receive_sample("round-collision-stamp", scan_c_with_stamp, at=RUN_AT)
    cases["case_02_mutual_rotation_stamp_resolves_bing"] = decision_c_stamp
    check("stamp_resolves_bing_uniquely",
          decision_c_stamp.get("accepted") is True
          and decision_c_stamp["recognition"]["route"] == "direction_stamp_plus_full_grid"
          and decision_c_stamp["recognition"]["orientation_q"] == 1
          and decision_c_stamp["receipt"]["author"]["author_id"] == "bing"
          and decision_c_stamp["receipt"]["label_id"] == "LABEL-BING-0001",
          decision_c_stamp.get("reason_code"))

    # The other mutually rotated original is also really issued and enters.
    scan_d_canonical = make_scan(
        label_ding, 0, scan_id="SCAN-D-CANONICAL-WITH-STAMP", captured_at=RUN_AT, stamp_readable=True
    )
    decision_d = desk.receive_sample("round-collision-stamp", scan_d_canonical, at=RUN_AT)
    cases["case_02_ding_label_enters"] = decision_d
    check("ding_mutual_rotation_label_enters",
          decision_d.get("accepted") is True
          and decision_d["receipt"]["author"]["author_id"] == "ding"
          and decision_d["receipt"]["label_id"] == "LABEL-DING-0001",
          decision_d.get("reason_code"))
    check("collision_round_has_two_distinct_slots",
          len(desk.cabinet_entries("round-collision-stamp")) == 2)

    # ------------------------------------------------------------------
    # 7. Fallback remediation: reissue a rotation-distinct original plate.
    # ------------------------------------------------------------------
    say("\n== 7. 无章碰撞的补救：印务重发旋转可区分原版 ==")
    reissue_entry = _entry(reissue_sheet, "APPR-BING-R1-20261201")
    plate_reissue = workshop.lock_plate(reissue_sheet, reissue_entry, at="2026-12-01T15:15:00+08:00")
    label_reissue = workshop.issue_label(
        reissue_sheet, reissue_entry, plate_reissue,
        label_id="LABEL-BING-R1-0001", issued_at="2026-12-01T15:20:00+08:00",
    )
    collision_audit_after = audit_rotation_collisions(workshop)
    cases["collision_audit_after_reissue"] = collision_audit_after
    check("reissue_plate_is_not_rotation_colliding",
          all(not (
              {c["plate_a"]["plate_id"], c["plate_b"]["plate_id"]} & {"PLATE-BING-R1"}
          ) for c in collision_audit_after["collisions"]))

    reissue_policy = {
        "round_id": "round-reissue-no-stamp",
        "venue_id": "museum-rotation-lab",
        "venue_name": "直角混淆实验场",
        "accepted_author_ids": ["bing"],
        "accepted_card_numbers": ["CARD-C-002"],
        "allowed_source_locations": ["丙版画室·绍兴"],
        "positioning_mark_screen": {
            "screen_id": "SCR-OLD-CORNER-MASK",
            "can_read_direction_stamp": False,
            "covers_corners": True,
        },
    }
    desk.open_round(reissue_policy)
    scan_reissue_q2 = make_scan(
        label_reissue, 2, scan_id="SCAN-BING-REISSUE-Q180-NOSTAMP", captured_at=RUN_AT, stamp_readable=False
    )
    _write_scan_image(desk, "round-reissue-no-stamp", label_reissue, scan_reissue_q2)
    decision_reissue = desk.receive_sample("round-reissue-no-stamp", scan_reissue_q2, at=RUN_AT)
    cases["reissued_distinct_plate_accepted_without_stamp"] = decision_reissue
    check("reissue_accepted_without_corner_stamp",
          decision_reissue.get("accepted") is True
          and decision_reissue["recognition"]["route"] == "exhaustive_rotations"
          and decision_reissue["recognition"]["orientation_q"] == 2
          and decision_reissue["receipt"]["label_id"] == "LABEL-BING-R1-0001",
          decision_reissue.get("reason_code"))

    # ------------------------------------------------------------------
    # 8. Third-party verification of every artifact and cabinet entry.
    # ------------------------------------------------------------------
    say("\n== 8. 第三方检件：重算凭据、SVG 墨点、锁版、台账与柜位 ==")
    label_verification = workshop.verify_all_labels()
    cases["label_verification"] = label_verification
    check("all_issued_label_credentials_verify", label_verification["ok"],
          [report["label_id"] for report in label_verification["labels"] if not report["ok"]])

    cabinet_rounds = [
        "round-normal-modern",
        "round-old-screen-no-stamp",
        "round-version-lineage",
        "round-collision-stamp",
        "round-reissue-no-stamp",
    ]
    cabinet_reports = {round_id: desk.verify_cabinet(round_id) for round_id in cabinet_rounds}
    cases["cabinet_verification"] = cabinet_reports
    check("all_expected_cabinets_have_real_files", all(report["ok"] for report in cabinet_reports.values()),
          {rid: report["checks"] for rid, report in cabinet_reports.items() if not report["ok"]})
    check("receiving_ledger_chain_valid", desk.ledger.verify()["ok"])
    check("printing_ledger_chain_valid", workshop.ledger.verify()["ok"])

    third_party = verify_case(root)
    cases["third_party_case_verification"] = third_party
    check("third_party_verify_case_ok", third_party["ok"], {
        "labels_ok": third_party["labels"]["ok"],
        "printing": third_party["printing_ledger"]["ok"],
        "receiving": third_party["receiving_ledger"]["ok"],
        "rounds": [(r["round_id"], r["cabinet_ok"]) for r in third_party["rounds"]],
    })

    # Persist a machine-readable report.  The decision objects are plain data.
    report = {
        "schema": "exhibition-label-demo-report/1",
        "ok": all(check["ok"] for check in checks),
        "method": "approved_corner_direction_stamp_plus_exact_full_grid_rotation_check",
        "chosen_method": "corner_direction_stamp",
        "root": str(root.resolve()),
        "check_count": len(checks),
        "checks": checks,
        "cases": cases,
        "summary": {
            "issued_labels": sorted(workshop.labels),
            "locked_plates": sorted(workshop.plates),
            "cabinet_slots": {rid: len(desk.cabinet_entries(rid)) for rid in cabinet_rounds},
            "rejected_rounds": ["round-policy-no-jia"],
            "ambiguity_holds": ["SCAN-C-Q90-MUTUAL-ROTATION-NOSTAMP"],
        },
    }
    write_json(root / "case-report.json", report)
    write_json(root / "checks.json", checks)

    say("\n== 验收结论 ==")
    say(f"PASS {len(checks)} checks")
    say(f"产物目录: {root}")
    say(f"标签凭据: {root / 'printing' / 'labels'}")
    say(f"第三方总验: {root / 'case-report.json'}")
    return report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run the exhibition label rotation/stamp acceptance case")
    parser.add_argument("--out", default=str(DEFAULT_OUTPUT), help="case output root")
    parser.add_argument("--no-reset", action="store_true", help="do not delete an existing output root")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    report = run_demo(args.out, reset=not args.no_reset, verbose=not args.quiet)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
