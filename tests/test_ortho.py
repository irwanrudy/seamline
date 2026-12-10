import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from seamline.dense.dsm import Raster
from seamline.ortho import orthomosaic
from seamline.sfm import Intrinsics
from seamline.sfm.reconstruct import Reconstruction

W, H, F = 800, 600, 700.0


def ground(x, y):
    """Tekstur tanah deterministik (0-255) pada bidang z=0."""
    return 127 + 60 * np.sin(x * 1.3) * np.cos(y * 0.9) + 60 * np.sin(0.4 * x + 0.7 * y)


def render(center):
    """Foto sintetis nadir bidang tanah z=0 dari titik `center` (kamera menghadap bawah)."""
    R = Rotation.from_euler("x", 180, degrees=True).as_matrix()
    t = -R @ center
    u, v = np.meshgrid(np.arange(W) + 0.0, np.arange(H) + 0.0)
    ray = np.stack([(u - W / 2) / F, (v - H / 2) / F, np.ones_like(u)], -1)
    d = ray @ R  # arah sinar di dunia (R^T d_cam)
    s = -center[2] / d[..., 2]
    P = center + d * s[..., None]
    g = ground(P[..., 0], P[..., 1])
    return np.clip(np.stack([g, g * 0.9, g * 0.8], -1), 0, 255).astype(np.uint8)


def scene():
    centers = [np.array([-2.0, 0, 10.0]), np.array([2.0, 0, 10.0])]
    imgs = [render(c) for c in centers]
    poses = {}
    for k, c in enumerate(centers):
        R = Rotation.from_euler("x", 180, degrees=True)
        poses[k] = (R.as_rotvec(), -R.apply(c))
    rec = Reconstruction(Intrinsics(F, W / 2, H / 2, 0.0, W, H), poses, np.zeros((0, 3)), [])
    dsm = Raster(np.zeros((60, 80), np.float32), x0=-4.0, y0=3.0, cell=0.1)  # 8 x 6 m, datar z=0
    return rec, imgs, dsm


def test_flat_ground_reproduced():
    rec, imgs, dsm = scene()
    m = orthomosaic(rec, lambda k: imgs[k], dsm, np.eye(3), np.zeros(3), cell=0.05, verbose=lambda s: None)
    H_, W_ = m.label.shape
    xs = m.x0 + (np.arange(W_) + 0.5) * m.cell
    ys = m.y0 - (np.arange(H_) + 0.5) * m.cell
    gx, gy = np.meshgrid(xs, ys)
    truth = np.clip(ground(gx, gy), 0, 255)
    inside = (m.label >= 0)
    assert inside.mean() > 0.9
    err = np.abs(m.rgb[..., 0].astype(float) - truth)[inside]
    assert np.median(err) < 3 and np.percentile(err, 95) < 12  # sesuai tekstur asli (nilai 0-255)
    assert set(np.unique(m.label[inside])) == {0, 1}  # kedua foto dipakai, seamline di tengah
    left = m.label[:, : W_ // 4][m.label[:, : W_ // 4] >= 0]
    right = m.label[:, -W_ // 4:][m.label[:, -W_ // 4:] >= 0]
    assert (left == 0).mean() > 0.9 and (right == 1).mean() > 0.9


def test_patch_forces_source():
    rec, imgs, dsm = scene()
    ring = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])  # kotak di tengah (area overlap)
    base = orthomosaic(rec, lambda k: imgs[k], dsm, np.eye(3), np.zeros(3), cell=0.05, verbose=lambda s: None)
    forced = orthomosaic(rec, lambda k: imgs[k], dsm, np.eye(3), np.zeros(3), cell=0.05,
                         patches=[(0, ring)], verbose=lambda s: None)
    c = forced.xy_to_px(np.array([[0.5, 0.5], [-0.5, -0.5]])).round().astype(int)
    assert all(forced.label[y, x] == 0 for x, y in c)
    assert (base.label != forced.label).any()
    assert forced.seam_overlay().shape == forced.rgb.shape


def test_tiled_equals_single_block():
    """Tile kecil (dengan pinggiran feather) harus menghasilkan piksel yang sama dengan satu blok."""
    rec, imgs, dsm = scene()
    ring = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
    kw = dict(cell=0.05, patches=[(0, ring)], verbose=lambda s: None)
    one = orthomosaic(rec, lambda k: imgs[k], dsm, np.eye(3), np.zeros(3), tile=10_000, workers=1, **kw)
    many = orthomosaic(rec, lambda k: imgs[k], dsm, np.eye(3), np.zeros(3), tile=37, workers=4, **kw)
    assert (one.label == many.label).all()
    assert np.abs(one.rgb.astype(int) - many.rgb.astype(int)).max() <= 1


def test_cli_ortho_and_patch(tmp_path, capsys):
    from pathlib import Path

    import pytest

    from seamline.cli import main
    from seamline.project import Project

    data = Path(__file__).parent.parent / "data" / "foto"
    if len(list(data.glob("*.JPG"))) < 4:
        pytest.skip("foto uji tidak ada")
    prj = str(tmp_path / "p")
    for a in (["baru", prj, "uji"], ["impor", prj, str(data), "--cepat"], ["fitur", prj], ["sfm", prj], ["dsm", prj]):
        assert main(a) == 0
    assert main(["orto", prj]) == 0
    prev = tmp_path / "p" / "products" / "orto_preview.png"
    assert prev.exists() and (tmp_path / "p" / "products" / "orto_seamline.png").exists()
    z = np.load(tmp_path / "p" / "work" / "ortho.npz")
    assert (z["label"] >= 0).mean() > 0.8 and len(np.unique(z["label"][z["label"] >= 0])) >= 2
    cx, cy = z["x0"] + z["rgb"].shape[1] * z["cell"] / 2, z["y0"] - z["rgb"].shape[0] * z["cell"] / 2
    d = z["rgb"].shape[1] * z["cell"] / 10
    poly = f"{cx-d},{cy-d} {cx+d},{cy-d} {cx+d},{cy+d} {cx-d},{cy+d}"
    assert main(["patch", "tambah", prj, "--foto", "0", "--poligon", poly]) == 0
    assert main(["orto", prj]) == 0
    z2 = np.load(tmp_path / "p" / "work" / "ortho.npz")
    h, w = z2["label"].shape
    assert z2["label"][h // 2, w // 2] == 0
    assert len(Project.open(prj).patches()) == 1
