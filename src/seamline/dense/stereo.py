"""Dense matching pasangan foto: rektifikasi + SGBM -> titik 3D di ruang SfM."""
from __future__ import annotations

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from ..sfm.reconstruct import Reconstruction


def _pose(rec: Reconstruction, i: int):
    r, t = rec.poses[i]
    return Rotation.from_rotvec(r).as_matrix(), np.asarray(t, float).reshape(3, 1)


def stereo_pair(rec: Reconstruction, i: int, j: int, path_i: str, path_j: str, scale: float = 0.25,
                block: int = 5, uniq: int = 8):
    """Kembalikan (titik Nx3 di ruang SfM, warna Nx3 uint8) dari pasangan (i, j)."""
    intr = rec.intr
    w, h = intr.width, intr.height
    sw, sh = round(w * scale), round(h * scale)
    K = np.array([[intr.f * scale, 0, intr.cx * scale], [0, intr.f * scale, intr.cy * scale], [0, 0, 1]])
    Ri, ti = _pose(rec, i)
    Rj, tj = _pose(rec, j)
    R = Rj @ Ri.T
    T = tj - R @ ti
    # Putar kerangka kamera (sumbu z) agar garis dasar horizontal: SGBM butuh epipolar horizontal.
    ang = np.pi - np.arctan2(T[1, 0], T[0, 0])
    Rz = Rotation.from_euler("z", ang).as_matrix()
    Rv, Tv = Rz @ R @ Rz.T, Rz @ T
    R1, R2, P1, P2, Q, _, _ = cv2.stereoRectify(K, None, K, None, (sw, sh), Rv, Tv, flags=cv2.CALIB_ZERO_DISPARITY, alpha=0)
    R1, R2 = R1 @ Rz, R2 @ Rz  # rektifikasi terhadap kerangka kamera asli
    m1 = cv2.initUndistortRectifyMap(K, None, R1, P1, (sw, sh), cv2.CV_16SC2)
    m2 = cv2.initUndistortRectifyMap(K, None, R2, P2, (sw, sh), cv2.CV_16SC2)
    gi = cv2.resize(cv2.imread(path_i), (sw, sh), interpolation=cv2.INTER_AREA)
    gj = cv2.resize(cv2.imread(path_j), (sw, sh), interpolation=cv2.INTER_AREA)
    ri, rj = cv2.remap(gi, *m1, cv2.INTER_LINEAR), cv2.remap(gj, *m2, cv2.INTER_LINEAR)

    # rentang disparitas dari titik SfM yang terlihat di kedua foto (+ margin)
    pts = rec.points
    Xi = (Ri @ pts.T + ti).T
    Xr = (R1 @ Xi.T).T
    Xj = (Rj @ pts.T + tj).T
    Xr2 = (R2 @ Xj.T).T
    ok = (Xr[:, 2] > 0) & (Xr2[:, 2] > 0)
    d = P1[0, 0] * Xr[ok, 0] / Xr[ok, 2] + P1[0, 2] - (P2[0, 0] * Xr2[ok, 0] / Xr2[ok, 2] + P2[0, 2])
    if ok.sum() < 20:
        return np.zeros((0, 3)), np.zeros((0, 3), np.uint8)
    lo, hi = np.percentile(d, [1, 99])
    span = hi - lo
    dmin = int(np.floor(lo - 0.3 * span - 8))
    ndisp = int(np.ceil((hi - lo + 0.6 * span + 16) / 16) * 16)
    sg = cv2.StereoSGBM_create(minDisparity=dmin, numDisparities=ndisp, blockSize=block,
                               P1=8 * 3 * block ** 2, P2=32 * 3 * block ** 2, disp12MaxDiff=1,
                               uniquenessRatio=uniq, speckleWindowSize=100, speckleRange=2,
                               mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
    disp = sg.compute(ri, rj).astype(np.float32) / 16.0
    valid = disp > dmin + 0.5
    xyz = cv2.reprojectImageTo3D(disp, Q, handleMissingValues=False)
    good = valid & np.isfinite(xyz).all(2) & (xyz[:, :, 2] > 0)
    Xrect = xyz[good]
    cols = ri[good][:, ::-1]
    Xc = (R1.T @ Xrect.T)  # kamera i
    world = (Ri.T @ (Xc - ti)).T
    return world, cols


def dense_points(rec: Reconstruction, paths: dict[int, str], pairs=None, scale: float = 0.25, verbose=print,
                 workers: int = 2):
    """Gabungkan titik dense dari pasangan foto berurutan (atau `pairs` yang diberikan).

    Pasangan dikerjakan paralel (OpenCV melepas GIL; SGBM sendiri sudah multi-thread, jadi 2 pekerja cukup)."""
    from concurrent.futures import ThreadPoolExecutor

    ids = sorted(rec.poses)
    pairs = pairs or list(zip(ids[:-1], ids[1:]))

    def one(ij):
        i, j = ij
        return stereo_pair(rec, i, j, paths[i], paths[j], scale)

    P, C = [], []
    with ThreadPoolExecutor(max(1, workers)) as ex:
        for (i, j), (X, c) in zip(pairs, ex.map(one, pairs)):
            verbose(f"  pasangan {i}-{j}: {len(X)} titik dense")
            P.append(X)
            C.append(c)
    return np.vstack(P), np.vstack(C)
