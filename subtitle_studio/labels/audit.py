"""Cross-plate rotation collision audit."""

from __future__ import annotations

from typing import Any

from .geometry import Grid, rotation_collision


def audit_rotation_collisions(workshop: Any) -> dict[str, Any]:
    plates = sorted(workshop.plates.values(), key=lambda plate: plate["plate_id"])
    collisions: list[dict[str, Any]] = []
    for index, plate_a in enumerate(plates):
        grid_a = Grid.from_dict(plate_a["grid"])
        for plate_b in plates[index + 1 :]:
            # Same-author revisions are lineage, not two different author
            # admissions.  The dangerous case is two distinct authors.
            if plate_a["author_id"] == plate_b["author_id"]:
                continue
            relation = rotation_collision(grid_a, Grid.from_dict(plate_b["grid"]))
            if relation is not None:
                collisions.append(
                    {
                        "plate_a": {"plate_id": plate_a["plate_id"], "author_id": plate_a["author_id"], "author_name": plate_a["author_name"]},
                        "plate_b": {"plate_id": plate_b["plate_id"], "author_id": plate_b["author_id"], "author_name": plate_b["author_name"]},
                        "relation": relation,
                        "required_mitigation": "readable_approved_direction_stamp_or_reissue_rotation_distinct_plate",
                    }
                )
    return {
        "schema": "exhibition-rotation-collision-audit/1",
        "plate_count": len(plates),
        "collision_count": len(collisions),
        "collisions": collisions,
        "stamp_method_selected": True,
    }
