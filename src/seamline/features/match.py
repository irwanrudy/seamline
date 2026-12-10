"""Cocokkan fitur dua foto: rasio Lowe + mutual check + verifikasi geometri (RANSAC)."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .detect import Features


@dataclass
class PairMatch:
    i: int
    j: int
    idx: np.ndarray  # (M,2) indeks fitur (foto i, foto j) yang lolos verifikasi
    n_raw: int  # jumlah kandidat sebelum verifikasi geometri

    @property
    def n_inliers(self) -> int:
        return len(self.idx)


def _top2(q: np.ndarray, t: np.ndarray, chunk: int = 1024, need_second: bool = True):
    """Untuk tiap baris q: jarak^2 terdekat, terdekat kedua, dan indeks terdekat di t (deskriptor berpanjang 1)."""
    n = len(q)
    d1, d2, nn = np.empty(n, np.float32), np.full(n, np.inf, np.float32), np.empty(n, np.int64)
    for s0 in range(0, n, chunk):
        sim = q[s0:s0 + chunk] @ t.T
        r = np.arange(len(sim))
        j = sim.argmax(1)
        v1 = sim[r, j]
        nn[s0:s0 + chunk], d1[s0:s0 + chunk] = j, 2 - 2 * v1
        if need_second and sim.shape[1] >= 2:
            sim[r, j] = -np.inf  # argmax dua kali jauh lebih cepat daripada argpartition
            d2[s0:s0 + chunk] = 2 - 2 * sim.max(1)
    return np.maximum(d1, 0), np.maximum(d2, 0), nn


def match_pair(a: Features, b: Features, ratio: float = 0.8, ransac_px: float = 3.0, min_inliers: int = 15):
    """Kembalikan array indeks (M,2) inlier, atau None bila gagal. Juga jumlah kandidat mentah."""
    if len(a) < 8 or len(b) < 8:
        return None, 0
    # RootSIFT berpanjang 1 -> jarak^2 = 2 - 2*dot. Perkalian matriks (BLAS) jauh lebih cepat daripada BFMatcher.
    da, db = a.desc, b.desc
    d1, d2, nn_ab = _top2(da, db)
    _, _, nn_ba = _top2(db, da, need_second=False)
    ratio_ok = d1 < (ratio * ratio) * d2  # (rasio jarak)^2
    qi = np.where(ratio_ok & (nn_ba[nn_ab] == np.arange(len(da))))[0]
    cand = list(zip(qi.tolist(), nn_ab[qi].tolist()))
    n_raw = len(cand)
    if n_raw < min_inliers:
        return None, n_raw
    idx = np.array(cand, np.int32)
    pa, pb = a.xy[idx[:, 0]], b.xy[idx[:, 1]]
    F, mask = cv2.findFundamentalMat(pa, pb, cv2.USAC_MAGSAC, ransac_px, 0.999, 10000)
    if F is None or mask is None:
        return None, n_raw
    keep = idx[mask.ravel().astype(bool)]
    return (keep if len(keep) >= min_inliers else None), n_raw


def match_all(feats: list[Features], pairs: list[tuple[int, int]], workers: int = 1, **kw) -> list[PairMatch]:
    def one(ij):
        i, j = ij
        idx, n_raw = match_pair(feats[i], feats[j], **kw)
        return None if idx is None else PairMatch(i, j, idx, n_raw)

    if workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(workers) as ex:
            out = list(ex.map(one, pairs))
    else:
        out = [one(ij) for ij in pairs]
    return [m for m in out if m is not None]
