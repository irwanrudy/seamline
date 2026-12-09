import zipfile

import pytest

from seamline.cli import main
from seamline.photos.exif import find_photos, read_photo_meta
from seamline.photos.qc import run_qc
from seamline.project import Project, parse_crs, read_aoi, suggest_utm
from seamline.project.aoi import ring_area_ha
from test_photos import make_photo

# Kotak 0.001 deg (~111 m x 110 m, ~1.2 ha) dekat Jakarta
KML = """<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><Polygon>
<outerBoundaryIs><LinearRing><coordinates>106.800,-6.200,0 106.801,-6.200,0 106.801,-6.201,0 106.800,-6.201,0 106.800,-6.200,0</coordinates>
</LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>"""


def test_crs_free_choice():
    assert parse_crs("32748").to_epsg() == 32748
    assert parse_crs("EPSG:23830").is_projected  # DGN95 / TM-3, bukan UTM
    assert suggest_utm(106.8, -6.2).to_epsg() == 32748
    with pytest.raises(ValueError):
        parse_crs("bukan-crs")


def test_aoi_kmz_area(tmp_path):
    kmz = tmp_path / "a.kmz"
    with zipfile.ZipFile(kmz, "w") as z:
        z.writestr("doc.kml", KML)
    rings = read_aoi(kmz)
    assert len(rings) == 1 and len(rings[0]) == 5
    ha = ring_area_ha(rings[0], parse_crs(32748))
    assert 1.0 < ha < 1.5
    with pytest.raises(ValueError):
        ring_area_ha(rings[0], parse_crs(4326))


def test_project_roundtrip(tmp_path):
    ph = tmp_path / "foto"; ph.mkdir()
    make_photo(ph / "a.jpg", -6.2, 106.8)
    make_photo(ph / "b.jpg", None, None)
    metas = [read_photo_meta(p) for p in find_photos(ph)]
    prj = Project.create(tmp_path / "p.seamline", "uji", crs="EPSG:32748")
    prj.save_photos(metas, run_qc(metas))
    prj.set_aoi(read_aoi_from_text(tmp_path))
    prj.close()
    prj = Project.open(tmp_path / "p.seamline")
    assert prj.get("name") == "uji" and prj.crs().to_epsg() == 32748
    rows = prj.photos()
    assert len(rows) == 2 and any("tanpa GPS" in r["issues"] for r in rows)
    assert len(prj.aoi()) == 1
    assert [h[1] for h in prj.history()] == ["create", "import_photos", "set_aoi"]
    with pytest.raises(FileExistsError):
        Project.create(tmp_path / "p.seamline", "lagi")


def read_aoi_from_text(tmp):
    f = tmp / "a.kml"; f.write_text(KML)
    return read_aoi(f)


def test_cli_flow(tmp_path, capsys):
    ph = tmp_path / "foto"; ph.mkdir()
    make_photo(ph / "a.jpg", -6.2, 106.8)
    (tmp_path / "a.kml").write_text(KML)
    prj = str(tmp_path / "p")
    assert main(["baru", prj, "uji", "--crs", "32748"]) == 0
    assert main(["impor", prj, str(ph)]) == 0
    assert main(["aoi", prj, str(tmp_path / "a.kml")]) == 0
    out = capsys.readouterr().out
    assert "1 foto disimpan" in out and "ha" in out
