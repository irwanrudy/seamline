"""Baca AOI (poligon) dari KML/KMZ, tanpa internet."""
from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pyproj import CRS, Transformer

Ring = list[tuple[float, float]]  # (lon, lat)


def _kml_bytes(path: Path) -> bytes:
    if path.suffix.lower() == ".kmz":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not names:
                raise ValueError("KMZ tidak berisi file .kml")
            name = "doc.kml" if "doc.kml" in names else names[0]
            return z.read(name)
    return path.read_bytes()


def read_aoi(path: str | Path) -> list[Ring]:
    """Semua cincin luar poligon di file, koordinat (lon, lat) WGS84."""
    root = ET.fromstring(_kml_bytes(Path(path)))
    rings: list[Ring] = []
    for el in root.iter():
        if el.tag.split("}")[-1] != "outerBoundaryIs":
            continue
        for c in el.iter():
            if c.tag.split("}")[-1] == "coordinates" and c.text:
                pts = []
                for tok in c.text.split():
                    parts = tok.split(",")
                    pts.append((float(parts[0]), float(parts[1])))
                if len(pts) >= 4:
                    rings.append(pts)
    if not rings:
        raise ValueError("Tidak ada poligon di file AOI")
    return rings


def ring_area_ha(ring: Ring, crs: CRS) -> float:
    """Luas (hektar) di CRS terproyeksi pilihan (rumus shoelace)."""
    if not crs.is_projected:
        raise ValueError("Luas butuh CRS terproyeksi (satuan meter)")
    t = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    xy = [t.transform(x, y) for x, y in ring]
    s = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))
    return abs(s) / 2 / 10_000
