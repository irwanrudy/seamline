from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from seamline.cli import main
from seamline.features import Features, PairMatch
from seamline.project import Project
from seamline.sfm import Intrinsics, reconstruct
from seamline.sfm.reconstruct import project

DATA = Path(__file__).parent.parent / "data" / "foto"


def synthetic(n_cams=4, n_pts=400, noise=0.3, seed=0):
    rng = np.random.default_rng(seed)
    intr = Intrinsics(f=2000.0, cx=1000.0, cy=750.0, width=2000, height=1500)
    X = np.c_[rng.uniform(-20, 20, (n_pts, 2)), rng.uniform(0, 25, n_pts)]  # relief cukup agar fokus teramati
    centers = [np.array([-6.0 + 4 * k, 0.0, 60.0]) for k in range(n_cams)]
    feats, truth = [], []
    for k, c in enumerate(centers):
        R = Rotation.from_euler("x", 180, degrees=True)  # kamera menghadap bawah
        t = -R.apply(c)
        uv = project(R, t, X, intr.f, intr.cx, intr.cy, 0.0) + rng.normal(0, noise, (n_pts, 2))
        feats.append(Features(f"c{k}", (2000, 1500), uv.astype(np.float32), np.zeros((n_pts, 128), np.float32)))
        truth.append(c)
    idx = np.c_[np.arange(n_pts), np.arange(n_pts)].astype(np.int32)
    matches = [PairMatch(i, j, idx, n_pts) for i in range(n_cams) for j in range(i + 1, n_cams)]
    return intr, feats, matches, truth


def test_recovers_camera_layout():
    intr, feats, matches, truth = synthetic()
    rec = reconstruct(feats, matches, Intrinsics(f=2000.0, cx=1000.0, cy=750.0, width=2000, height=1500), verbose=lambda s: None)
    assert len(rec.poses) == 4 and rec.rms_px < 1.0
    c = rec.centers
    d_est = [np.linalg.norm(c[k + 1] - c[k]) for k in range(3)]
    assert max(d_est) / min(d_est) == pytest.approx(1.0, abs=0.05)  # jarak antar kamera sama (skala bebas)
    assert rec.intr.f == 2000.0  # intrinsik tidak diubah (ambigu pada jalur sejajar)


@pytest.mark.skipif(len(list(DATA.glob("*.JPG"))) < 4, reason="foto uji tidak ada")
def test_real_photos_sfm(tmp_path):
    prj = str(tmp_path / "p")
    assert main(["baru", prj, "uji"]) == 0
    assert main(["impor", prj, str(DATA), "--cepat"]) == 0
    assert main(["fitur", prj]) == 0
    assert main(["sfm", prj]) == 0
    z = np.load(tmp_path / "p" / "work" / "sfm.npz")
    assert len(z["ids"]) == 4 and float(z["rms"]) < 1.5 and len(z["points"]) > 1000
    assert z["intr"][0] == pytest.approx(3666.67, rel=1e-3)  # kalibrasi DJI dipakai apa adanya


def test_gross_outlier_observation_does_not_poison_rms():
    """Regresi: satu pengamatan salah (mis. titik jatuh di belakang kamera) tak boleh menaikkan RMS akhir."""
    intr, feats, matches, _ = synthetic(n_cams=5, n_pts=300, noise=0.2, seed=3)
    # sisipkan kecocokan salah pada foto terakhir: fitur 0 dipindah jauh dari posisinya
    feats[4].xy[0] += np.array([900.0, -600.0], np.float32)
    rec = reconstruct(feats, matches, Intrinsics(f=2000.0, cx=1000.0, cy=750.0, width=2000, height=1500), verbose=lambda s: None)
    assert len(rec.poses) == 5 and rec.rms_px < 1.0
