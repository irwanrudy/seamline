from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import CRS

from seamline.cli import main
from seamline.export_geo import write_geotiff
from seamline.project import Project


def make_project(tmp_path, georef=True, crs="EPSG:32748"):
    prj = Project.create(tmp_path / "p", "uji", crs=crs)
    z = np.arange(20 * 30, dtype=np.float32).reshape(20, 30)
    z[0, 0] = np.nan
    np.savez(tmp_path / "p" / "work" / "dsm.npz", z=z, x0=700000.0, y0=9300100.0, cell=0.5, georeferenced=georef,
             A=np.eye(3), b=np.zeros(3))
    rgb = np.random.default_rng(0).integers(0, 255, (40, 60, 3), dtype=np.uint8)
    label = np.zeros((40, 60), np.int16)
    label[:, :5] = -1
    np.savez(tmp_path / "p" / "work" / "ortho.npz", rgb=rgb, label=label, x0=700000.0, y0=9300100.0, cell=0.25, georeferenced=georef)
    return prj, z, rgb


def test_export_georeferenced(tmp_path, capsys):
    prj, z, rgb = make_project(tmp_path)
    prj.close()
    assert main(["ekspor", str(tmp_path / "p")]) == 0
    with rasterio.open(tmp_path / "p" / "products" / "dsm.tif") as d:
        assert d.crs.to_epsg() == 32748 and d.nodata == -9999.0
        assert d.transform.c == 700000.0 and d.transform.f == 9300100.0 and d.transform.a == 0.5 and d.transform.e == -0.5
        a = d.read(1)
        assert a[0, 0] == -9999.0 and a[1, 1] == z[1, 1]
        assert d.profile.get("tiled") and d.driver == "GTiff"
    with rasterio.open(tmp_path / "p" / "products" / "ortofoto.tif") as o:
        assert o.count == 4 and o.crs.to_epsg() == 32748 and o.transform.a == 0.25
        assert np.array_equal(o.read([1, 2, 3]).transpose(1, 2, 0), rgb)
        alpha = o.read(4)
        assert (alpha[:, :5] == 0).all() and (alpha[:, 5:] == 255).all()


def test_free_crs_and_warning_when_not_georeferenced(tmp_path, capsys):
    prj, _, _ = make_project(tmp_path, georef=False)
    prj.close()
    assert main(["ekspor", str(tmp_path / "p"), "--tujuan", str(tmp_path / "out")]) == 0
    assert "belum georeferensi" in capsys.readouterr().out
    with rasterio.open(tmp_path / "out" / "dsm.tif") as d:
        assert d.crs is None


def test_custom_crs_tm3(tmp_path):
    prj, _, _ = make_project(tmp_path, crs="EPSG:23830")
    prj.close()
    assert main(["ekspor", str(tmp_path / "p"), "--biasa"]) == 0
    with rasterio.open(tmp_path / "p" / "products" / "dsm.tif") as d:
        assert d.crs.to_epsg() == 23830


def test_overviews_in_cog(tmp_path):
    a = np.random.default_rng(1).integers(0, 255, (1500, 1500, 3), dtype=np.uint8)
    f = write_geotiff(tmp_path / "x.tif", a, 0.0, 1500.0, 1.0, CRS.from_epsg(32748))
    with rasterio.open(f) as r:
        assert r.overviews(1)  # COG punya overview untuk tampil cepat


def test_dsm_flag_not_georeferenced_without_georef(tmp_path):
    """Regresi: DSM tanpa georef.json harus bertanda georeferenced=False (dulu salah terbaca True)."""
    data = Path(__file__).parent.parent / "data" / "foto"
    if len(list(data.glob("*.JPG"))) < 4:
        pytest.skip("foto uji tidak ada")
    prj = str(tmp_path / "p")
    for a in (["baru", prj, "uji"], ["impor", prj, str(data), "--cepat"], ["fitur", prj], ["sfm", prj], ["dsm", prj]):
        assert main(a) == 0
    assert not bool(np.load(tmp_path / "p" / "work" / "dsm.npz")["georeferenced"])
