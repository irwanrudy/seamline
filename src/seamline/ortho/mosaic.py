"""Ortorektifikasi per foto memakai DSM, mosaik dengan seamline otomatis, dan patch (edit seamline)."""
from __future__ import annotations

import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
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


def _project(X, pose, intr, shape=None):
    """X (N,3) ruang SfM -> (u,v) piksel foto, depth. Float32 (cukup: galat << 0,01 piksel)."""
    R = Rotation.from_rotvec(pose[0]).as_matrix().astype(np.float32)
    Xc = X @ R.T + np.asarray(pose[1], np.float32)
    z = Xc[:, 2]
    zs = np.where(z > 1e-9, z, np.float32(np.nan))
    xn = Xc[:, :2] / zs[:, None]
    d = 1 + np.float32(intr.k1) * (xn ** 2).sum(1, keepdims=True)
    uv = np.float32(intr.f) * xn * d + np.array([intr.cx, intr.cy], np.float32)
    return uv, z


class _ImageCache:
    """LRU kecil agar foto tidak dibaca ulang tiap tile (aman untuk banyak thread)."""

    def __init__(self, load, size):
        self.load, self.size, self.d, self.lock = load, size, OrderedDict(), threading.Lock()

    def get(self, k):
        with self.lock:
            if k in self.d:
                self.d.move_to_end(k)
                return self.d[k]
        img = self.load(k)
        with self.lock:
            self.d[k] = img
            while len(self.d) > self.size:
                self.d.popitem(last=False)
        return img


def _dsm_sampler(zfill: np.ndarray, dsm: Raster):
    """Tinggi DSM (interpolasi bilinear) di koordinat dunia/lokal L."""
    def sample(x, y):
        mx = ((x - dsm.x0) / dsm.cell - 0.5).astype(np.float32)
        my = ((dsm.y0 - y) / dsm.cell - 0.5).astype(np.float32)
        return cv2.remap(zfill, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return sample


def orthomosaic(rec: Reconstruction, load: Callable[[int], np.ndarray], dsm: Raster,
                A: np.ndarray, b: np.ndarray, cell: float | None = None,
                patches: list[tuple[int, np.ndarray]] | None = None, feather_px: float = 3.0,
                verbose=print, tile: int = 768, workers: int = 4, cache: int = 8) -> Mosaic:
    """dsm: raster di sistem dunia/lokal L; X_sfm = A^-1 (L - b).
    patches: daftar (indeks_foto, poligon Nx2 dalam koordinat L) — dipaksa dari foto itu, diterapkan berurutan.

    Diproses per tile (`tile` piksel + pinggiran untuk feather) dan hanya dengan foto yang menutup tile itu,
    jadi memori tidak bergantung pada jumlah foto. Hasil per piksel sama dengan proses satu blok."""
    cell = cell or dsm.cell / 4
    Hd, Wd = dsm.z.shape
    W, H = int(round(Wd * dsm.cell / cell)), int(round(Hd * dsm.cell / cell))
    zfill = _fill_nan(dsm.z).astype(np.float32)
    zs = _dsm_sampler(zfill, dsm)
    Ainv_T = np.linalg.inv(A).T
    ids = sorted(rec.poses)
    halo = int(np.ceil(3 * feather_px)) + 1
    margin = 4

    def to_sfm(gx, gy):
        L = np.stack([gx, gy, zs(gx, gy)], -1).reshape(-1, 3)
        return ((L - b) @ Ainv_T).astype(np.float32)

    def project_k(k, X, w, h, shape):
        uv, depth = _project(X, rec.poses[k], rec.intr, None)
        u, v = uv[:, 0].reshape(shape).astype(np.float32), uv[:, 1].reshape(shape).astype(np.float32)
        ok = (depth.reshape(shape) > 0) & (u >= margin) & (u < w - margin) & (v >= margin) & (v < h - margin)
        return u, v, ok

    # --- peta liputan kasar: foto mana menutup bagian mana (untuk memilih foto per tile) ---
    cs = 32
    Wc, Hc = (W + cs - 1) // cs, (H + cs - 1) // cs
    gx, gy = np.meshgrid(dsm.x0 + (np.arange(Wc) * cs + cs / 2) * cell, dsm.y0 - (np.arange(Hc) * cs + cs / 2) * cell)
    Xc = to_sfm(gx, gy)
    size = {k: (rec.intr.width, rec.intr.height) for k in ids}
    cover = {}
    for k in ids:
        w, h = size[k]
        cover[k] = project_k(k, Xc, w, h, (Hc, Wc))[2]
        cover[k] = cv2.dilate(cover[k].astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        verbose(f"  foto {k}: menutup {cover[k].mean() * 100:.0f}% area")

    patch_px = []
    for k, ring in patches or []:
        if k not in rec.poses:
            raise ValueError(f"Foto {k} tidak terdaftar di SfM; patch dilewati.")
        patch_px.append((k, np.round(np.c_[(ring[:, 0] - dsm.x0) / cell, (dsm.y0 - ring[:, 1]) / cell]).astype(np.int32)))

    rgb_out = np.zeros((H, W, 3), np.uint8)
    label_out = np.full((H, W), -1, np.int16)
    images = _ImageCache(load, cache)

    def do_tile(r0, c0):
        r1, c1 = min(r0 + tile, H), min(c0 + tile, W)
        R0, R1, C0, C1 = max(r0 - halo, 0), min(r1 + halo, H), max(c0 - halo, 0), min(c1 + halo, W)
        cand = [k for k in ids if cover[k][R0 // cs: (R1 - 1) // cs + 1, C0 // cs: (C1 - 1) // cs + 1].any()]
        if not cand:
            return
        th, tw = R1 - R0, C1 - C0
        gx, gy = np.meshgrid(dsm.x0 + (np.arange(C0, C1) + 0.5) * cell, dsm.y0 - (np.arange(R0, R1) + 0.5) * cell)
        X = to_sfm(gx, gy)
        uvs, valid, score = {}, {}, []
        for k in cand:
            img = images.get(k)
            h, w = img.shape[:2]
            u, v, ok = project_k(k, X, w, h, (th, tw))
            uvs[k], valid[k] = (u, v), ok
            r = np.hypot(u - rec.intr.cx, v - rec.intr.cy) / np.hypot(w, h)  # jarak dari pusat foto (dekat nadir = kecil)
            score.append(np.where(ok, r, np.inf))
        stack = np.stack(score)
        label = np.where(np.isfinite(stack.min(0)), np.array(cand)[stack.argmin(0)], -1).astype(np.int16)
        del stack, score
        for k, px in patch_px:
            if k not in valid:
                continue
            m = np.zeros((th, tw), np.uint8)
            cv2.fillPoly(m, [px - [C0, R0]], 1)
            label[(m > 0) & valid[k]] = k
        acc = np.zeros((th, tw, 3), np.float32)
        wsum = np.zeros((th, tw), np.float32)
        for k in cand:
            m = ((label == k) & valid[k]).astype(np.float32)
            if not m.any():
                continue  # foto ini tidak menyumbang apa pun di tile: lewati remap warna
            wgt = cv2.GaussianBlur(m, (0, 0), feather_px) * valid[k] if feather_px > 0 else m
            u, v = uvs[k]
            col = cv2.remap(images.get(k), u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            acc += col * wgt[..., None]
            wsum += wgt
        rgb = np.where(wsum[..., None] > 1e-4, acc / np.maximum(wsum[..., None], 1e-4), 0)
        sl = (slice(r0 - R0, r1 - R0), slice(c0 - C0, c1 - C0))
        rgb_out[r0:r1, c0:c1] = np.clip(rgb[sl], 0, 255).astype(np.uint8)
        label_out[r0:r1, c0:c1] = label[sl]

    tiles = [(r, c) for r in range(0, H, tile) for c in range(0, W, tile)]
    verbose(f"  {len(tiles)} tile @ {tile}px, {workers} thread")
    if workers > 1:
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(lambda rc: do_tile(*rc), tiles))
    else:
        for rc in tiles:
            do_tile(*rc)
    return Mosaic(rgb_out, label_out, dsm.x0, dsm.y0, cell)
