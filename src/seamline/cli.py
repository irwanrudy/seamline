"""Perintah baris: `seamline qc <folder_foto> [--xlsx hasil.xlsx]`."""
from __future__ import annotations

import argparse
import sys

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
