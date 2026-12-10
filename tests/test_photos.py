import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from seamline.cli import main
from seamline.photos.exif import find_photos, read_photo_meta
from seamline.photos.qc import run_qc


def make_photo(path: Path, lat, lon, sharp=True, rel_alt=80.0, gray=None):
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 255, (300, 400, 3), dtype=np.uint8) if gray is None else np.full((300, 400, 3), gray, np.uint8)
    im = Image.fromarray(arr)
    if not sharp:
        im = im.filter(ImageFilter.GaussianBlur(8))
    ex = Image.Exif()
    ex[0x010F], ex[0x0110] = "DJI", "FC3582"
    if lat is not None:
        g = ex.get_ifd(0x8825)
        g[1], g[3] = ("S" if lat < 0 else "N"), ("W" if lon < 0 else "E")
        a, b = abs(lat), abs(lon)
        g[2] = (int(a), int(a % 1 * 60), (a % 1 * 60 % 1) * 60)
        g[4] = (int(b), int(b % 1 * 60), (b % 1 * 60 % 1) * 60)
        g[5], g[6] = 0, 120.0
    e = ex.get_ifd(0x8769)
    e[0x9003], e[0x920A], e[0xA405] = "2026:01:02 10:11:12", 6.72, 24
    xmp = f'<x:xmpmeta drone-dji:RelativeAltitude="+{rel_alt}" drone-dji:GimbalYawDegree="-45.5"/>'.encode()
    im.save(path, "JPEG", exif=ex.tobytes(), xmp=xmp)


def test_read_meta(tmp_path):
    p = tmp_path / "a.jpg"
    make_photo(p, -6.5, 106.8)
    m = read_photo_meta(p)
    assert m.make == "DJI" and m.width == 400
    assert m.lat == pytest.approx(-6.5, abs=1e-4) and m.lon == pytest.approx(106.8, abs=1e-4)
    assert m.alt == 120.0 and m.rel_alt == 80.0 and m.yaw == -45.5
    assert m.taken_at == "2026-01-02T10:11:12"


def test_qc_flags(tmp_path):
    make_photo(tmp_path / "ok1.jpg", -6.5, 106.8)
    make_photo(tmp_path / "ok2.jpg", -6.5, 106.8003)
    make_photo(tmp_path / "blur.jpg", -6.5, 106.8006, sharp=False)
    make_photo(tmp_path / "nogps.jpg", None, None)
    make_photo(tmp_path / "dark.jpg", -6.5, 106.8009, gray=10)
    metas = [read_photo_meta(p) for p in find_photos(tmp_path)]
    rep = run_qc(metas)
    by = {Path(q.path).name: q for q in rep.photos}
    assert by["ok1.jpg"].ok and by["ok2.jpg"].ok
    assert "blur" in by["blur.jpg"].issues
    assert "tanpa GPS" in by["nogps.jpg"].issues
    assert "terlalu gelap" in by["dark.jpg"].issues
    assert rep.n_with_gps == 4 and rep.gsd_cm and rep.gsd_cm > 0


def test_duplicate_position(tmp_path):
    make_photo(tmp_path / "a.jpg", -6.5, 106.8)
    make_photo(tmp_path / "b.jpg", -6.5, 106.8)
    rep = run_qc([read_photo_meta(p) for p in find_photos(tmp_path)], with_pixels=False)
    assert all(any("duplikat" in i for i in q.issues) for q in rep.photos)


def test_cli_xlsx(tmp_path, capsys):
    make_photo(tmp_path / "a.jpg", -6.5, 106.8)
    out = tmp_path / "hasil.xlsx"
    assert main(["qc", str(tmp_path), "--xlsx", str(out)]) == 0
    assert out.exists()
    assert "Foto: 1" in capsys.readouterr().out


def test_nan_gps_treated_as_missing():
    """Foto DJI mentah tanpa fix GPS menyimpan 0/0 -> NaN di EXIF; harus dianggap kosong."""
    from seamline.photos.exif import _dms, _num
    nan = float("nan")
    assert _dms((nan, nan, nan), "N") is None
    assert _num(nan) is None and _num(float("inf")) is None
    assert _num("12.5") == 12.5
