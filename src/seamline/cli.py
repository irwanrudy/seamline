"""Perintah baris: `seamline qc <folder_foto> [--xlsx hasil.xlsx]`."""
from __future__ import annotations

import argparse
import sys

from .export import export_xlsx
from .photos.exif import find_photos, read_photo_meta
from .photos.qc import run_qc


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seamline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("qc", help="baca EXIF dan cek kualitas foto")
    q.add_argument("folder")
    q.add_argument("--xlsx", help="simpan hasil ke Excel")
    q.add_argument("--cepat", action="store_true", help="lewati analisis piksel (blur/eksposur)")
    q.set_defaults(func=cmd_qc)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
