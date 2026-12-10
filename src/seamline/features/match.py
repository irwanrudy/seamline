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


def match_pair(a: Features, b: Features, ratio: float = 0.8, ransac_px: float = 3.0, min_inliers: int = 15):
    """Kembalikan array indeks (M,2) inlier, atau None bila gagal. Juga jumlah kandidat mentah."""
    if len(a) < 8 or len(b) < 8:
        return None, 0
    bf = cv2.BFMatcher(cv2.NORM_L2)
    ab = bf.knnMatch(a.desc, b.desc, k=2)
    ba = bf.knnMatch(b.desc, a.desc, k=1)
    back = {m[0].queryIdx: m[0].trainIdx for m in ba if m}
    cand = [
        (m[0].queryIdx, m[0].trainIdx)
        for m in ab
        if len(m) == 2 and m[0].distance < ratio * m[1].distance and back.get(m[0].trainIdx) == m[0].queryIdx
    ]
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


def match_all(feats: list[Features], pairs: list[tuple[int, int]], **kw) -> list[PairMatch]:
    out = []
    for i, j in pairs:
        idx, n_raw = match_pair(feats[i], feats[j], **kw)
        if idx is not None:
            out.append(PairMatch(i, j, idx, n_raw))
    return out
