"""SfM inkremental: track fitur -> pasangan awal -> registrasi PnP -> triangulasi -> bundle adjustment.

Catatan: pada jalur terbang lurus dengan kamera sejajar (nadir), fokus dan skala kedalaman saling
meniadakan (ambigu), sehingga intrinsik DEFAULT-nya tidak ikut dioptimasi dan dipakai dari kalibrasi
DJI (XMP). Aktifkan refine_intrinsics hanya bila ada jalur silang/kemiringan kamera.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.sparse import bsr_matrix, csr_matrix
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
def bundle_adjust(intr: Intrinsics, poses, points, obs, fix_cam, refine_intr=True, max_nfev=50, tol=1e-8,
                  huber=2.0, max_points: int | None = None):
    """BA penuh, atau (bila `max_points` terisi dan titik lebih banyak) BA pada subset titik yang paling teramati,
    lalu titik sisanya diperbaiki satu per satu terhadap pose baru (Gauss-Newton, pose tetap).
    Waktu BA jadi dibatasi oleh `max_points`, bukan oleh ukuran proyek."""
    npnt = len(points)
    if max_points is None or npnt <= max_points:
        return _bundle_adjust(intr, poses, points, obs, fix_cam, refine_intr, max_nfev, tol, huber)
    o = np.array(obs, float)
    count = np.bincount(o[:, 1].astype(int), minlength=npnt)
    # acak tetap, titik teramati >=3 foto didahulukan (kendala lebih kuat); BUKAN yang terbanyak teramati,
    # karena itu membuat jumlah pengamatan (dan waktu BA) tetap besar
    order = np.lexsort((np.random.default_rng(0).random(npnt), count < 3))
    sel = np.sort(order[:max_points])
    new_id = np.full(npnt, -1)
    new_id[sel] = np.arange(len(sel))
    m = new_id[o[:, 1].astype(int)] >= 0
    sub = o[m].copy()
    sub[:, 1] = new_id[sub[:, 1].astype(int)]
    poses2, Xs, intr2, _ = _bundle_adjust(intr, poses, np.asarray(points)[sel], [tuple(r) for r in sub], fix_cam,
                                          refine_intr, max_nfev, tol, huber)
    X = np.asarray(points, float).copy()
    X[sel] = Xs
    X = _refine_points(poses2, intr2, X, o, sel_mask=new_id < 0)
    r = _reproj_errors(poses2, intr2, X, o)
    return poses2, X, intr2, r


def _cam_rt(poses, cams):
    R = {c: Rotation.from_rotvec(poses[c][0]).as_matrix() for c in cams}
    t = {c: np.asarray(poses[c][1], float) for c in cams}
    return R, t


def _reproj_errors(poses, intr, X, o):
    oc, op = o[:, 0].astype(int), o[:, 1].astype(int)
    R, t = _cam_rt(poses, set(oc.tolist()))
    Xc = np.empty((len(o), 3))
    for c in set(oc.tolist()):
        m = oc == c
        Xc[m] = X[op[m]] @ R[c].T + t[c]
    return np.linalg.norm(_proj_cam(Xc, intr.f, intr.cx, intr.cy, intr.k1) - o[:, 2:4], axis=1)


def _refine_points(poses, intr, X, o, sel_mask, iters=4):
    """Gauss-Newton per titik (pose dan intrinsik tetap), hanya untuk titik dengan sel_mask=True. Vektor."""
    oc, op = o[:, 0].astype(int), o[:, 1].astype(int)
    use = sel_mask[op]
    oc, op, uvo = oc[use], op[use], o[use, 2:4]
    cams = sorted(set(oc.tolist()))
    R, t = _cam_rt(poses, cams)
    Ro, to = np.empty((len(oc), 3, 3)), np.empty((len(oc), 3))
    for c in cams:
        m = oc == c
        Ro[m], to[m] = R[c], t[c]
    X = X.copy()
    h = 1e-6
    npnt = len(X)
    for _ in range(iters):
        def proj(Xq):
            return _proj_cam(np.einsum("nij,nj->ni", Ro, Xq[op]) + to, intr.f, intr.cx, intr.cy, intr.k1)
        r = proj(X) - uvo
        B = np.empty((len(oc), 2, 3))
        for d in range(3):
            Xp, Xm = X.copy(), X.copy()
            Xp[:, d] += h
            Xm[:, d] -= h
            B[:, :, d] = (proj(Xp) - proj(Xm)) / (2 * h)
        e = np.linalg.norm(r, axis=1)
        w = np.where(e <= 2.0, 1.0, np.sqrt(2.0 / np.maximum(e, 1e-12)))
        V = np.zeros((npnt, 9))
        g = np.zeros((npnt, 3))
        BB = np.einsum("nki,nkj->nij", B, B).reshape(-1, 9) * (w ** 2)[:, None]
        Bg = np.einsum("nki,nk->ni", B, r) * (w ** 2)[:, None]
        for q in range(9):
            V[:, q] = np.bincount(op, BB[:, q], npnt)
        for q in range(3):
            g[:, q] = np.bincount(op, Bg[:, q], npnt)
        V = V.reshape(npnt, 3, 3) + 1e-9 * np.eye(3)[None]
        ok = sel_mask & (np.abs(np.linalg.det(V)) > 1e-30)
        step = np.zeros_like(X)
        step[ok] = -np.einsum("pij,pj->pi", np.linalg.inv(V[ok]), g[ok])
        X += step
    return X


def _bundle_adjust(intr: Intrinsics, poses, points, obs, fix_cam, refine_intr=True, max_nfev=50, tol=1e-8,
                   huber=2.0):
    """Levenberg-Marquardt dengan Schur complement: titik (blok 3x3) dieliminasi, tersisa sistem kecil
    berukuran 6*(jumlah kamera)+intrinsik yang diselesaikan padat. Kerugian Huber lewat IRLS."""
    cams = sorted(poses)
    free = [c for c in cams if c != fix_cam]
    fidx = {c: k for k, c in enumerate(free)}
    nc, npnt = len(free), len(points)
    o = np.array(obs, float)
    oc = o[:, 0].astype(int)
    op = o[:, 1].astype(int)
    uv = o[:, 2:4]
    n = len(o)
    fixed_r = Rotation.from_rotvec(poses[fix_cam][0])
    fixed_R = fixed_r.as_matrix()
    fixed_t = np.array(poses[fix_cam][1], float)
    is_fixed = oc == fix_cam
    fr = np.array([fidx.get(c, 0) for c in oc])
    n_intr = 2 if refine_intr else 0
    m = 6 * nc + n_intr  # parameter sisi-kamera (kamera bebas + intrinsik)

    cam = np.array([np.r_[poses[c][0], poses[c][1]] for c in free], float).reshape(nc, 6)
    X = np.array(points, float).reshape(npnt, 3)
    intr_par = np.array([intr.f, intr.k1], float)

    def rot_per_obs(rv_cam):
        Rm = Rotation.from_rotvec(rv_cam).as_matrix() if len(rv_cam) else np.zeros((0, 3, 3))
        Rm = np.concatenate([Rm, fixed_R[None]])  # indeks terakhir = kamera tetap
        return Rm[np.where(is_fixed, nc, fr)]

    def project_obs(cam_, X_, ip, Ro=None):
        Ro = rot_per_obs(cam_[:, :3]) if Ro is None else Ro
        to = np.where(is_fixed[:, None], fixed_t, cam_[fr, 3:6] if nc else fixed_t)
        Xc = np.einsum("nij,nj->ni", Ro, X_[op]) + to
        return _proj_cam(Xc, ip[0], intr.cx, intr.cy, ip[1])

    def residual(cam_, X_, ip):
        return project_obs(cam_, X_, ip) - uv  # (n,2)

    def blocks(cam_, X_, ip):
        """Turunan numerik (beda pusat) per-pengamatan: A (n,2,6) kamera, B (n,2,3) titik, C (n,2,n_intr)."""
        Ro = rot_per_obs(cam_[:, :3])
        h = 1e-6
        A, B = np.zeros((n, 2, 6)), np.zeros((n, 2, 3))
        for d in range(3):
            e = np.zeros(3)
            e[d] = h
            A[:, :, d] = (project_obs(cam_ + np.r_[e, 0, 0, 0], X_, ip) - project_obs(cam_ - np.r_[e, 0, 0, 0], X_, ip)) / (2 * h)
            A[:, :, 3 + d] = (project_obs(cam_ + np.r_[0, 0, 0, e], X_, ip, Ro) - project_obs(cam_ - np.r_[0, 0, 0, e], X_, ip, Ro)) / (2 * h)
            Xp, Xm = X_.copy(), X_.copy()
            Xp[:, d] += h
            Xm[:, d] -= h
            B[:, :, d] = (project_obs(cam_, Xp, ip, Ro) - project_obs(cam_, Xm, ip, Ro)) / (2 * h)
        A[is_fixed] = 0
        C = np.zeros((n, 2, n_intr))
        if refine_intr:
            C[:, :, 0] = (project_obs(cam_, X_, ip + [1e-2, 0], Ro) - project_obs(cam_, X_, ip - [1e-2, 0], Ro)) / 2e-2
            C[:, :, 1] = (project_obs(cam_, X_, ip + [0, 1e-6], Ro) - project_obs(cam_, X_, ip - [0, 1e-6], Ro)) / 2e-6
        return A, B, C

    def robust(r):
        """Bobot IRLS Huber per pengamatan dan biaya total."""
        e = np.linalg.norm(r, axis=1)
        w = np.where(e <= huber, 1.0, np.sqrt(huber / np.maximum(e, 1e-12)))
        cost = np.where(e <= huber, 0.5 * e ** 2, huber * (e - 0.5 * huber)).sum()
        return w, cost

    # indeks kolom sisi-kamera tiap pengamatan: kamera bebas 6 kolom + intrinsik
    cam_cols = np.where(is_fixed[:, None], -1, 6 * fr[:, None] + np.arange(6)[None])
    int_cols = 6 * nc + np.arange(n_intr)[None, :].repeat(n, 0)
    all_cols = np.concatenate([cam_cols, int_cols], 1)  # (n, 6+n_intr)
    S_pt = csr_matrix((np.ones(n), (op, np.arange(n))), shape=(npnt, n))  # jumlah per titik

    r = residual(cam, X, intr_par)
    w, cost = robust(r)
    lam = 1e-3
    for it in range(max_nfev):
        A, B, C = blocks(cam, X, intr_par)
        Jc = np.concatenate([A, C], 2) * w[:, None, None]  # (n,2,6+n_intr), sudah berbobot
        Bw = B * w[:, None, None]
        rw = r * w[:, None]
        k = Jc.shape[2]
        k = Jc.shape[2]
        # U = sum_i Jc_i^T Jc_i dan gc = sum_i Jc_i^T r_i, disebar ke kolom parameter (kolom -1 = kamera tetap, diabaikan)
        cols_safe = np.where(all_cols >= 0, all_cols, m)  # kolom dummy m
        JJ = np.einsum("nka,nkb->nab", Jc, Jc)  # (n,k,k)
        flat = (cols_safe[:, :, None] * (m + 1) + cols_safe[:, None, :]).ravel()
        U = np.bincount(flat, JJ.ravel(), (m + 1) * (m + 1)).reshape(m + 1, m + 1)[:m, :m]
        gc = np.bincount(cols_safe.ravel(), np.einsum("nka,nk->na", Jc, rw).ravel(), m + 1)[:m]
        V = (S_pt @ np.einsum("nki,nkj->nij", Bw, Bw).reshape(n, 9)).reshape(npnt, 3, 3)
        gp = (S_pt @ np.einsum("nki,nk->ni", Bw, rw)).reshape(npnt, 3)
        # W = Jc^T Bw (m x 3*npnt), sparse
        Wc = np.einsum("nka,nkb->nab", Jc, Bw)  # (n,6+n_intr,3)
        wr = np.repeat(all_cols[:, :, None], 3, 2)
        wcc = np.repeat((3 * op)[:, None, None] + np.arange(3)[None, None, :], k, 1)
        kw = wr >= 0
        W = csr_matrix((Wc[kw], (wr[kw], wcc[kw])), shape=(m, 3 * npnt))
        accepted = False
        for _try in range(8):
            Vd = V + lam * np.einsum("pii->pi", V)[:, :, None] * np.eye(3)[None] + 1e-12 * np.eye(3)[None]
            Vinv = np.linalg.inv(Vd)
            Vinv_b = bsr_matrix((Vinv, np.arange(npnt), np.arange(npnt + 1)), shape=(3 * npnt, 3 * npnt))
            T = W @ Vinv_b
            Sred = U + lam * np.diag(np.diag(U)) + 1e-9 * np.eye(m) - (T @ W.T).toarray()
            rhs = -gc + T @ gp.ravel()
            try:
                dc = np.linalg.solve(Sred, rhs)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            dp = np.einsum("pij,pj->pi", Vinv, -gp - (W.T @ dc).reshape(npnt, 3))
            cam_n = cam + dc[:6 * nc].reshape(nc, 6)
            ip_n = intr_par + (dc[6 * nc:] if n_intr else 0)
            X_n = X + dp
            r_n = residual(cam_n, X_n, ip_n)
            w_n, cost_n = robust(r_n)
            if cost_n < cost:
                rel = (cost - cost_n) / max(cost, 1e-12)
                cam, X, intr_par, r, w, cost = cam_n, X_n, ip_n, r_n, w_n, cost_n
                lam = max(lam / 3, 1e-9)
                accepted = True
                break
            lam *= 4
        if not accepted or rel < tol:
            break

    new_poses = {fix_cam: poses[fix_cam]}
    for c in free:
        new_poses[c] = (cam[fidx[c], :3].copy(), cam[fidx[c], 3:6].copy())
    new_intr = Intrinsics(float(intr_par[0]), intr.cx, intr.cy, float(intr_par[1]), intr.width, intr.height)
    if not refine_intr:
        new_intr = Intrinsics(intr.f, intr.cx, intr.cy, intr.k1, intr.width, intr.height)
    return new_poses, X, new_intr, np.linalg.norm(r, axis=1)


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

    und_cache: dict = {}

    def undistorted(c):
        """Koordinat ternormalisasi seluruh fitur foto c (dihitung sekali per intrinsik)."""
        key = (intr.f, intr.cx, intr.cy, intr.k1)
        if und_cache.get("key") != key:
            und_cache.clear()
            und_cache["key"] = key
        if c not in und_cache:
            und_cache[c] = _undistort(feats[c].xy.astype(np.float64), intr)
        return und_cache[c]

    def build_img_tracks():
        it: list[list[int]] = [[] for _ in range(n_img)]
        for ti, tr in enumerate(tracks):
            for c in tr:
                it[c].append(ti)
        return it

    img_tracks = build_img_tracks()

    def triangulate_new(new_cam=None):
        """Triangulasi track yang belum punya titik. Dengan new_cam: hanya track yang memuat foto itu
        (track lain tidak berubah sejak percobaan terakhir, jadi hasilnya sama)."""
        added = 0
        CM = {c: cam_matrix(c) for c in poses}
        CC = {c: -CM[c][:, :3].T @ CM[c][:, 3] for c in poses}
        for ti in (range(len(tracks)) if new_cam is None else img_tracks[new_cam]):
            if ti in point_of_track:
                continue
            tr = tracks[ti]
            reg = [c for c in tr if c in poses]
            if len(reg) < 2:
                continue
            xs = [undistorted(c)[tr[c]] for c in reg]
            X = _triangulate_multi([CM[c] for c in reg], xs)
            if X is None:
                continue
            ok, errs = True, []
            for c, x in zip(reg, xs):
                Xc = CM[c] @ np.r_[X, 1]
                if Xc[2] <= 0:
                    ok = False
                    break
                errs.append(np.linalg.norm(Xc[:2] / Xc[2] - x) * intr.f)
            if not ok or max(errs) > max_reproj_px:
                continue
            cs = [CC[c] for c in reg]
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
                                            max_nfev=10 if fast else 20, tol=1e-5 if fast else 1e-6,
                                            max_points=8000 if fast else 10000)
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
            ids = [ti for ti in img_tracks[c] if ti in point_of_track]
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
            img_tracks = build_img_tracks()
            point_of_track = {ti: pi for ti, pi in point_of_track.items() if len(tracks[ti]) >= 2}
            continue
        poses[c] = (rvec.ravel(), tvec.ravel())
        add = triangulate_new(c)
        # BA penuh tiap foto itu O(n^2) untuk n besar: 6 foto pertama selalu, sesudahnya tiap model tumbuh 50%
        if len(poses) <= 6 or len(poses) >= 1.5 * n_at_ba:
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
