"""Ekspor daftar foto + hasil QC ke Excel (pengganti logbook manual)."""
from __future__ import annotations

from openpyxl import Workbook

from .photos.exif import PhotoMeta
from .photos.qc import QCReport


def export_xlsx(metas: list[PhotoMeta], report: QCReport, out_path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Foto"
    ws.append(["File", "Waktu", "Lat", "Lon", "Alt GPS (m)", "Tinggi rel (m)",
               "Blur", "Gray rata2", "Status", "Catatan"])
    for m, q in zip(metas, report.photos):
        ws.append([m.path, m.taken_at, m.lat, m.lon, m.alt, m.rel_alt,
                   q.blur_score, q.mean_gray, "OK" if q.ok else "CEK", "; ".join(q.issues)])
    ws2 = wb.create_sheet("Ringkasan")
    ws2.append(["Jumlah foto", report.n_photos])
    ws2.append(["Foto ber-GPS", report.n_with_gps])
    ws2.append(["Foto bermasalah", report.n_flagged])
    ws2.append(["GSD perkiraan (cm/px)", report.gsd_cm])
    ws2.append(["Jarak median antar foto (m)", report.median_spacing_m])
    ws2.append(["Perkiraan overlap", report.est_overlap])
    for n in report.notes:
        ws2.append(["Catatan", n])
    wb.save(out_path)
