"""Perintah baris: `seamline qc <folder_foto> [--xlsx hasil.xlsx]`."""
from __future__ import annotations

import argparse
import sys

import numpy as np

from .export import export_xlsx
from .photos.exif import find_photos, read_photo_meta
from .photos.qc import run_qc
from .project import Project, crs_info, parse_crs, read_aoi
from .project.aoi import ring_area_ha


def cmd_qc(args) -> int:
    paths = find_photos(args.folder)
    if not paths:
        print(f"Tidak ada foto di {args.folder}")
        return 1
    metas = [read_photo_meta(p) for p in paths]
    rep = run_qc(metas, with_pixels=not args.cepat)
    print(f"Foto: {rep.n_photos} | ber-GPS: {rep.n_with_gps} | bermasalah: {rep.n_flagged}")
    if rep.gsd_cm:
        print(f"GSD perkiraan: {rep.gsd_cm:.2f} cm/px")
    if rep.est_overlap is not None:
        print(f"Overlap perkiraan: {rep.est_overlap * 100:.0f}% (jarak median {rep.median_spacing_m:.1f} m)")
    for n in rep.notes:
        print("Catatan:", n)
    for m, q in zip(metas, rep.photos):
        if not q.ok:
            print(f"  CEK {m.path}: {', '.join(q.issues)}")
    if args.xlsx:
        export_xlsx(metas, rep, args.xlsx)
        print(f"Excel ditulis: {args.xlsx}")
    return 0


def cmd_baru(args) -> int:
    p = Project.create(args.folder, args.nama, args.crs)
    c = p.crs()
    print(f"Proyek dibuat: {args.folder}" + (f" | CRS: {crs_info(c)['name']}" if c else " | CRS belum dipilih"))
    return 0


def cmd_impor(args) -> int:
    p = Project.open(args.folder)
    paths = find_photos(args.foto)
    if not paths:
        print(f"Tidak ada foto di {args.foto}")
        return 1
    metas = [read_photo_meta(x) for x in paths]
    rep = run_qc(metas, with_pixels=not args.cepat)
    p.save_photos(metas, rep)
    print(f"{len(metas)} foto disimpan; bermasalah: {rep.n_flagged}")
    return 0


def cmd_fitur(args) -> int:
    import os

    args.thread = args.thread or os.cpu_count() or 1
    import numpy as np

    from .features import Features, detect_features, match_all, select_pairs
    from .photos.exif import PhotoMeta

    p = Project.open(args.folder)
    rows = p.photos()
    if len(rows) < 2:
        print("Impor minimal 2 foto dulu (seamline impor).")
        return 1
    fdir = p.folder / "work" / "features"
    fdir.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor

    def one(n):
        f = fdir / f"{n:05d}.npz"
        ft = Features.load(str(f)) if f.exists() else None
        if ft is None or ft.path != rows[n]["path"]:
            ft = detect_features(rows[n]["path"])
            ft.save(str(f))
        return ft

    with ThreadPoolExecutor(args.thread) as ex:
        feats = []
        for n, ft in enumerate(ex.map(one, range(len(rows)))):
            feats.append(ft)
            print(f"  [{n + 1}/{len(rows)}] {len(ft)} fitur", end="\r")
    keys = PhotoMeta.__dataclass_fields__
    metas = [PhotoMeta(**{k: r[k] for k in keys}) for r in rows]
    pairs = select_pairs(metas, k=args.tetangga)
    res = match_all(feats, pairs, workers=args.thread)
    p.save_matches([(m.i, m.j, m.n_raw, m.n_inliers) for m in res])
    mdir = p.folder / "work" / "matches"
    mdir.mkdir(parents=True, exist_ok=True)
    for old in mdir.glob("*.npz"):
        old.unlink()
    for m in res:
        np.savez_compressed(mdir / f"{m.i:05d}_{m.j:05d}.npz", i=m.i, j=m.j, idx=m.idx, n_raw=m.n_raw)
    p.log("matching", {"pairs": len(pairs), "ok": len(res), "k": args.tetangga})
    print(f"\nPasangan dicoba: {len(pairs)} | berhasil: {len(res)}")
    for m in res:
        print(f"  {m.i}-{m.j}: {m.n_inliers} inlier (dari {m.n_raw})")
    return 0


def cmd_sfm(args) -> int:
    from .features import Features, PairMatch
    from .photos.exif import PhotoMeta
    from .sfm import Intrinsics, reconstruct

    p = Project.open(args.folder)
    rows = p.photos()
    fdir, mdir = p.folder / "work" / "features", p.folder / "work" / "matches"
    files = sorted(mdir.glob("*.npz")) if mdir.exists() else []
    if not files:
        print("Belum ada hasil matching. Jalankan: seamline fitur")
        return 1
    feats = [Features.load(str(fdir / f"{n:05d}.npz")) for n in range(len(rows))]
    matches = []
    for f in files:
        z = np.load(f)
        matches.append(PairMatch(int(z["i"]), int(z["j"]), z["idx"], int(z["n_raw"])))
    keys = PhotoMeta.__dataclass_fields__
    intr = Intrinsics.from_meta(PhotoMeta(**{k: rows[0][k] for k in keys}))
    rec = reconstruct(feats, matches, intr)
    out = p.folder / "work" / "sfm.npz"
    rec.save(str(out))
    p.log("sfm", {"photos": len(rec.poses), "points": len(rec.points), "rms_px": round(rec.rms_px, 3), "f": rec.intr.f})
    print(f"Disimpan: {out}")
    return 0


def cmd_georef(args) -> int:
    import json
    from pathlib import Path

    from .geo import georef_from_gcp, georef_from_gps, read_gcp, read_picks, triangulate_picks
    from .sfm.reconstruct import Reconstruction

    p = Project.open(args.folder)
    sfm = p.folder / "work" / "sfm.npz"
    if not sfm.exists():
        print("Belum ada hasil SfM. Jalankan: seamline sfm")
        return 1
    crs = p.crs()
    if crs is None:
        print("CRS proyek belum dipilih. Jalankan: seamline crs <proyek> <EPSG/WKT>")
        return 1
    rec = Reconstruction.load(str(sfm))
    rows = p.photos()
    try:
        if args.gcp:
            if not args.pick:
                print("Sertakan --pick (CSV pick piksel GCP di foto).")
                return 1
            idx = {Path(r["path"]).name: n for n, r in enumerate(rows)}
            sfm_xyz = triangulate_picks(rec, idx, read_picks(args.pick))
            check = {x.strip() for x in (args.cek or "").split(",") if x.strip()}
            g = georef_from_gcp(sfm_xyz, read_gcp(args.gcp), check=check, crs_wkt=crs.to_wkt())
        else:
            ll = {n: (r["lon"], r["lat"], r["alt"] if r["alt"] is not None else 0.0)
                  for n, r in enumerate(rows) if r["lat"] is not None and r["lon"] is not None}
            if not ll:
                print("Foto tidak punya GPS. Gunakan --gcp dan --pick.")
                return 1
            g = georef_from_gps(rec.centers, ll, crs)
    except ValueError as e:
        print(f"Gagal: {e}")
        return 1
    out = p.folder / "work" / "georef.json"
    out.write_text(json.dumps(g.to_json(), indent=1))
    p.log("georef", {"mode": "gcp" if args.gcp else "gps", "rmse_fit": round(g.rmse_fit, 4)})
    j = g.to_json()
    print(f"Skala: {g.s:.4f} | RMSE titik kontrol (3D): {g.rmse_fit:.3f} m")
    if j["rmse_check"]:
        c = j["rmse_check"]
        print(f"RMSE titik cek: X {c['x']:.3f} Y {c['y']:.3f} Z {c['z']:.3f} (3D {c['3d']:.3f}) m")
    for n, r in {**g.residuals, **g.check_residuals}.items():
        tag = " (cek)" if n in g.check_residuals else ""
        print(f"  {n}{tag}: dx {r[0]:+.3f} dy {r[1]:+.3f} dz {r[2]:+.3f}")
    print(f"Disimpan: {out}")
    return 0


def cmd_dsm(args) -> int:
    import json

    import cv2

    from .dense import dense_points, grid_dsm, up_vector
    from .dense.dsm import frame_from_up
    from .geo import Georef
    from .sfm.reconstruct import Reconstruction

    p = Project.open(args.folder)
    sfm = p.folder / "work" / "sfm.npz"
    if not sfm.exists():
        print("Belum ada hasil SfM. Jalankan: seamline sfm")
        return 1
    rec = Reconstruction.load(str(sfm))
    rows = p.photos()
    paths = {n: r["path"] for n, r in enumerate(rows)}
    X, _ = dense_points(rec, paths, scale=args.skala)
    gf = p.folder / "work" / "georef.json"
    if gf.exists() and not args.lokal:
        g = Georef.from_json(json.loads(gf.read_text()))
        is_geo = True
        L, mode = g.apply(X), "georeferensi (meter, CRS proyek)"
        Ls = g.apply(rec.points)
        A, bvec = g.s * g.R, g.t
    else:
        is_geo = False
        fr = frame_from_up(up_vector(rec))
        A, bvec = fr, np.zeros(3)
        L, mode = X @ fr.T, "lokal (skala sembarang, belum georeferensi)"
        Ls = rec.points @ fr.T
    dsm = grid_dsm(L, cell=args.sel)
    zs = dsm.sample(Ls[:, :2])
    ok = np.isfinite(zs)
    d = zs[ok] - Ls[ok, 2]
    out = p.folder / "work" / "dsm.npz"
    np.savez_compressed(out, z=dsm.z, x0=dsm.x0, y0=dsm.y0, cell=dsm.cell, georeferenced=is_geo, A=A, b=bvec)
    z = dsm.z
    lo, hi = np.nanpercentile(z, [2, 98])
    img = cv2.applyColorMap((np.nan_to_num(np.clip((z - lo) / (hi - lo + 1e-9), 0, 1)) * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
    img[~np.isfinite(z)] = 0
    cv2.imwrite(str(p.folder / "work" / "dsm_preview.png"), img)
    p.log("dsm", {"cell": dsm.cell, "mode": mode, "valid": round(dsm.valid_fraction, 3)})
    print(f"DSM {z.shape[1]}x{z.shape[0]} sel, ukuran sel {dsm.cell:.4g}, terisi {dsm.valid_fraction * 100:.0f}%, mode: {mode}")
    if ok.sum():
        print(f"Konsistensi dengan titik SfM ({ok.sum()} titik): median {np.median(d):+.4g}, MAD {np.median(abs(d - np.median(d))):.4g}")
    print(f"Disimpan: {out}")
    return 0


def cmd_orto(args) -> int:
    import cv2

    from .dense.dsm import Raster
    from .ortho import orthomosaic
    from .sfm.reconstruct import Reconstruction

    p = Project.open(args.folder)
    sfm, dsmf = p.folder / "work" / "sfm.npz", p.folder / "work" / "dsm.npz"
    if not (sfm.exists() and dsmf.exists()):
        print("Perlu hasil SfM dan DSM. Jalankan: seamline sfm, lalu seamline dsm")
        return 1
    rec = Reconstruction.load(str(sfm))
    z = np.load(dsmf)
    dsm = Raster(z["z"], float(z["x0"]), float(z["y0"]), float(z["cell"]))
    rows = p.photos()
    load = lambda k: cv2.cvtColor(cv2.imread(rows[k]["path"]), cv2.COLOR_BGR2RGB)
    patches = p.patches()
    mos = orthomosaic(rec, load, dsm, z["A"], z["b"], cell=args.sel, patches=patches, feather_px=args.feather)
    cv2.imwrite(str(p.folder / "products" / "orto_preview.png"), cv2.cvtColor(mos.rgb, cv2.COLOR_RGB2BGR))
    cv2.imwrite(str(p.folder / "products" / "orto_seamline.png"), cv2.cvtColor(mos.seam_overlay(), cv2.COLOR_RGB2BGR))
    np.savez_compressed(p.folder / "work" / "ortho.npz", rgb=mos.rgb, label=mos.label, x0=mos.x0, y0=mos.y0, cell=mos.cell,
                        georeferenced=z["georeferenced"])
    p.log("ortho", {"cell": mos.cell, "patches": len(patches)})
    print(f"Orto {mos.rgb.shape[1]}x{mos.rgb.shape[0]} piksel, sel {mos.cell:.4g}, patch dipakai: {len(patches)}")
    print(f"Pratinjau: {p.folder / 'products' / 'orto_preview.png'} dan orto_seamline.png (garis seamline)")
    return 0


def cmd_patch(args) -> int:
    p = Project.open(args.folder)
    if args.aksi == "daftar":
        for pid, foto, ring in p.patch_rows():
            print(f"  #{pid}: foto {foto}, {len(ring)} titik")
        return 0
    if args.aksi == "hapus":
        p.delete_patch(int(args.id))
        print(f"Patch #{args.id} dihapus")
        return 0
    if args.foto is None or not args.poligon:
        print("Butuh --foto dan --poligon \"x1,y1 x2,y2 x3,y3 ...\" (koordinat sistem DSM/orto)")
        return 1
    ring = [tuple(float(v) for v in pt.split(",")) for pt in args.poligon.split()]
    if len(ring) < 3:
        print("Poligon minimal 3 titik")
        return 1
    pid = p.add_patch(args.foto, ring)
    print(f"Patch #{pid} ditambahkan (foto {args.foto}). Jalankan: seamline orto")
    return 0


def cmd_ekspor(args) -> int:
    from pathlib import Path

    from .export_geo import write_geotiff

    p = Project.open(args.folder)
    out = Path(args.tujuan) if args.tujuan else p.folder / "products"
    out.mkdir(parents=True, exist_ok=True)
    crs = p.crs()
    done = []
    dsmf, ortf = p.folder / "work" / "dsm.npz", p.folder / "work" / "ortho.npz"
    if not dsmf.exists() and not ortf.exists():
        print("Belum ada DSM/orto. Jalankan: seamline dsm, lalu seamline orto")
        return 1
    geo = None
    for f in (dsmf, ortf):
        if f.exists():
            geo = bool(np.load(f)["georeferenced"])
            break
    if not geo:
        print("PERINGATAN: hasil belum georeferensi (koordinat lokal, skala sembarang). Jalankan seamline georef lalu ulangi dsm/orto.")
        crs = None
    elif crs is None:
        print("PERINGATAN: CRS proyek belum dipilih; file ditulis tanpa CRS.")
    if dsmf.exists():
        z = np.load(dsmf)
        arr = np.where(np.isfinite(z["z"]), z["z"], -9999).astype(np.float32)
        done.append(write_geotiff(out / "dsm.tif", arr, float(z["x0"]), float(z["y0"]), float(z["cell"]), crs,
                                  nodata=-9999.0, cog=not args.biasa, description="DSM (Seamline)"))
    if ortf.exists():
        o = np.load(ortf)
        done.append(write_geotiff(out / "ortofoto.tif", o["rgb"], float(o["x0"]), float(o["y0"]), float(o["cell"]), crs,
                                  alpha=o["label"] >= 0, cog=not args.biasa, description="Ortofoto (Seamline)"))
    p.log("ekspor", {"files": [d.name for d in done], "crs": crs.to_epsg() if crs else None})
    for d in done:
        print(f"Ditulis: {d} ({d.stat().st_size / 1e6:.1f} MB)")
    return 0


def cmd_aoi(args) -> int:
    p = Project.open(args.folder)
    rings = read_aoi(args.file)
    p.set_aoi(rings)
    msg = f"AOI: {len(rings)} poligon"
    c = p.crs()
    if c and c.is_projected:
        msg += f", luas {sum(ring_area_ha(r, c) for r in rings):.1f} ha"
    print(msg)
    return 0


def cmd_crs(args) -> int:
    p = Project.open(args.folder)
    if args.kode:
        p.set_crs(args.kode)
    c = p.crs()
    print(crs_info(c) if c else "CRS belum dipilih")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seamline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("qc", help="baca EXIF dan cek kualitas foto")
    q.add_argument("folder")
    q.add_argument("--xlsx", help="simpan hasil ke Excel")
    q.add_argument("--cepat", action="store_true", help="lewati analisis piksel (blur/eksposur)")
    q.set_defaults(func=cmd_qc)
    b = sub.add_parser("baru", help="buat proyek baru")
    b.add_argument("folder"); b.add_argument("nama"); b.add_argument("--crs", help="EPSG/WKT, bebas")
    b.set_defaults(func=cmd_baru)
    i = sub.add_parser("impor", help="impor foto + QC ke proyek")
    i.add_argument("folder"); i.add_argument("foto"); i.add_argument("--cepat", action="store_true")
    i.set_defaults(func=cmd_impor)
    ft = sub.add_parser("fitur", help="deteksi fitur + cocokkan pasangan foto")
    ft.add_argument("folder"); ft.add_argument("--tetangga", type=int, default=8, help="jumlah tetangga GPS per foto")
    ft.add_argument("--thread", type=int, default=0, help="jumlah thread (0 = semua inti CPU)")
    ft.set_defaults(func=cmd_fitur)
    sf = sub.add_parser("sfm", help="rekonstruksi pose kamera + titik 3D (SfM)")
    sf.add_argument("folder")
    sf.set_defaults(func=cmd_sfm)
    gr = sub.add_parser("georef", help="georeferensi hasil SfM (GCP atau GPS foto)")
    gr.add_argument("folder")
    gr.add_argument("--gcp", help="CSV koordinat lapangan: nama,x,y,z (di CRS proyek)")
    gr.add_argument("--pick", help="CSV pick piksel: gcp,foto,px,py")
    gr.add_argument("--cek", help="nama titik cek, pisah koma (tidak dipakai untuk fit)")
    gr.set_defaults(func=cmd_georef)
    ds = sub.add_parser("dsm", help="dense matching + DSM")
    ds.add_argument("folder")
    ds.add_argument("--skala", type=float, default=0.25, help="skala foto untuk dense (0.25 = seperempat)")
    ds.add_argument("--sel", type=float, default=None, help="ukuran sel DSM (satuan koordinat); otomatis bila kosong")
    ds.add_argument("--lokal", action="store_true", help="abaikan georeferensi, pakai kerangka lokal")
    ds.set_defaults(func=cmd_dsm)
    ot = sub.add_parser("orto", help="ortorektifikasi + mosaik (seamline otomatis + patch)")
    ot.add_argument("folder")
    ot.add_argument("--sel", type=float, default=None, help="ukuran sel orto; bawaan = sel DSM / 4")
    ot.add_argument("--feather", type=float, default=3.0, help="lebar penghalusan seamline (piksel)")
    ot.set_defaults(func=cmd_orto)
    pt = sub.add_parser("patch", help="edit seamline: paksa area poligon dari satu foto")
    pt.add_argument("aksi", choices=["tambah", "daftar", "hapus"])
    pt.add_argument("folder")
    pt.add_argument("--foto", type=int, help="indeks foto sumber (urutan di proyek, mulai 0)")
    pt.add_argument("--poligon", help='"x1,y1 x2,y2 ..." di koordinat sistem DSM/orto')
    pt.add_argument("--id")
    pt.set_defaults(func=cmd_patch)
    ek = sub.add_parser("ekspor", help="ekspor ortofoto + DSM sebagai GeoTIFF/COG")
    ek.add_argument("folder")
    ek.add_argument("--tujuan", help="folder keluaran (bawaan: products/ di proyek)")
    ek.add_argument("--biasa", action="store_true", help="GeoTIFF biasa, bukan COG")
    ek.set_defaults(func=cmd_ekspor)
    a = sub.add_parser("aoi", help="impor AOI dari KML/KMZ")
    a.add_argument("folder"); a.add_argument("file")
    a.set_defaults(func=cmd_aoi)
    c = sub.add_parser("crs", help="lihat/atur CRS proyek")
    c.add_argument("folder"); c.add_argument("kode", nargs="?")
    c.set_defaults(func=cmd_crs)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
