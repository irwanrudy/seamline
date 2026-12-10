from pathlib import Path

import cv2
import numpy as np
import pytest

from seamline.cli import main
from seamline.features import detect_features, match_pair
from seamline.project import Project

DATA = Path(__file__).parent.parent / "data" / "foto"


def textured(path, shift=(0, 0), seed=3):
    """Gambar bertekstur acak; shift menggeser tampilan (simulasi foto tumpang-tindih)."""
    rng = np.random.default_rng(seed)
    base = cv2.GaussianBlur(rng.integers(0, 255, (900, 1200), dtype=np.uint8), (0, 0), 2.5)
    base = cv2.normalize(base, None, 0, 255, cv2.NORM_MINMAX)
    dx, dy = shift
    cv2.imwrite(str(path), base[dy:dy + 600, dx:dx + 800])


def test_match_shifted_pair(tmp_path):
    textured(tmp_path / "a.jpg", (0, 0))
    textured(tmp_path / "b.jpg", (200, 100))
    a, b = detect_features(str(tmp_path / "a.jpg")), detect_features(str(tmp_path / "b.jpg"))
    idx, _ = match_pair(a, b)
    assert idx is not None and len(idx) > 30
    d = a.xy[idx[:, 0]] - b.xy[idx[:, 1]]
    assert np.median(d[:, 0]) == pytest.approx(200, abs=2) and np.median(d[:, 1]) == pytest.approx(100, abs=2)


def test_unrelated_images_fail(tmp_path):
    textured(tmp_path / "a.jpg", seed=3)
    textured(tmp_path / "b.jpg", seed=9)
    idx, _ = match_pair(detect_features(str(tmp_path / "a.jpg")), detect_features(str(tmp_path / "b.jpg")))
    assert idx is None


def test_features_roundtrip(tmp_path):
    textured(tmp_path / "a.jpg")
    f = detect_features(str(tmp_path / "a.jpg"))
    f.save(str(tmp_path / "f.npz"))
    from seamline.features import Features
    g = Features.load(str(tmp_path / "f.npz"))
    assert len(g) == len(f) and g.size == f.size


@pytest.mark.skipif(len(list(DATA.glob("*.JPG"))) < 4, reason="foto uji tidak ada")
def test_real_photos_cli(tmp_path, capsys):
    prj = str(tmp_path / "p")
    assert main(["baru", prj, "uji"]) == 0
    assert main(["impor", prj, str(DATA), "--cepat"]) == 0
    assert main(["fitur", prj]) == 0
    rows = {(i, j): n for i, j, _, n in Project.open(prj).matches()}
    assert rows[(0, 1)] > 500 and rows[(1, 2)] > 500 and rows[(2, 3)] > 500  # foto berurutan
    assert (tmp_path / "p" / "work" / "features" / "00000.npz").exists()
