"""GCP: baca CSV koordinat lapangan + CSV pick piksel di foto, lalu triangulasi ke ruang SfM."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from ..sfm.reconstruct import Reconstruction, _triangulate_multi, _undistort
from scipy.spatial.transform import Rotation


def _rows(path: str | Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        sample = f.read(2048); f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
        rd = csv.DictReader(f, dialect=dialect)
        for r in rd:
            yield {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}


def _f(v: str) -> float:
    return float(v.replace(",", ".")) if v else float("nan")


def read_gcp(path) -> dict[str, np.ndarray]:
    """Kolom: nama, x, y, z (koordinat di CRS proyek; judul kolom boleh name/id/nama dan x/y/z, e/n/h)."""
    out = {}
    for r in _rows(path):
        name = r.get("nama") or r.get("name") or r.get("id") or r.get("gcp")
        x = r.get("x", r.get("e", r.get("easting")))
        y = r.get("y", r.get("n", r.get("northing")))
        z = r.get("z", r.get("h", r.get("elevation", "")))
        if not name or x is None or y is None:
            raise ValueError("CSV GCP butuh kolom: nama, x, y, z")
        out[name] = np.array([_f(x), _f(y), _f(z)])
    return out


def read_picks(path) -> list[tuple[str, str, float, float]]:
    """Kolom: gcp, foto (nama file), px, py (piksel di foto asli)."""
    out = []
    for r in _rows(path):
        out.append((r["gcp"], r["foto"], _f(r["px"]), _f(r["py"])))
    return out


def triangulate_picks(rec: Reconstruction, photo_index: dict[str, int], picks) -> dict[str, np.ndarray]:
    """Posisi 3D tiap GCP di ruang SfM dari pick pada >=2 foto yang sudah terdaftar."""
    by: dict[str, list[tuple[int, np.ndarray]]] = {}
    for name, foto, px, py in picks:
        i = photo_index.get(Path(foto).name)
        if i is not None and i in rec.poses:
            by.setdefault(name, []).append((i, np.array([px, py], float)))
    out = {}
    for name, obs in by.items():
        if len(obs) < 2:
            continue
        Ps, xs = [], []
        for i, uv in obs:
            r, t = rec.poses[i]
            Ps.append(np.hstack([Rotation.from_rotvec(r).as_matrix(), np.reshape(t, (3, 1))]))
            xs.append(_undistort(uv[None], rec.intr)[0])
        X = _triangulate_multi(Ps, xs)
        if X is not None:
            out[name] = X
    return out
