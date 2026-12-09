"""Pilih pasangan foto yang perlu dicocokkan (matching) memakai GPS, supaya tidak all-vs-all."""
from __future__ import annotations

import numpy as np

from ..photos.exif import PhotoMeta
from ..photos.qc import _local_xy


def select_pairs(metas: list[PhotoMeta], k: int = 8, max_dist_m: float | None = None) -> list[tuple[int, int]]:
    """Pasangan (i, j), i<j: tiap foto dipasangkan dengan k tetangga GPS terdekat.

    Foto tanpa GPS dipasangkan dengan semua foto lain (aman, tapi lebih lambat).
    max_dist_m membatasi jarak; None = tanpa batas.
    """
    n = len(metas)
    xy = _local_xy(metas)
    has = np.isfinite(xy[:, 0])
    pairs: set[tuple[int, int]] = set()

    idx = np.where(has)[0]
    if len(idx) >= 2:
        p = xy[idx]
        d = np.linalg.norm(p[:, None] - p[None], axis=2)
        np.fill_diagonal(d, np.inf)
        for a in range(len(idx)):
            order = np.argsort(d[a])[: min(k, len(idx) - 1)]
            for b in order:
                if max_dist_m is None or d[a, b] <= max_dist_m:
                    i, j = sorted((int(idx[a]), int(idx[b])))
                    pairs.add((i, j))

    for i in np.where(~has)[0]:
        for j in range(n):
            if j != i:
                pairs.add(tuple(sorted((int(i), j))))
    return sorted(pairs)
