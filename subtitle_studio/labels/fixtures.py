"""Deterministic fixture bundles for the exhibition-label acceptance case.

The dot patterns are fixed, data-only grids.  The first two normal plates have
disjoint quarter-turn families; the collision session deliberately contains
two different-author plates related by a 90-degree rotation.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .seals import seal_document

STAMP_ROWS = ["#..", "#..", "##."]
STAMP_TEMPLATE_ID = "DIR-L-90-01"

# 8x8 author body grids.  A1/B/A2/E were selected so their four rotation
# fingerprints never intersect.
JIA_V1_ROWS = [
    "#.##.#.#",
    "#....#..",
    "..#..#..",
    "...#.#..",
    "#.#.#..#",
    "..##....",
    "..#.#.##",
    ".#.....#",
]
YI_V1_ROWS = [
    "##...#.#",
    "..###.##",
    "...#....",
    "..#.###.",
    "#.......",
    ".#..#.##",
    "##..####",
    ".#.....#",
]
JIA_V2_ROWS = [
    "....####",
    "##......",
    "####.#..",
    "####...#",
    ".#.....#",
    "......#.",
    "....##.#",
    "....#..#",
]
BING_V1_ROWS = [
    "..#.#...",
    "#...#.#.",
    "..#.#..#",
    "###...#.",
    "....#.#.",
    ".#...#.#",
    ".....#..",
    "...#.#..",
]
# Exact clockwise 90-degree rotation of BING_V1_ROWS.
DING_V1_ROWS = [
    "....#.#.",
    "..#.#...",
    "....##.#",
    "#.......",
    "...#.###",
    "###.....",
    "...##.#.",
    "..#..#..",
]
BING_REISSUE_ROWS = [
    "...#.#.#",
    "#.#...#.",
    "#.#..#..",
    "#...#.##",
    "..###...",
    "##.....#",
    "...##...",
    "..###...",
]

ALLOWED_ALL = [0, 90, 180, 270]


def package_from_rows(
    *,
    package_id: str,
    name: str,
    glyph: str,
    rows: list[str],
    version: str = "1.0.0",
) -> dict[str, Any]:
    ops: list[dict[str, int]] = []
    for y, row in enumerate(rows):
        if len(row) != 8:
            raise ValueError(f"fixture row must be 8 cells: {row!r}")
        for x, cell in enumerate(row):
            if cell == "#":
                ops.append({"op": "square", "x": x, "y": y})
            elif cell != ".":
                raise ValueError("fixture rows may contain only # and .")
    return {
        "schema": "grid-font-pack/1",
        "id": package_id,
        "name": name,
        "version": version,
        "fallback": glyph,
        "glyphs": {glyph: {"primitive": "plate", "advance": 8}},
        "primitives": {"plate": ops},
    }


def _stamp_spec() -> dict[str, Any]:
    return {
        "stamp_id": STAMP_TEMPLATE_ID,
        "pattern_rows": list(STAMP_ROWS),
        "pattern_width": 3,
        "pattern_height": 3,
        "origin": [0, 0],
        "corner": "top_left",
        "approved": True,
        "direction": "asymmetric-L-quarter-turn",
    }


def _entry(
    *,
    approval_id: str,
    author_id: str,
    author_name: str,
    card_no: str,
    source_location: str,
    package_id: str,
    package_name: str,
    glyph: str,
    plate_id: str,
    plate_version: str,
    rows: list[str],
    lock_id: str,
) -> dict[str, Any]:
    return {
        "approval_id": approval_id,
        "author_id": author_id,
        "author_name": author_name,
        "card_no": card_no,
        "source_location": source_location,
        "mold_package_id": package_id,
        "mold_package_name": package_name,
        "mold_package": package_from_rows(
            package_id=package_id, name=package_name, glyph=glyph, rows=rows,
            version=plate_version.lstrip("v") + ".0.0" if plate_version.startswith("v") else "1.0.0",
        ),
        "glyph": glyph,
        "plate_id": plate_id,
        "plate_version": plate_version,
        "lock_id": lock_id,
        "lock_profile": {
            "text": glyph,
            "font_size": 5,
            "line_width": 8,
            "canvas_width": 8,
            "canvas_height": 8,
            "work_budget": 512,
            "cell_budget": 512,
            "mode": "live",
        },
        "allowed_rotations": list(ALLOWED_ALL),
        "stamp": _stamp_spec(),
        "author_signature": {
            "signer": f"{author_name}作者署名",
            "method": "offline-hmac-approval-sheet",
            "approval_ref": approval_id,
        },
    }


def normal_sheet() -> dict[str, Any]:
    sheet = {
        "schema": "exhibition-signature-approval-sheet/1",
        "sheet_id": "APPR-SHEET-NORMAL-20261201",
        "title": "滨海艺术馆本轮展签署名认可单",
        "issued_by": "印务工场",
        "issued_at": "2026-12-01T09:00:00+08:00",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "authors": [
            _entry(
                approval_id="APPR-JIA-20261201",
                author_id="jia",
                author_name="甲",
                card_no="CARD-A-001",
                source_location="甲工作室·兰溪",
                package_id="exh-jia-v1",
                package_name="甲作者真锁格版 v1",
                glyph="甲",
                plate_id="PLATE-JIA-V1",
                plate_version="v1",
                rows=JIA_V1_ROWS,
                lock_id="plate-jia-v1",
            ),
            _entry(
                approval_id="APPR-YI-20261201",
                author_id="yi",
                author_name="乙",
                card_no="CARD-B-001",
                source_location="乙印坊·临海",
                package_id="exh-yi-v1",
                package_name="乙作者真锁格版 v1",
                glyph="乙",
                plate_id="PLATE-YI-V1",
                plate_version="v1",
                rows=YI_V1_ROWS,
                lock_id="plate-yi-v1",
            ),
        ],
    }
    return seal_document(sheet)


def jia_revision_sheet() -> dict[str, Any]:
    sheet = {
        "schema": "exhibition-signature-approval-sheet/1",
        "sheet_id": "APPR-SHEET-JIA-V2-20261201",
        "title": "甲作者印务台换锁版认可单（旧版保留）",
        "issued_by": "印务工场",
        "issued_at": "2026-12-01T09:20:00+08:00",
        "venue_id": "museum-binhai",
        "venue_name": "滨海艺术馆",
        "authors": [
            _entry(
                approval_id="APPR-JIA-V2-20261201",
                author_id="jia",
                author_name="甲",
                card_no="CARD-A-001",
                source_location="甲工作室·兰溪",
                package_id="exh-jia-v2",
                package_name="甲作者印务台现行锁版 v2",
                glyph="甲",
                plate_id="PLATE-JIA-V2",
                plate_version="v2",
                rows=JIA_V2_ROWS,
                lock_id="plate-jia-v2",
            )
        ],
    }
    return seal_document(sheet)


def collision_sheet() -> dict[str, Any]:
    sheet = {
        "schema": "exhibition-signature-approval-sheet/1",
        "sheet_id": "APPR-SHEET-ROTATION-LAB-20261201",
        "title": "直角改向混淆独立场次署名认可单",
        "issued_by": "印务工场",
        "issued_at": "2026-12-01T14:00:00+08:00",
        "venue_id": "museum-rotation-lab",
        "venue_name": "直角混淆实验场",
        "authors": [
            _entry(
                approval_id="APPR-BING-20261201",
                author_id="bing",
                author_name="丙",
                card_no="CARD-C-001",
                source_location="丙版画室·绍兴",
                package_id="exh-bing-v1",
                package_name="丙作者直角混淆原版",
                glyph="丙",
                plate_id="PLATE-BING-V1",
                plate_version="v1",
                rows=BING_V1_ROWS,
                lock_id="plate-bing-v1",
            ),
            _entry(
                approval_id="APPR-DING-20261201",
                author_id="ding",
                author_name="丁",
                card_no="CARD-D-001",
                source_location="丁印坊·宁波",
                package_id="exh-ding-v1",
                package_name="丁作者互为转向版",
                glyph="丁",
                plate_id="PLATE-DING-V1",
                plate_version="v1",
                rows=DING_V1_ROWS,
                lock_id="plate-ding-v1",
            ),
        ],
    }
    return seal_document(sheet)


def bing_reissue_sheet() -> dict[str, Any]:
    sheet = {
        "schema": "exhibition-signature-approval-sheet/1",
        "sheet_id": "APPR-SHEET-BING-REISSUE-20261201",
        "title": "丙作者旋转不可区分后重发原版认可单",
        "issued_by": "印务工场",
        "issued_at": "2026-12-01T15:10:00+08:00",
        "venue_id": "museum-rotation-lab",
        "venue_name": "直角混淆实验场",
        "authors": [
            _entry(
                approval_id="APPR-BING-R1-20261201",
                author_id="bing",
                author_name="丙",
                card_no="CARD-C-002",
                source_location="丙版画室·绍兴",
                package_id="exh-bing-r1",
                package_name="丙作者重发旋转可区分原版",
                glyph="丙",
                plate_id="PLATE-BING-R1",
                plate_version="r1",
                rows=BING_REISSUE_ROWS,
                lock_id="plate-bing-r1",
            )
        ],
    }
    return seal_document(sheet)


def all_fixture_sheets() -> list[dict[str, Any]]:
    return [normal_sheet(), jia_revision_sheet(), collision_sheet(), bing_reissue_sheet()]


def clone_sheet(sheet: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(sheet)
