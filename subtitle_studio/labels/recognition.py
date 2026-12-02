"""Whole-grid scan recognition and safe multi-author ambiguity handling."""

from __future__ import annotations

from typing import Any

from .geometry import Grid, angle_for_q
from .seals import verify_sealed_document


def make_scan(
    label: dict[str, Any],
    q: int,
    *,
    scan_id: str,
    captured_at: str,
    stamp_readable: bool = True,
    screen_id: str | None = None,
) -> dict[str, Any]:
    """Create a deterministic reader sample after a legal quarter-turn.

    The body is sampled as a rotated exact grid.  When the corner stamp is
    readable, its observed rotated grid is included separately; a covered or
    absent corner produces ``stamp=None``.
    """

    q = int(q) % 4
    body = Grid.from_dict(label["body_grid"]).rotate_q(q)
    scan: dict[str, Any] = {
        "schema": "exhibition-scan-sample/1",
        "scan_id": scan_id,
        "captured_at": captured_at,
        "screen_id": screen_id,
        "paper_rotation_q_actual": q,  # fixture truth; recognition never trusts it
        "body_grid": body.to_dict(),
        "stamp": None,
    }
    if stamp_readable:
        stamp = label["stamp"]
        observed_stamp = Grid.from_dict(stamp["pattern"]).rotate_q(q)
        corners = ["top_left", "top_right", "bottom_right", "bottom_left"]
        scan["stamp"] = {
            "readable": True,
            "template_id": stamp["template_id"],
            "observed_grid": observed_stamp.to_dict(),
            "detected_corner_in_scan": corners[q],
            "confidence": 1.0,
        }
    return scan


def _match(
    label: dict[str, Any],
    q: int,
    route: str,
    *,
    stamp_orientation_q: int | None = None,
) -> dict[str, Any]:
    return {
        "label_id": label["label_id"],
        "card_no": label["card_no"],
        "author_id": label["author"]["author_id"],
        "author_name": label["author"]["name"],
        "plate_id": label["plate"]["plate_id"],
        "plate_version": label["plate"]["plate_version"],
        "allowed_rotations": list(label["allowed_rotations"]),
        "matched_q": q,
        "matched_angle": angle_for_q(q),
        "match_type": "exact_whole_grid",
        "route": route,
        "stamp_orientation_q": stamp_orientation_q,
    }


def _exhaustive_matches(scan_body: Grid, labels: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for label in labels.values():
        reference = Grid.from_dict(label["body_grid"])
        allowed_qs = {int(angle) // 90 for angle in label.get("allowed_rotations", [0, 90, 180, 270])}
        for q in sorted(allowed_qs):
            if reference.rotate_q(q) == scan_body:
                matches.append(_match(label, q, "exhaustive_rotations"))
    return matches


def _author_candidates(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for match in matches:
        author_id = match["author_id"]
        candidate = grouped.setdefault(
            author_id,
            {
                "author_id": author_id,
                "author_name": match["author_name"],
                "label_ids": [],
                "card_numbers": [],
                "plate_ids": [],
                "orientations": [],
            },
        )
        if match["label_id"] not in candidate["label_ids"]:
            candidate["label_ids"].append(match["label_id"])
        if match["card_no"] not in candidate["card_numbers"]:
            candidate["card_numbers"].append(match["card_no"])
        if match["plate_id"] not in candidate["plate_ids"]:
            candidate["plate_ids"].append(match["plate_id"])
        orientation = {"q": match["matched_q"], "angle": match["matched_angle"], "label_id": match["label_id"]}
        if orientation not in candidate["orientations"]:
            candidate["orientations"].append(orientation)
    return list(grouped.values())


def recognize_scan(scan: dict[str, Any], workshop: Any) -> dict[str, Any]:
    """Recognize one scan against every issued label in the workshop catalog."""

    scan_body = Grid.from_dict(scan["body_grid"])
    labels = workshop.labels
    stamp_observation = scan.get("stamp") or None

    exhaustive = _exhaustive_matches(scan_body, labels)
    base: dict[str, Any] = {
        "scan_id": scan.get("scan_id"),
        "stamp_readable": bool(stamp_observation and stamp_observation.get("readable")),
        "exhaustive_matches": exhaustive,
        "exhaustive_author_candidates": _author_candidates(exhaustive),
    }

    if base["stamp_readable"]:
        observed_stamp = Grid.from_dict(stamp_observation["observed_grid"])
        stamp_votes: list[tuple[dict[str, Any], int]] = []
        invalid_stamp_labels: list[str] = []
        for label in labels.values():
            stamp = label.get("stamp", {})
            if not verify_sealed_document(stamp, secret=workshop.secret):
                invalid_stamp_labels.append(label["label_id"])
                continue
            template = Grid.from_dict(stamp["pattern"])
            for q in range(4):
                if template.rotate_q(q) == observed_stamp:
                    stamp_votes.append((label, q))

        orientation_qs = {q for _label, q in stamp_votes}
        if not stamp_votes:
            return {
                **base,
                "decision": "stamp_unrecognized",
                "ok": False,
                "route": "direction_stamp",
                "orientation_q": None,
                "orientation_angle": None,
                "matches": [],
                "author_candidates": [],
                "reason_code": "DIRECTION_STAMP_PATTERN_NOT_APPROVED",
                "message": "可读边章与所有已批准方向章格图均不匹配；不得据此猜测朝向。",
                "invalid_stamp_labels": invalid_stamp_labels,
                "remediation": ["reinspect_or_reissue_direction_stamp"],
            }
        if len(orientation_qs) != 1:
            return {
                **base,
                "decision": "stamp_orientation_ambiguous",
                "ok": False,
                "route": "direction_stamp",
                "orientation_q": None,
                "orientation_angle": None,
                "matches": [],
                "author_candidates": _author_candidates([m for label, q in stamp_votes for m in [_match(label, q, "direction_stamp")]]),
                "reason_code": "DIRECTION_STAMP_ORIENTATION_AMBIGUOUS",
                "message": "方向章在不同批准版上给出互相冲突的朝向。",
                "invalid_stamp_labels": invalid_stamp_labels,
                "remediation": ["use_a_unique_asymmetric_stamp", "manual_board_review"],
            }

        stamp_q = next(iter(orientation_qs))
        stamp_matches: list[dict[str, Any]] = []
        for label, q in stamp_votes:
            if q != stamp_q:
                continue
            allowed_qs = {int(angle) // 90 for angle in label.get("allowed_rotations", [0, 90, 180, 270])}
            if stamp_q not in allowed_qs:
                continue
            reference = Grid.from_dict(label["body_grid"])
            if reference.rotate_q(stamp_q) == scan_body:
                stamp_matches.append(_match(label, stamp_q, "direction_stamp", stamp_orientation_q=stamp_q))

        candidates = _author_candidates(stamp_matches)
        result = {
            **base,
            "route": "direction_stamp_plus_full_grid",
            "orientation_q": stamp_q,
            "orientation_angle": angle_for_q(stamp_q),
            "matches": stamp_matches,
            "author_candidates": candidates,
            "invalid_stamp_labels": invalid_stamp_labels,
        }
        if not stamp_matches:
            result.update(
                {
                    "decision": "no_match",
                    "ok": False,
                    "reason_code": "BODY_GRID_MISMATCH_AFTER_STAMP_ORIENTATION",
                    "message": "边章还原朝向后，整组本体格点不匹配任何实发标签。",
                    "remediation": ["check_printing_issue_ledger", "reject_or_reissue"],
                }
            )
            return result
        if len(candidates) >= 2:
            result.update(
                {
                    "decision": "ambiguous",
                    "ok": False,
                    "reason_code": "AMBIGUOUS_AUTHOR_AFTER_STAMP",
                    "message": "边章只恢复朝向；朝向后的本体仍对应两位异作者准入版，不能叫出一位。",
                    "remediation": ["reissue_rotation_or_body_distinct_plate", "manual_author_review"],
                }
            )
            return result
        selected = stamp_matches[0]
        result.update(
            {
                "decision": "unique",
                "ok": True,
                "reason_code": "UNIQUE_AUTHOR_ATTRIBUTION_WITH_STAMP",
                "selected_label_id": selected["label_id"],
                "selected_match": selected,
                "message": "方向章还原朝向，并由整组本体格点唯一匹配实发标签。",
            }
        )
        return result

    # No readable corner stamp: enumerate every approved turn over the full grid.
    candidates = _author_candidates(exhaustive)
    if not exhaustive:
        return {
            **base,
            "route": "exhaustive_rotations",
            "orientation_q": None,
            "orientation_angle": None,
            "decision": "no_match",
            "ok": False,
            "author_candidates": [],
            "reason_code": "NO_ISSUED_LABEL_GRID_MATCH",
            "message": "在所有允许转向下，整组格点均不匹配印务台账中的实发标签。",
            "remediation": ["verify_printing_issue", "inspect_scan_quality"],
        }
    if len(candidates) >= 2:
        return {
            **base,
            "route": "exhaustive_rotations",
            "orientation_q": None,
            "orientation_angle": None,
            "decision": "ambiguous",
            "ok": False,
            "author_candidates": candidates,
            "reason_code": "ROTATIONAL_ATTRIBUTION_COLLISION",
            "message": "无可用边章时，允许转向的整组格点可能对应两位异作者准入版；不得随意指名。",
            "remediation": [
                "read_approved_direction_stamp",
                "ask_printing_workshop_to_reissue_rotation_distinct_original_plate",
            ],
        }
    selected = exhaustive[0]
    return {
        **base,
        "route": "exhaustive_rotations",
        "orientation_q": selected["matched_q"],
        "orientation_angle": selected["matched_angle"],
        "decision": "unique",
        "ok": True,
        "author_candidates": candidates,
        "reason_code": "UNIQUE_AUTHOR_ATTRIBUTION_ALL_ROTATIONS",
        "selected_label_id": selected["label_id"],
        "selected_match": selected,
        "message": "扫不到边章，但任意允许转向下整组格点只归属一位作者的实发标签。",
    }
