"""Georeferensi: transformasi similaritas 3D (skala, rotasi, geser) dari ruang SfM ke koordinat dunia."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from pyproj import CRS, Transformer


@dataclass
class Georef:
    s: float
    R: np.ndarray  # (3,3)
    t: np.ndarray  # (3,)
    crs_wkt: str | None = None
    rmse_fit: float = 0.0  # RMSE titik kontrol (m), 3D
    residuals: dict[str, np.ndarray] = field(default_factory=dict)  # nama -> (dx,dy,dz) titik kontrol
    check_residuals: dict[str, np.ndarray] = field(default_factory=dict)  # titik cek (tidak dipakai fit)

    def apply(self, X: np.ndarray) -> np.ndarray:
        return self.s * (np.asarray(X, float) @ self.R.T) + self.t

    @staticmethod
    def rmse(res: dict[str, np.ndarray]) -> dict[str, float] | None:
        if not res:
            return None
        a = np.array(list(res.values()))
        return {"x": float(np.sqrt((a[:, 0] ** 2).mean())), "y": float(np.sqrt((a[:, 1] ** 2).mean())),
                "z": float(np.sqrt((a[:, 2] ** 2).mean())), "3d": float(np.sqrt((a ** 2).sum(1).mean()))}

    def to_json(self) -> dict:
        return {"s": self.s, "R": self.R.tolist(), "t": self.t.tolist(), "crs_wkt": self.crs_wkt,
                "rmse_fit": self.rmse_fit, "rmse_control": self.rmse(self.residuals),
                "rmse_check": self.rmse(self.check_residuals)}

    @classmethod
    def from_json(cls, d: dict) -> "Georef":
        return cls(d["s"], np.array(d["R"]), np.array(d["t"]), d.get("crs_wkt"), d.get("rmse_fit", 0.0))


def fit_similarity(src: np.ndarray, dst: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """Umeyama: dst ≈ s R src + t. Butuh >=3 titik tidak segaris."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    if len(src) < 3:
        raise ValueError("Butuh minimal 3 titik kontrol.")
    ms, md = src.mean(0), dst.mean(0)
    A, B = src - ms, dst - md
    sv = np.linalg.svd(A, compute_uv=False)
    if sv[1] < 1e-6 * max(sv[0], 1e-12):
        raise ValueError("Titik kontrol hampir segaris: rotasi tidak dapat ditentukan. Tambahkan titik di sisi lain jalur.")
    U, D, Vt = np.linalg.svd(B.T @ A / len(src))
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1
    R = U @ S @ Vt
    var = (A ** 2).sum() / len(src)
    s = float((D * np.diag(S)).sum() / var)
    t = md - s * R @ ms
    return s, R, t


def georef_from_gcp(sfm_xyz: dict[str, np.ndarray], world_xyz: dict[str, np.ndarray],
                    check: set[str] | None = None, crs_wkt: str | None = None) -> Georef:
    """sfm_xyz: posisi GCP di ruang SfM (hasil triangulasi); world_xyz: koordinat lapangan.
    Titik di `check` tidak dipakai menghitung transformasi, hanya dievaluasi (titik cek independen)."""
    check = check or set()
    names = [n for n in sfm_xyz if n in world_xyz]
    fit = [n for n in names if n not in check]
    s, R, t = fit_similarity(np.array([sfm_xyz[n] for n in fit]), np.array([world_xyz[n] for n in fit]))
    g = Georef(s, R, t, crs_wkt)
    g.residuals = {n: g.apply(sfm_xyz[n][None])[0] - world_xyz[n] for n in fit}
    g.check_residuals = {n: g.apply(sfm_xyz[n][None])[0] - world_xyz[n] for n in names if n in check}
    g.rmse_fit = g.rmse(g.residuals)["3d"]
    return g


def georef_from_gps(centers: dict[int, np.ndarray], lonlat_alt: dict[int, tuple[float, float, float]],
                    crs: CRS, use_alt: bool = True) -> Georef:
    """Georeferensi dari posisi GPS foto (lon, lat, alt) ke CRS terproyeksi pilihan. Akurasi = akurasi GPS drone (meter)."""
    if not crs.is_projected:
        raise ValueError("Georeferensi GPS butuh CRS terproyeksi (meter).")
    ids = [i for i in centers if i in lonlat_alt]
    tr = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    dst = np.array([[*tr.transform(lonlat_alt[i][0], lonlat_alt[i][1]), lonlat_alt[i][2] if use_alt else 0.0] for i in ids])
    src = np.array([centers[i] for i in ids])
    s, R, t = fit_similarity(src, dst)
    g = Georef(s, R, t, crs.to_wkt())
    g.residuals = {str(i): g.apply(src[k][None])[0] - dst[k] for k, i in enumerate(ids)}
    g.rmse_fit = g.rmse(g.residuals)["3d"]
    return g
