"""QC foto: blur, eksposur, GPS hilang, duplikat, GSD & overlap perkiraan."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from .exif import PhotoMeta

# Ambang bawaan; bisa disesuaikan per proyek.
BLUR_MIN = 60.0  # varians Laplacian (gambar 1000 px) di bawah ini = curiga blur
DARK_MAX = 40.0  # rata-rata abu-abu di bawah ini = terlalu gelap
BRIGHT_MIN = 215.0
CLIP_MAX = 0.10  # porsi piksel jenuh (<=3 atau >=252) di atas ini = bermasalah
MIN_SPACING_M = 0.5  # dua foto lebih dekat dari ini = duplikat posisi
EARTH_R = 6371008.8


@dataclass
class PhotoQC:
    path: str
    blur_score: float | None = None
    mean_gray: float | None = None
    clipped: float | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


@dataclass
class QCReport:
    photos: list[PhotoQC]
    n_photos: int = 0
    n_with_gps: int = 0
    gsd_cm: float | None = None
    median_spacing_m: float | None = None
    est_overlap: float | None = None  # perkiraan overlap antar tetangga terdekat (0-1)
    notes: list[str] = field(default_factory=list)

    @property
    def n_flagged(self) -> int:
        return sum(1 for p in self.photos if not p.ok)


def image_stats(path: str, max_side: int = 1000) -> tuple[float, float, float]:
    """(blur_score, mean_gray, clipped_fraction) dihitung di gambar yang diperkecil."""
    with Image.open(path) as im:
        im.draft("L", (max_side * 2, max_side * 2))  # percepat JPEG
        g = im.convert("L")
        g.thumbnail((max_side, max_side))
        a = np.asarray(g, dtype=np.float32)
    lap = (
        -4 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]
    )
    return float(lap.var()), float(a.mean()), float(((a <= 3) | (a >= 252)).mean())


def _local_xy(metas: list[PhotoMeta]) -> np.ndarray:
    """Koordinat meter lokal (equirectangular) untuk foto ber-GPS; NaN jika tak ada."""
    pts = np.full((len(metas), 2), np.nan)
    ref = next((m for m in metas if m.has_gps), None)
    if ref is None:
        return pts
    lat0 = math.radians(ref.lat)
    for i, m in enumerate(metas):
        if m.has_gps:
            pts[i, 0] = math.radians(m.lon - ref.lon) * EARTH_R * math.cos(lat0)
            pts[i, 1] = math.radians(m.lat - ref.lat) * EARTH_R
    return pts


def gsd_cm(meta: PhotoMeta, height_m: float) -> float | None:
    """GSD (cm/piksel) dari fokal, tinggi terbang, dan lebar sensor turunan 35mm-equiv."""
    if not (meta.focal_mm and meta.focal_35mm and meta.width and height_m > 0):
        return None
    diag_ratio = meta.focal_35mm / meta.focal_mm  # crop factor
    sensor_w_mm = 36.0 / diag_ratio if meta.width >= meta.height else 24.0 / diag_ratio
    return sensor_w_mm * height_m * 100 / (meta.focal_mm * meta.width)


def run_qc(metas: list[PhotoMeta], with_pixels: bool = True) -> QCReport:
    rep = QCReport(photos=[], n_photos=len(metas))
    xy = _local_xy(metas)
    rep.n_with_gps = int(np.isfinite(xy[:, 0]).sum())

    for m in metas:
        q = PhotoQC(path=m.path)
        if with_pixels:
            try:
                q.blur_score, q.mean_gray, q.clipped = image_stats(m.path)
            except Exception as e:  # file rusak
                q.issues.append(f"tidak bisa dibaca: {e}")
            else:
                if q.blur_score < BLUR_MIN:
                    q.issues.append("blur")
                if q.mean_gray < DARK_MAX:
                    q.issues.append("terlalu gelap")
                if q.mean_gray > BRIGHT_MIN:
                    q.issues.append("terlalu terang")
                if q.clipped > CLIP_MAX:
                    q.issues.append("banyak piksel jenuh")
        if not m.has_gps:
            q.issues.append("tanpa GPS")
        rep.photos.append(q)

    # Duplikat posisi + jarak tetangga terdekat
    idx = np.where(np.isfinite(xy[:, 0]))[0]
    if len(idx) >= 2:
        p = xy[idx]
        d = np.linalg.norm(p[:, None] - p[None], axis=2)
        np.fill_diagonal(d, np.inf)
        nn = d.min(axis=1)
        rep.median_spacing_m = float(np.median(nn))
        for k, i in enumerate(idx):
            if nn[k] < MIN_SPACING_M:
                rep.photos[i].issues.append("posisi duplikat (hampir sama dgn foto lain)")

    # Tinggi terbang & GSD (pakai foto pertama yang punya fokal)
    heights = [m.rel_alt for m in metas if m.rel_alt]
    h = float(np.median(heights)) if heights else None
    if h:
        for m in metas:
            g = gsd_cm(m, h)
            if g:
                rep.gsd_cm = g
                if rep.median_spacing_m and m.focal_mm and m.focal_35mm:
                    short = (24.0 if m.width >= m.height else 36.0) / (m.focal_35mm / m.focal_mm)
                    foot = short * h / m.focal_mm  # sisi pendek footprint (m)
                    rep.est_overlap = max(0.0, 1 - rep.median_spacing_m / foot)
                break
    else:
        rep.notes.append("Tinggi relatif (XMP) tidak ada; GSD & overlap tidak dihitung.")
    if rep.n_with_gps < rep.n_photos:
        rep.notes.append(f"{rep.n_photos - rep.n_with_gps} foto tanpa GPS.")
    return rep
