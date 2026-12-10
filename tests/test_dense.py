from pathlib import Path

import numpy as np
import pytest

from seamline.cli import main
from seamline.dense import grid_dsm

DATA = Path(__file__).parent.parent / "data" / "foto"


def test_grid_dsm_slope_and_median():
    rng = np.random.default_rng(0)
    xy = rng.uniform(0, 10, (40000, 2))
    z = 0.5 * xy[:, 0] + rng.normal(0, 0.02, len(xy))
    z[:200] += 30  # pencilan tinggi harus tak berpengaruh (median)
    d = grid_dsm(np.c_[xy, z], cell=0.5)
    cols = np.arange(d.z.shape[1])
    expect = 0.5 * (d.x0 + (cols + 0.5) * d.cell)
    mid = d.z[d.z.shape[0] // 2]
    ok = np.isfinite(mid) & (cols > 1) & (cols < len(cols) - 2)
    assert np.abs(mid[ok] - expect[ok]).max() < 0.35  # sel 0.5 m pada lereng 0.5: galat maks ~ setengah sel * kemiringan
    assert d.valid_fraction > 0.95


def test_hole_filling_is_limited():
    xy = np.array([[x, y] for x in np.arange(0, 3, 0.1) for y in np.arange(0, 3, 0.1)] + [[20, 20]], float)
    z = np.ones(len(xy))
    d = grid_dsm(np.c_[xy, z], cell=0.2, max_hole_cells=2, trim=0)
    v = d.sample(np.array([[1.5, 1.5], [10.0, 10.0]]))
    assert np.isfinite(v[0]) and np.isnan(v[1])  # celah lebar tidak diisi


@pytest.mark.skipif(len(list(DATA.glob("*.JPG"))) < 4, reason="foto uji tidak ada")
def test_real_photos_dsm_consistent_with_sparse(tmp_path, capsys):
    prj = str(tmp_path / "p")
    for a in (["baru", prj, "uji"], ["impor", prj, str(DATA), "--cepat"], ["fitur", prj], ["sfm", prj]):
        assert main(a) == 0
    capsys.readouterr()
    assert main(["dsm", prj]) == 0
    z = np.load(tmp_path / "p" / "work" / "dsm.npz")
    assert float(np.isfinite(z["z"]).mean()) > 0.8
    out = capsys.readouterr().out
    mad = float(out.split("MAD")[1].split()[0])
    height_range = float(np.nanpercentile(z["z"], 99) - np.nanpercentile(z["z"], 1))
    assert mad < 0.05 * height_range  # DSM dense selaras dengan titik jarang SfM
