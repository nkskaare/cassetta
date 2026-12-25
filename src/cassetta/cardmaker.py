"""Turn an SVG icon into a two-colour, print-ready Cassetta card.

    uv run cassetta-card src/cassetta/icons/rocket.svg --primary '#D23A20' --secondary '#FFFFFF'

Writes one .3mf (both colours as parts of one object) and one .stl per colour.
All sizes are millimetres. The card prints face down, so the colour changes are
only in the first layers. The NFC sticker ends up sealed inside: pause the
print at `CardSpec.pause_z`, lay the sticker in the pocket, and the next layers
close it. Add that pause in the slicer; Bambu Studio 2.9 ignores one stored in the file.
"""
from __future__ import annotations

import argparse
import io
import math
import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import shapely
from manifold3d import CrossSection, Manifold, Mesh
from shapely.affinity import scale, translate
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient
from svgelements import SVG, Move, Path as SvgPath, Shape


@dataclass(frozen=True)
class CardSpec:
    width: float = 60
    height: float = 80
    thickness: float = 4
    corner: float = 8            # rounding seen from above
    front_chamfer: float = 0.6   # 45 degrees, because this edge sits on the print bed
    back_round: float = 1.0
    inlay_depth: float = 0.8     # how deep the second colour goes
    border_inset: float = 3
    border_width: float = 1.6
    icon_size: float = 40
    tag_diameter: float = 26     # 25 mm round sticker + clearance
    tag_depth: float = 0.4       # pocket height; stickers are 0.1 to 0.3 mm thick
    tag_cover: float = 1.0       # solid plastic between the sticker and the back
    layer_height: float = 0.2
    min_feature: float = 0.8     # two lines from a 0.4 mm nozzle

    @property
    def pause_z(self) -> float:
        """Top of the first layer that covers the pocket. The printer stops before it."""
        return self.thickness - self.tag_cover + self.layer_height


def rounded_rect(w: float, h: float, r: float):
    return shapely.box(-w / 2 + r, -h / 2 + r, w / 2 - r, h / 2 - r).buffer(r, quad_segs=24)


def fill(rings, rule: str):
    """Area enclosed by one SVG element, following its fill rule."""
    if rule == "evenodd":
        shape = Polygon()
        for ring in rings:
            shape = shape.symmetric_difference(Polygon(ring).buffer(0))
        return shape
    # nonzero = wound at least once in either direction
    both = CrossSection(rings) + CrossSection([ring[::-1] for ring in rings])
    shape = Polygon()
    for ring in both.to_polygons():
        shape = shape.symmetric_difference(Polygon(ring).buffer(0))
    return shape


def load_icon(svg: str, size: float):
    """Merge every filled and stroked element of an SVG into one flat shape."""
    # We scale to fit anyway, and sizes like "1em" trip up the parser.
    svg = re.sub(r"<svg\b[^>]*viewBox[^>]*>", lambda m: re.sub(r"\s(width|height)\s*=\s*(\"[^\"]*\"|'[^']*')", "", m[0]), svg, count=1)
    geoms = []
    for el in SVG.parse(io.StringIO(svg), reify=True).elements():
        if not isinstance(el, Shape):
            continue
        rings = []
        for sub in SvgPath(el).as_subpaths():
            pts = []
            for seg in SvgPath(sub):
                if isinstance(seg, Move) or seg.start is None:
                    continue
                n = 1 if type(seg).__name__ in ("Line", "Close") else 24
                pts += [seg.point(i / n) for i in range(n + 1)]
            if len(pts) > 1:
                rings.append([(p.x, p.y) for p in pts])
        if el.fill is None or el.fill.value is not None:
            closed = [np.array(ring) for ring in rings if len(ring) > 3]
            if closed:
                geoms.append(fill(closed, el.values.get("fill-rule", "nonzero")))
        if el.stroke is not None and el.stroke.value is not None and el.stroke_width:
            geoms += [LineString(r).buffer(el.stroke_width / 2) for r in rings]
    icon = shapely.union_all(geoms)
    if icon.is_empty:
        raise ValueError("This SVG has no shapes to print")
    x0, y0, x1, y1 = icon.bounds
    k = size / max(x1 - x0, y1 - y0)
    icon = translate(icon, -(x0 + x1) / 2, -(y0 + y1) / 2)
    return scale(icon, k, -k, origin=(0, 0)).simplify(0.01)  # SVG's y axis points down


def lost_detail(shape, min_feature: float) -> float:
    """Share of the area that is too thin to print."""
    r = min_feature / 2
    return 1 - shape.buffer(-r).buffer(r).intersection(shape).area / shape.area


def extrude(shape, z0: float, z1: float) -> Manifold:
    rings = []
    for poly in getattr(shape, "geoms", [shape]):
        poly = orient(poly)  # outlines counter-clockwise, holes clockwise
        for ring in (poly.exterior, *poly.interiors):
            rings.append(np.asarray(ring.coords)[:-1])
    section = CrossSection(rings)
    return Manifold.extrude(section, z1 - z0).translate((0, 0, z0))


def build(spec: CardSpec, icon) -> tuple[Manifold, Manifold]:
    """Returns (primary, secondary), modelled face up with the back at z = 0."""
    s, t = spec, spec.thickness

    def slab(z, inset):
        shape = rounded_rect(s.width - 2 * inset, s.height - 2 * inset, s.corner - inset)
        return extrude(shape, z, z + 1e-3)

    slabs = []
    for i in range(9):
        a = i / 8 * math.pi / 2
        slabs.append(slab(s.back_round * (1 - math.sin(a)), s.back_round * (1 - math.cos(a))))
    slabs += [slab(t - s.front_chamfer - 1e-3, 0), slab(t - 1e-3, s.front_chamfer)]
    blank = Manifold.batch_hull(slabs)  # fine because a card is convex

    outer = rounded_rect(s.width - 2 * s.border_inset, s.height - 2 * s.border_inset,
                         s.corner - s.border_inset)
    face = outer.difference(outer.buffer(-s.border_width)).union(icon)
    inlay = extrude(face, t - s.inlay_depth, t)
    pocket = extrude(shapely.Point(0, 0).buffer(s.tag_diameter / 2, quad_segs=24), s.tag_cover, s.tag_cover + s.tag_depth)
    return blank - extrude(face, t - s.inlay_depth, t + 1) - pocket, inlay


def arrays(m: Manifold):
    mesh: Mesh = m.to_mesh()
    return np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts)


def stl_bytes(m: Manifold) -> bytes:
    v, f = arrays(m)
    tri = v[f].astype("<f4")
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    return b"\0" * 80 + struct.pack("<I", len(tri)) + rec.tobytes()


def threemf_bytes(name: str, parts: list[tuple[str, str, Manifold]]) -> bytes:
    """One object made of coloured parts, plus filament slots for Bambu Studio."""
    name = escape(name, {'"': "&quot;"})
    objects, comps, cfg, mats = [], [], [], []
    for i, (label, colour, m) in enumerate(parts, 1):
        v, f = arrays(m)
        vs = "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in v)
        ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
        objects.append(f'<object id="{i}" type="model" name="{label}" pid="100" pindex="{i-1}">'
                       f"<mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>")
        comps.append(f'<component objectid="{i}"/>')
        mats.append(f'<base name="{label}" displaycolor="{colour}"/>')
        cfg.append(f'<part id="{i}" subtype="normal_part"><metadata key="name" value="{label}"/>'
                   f'<metadata key="extruder" value="{i}"/></part>')
    top = len(parts) + 1
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<resources><basematerials id="100">{"".join(mats)}</basematerials>{"".join(objects)}'
             f'<object id="{top}" type="model" name="{name}"><components>{"".join(comps)}</components>'
             f'</object></resources><build><item objectid="{top}" transform="1 0 0 0 1 0 0 0 1 128 128 0"/></build></model>')
    config = ('<?xml version="1.0" encoding="UTF-8"?><config>'
              f'<object id="{top}"><metadata key="name" value="{name}"/>'
              f'<metadata key="extruder" value="1"/>{"".join(cfg)}</object></config>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/><Default Extension="config" ContentType="application/xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", config)
    return out.getvalue()


@dataclass(frozen=True)
class PrintFiles:
    threemf: bytes
    primary_stl: bytes
    secondary_stl: bytes
    lost_detail: float


def make_card(svg: str, name: str, primary: str, secondary: str, spec: CardSpec = CardSpec()) -> PrintFiles:
    icon = load_icon(svg, spec.icon_size)
    # Turn over (a rotation, not a mirror) so the face lies on the bed.
    a, b = (m.rotate((0, 180, 0)).translate((0, 0, spec.thickness)) for m in build(spec, icon))
    parts = [("card", primary, a), ("icon and border", secondary, b)]
    return PrintFiles(threemf_bytes(name, parts), stl_bytes(a), stl_bytes(b),
                      lost_detail(icon, spec.min_feature))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("svg", type=Path)
    ap.add_argument("--primary", default="#D23A20")
    ap.add_argument("--secondary", default="#FFFFFF")
    ap.add_argument("--out", type=Path, default=Path("cards"))
    args = ap.parse_args()

    name = args.svg.stem
    files = make_card(args.svg.read_text(), name, args.primary, args.secondary)
    if files.lost_detail > 0.02:
        print(f"warning: {files.lost_detail:.0%} of this icon is too thin and may not print")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{name}.3mf").write_bytes(files.threemf)
    (args.out / f"{name}-primary.stl").write_bytes(files.primary_stl)
    (args.out / f"{name}-secondary.stl").write_bytes(files.secondary_stl)
    print(f"Wrote {args.out / name}.3mf. Add a pause at {CardSpec().pause_z:g} mm in the slicer, for the sticker.")


if __name__ == "__main__":
    main()
