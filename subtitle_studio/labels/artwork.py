"""SVG label artwork and deterministic scan-fixture rendering.

The SVG is deliberately plain data graphics: every ink cell is a rect carrying
its layer and integer coordinate.  A third party can inspect the XML and
rebuild the exact dot set without PIL, font rendering, or system resources.
"""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .geometry import Grid

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_label_svg(label: dict[str, Any], *, cell: int = 24, margin: int = 34) -> str:
    grid_w = int(label["label_grid"]["width"])
    grid_h = int(label["label_grid"]["height"])
    width = margin * 2 + grid_w * cell
    height = margin * 2 + grid_h * cell
    ox = margin
    oy = margin + 18  # leave a compact header line

    parts: list[str] = [
        f'<svg xmlns="{SVG_NS}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Exhibition label {label["label_id"]}">',
        '<rect width="100%" height="100%" fill="#fbf7ec"/>',
        f'<text x="{margin}" y="20" font-family="monospace" font-size="13" fill="#222">{_xml_escape(label["label_id"])} · {_xml_escape(label["card_no"])} · {_xml_escape(label["author"]["name"])}</text>',
        f'<rect x="{ox - 6}" y="{oy - 6}" width="{grid_w * cell + 12}" height="{grid_h * cell + 12}" fill="none" stroke="#222" stroke-width="2"/>',
    ]

    for dot in sorted(label["ink_dots"], key=lambda d: (d["y"], d["x"], d.get("layer", ""))):
        x = int(dot["x"])
        y = int(dot["y"])
        layer = dot.get("layer", "author_body")
        fill = "#111111" if layer == "author_body" else "#9b1c1c"
        kind = "direction-stamp" if layer == "direction_stamp" else "author-body"
        parts.append(
            f'<rect class="ink {kind}" data-layer="{layer}" data-x="{x}" data-y="{y}" '
            f'x="{ox + x * cell}" y="{oy + y * cell}" width="{cell}" height="{cell}" fill="{fill}"/>'
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_scan_svg(
    label: dict[str, Any],
    q: int,
    *,
    stamp_visible: bool = True,
    cell: int = 24,
    margin: int = 42,
) -> str:
    """Render a simulated reader image after a legal quarter-turn."""

    grid_w = int(label["label_grid"]["width"])
    grid_h = int(label["label_grid"]["height"])
    size = margin * 2 + max(grid_w, grid_h) * cell
    center = margin + (grid_w * cell) / 2
    # Rotate the complete plate artwork around the grid center.  The SVG data
    # coordinates remain canonical; the scan JSON carries the observed grids.
    parts: list[str] = [
        f'<svg xmlns="{SVG_NS}" width="{size}" height="{size}" viewBox="0 0 {size} {size}" role="img" aria-label="Scan {label["label_id"]} q={q}">',
        '<rect width="100%" height="100%" fill="#e9e9e6"/>',
        f'<g transform="rotate({int(q) * 90} {center} {center})">',
        f'<rect x="{margin - 8}" y="{margin - 8}" width="{grid_w * cell + 16}" height="{grid_h * cell + 16}" fill="#fbf7ec" stroke="#333" stroke-width="2"/>',
    ]
    for dot in sorted(label["ink_dots"], key=lambda d: (d["y"], d["x"], d.get("layer", ""))):
        if not stamp_visible and dot.get("layer") == "direction_stamp":
            continue
        x = int(dot["x"])
        y = int(dot["y"])
        layer = dot.get("layer", "author_body")
        fill = "#111111" if layer == "author_body" else "#9b1c1c"
        parts.append(
            f'<rect data-layer="{layer}" data-x="{x}" data-y="{y}" '
            f'x="{margin + x * cell}" y="{margin + y * cell}" width="{cell}" height="{cell}" fill="{fill}"/>'
        )
    parts.append("</g>")
    if not stamp_visible:
        # The fixture scan carries stamp=None because the old screen masks the
        # corner; the stamp rectangles are omitted rather than reconstructed.
        parts.append(
            f'<text x="{margin}" y="{size - 12}" font-family="monospace" font-size="12" fill="#555">'
            'corner direction stamp not readable</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _xml_escape(value: Any) -> str:
    from xml.sax.saxutils import escape

    return escape(str(value))


def extract_svg_ink(svg_text: str) -> dict[str, set[tuple[int, int]]]:
    root = ET.fromstring(svg_text)
    layers: dict[str, set[tuple[int, int]]] = {"author_body": set(), "direction_stamp": set()}
    for element in root.iter():
        if not element.tag.endswith("rect"):
            continue
        if "data-x" not in element.attrib or "data-y" not in element.attrib:
            continue
        layer = element.attrib.get("data-layer", "author_body")
        layers.setdefault(layer, set()).add((int(element.attrib["data-x"]), int(element.attrib["data-y"])))
    return layers


def svg_sha256(svg_text: str) -> str:
    return _sha256_text(svg_text)


def write_svg(path: str | Path, svg_text: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg_text, encoding="utf-8")
    return path


def grid_ascii(grid: Grid) -> str:
    return grid.ascii_art()
