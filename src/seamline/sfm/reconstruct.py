"""SfM inkremental: track fitur -> pasangan awal -> registrasi PnP -> triangulasi -> bundle adjustment.

Catatan: pada jalur terbang lurus dengan kamera sejajar (nadir), fokus dan skala kedalaman saling
meniadakan (ambigu), sehingga intrinsik DEFAULT-nya tidak ikut dioptimasi dan dipakai dari kalibrasi
DJI (XMP). Aktifkan refine_intrinsics hanya bila ada jalur silang/kemiringan kamera.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import csr_matrix
from scipy.spatial.transform import Rotation

from ..features.detect import Features
from ..features.match import PairMatch
from .camera import Intrinsics


@dataclass
class Reconstruction:
    intr: Intrinsics
    poses: dict[int, tuple[np.ndarray, np.ndarray]]  # img -> (rvec(3), t(3)); X_cam = R X + t
    points: np.ndarray  # (P,3), skala sembarang (belum georeferensi)
    obs: list[tuple[int, int, float, float]]  # (img, point_idx, x, y) piksel
    rms_px: float = 0.0
    log: list[str] = field(default_factory=list)

    @property
    def centers(self) -> dict[int, np.ndarray]:
        return {i: -Rotation.from_rotvec(r).inv().apply(t) for i, (r, t) in self.poses.items()}

    def save(self, f: str) -> None:
        ids = sorted(self.poses)
        np.savez_compressed(
            f, ids=ids, rvec=[self.poses[i][0] for i in ids], t=[self.poses[i][1] for i in ids],
            points=self.points, obs=np.array(self.obs, float).reshape(-1, 4),
            intr=[self.intr.f, self.intr.cx, self.intr.cy, self.intr.k1, self.intr.width, self.intr.height],
            rms=self.rms_px)


    @classmethod
    def load(cls, f: str) -> "Reconstruction":
        z = np.load(f)
        i = z["intr"]
        intr = Intrinsics(float(i[0]), float(i[1]), float(i[2]), float(i[3]), int(i[4]), int(i[5]))
        poses = {int(k): (r.copy(), t.copy()) for k, r, t in zip(z["ids"], z["rvec"], z["t"])}
        obs = [(int(a), int(b), float(c), float(d)) for a, b, c, d in z["obs"]]
        return cls(intr, poses, z["points"], obs, float(z["rms"]))


# ---------- proyeksi ----------
def project(R: Rotation, t, X, intr_f, cx, cy, k1):
    Xc = R.apply(X) + t
    xn = Xc[:, :2] / Xc[:, 2:3]
    d = 1 + k1 * (xn ** 2).sum(1, keepdims=True)
    return intr_f * xn * d + np.array([cx, cy])


def _undistort(xy, intr: Intrinsics):
    """Piksel -> koordinat ter-normalisasi bebas distorsi (iterasi sederhana)."""
    xn = (xy - [intr.cx, intr.cy]) / intr.f
    u = xn.copy()
    for _ in range(5):
        u = xn / (1 + intr.k1 * (u ** 2).sum(1, keepdims=True))
    return u


# ---------- track ----------
def build_tracks(feats: list[Features], matches: list[PairMatch]):
    """Gabungkan pasangan fitur menjadi track (union-find). Buang track yang ambigu."""
    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for m in matches:
        for fi, fj in m.idx:
            ra, rb = find((m.i, int(fi))), find((m.j, int(fj)))
            if ra != rb:
                parent[ra] = rb
    groups: dict = {}
    for node in list(parent):
        groups.setdefault(find(node), []).append(node)
    tracks = []
    for nodes in groups.values():
        imgs = [n[0] for n in nodes]
        if len(nodes) >= 2 and len(set(imgs)) == len(imgs):
            tracks.append({n[0]: n[1] for n in nodes})
    return tracks  # list[{img: feat_idx}]


def _tri_angle(c1, c2, X):
    a, b = X - c1, X - c2
    cosv = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-12)
    return np.degrees(np.arccos(np.clip(cosv, -1, 1)))


def _triangulate_multi(Ps, xs):
    """DLT dari >=2 pandangan. Ps: list (3x4) pada koordinat ternormalisasi, xs: list (2,)."""
    A = []
    for P, x in zip(Ps, xs):
        A.append(x[0] * P[2] - P[0])
        A.append(x[1] * P[2] - P[1])
    _, _, vt = np.linalg.svd(np.array(A))
    X = vt[-1]
    return X[:3] / X[3] if abs(X[3]) > 1e-12 else None


# ---------- bundle adjustment ----------
def bundle_adjust(intr: Intrinsics, poses, points, obs, fix_cam, refine_intr=True, max_nfev=50, tol=1e-8):
    cams = sorted(poses)
    cidx = {c: k for k, c in enumerate(cams)}
    free = [c for c in cams if c != fix_cam]
    fidx = {c: k for k, c in enumerate(free)}
    nc, npnt = len(free), len(points)
    o = np.array(obs, float)
    oc = o[:, 0].astype(int)
    op = o[:, 1].astype(int)
    uv = o[:, 2:4]
    fixed_r = Rotation.from_rotvec(poses[fix_cam][0])
    fixed_t = np.array(poses[fix_cam][1])
    n_cam_par = 6 * nc
    n_intr = 2 if refine_intr else 0

    x0 = np.concatenate([
        np.array([np.r_[poses[c][0], poses[c][1]] for c in free]).ravel(),
        points.ravel(), [intr.f, intr.k1][:n_intr] if refine_intr else []])

    def unpack(x):
        cp = x[:n_cam_par].reshape(nc, 6)
        pts = x[n_cam_par:n_cam_par + 3 * npnt].reshape(npnt, 3)
        f, k1 = (x[-2], x[-1]) if refine_intr else (intr.f, intr.k1)
        return cp, pts, f, k1

    is_fixed = np.array([c == fix_cam for c in oc])
    fr = np.array([fidx.get(c, 0) for c in oc])

    def resid(x):
        cp, pts, f, k1 = unpack(x)
        P = pts[op]
        out = np.empty((len(o), 2))
        if (~is_fixed).any():
            m = ~is_fixed
            R = Rotation.from_rotvec(cp[fr[m], :3])
            Xc = R.apply(P[m]) + cp[fr[m], 3:6]
            out[m] = _proj_cam(Xc, f, intr.cx, intr.cy, k1)
        if is_fixed.any():
            Xc = fixed_r.apply(P[is_fixed]) + fixed_t
            out[is_fixed] = _proj_cam(Xc, f, intr.cx, intr.cy, k1)
        return (out - uv).ravel()

    # Jacobian sparse: tiap pengamatan hanya bergantung pada 1 kamera (6), 1 titik (3), dan intrinsik (n_intr).
    # Turunan numerik (beda pusat) dihitung vektor per-pengamatan, bukan lewat evaluasi seluruh residual.
    m_free = ~is_fixed

    def obs_proj(rv, t, P, f, k1):
        return _proj_cam(Rotation.from_rotvec(rv).apply(P) + t, f, intr.cx, intr.cy, k1)

    # struktur kolom/baris (tetap sepanjang optimasi)
    ob = np.arange(len(o))
    row2 = np.stack([2 * ob, 2 * ob + 1], 1)  # (n,2)
    cam_cols = np.where(m_free[:, None], 6 * fr[:, None] + np.arange(6)[None], -1)  # (n,6)
    pt_cols = n_cam_par + 3 * op[:, None] + np.arange(3)[None]  # (n,3)
    in_cols = n_cam_par + 3 * npnt + np.arange(n_intr)[None, :].repeat(len(o), 0)  # (n,n_intr)
    all_cols = np.concatenate([cam_cols, pt_cols, in_cols], 1)  # (n, 6+3+n_intr)
    rr = np.repeat(row2[:, :, None], all_cols.shape[1], 2)  # (n,2,k)
    cc = np.repeat(all_cols[:, None, :], 2, 1)
    keep = cc >= 0
    jr, jc = rr[keep], cc[keep]

    def jac(x):
        cp, pts, f, k1 = unpack(x)
        rv = np.where(m_free[:, None], cp[fr, :3], fixed_r.as_rotvec())
        tt = np.where(m_free[:, None], cp[fr, 3:6], fixed_t)
        P = pts[op]
        base = [rv, tt, P]
        blocks = []  # tiap blok: (n,2,k)
        for q in (0, 1, 2):
            cols = []
            for d in range(3):
                h = 1e-6
                lo, hi = [a.copy() for a in base], [a.copy() for a in base]
                lo[q][:, d] -= h
                hi[q][:, d] += h
                cols.append((obs_proj(*hi, f, k1) - obs_proj(*lo, f, k1)) / (2 * h))
            blocks.append(np.stack(cols, 2))
        J_cam = np.concatenate([blocks[0], blocks[1]], 2)  # (n,2,6)
        J_pt = blocks[2]
        parts = [J_cam, J_pt]
        if refine_intr:
            hf, hk = 1e-2, 1e-6
            jf = (obs_proj(rv, tt, P, f + hf, k1) - obs_proj(rv, tt, P, f - hf, k1)) / (2 * hf)
            jk = (obs_proj(rv, tt, P, f, k1 + hk) - obs_proj(rv, tt, P, f, k1 - hk)) / (2 * hk)
            parts.append(np.stack([jf, jk], 2))
        Jall = np.concatenate(parts, 2)  # (n,2,k)
        return csr_matrix((Jall[keep], (jr, jc)), shape=(2 * len(o), len(x0)))

    sol = least_squares(resid, x0, jac=jac, loss="huber", f_scale=2.0, x_scale="jac",
                        method="trf", max_nfev=max_nfev, ftol=tol, xtol=tol)
    cp, pts, f, k1 = unpack(sol.x)
    new_poses = {fix_cam: poses[fix_cam]}
    for c in free:
        new_poses[c] = (cp[fidx[c], :3].copy(), cp[fidx[c], 3:6].copy())
    new_intr = Intrinsics(f, intr.cx, intr.cy, k1, intr.width, intr.height)
    r = resid(sol.x).reshape(-1, 2)
    return new_poses, pts, new_intr, np.linalg.norm(r, axis=1)


def _proj_cam(Xc, f, cx, cy, k1):
    xn = Xc[:, :2] / Xc[:, 2:3]
    d = 1 + k1 * (xn ** 2).sum(1, keepdims=True)
    return f * xn * d + np.array([cx, cy])


# ---------- pipeline ----------
def reconstruct(feats: list[Features], matches: list[PairMatch], intr: Intrinsics,
                min_angle_deg: float = 1.0, max_reproj_px: float = 4.0, refine_intrinsics: bool = False,
                verbose=print) -> Reconstruction:
    log: list[str] = []

    def say(s):
        log.append(s)
        verbose(s)

    tracks = build_tracks(feats, matches)
    say(f"Track: {len(tracks)}")
    if not tracks:
        raise ValueError("Tidak ada track; matching belum menghasilkan pasangan.")
    n_img = len(feats)
    px = lambda im, fi: feats[im].xy[fi]

    # --- pasangan awal: banyak inlier + sudut triangulasi cukup ---
    best = None
    for m in sorted(matches, key=lambda m: -m.n_inliers)[:10]:
        a, b = _undistort(feats[m.i].xy[m.idx[:, 0]], intr), _undistort(feats[m.j].xy[m.idx[:, 1]], intr)
        E, mask = cv2.findEssentialMat(a, b, np.eye(3), cv2.RANSAC, 0.999, 1.5 / intr.f)
        if E is None or E.shape != (3, 3):
            continue
        n, R, t, mk = cv2.recoverPose(E, a, b, np.eye(3), mask=mask.copy())
        sel = mk.ravel() > 0
        if sel.sum() < 30:
            continue
        P1, P2 = np.hstack([np.eye(3), np.zeros((3, 1))]), np.hstack([R, t])
        Xh = cv2.triangulatePoints(P1, P2, a[sel].T, b[sel].T)
        X = (Xh[:3] / Xh[3]).T
        ang = np.median(_tri_angle(np.zeros(3), (-R.T @ t).ravel(), X))
        score = sel.sum() * min(ang, 10)
        if ang >= min_angle_deg and (best is None or score > best[0]):
            best = (score, m.i, m.j, R, t.ravel(), sel.sum(), ang)
    if best is None:
        raise ValueError("Pasangan awal tidak ditemukan (paralaks/inlier kurang).")
    _, i0, j0, R0, t0, n0, ang0 = best
    say(f"Pasangan awal: foto {i0} & {j0} ({n0} inlier, sudut median {ang0:.1f}°)")

    poses = {i0: (np.zeros(3), np.zeros(3)), j0: (Rotation.from_matrix(R0).as_rotvec(), t0)}
    point_of_track: dict[int, int] = {}
    pts: list[np.ndarray] = []

    def cam_matrix(c):
        r, t = poses[c]
        return np.hstack([Rotation.from_rotvec(r).as_matrix(), np.reshape(t, (3, 1))])

    def triangulate_new():
        added = 0
        for ti, tr in enumerate(tracks):
            if ti in point_of_track:
                continue
            reg = [c for c in tr if c in poses]
            if len(reg) < 2:
                continue
            xs = [_undistort(px(c, tr[c])[None], intr)[0] for c in reg]
            X = _triangulate_multi([cam_matrix(c) for c in reg], xs)
            if X is None:
                continue
            ok, errs, cs = True, [], []
            for c, x in zip(reg, xs):
                Xc = cam_matrix(c) @ np.r_[X, 1]
                if Xc[2] <= 0:
                    ok = False
                    break
                errs.append(np.linalg.norm(Xc[:2] / Xc[2] - x) * intr.f)
                cs.append(-cam_matrix(c)[:, :3].T @ cam_matrix(c)[:, 3])
            if not ok or max(errs) > max_reproj_px:
                continue
            ang = max(_tri_angle(cs[a], cs[b], X[None])[0] for a in range(len(cs)) for b in range(a + 1, len(cs)))
            if ang < min_angle_deg:
                continue
            point_of_track[ti] = len(pts)
            pts.append(X)
            added += 1
        return added

    def current_obs():
        obs = []
        for ti, pi in point_of_track.items():
            for c, fi in tracks[ti].items():
                if c in poses:
                    x, y = px(c, fi)
                    obs.append((c, pi, float(x), float(y)))
        return obs

    def run_ba(refine_intr, fast=False):
        nonlocal poses, intr
        P = np.array(pts)
        # tahap antara: iterasi dan toleransi longgar (cukup untuk triangulasi/PnP berikutnya); final: ketat
        poses, P, intr, err = bundle_adjust(intr, poses, P, current_obs(), fix_cam=i0, refine_intr=refine_intr,
                                            max_nfev=12 if fast else 50, tol=1e-5 if fast else 1e-8)
        pts[:] = list(P)
        return err

    say(f"Titik awal: {triangulate_new()}")
    run_ba(False, fast=True)
    n_at_ba = len(poses)

    # --- registrasi foto lain ---
    while True:
        cand = []
        for c in range(n_img):
            if c in poses:
                continue
            ids = [ti for ti, tr in enumerate(tracks) if c in tr and ti in point_of_track]
            if len(ids) >= 12:
                cand.append((len(ids), c, ids))
        if not cand:
            break
        _, c, ids = max(cand)
        X = np.array([pts[point_of_track[ti]] for ti in ids])
        u = np.array([px(c, tracks[ti][c]) for ti in ids], np.float64)
        un = _undistort(u, intr)
        ok, rvec, tvec, inl = cv2.solvePnPRansac(X, un, np.eye(3), None, iterationsCount=2000,
                                                 reprojectionError=max_reproj_px / intr.f, confidence=0.999)
        if not ok or inl is None or len(inl) < 12:
            say(f"Foto {c}: PnP gagal ({0 if inl is None else len(inl)} inlier)")
            feats_skip = c
            tracks = [{k: v for k, v in tr.items() if k != c} for tr in tracks]  # abaikan foto ini
            point_of_track = {ti: pi for ti, pi in point_of_track.items() if len(tracks[ti]) >= 2}
            continue
        poses[c] = (rvec.ravel(), tvec.ravel())
        add = triangulate_new()
        # BA penuh tiap foto itu O(n^2) untuk n besar: 8 foto pertama selalu, sesudahnya tiap model tumbuh 25%
        if len(poses) <= 8 or len(poses) >= 1.25 * n_at_ba:
            err = run_ba(refine_intrinsics and len(poses) >= 3, fast=True)
            n_at_ba = len(poses)
            rms_txt = f", RMS {np.sqrt((err ** 2).mean()):.2f}px"
        else:
            rms_txt = ""
        say(f"Foto {c} terdaftar ({len(inl)} inlier PnP), +{add} titik{rms_txt}")

    # --- final: BA bersama intrinsik, buang outlier, ulang ---
    err = run_ba(refine_intrinsics)
    # buang pengamatan buruk (bukan seluruh titik): satu pengamatan salah tak boleh meracuni titik yang lain
    obs = current_obs()
    pt_to_track = {pi: ti for ti, pi in point_of_track.items()}
    n_bad = 0
    for (c, pi, *_), e in zip(obs, err):
        if e >= max_reproj_px:
            tracks[pt_to_track[pi]].pop(c, None)
            n_bad += 1
    for ti in list(point_of_track):
        if sum(1 for c in tracks[ti] if c in poses) < 2:
            del point_of_track[ti]
    remap = {old: new for new, old in enumerate(sorted(set(point_of_track.values())))}
    if len(remap) != len(pts):
        pts[:] = [pts[old] for old in sorted(remap)]
        point_of_track = {t: remap[p] for t, p in point_of_track.items()}
    if n_bad:
        err = run_ba(refine_intrinsics)
    obs = current_obs()
    rms = float(np.sqrt((err ** 2).mean()))
    say(f"Selesai: {len(poses)}/{n_img} foto, {len(pts)} titik, RMS {rms:.2f}px, f={intr.f:.1f}px, k1={intr.k1:.4f}")
    return Reconstruction(intr, poses, np.array(pts), obs, rms, log)
