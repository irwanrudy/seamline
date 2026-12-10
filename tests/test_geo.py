import json

import numpy as np
import pytest
from pyproj import CRS
from scipy.spatial.transform import Rotation

from seamline.geo import fit_similarity, georef_from_gcp, georef_from_gps, read_gcp, read_picks, triangulate_picks
from seamline.sfm import reconstruct
from test_sfm import synthetic
from seamline.sfm.reconstruct import project

RNG = np.random.default_rng(5)


def test_fit_similarity_exact():
    src = RNG.uniform(-5, 5, (6, 3))
    R = Rotation.from_euler("xyz", [10, -20, 70], degrees=True).as_matrix()
    dst = 2.5 * src @ R.T + [700000, 9300000, 40]
    s, Rr, t = fit_similarity(src, dst)
    assert s == pytest.approx(2.5) and np.allclose(Rr, R) and np.allclose(t, [700000, 9300000, 40])


def test_collinear_rejected():
    src = np.c_[np.arange(5.0), np.zeros(5), np.zeros(5)]
    with pytest.raises(ValueError, match="segaris"):
        fit_similarity(src, src * 2)


def test_gcp_pipeline_with_check_points(tmp_path):
    intr, feats, matches, centers = synthetic(n_pts=500, noise=0.3)
    rec = reconstruct(feats, matches, intr, verbose=lambda s: None)
    # 6 GCP dunia nyata (UTM 48S) di medan sintetis; tiap GCP terlihat di semua foto
    gcp_local = np.array([[-15, -10, 3], [15, -12, 20], [0, 0, 10], [12, 14, 5], [-14, 13, 18], [5, -5, 8]], float)
    off = np.array([700000.0, 9300000.0, 100.0])
    world = {f"G{k}": p + off for k, p in enumerate(gcp_local)}
    rows = ["gcp;foto;px;py"]
    for k, p in enumerate(gcp_local):
        for c in range(4):
            R = Rotation.from_euler("x", 180, degrees=True)
            uv = project(R, -R.apply(centers[c]), p[None], intr.f, intr.cx, intr.cy, 0.0)[0]
            rows.append(f"G{k};c{c}.jpg;{str(round(uv[0], 2)).replace('.', ',')};{uv[1]:.2f}")
    (tmp_path / "pick.csv").write_text("\n".join(rows))
    (tmp_path / "gcp.csv").write_text("Nama,X,Y,Z\n" + "\n".join(f"{n},{p[0]},{p[1]},{p[2]}" for n, p in world.items()))
    wr = read_gcp(tmp_path / "gcp.csv")
    sfm_xyz = triangulate_picks(rec, {f"c{k}.jpg": k for k in range(4)}, read_picks(tmp_path / "pick.csv"))
    assert len(sfm_xyz) == 6
    g = georef_from_gcp(sfm_xyz, wr, check={"G5"}, crs_wkt=CRS.from_epsg(32748).to_wkt())
    assert g.rmse_fit < 0.15  # meter; ukuran medan 40 m, noise piksel 0.3
    assert np.linalg.norm(g.check_residuals["G5"]) < 0.3
    json.dumps(g.to_json())


def test_gps_georef_requires_noncollinear():
    # tiga kamera tidak segaris di ruang SfM
    centers = {0: np.array([0., 0, 0]), 1: np.array([1., 0, 0]), 2: np.array([0., 1, 0]), 3: np.array([1., 1, 0.1])}
    crs = CRS.from_epsg(32748)
    from pyproj import Transformer
    inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ll = {i: (*inv.transform(700000 + 50 * c[0], 9300000 + 50 * c[1]), 100.0 + 50 * c[2]) for i, c in centers.items()}
    g = georef_from_gps(centers, ll, crs)
    assert g.s == pytest.approx(50, rel=1e-3) and g.rmse_fit < 0.01
    line = {i: np.array([float(i), 0, 0]) for i in range(4)}
    with pytest.raises(ValueError, match="segaris"):
        georef_from_gps(line, {i: (106.8 + 0.001 * i, -6.2, 100.0) for i in range(4)}, crs)


def test_cli_georef_gcp(tmp_path, capsys):
    """Jalur lengkap lewat CLI memakai SfM sintetis yang disimpan sebagai sfm.npz."""
    from seamline.cli import main
    from seamline.project import Project
    from seamline.photos.exif import PhotoMeta
    intr, feats, matches, centers = synthetic(n_pts=500, noise=0.3)
    rec = reconstruct(feats, matches, intr, verbose=lambda s: None)
    prj = Project.create(tmp_path / "p", "uji", crs="EPSG:32748")
    prj.save_photos([PhotoMeta(path=f"/x/c{k}.jpg") for k in range(4)])
    rec.save(str(tmp_path / "p" / "work" / "sfm.npz"))
    gl = np.array([[-15, -10, 3], [15, -12, 20], [0, 0, 10], [12, 14, 5], [-14, 13, 18], [5, -5, 8]], float)
    off = np.array([700000.0, 9300000.0, 100.0])
    (tmp_path / "g.csv").write_text("nama,x,y,z\n" + "\n".join(f"G{k},{p[0]+off[0]},{p[1]+off[1]},{p[2]+off[2]}" for k, p in enumerate(gl)))
    R = Rotation.from_euler("x", 180, degrees=True)
    rows = ["gcp,foto,px,py"]
    for k, p in enumerate(gl):
        for c in range(4):
            uv = project(R, -R.apply(centers[c]), p[None], intr.f, intr.cx, intr.cy, 0.0)[0]
            rows.append(f"G{k},c{c}.jpg,{uv[0]:.2f},{uv[1]:.2f}")
    (tmp_path / "pick.csv").write_text("\n".join(rows))
    assert main(["georef", str(tmp_path / "p"), "--gcp", str(tmp_path / "g.csv"), "--pick", str(tmp_path / "pick.csv"), "--cek", "G5"]) == 0
    out = capsys.readouterr().out
    assert "RMSE titik cek" in out and "G5 (cek)" in out
    assert (tmp_path / "p" / "work" / "georef.json").exists()
    assert main(["georef", str(tmp_path / "p")]) == 1  # tanpa GCP dan tanpa GPS foto
