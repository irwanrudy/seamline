"""Generator dataset sintetis berskala besar untuk benchmark Seamline.

Medan: bukit halus + bangunan kotak, tekstur multi-skala (cukup kaya untuk SIFT).
Kamera: nadir, jalur zig-zag (lawnmower) ber-overlap, EXIF GPS + XMP DJI palsu supaya
seluruh CLI bisa dijalankan apa adanya. Kebenaran dasar (tinggi medan) disimpan di truth.npz.

Batasan: tanpa oklusi (dinding bangunan tampak "tersapu"), cahaya seragam, tanpa distorsi lensa.

    python bench/synth.py out_dir --nx 6 --ny 6
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pyproj import Transformer

E0, N0 = 700000.0, 9300000.0  # asal ENU di UTM 48S (EPSG:32748)
EPSG = 32748


def _noise(rng, shape, scale_px):
    """Noise halus: grid acak kecil lalu di-resize bikubik."""
    h, w = shape
    g = rng.normal(size=(max(2, int(h / scale_px) + 2), max(2, int(w / scale_px) + 2))).astype(np.float32)
    return cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)


def make_terrain(size_m: float, res: float, seed: int):
    """Tinggi (m) pada grid `res` m. Sumbu: kolom = timur, baris 0 = utara. Mengembalikan (H, rng)."""
    rng = np.random.default_rng(seed)
    n = int(size_m / res)
    h = 4.0 * _noise(rng, (n, n), n / 4) + 1.2 * _noise(rng, (n, n), n / 12)
    h -= h.min()
    for _ in range(int(size_m * size_m / 6000)):  # bangunan kotak 5-18 m, tinggi 3-12 m
        w, d = rng.uniform(5, 18, 2)
        cx, cy = rng.uniform(0.1, 0.9, 2) * size_m
        c0, c1 = int((cx - w / 2) / res), int((cx + w / 2) / res)
        r0, r1 = int((cy - d / 2) / res), int((cy + d / 2) / res)
        h[r0:r1, c0:c1] = h[r0:r1, c0:c1].mean() + rng.uniform(3, 12)
    return h.astype(np.float32), rng


def make_texture(size_m: float, res: float, rng):
    n = int(size_m / res)
    tex = np.zeros((n, n, 3), np.float32)
    base = rng.uniform(70, 150, 3)
    for sc, amp in ((n / 3, 30), (n / 12, 25), (n / 40, 22), (n / 120, 18), (6, 14), (2.5, 10)):
        tex += _noise(rng, (n, n), sc)[..., None] * rng.uniform(0.5, 1.0, 3) * amp
    return np.clip(tex + base, 0, 255).astype(np.uint8)


def sample(img, x, y, res, border=cv2.BORDER_REFLECT):
    """Ambil nilai raster pada koordinat ENU (x timur, y utara; baris 0 = utara)."""
    n = img.shape[0]
    mx = (x / res - 0.5).astype(np.float32)
    my = ((n * res - y) / res - 0.5).astype(np.float32)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=border)


def render(h, tex, hres, tres, C, f, w, hgt, iters=6):
    u, v = np.meshgrid(np.arange(w, dtype=np.float32) + 0.5, np.arange(hgt, dtype=np.float32) + 0.5)
    xn, yn = (u - w / 2) / f, (v - hgt / 2) / f
    zg = np.zeros_like(xn)
    for _ in range(iters):
        s = C[2] - zg
        x, y = C[0] + xn * s, C[1] - yn * s
        zg = sample(h, x, y, hres)
    return sample(tex, x, y, tres)


def to_dms(deg):
    a = abs(deg)
    d = int(a)
    m = int((a - d) * 60)
    s = (a - d - m / 60) * 3600
    return (float(d), float(m), float(s))


def generate(out: Path, nx=6, ny=6, alt=80.0, front=0.8, side=0.7, w=2000, hgt=1500, f=1400.0,
             gps_sigma=0.3, seed=0, quiet=False):
    out.mkdir(parents=True, exist_ok=True)
    fx, fy = alt / f * w, alt / f * hgt  # tapak foto (m): sepanjang x timur, y utara
    step_x, step_y = fx * (1 - front), fy * (1 - side)
    # jalur terbang lurus sepanjang x (timur), antar jalur geser ke utara; foto menghadap "atas = utara"
    size = max((nx - 1) * step_x + fx, (ny - 1) * step_y + fy) + 40
    hres, tres = 0.25, 0.08
    h, rng = make_terrain(size, hres, seed)
    tex = make_texture(size, tres, rng)
    tr = Transformer.from_crs(EPSG, 4326, always_xy=True)
    rng_gps = np.random.default_rng(seed + 1)
    x0, y0 = (size - (nx - 1) * step_x) / 2, (size - (ny - 1) * step_y) / 2
    base_alt = 0.0  # tinggi GPS dasar (m); 0 agar bias z DSM = galat sebenarnya
    n = 0
    meta = []
    for r in range(ny):
        cols = range(nx) if r % 2 == 0 else range(nx - 1, -1, -1)
        for c in cols:
            C = np.array([x0 + c * step_x, y0 + r * step_y, float(h.max()) + alt - 3.0])
            img = render(h, tex, hres, tres, C, f, w, hgt)
            gx, gy = C[0] + rng_gps.normal(0, gps_sigma), C[1] + rng_gps.normal(0, gps_sigma)
            lon, lat = tr.transform(E0 + gx, N0 + gy)
            ex = Image.Exif()
            ex[0x010F], ex[0x0110] = "Synth", "SynthCam"
            ex[0x8769] = {0x9003: "2026:01:01 10:%02d:%02d" % (n // 60 % 60, n % 60), 0xA405: 24}
            ex[0x8825] = {1: "S" if lat < 0 else "N", 2: to_dms(lat), 3: "E" if lon >= 0 else "W", 4: to_dms(lon),
                          5: 0, 6: float(base_alt + C[2] + rng_gps.normal(0, gps_sigma))}
            xmp = (f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                   f'<rdf:Description xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/" '
                   f'drone-dji:RelativeAltitude="+{C[2]:.2f}" drone-dji:GimbalYawDegree="+0.0" '
                   f'drone-dji:GimbalPitchDegree="-90.0" drone-dji:CalibratedFocalLength="{f}" '
                   f'drone-dji:CalibratedOpticalCenterX="{w / 2}" drone-dji:CalibratedOpticalCenterY="{hgt / 2}"/>'
                   f'</rdf:RDF></x:xmpmeta>').encode()
            Image.fromarray(img).save(out / f"S_{n:05d}.JPG", "JPEG", quality=92, exif=ex, xmp=xmp)
            meta.append({"n": n, "x": float(C[0]), "y": float(C[1]), "z": float(C[2])})
            n += 1
    np.savez_compressed(out / "truth.npz", h=h, res=hres, size=size, E0=E0, N0=N0)
    (out / "meta.json").write_text(json.dumps({"n": n, "nx": nx, "ny": ny, "alt": alt, "footprint": [fx, fy],
                                               "size_m": size, "epsg": EPSG, "cams": meta}, indent=1))
    if not quiet:
        print(f"{n} foto di {out} | medan {size:.0f} m x {size:.0f} m ({size * size / 1e4:.1f} ha) | tapak foto {fx:.0f} x {fy:.0f} m")
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--nx", type=int, default=6, help="foto per jalur")
    ap.add_argument("--ny", type=int, default=6, help="jumlah jalur")
    ap.add_argument("--alt", type=float, default=80.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    generate(Path(a.out), a.nx, a.ny, a.alt, seed=a.seed)
