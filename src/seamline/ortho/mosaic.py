"""Ortorektifikasi per foto memakai DSM, mosaik dengan seamline otomatis, dan patch (edit seamline)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation

from ..dense.dsm import Raster
from ..sfm.reconstruct import Reconstruction


@dataclass
class Mosaic:
    rgb: np.ndarray  # (H,W,3) uint8
    label: np.ndarray  # (H,W) int16: indeks foto sumber per piksel, -1 = kosong
    x0: float
    y0: float
    cell: float

    def seam_overlay(self, color=(255, 0, 0)) -> np.ndarray:
        """Orto dengan garis seamline (batas antar foto sumber) berwarna."""
        out = self.rgb.copy()
        lab = self.label
        edge = np.zeros(lab.shape, bool)
        edge[:, 1:] |= lab[:, 1:] != lab[:, :-1]
        edge[1:, :] |= lab[1:, :] != lab[:-1, :]
        edge &= lab >= 0
        edge = cv2.dilate(edge.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        out[edge] = color
        return out

    def xy_to_px(self, xy: np.ndarray) -> np.ndarray:
        return np.c_[(xy[:, 0] - self.x0) / self.cell, (self.y0 - xy[:, 1]) / self.cell]


def _fill_nan(z: np.ndarray) -> np.ndarray:
    nan = ~np.isfinite(z)
    if not nan.any():
        return z
    if nan.all():
        return np.zeros_like(z)
    _, (ri, ci) = ndimage.distance_transform_edt(nan, return_indices=True)
    return z[ri, ci]


def _project(X, pose, intr, shape):
    """X (N,3) ruang SfM -> (u,v) piksel foto, depth. """
    R = Rotation.from_rotvec(pose[0]).as_matrix()
    Xc = X @ R.T + np.asarray(pose[1])
    z = Xc[:, 2]
    xn = Xc[:, :2] / np.where(z[:, None] > 1e-9, z[:, None], np.nan)
    d = 1 + intr.k1 * (xn ** 2).sum(1, keepdims=True)
    uv = intr.f * xn * d + [intr.cx, intr.cy]
    return uv, z


def orthomosaic(rec: Reconstruction, load: Callable[[int], np.ndarray], dsm: Raster,
                A: np.ndarray, b: np.ndarray, cell: float | None = None,
                patches: list[tuple[int, np.ndarray]] | None = None, feather_px: float = 3.0,
                verbose=print) -> Mosaic:
    """dsm: raster di sistem dunia/lokal L; X_sfm = A^-1 (L - b).
    patches: daftar (indeks_foto, poligon Nx2 dalam koordinat L) — dipaksa dari foto itu, diterapkan berurutan."""
    cell = cell or dsm.cell / 4
    Hd, Wd = dsm.z.shape
    W, H = int(round(Wd * dsm.cell / cell)), int(round(Hd * dsm.cell / cell))
    z = cv2.resize(_fill_nan(dsm.z).astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    xs = dsm.x0 + (np.arange(W) + 0.5) * cell
    ys = dsm.y0 - (np.arange(H) + 0.5) * cell
    gx, gy = np.meshgrid(xs, ys)
    L = np.stack([gx, gy, z], -1).reshape(-1, 3)
    X = (L - b) @ np.linalg.inv(A).T

    ids = sorted(rec.poses)
    colors, valid, score = {}, {}, {}
    margin = 4
    for k in ids:
        img = load(k)
        h, w = img.shape[:2]
        uv, depth = _project(X, rec.poses[k], rec.intr, img.shape)
        u, v = uv[:, 0].reshape(H, W).astype(np.float32), uv[:, 1].reshape(H, W).astype(np.float32)
        ok = (depth.reshape(H, W) > 0) & (u >= margin) & (u < w - margin) & (v >= margin) & (v < h - margin)
        col = cv2.remap(img, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        r = np.hypot(u - rec.intr.cx, v - rec.intr.cy) / np.hypot(w, h)  # jarak dari pusat foto (dekat nadir = kecil)
        colors[k], valid[k], score[k] = col.astype(np.float32), ok, np.where(ok, r, np.inf)
        verbose(f"  foto {k}: menutup {ok.mean() * 100:.0f}% area")

    stack = np.stack([score[k] for k in ids])
    best = stack.argmin(0)
    label = np.where(np.isfinite(stack.min(0)), np.array(ids)[best], -1).astype(np.int16)

    for k, ring in patches or []:
        if k not in valid:
            raise ValueError(f"Foto {k} tidak terdaftar di SfM; patch dilewati.")
        px = np.c_[(ring[:, 0] - dsm.x0) / cell, (dsm.y0 - ring[:, 1]) / cell]
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, [np.round(px).astype(np.int32)], 1)
        label[(m > 0) & valid[k]] = k

    # gabung dengan feathering di sepanjang seamline
    acc = np.zeros((H, W, 3), np.float32)
    wsum = np.zeros((H, W), np.float32)
    for k in ids:
        m = ((label == k) & valid[k]).astype(np.float32)
        if not m.any():
            continue
        wgt = cv2.GaussianBlur(m, (0, 0), feather_px) * valid[k] if feather_px > 0 else m
        acc += colors[k] * wgt[..., None]
        wsum += wgt
    rgb = np.where(wsum[..., None] > 1e-4, acc / np.maximum(wsum[..., None], 1e-4), 0)
    return Mosaic(np.clip(rgb, 0, 255).astype(np.uint8), label, dsm.x0, dsm.y0, cell)
