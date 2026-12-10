"""Grid DSM 2.5D dari titik 3D: median per sel, buang pencilan, isi lubang kecil."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation

from ..sfm.reconstruct import Reconstruction


@dataclass
class Raster:
    z: np.ndarray  # (H,W) float32, NaN = kosong; baris 0 = sisi y terbesar (utara)
    x0: float  # x sudut kiri
    y0: float  # y sudut atas
    cell: float

    @property
    def valid_fraction(self) -> float:
        return float(np.isfinite(self.z).mean())

    def sample(self, xy: np.ndarray) -> np.ndarray:
        c = ((xy[:, 0] - self.x0) / self.cell).astype(int)
        r = ((self.y0 - xy[:, 1]) / self.cell).astype(int)
        out = np.full(len(xy), np.nan)
        m = (c >= 0) & (c < self.z.shape[1]) & (r >= 0) & (r < self.z.shape[0])
        out[m] = self.z[r[m], c[m]]
        return out


def up_vector(rec: Reconstruction) -> np.ndarray:
    """Arah 'atas' di ruang SfM dari rata-rata sumbu optik kamera (foto nadir: sumbu optik menunjuk ke bawah)."""
    axes = np.array([Rotation.from_rotvec(r).as_matrix()[2] for r, _ in rec.poses.values()])
    a = axes.mean(0)
    return -a / np.linalg.norm(a)


def frame_from_up(up: np.ndarray, x_hint: np.ndarray | None = None) -> np.ndarray:
    """Matriks (3x3) baris = sumbu (e1, e2, up) ruang lokal tegak. Z = tinggi."""
    h = np.array([1.0, 0, 0]) if x_hint is None else x_hint
    e1 = h - up * (h @ up)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up, e1)
    return np.vstack([e1, e2, up])


def grid_dsm(xyz: np.ndarray, cell: float | None = None, max_hole_cells: int = 6, trim: float = 1.0) -> Raster:
    """xyz: titik di sistem dengan Z = tinggi. cell otomatis dari kerapatan titik bila None."""
    if len(xyz) == 0:
        raise ValueError("Tidak ada titik untuk DSM.")
    lo = np.percentile(xyz, trim, axis=0)
    hi = np.percentile(xyz, 100 - trim, axis=0)
    xyz = xyz[((xyz >= lo) & (xyz <= hi)).all(1)]
    area = (hi[0] - lo[0]) * (hi[1] - lo[1])
    if cell is None:
        cell = float(np.sqrt(area / len(xyz)) * 2.0)
    W = int(np.ceil((hi[0] - lo[0]) / cell)) + 1
    H = int(np.ceil((hi[1] - lo[1]) / cell)) + 1
    c = ((xyz[:, 0] - lo[0]) / cell).astype(int)
    r = ((hi[1] - xyz[:, 1]) / cell).astype(int)
    key = r * W + c
    order = np.lexsort((xyz[:, 2], key))  # urut per sel, lalu per tinggi: median = elemen tengah tiap segmen
    key, z = key[order], xyz[order, 2]
    uniq, start, cnt = np.unique(key, return_index=True, return_counts=True)
    med = (0.5 * (z[start + (cnt - 1) // 2] + z[start + cnt // 2])).astype(np.float32)
    grid = np.full(H * W, np.nan, np.float32)
    grid[uniq] = med
    grid = grid.reshape(H, W)
    # isi lubang kecil: nilai tetangga terdekat hanya bila jarak <= max_hole_cells
    if max_hole_cells > 0:
        nan = ~np.isfinite(grid)
        dist, (ri, ci) = ndimage.distance_transform_edt(nan, return_indices=True)
        fill = nan & (dist <= max_hole_cells)
        grid[fill] = grid[ri[fill], ci[fill]]
    return Raster(grid, float(lo[0]), float(hi[1]), cell)
