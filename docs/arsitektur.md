# Arsitektur

## Stack
| Lapisan | Pilihan | Alasan |
|---|---|---|
| Logika & prototipe | Python 3.10+ (NumPy, Pillow) | Cepat ditulis dan diuji; mudah dibaca |
| Bagian berat | C++ (OpenCV, Ceres, Eigen) lewat binding | Feature matching, bundle adjustment, dense matching |
| UI | Qt (PySide6) | Desktop, offline, ada viewer peta/raster |
| Data proyek | SQLite + file di folder proyek | Tanpa server, mudah dibackup |
| CRS | PROJ/EPSG (dibundel) | Offline, CRS bebas |
| Raster | GeoTIFF / COG (GDAL atau rasterio) | Kompatibel ArcGIS/QGIS |
| Komputasi | CPU dulu, CUDA opsional | GPU laptop site bervariasi (Intel/Nvidia) |

Prinsip: tulis versi Python yang benar dulu, ukur, baru pindahkan hot-spot ke C++.

## Modul (`src/seamline/`)
```
photos/     exif.py (baca EXIF/XMP), qc.py (blur, eksposur, GPS, GSD, overlap)   <- ada
export.py   ekspor Excel (logbook/ringkasan QC)                                 <- ada
cli.py      antarmuka baris perintah                                            <- ada
project/    folder proyek + database SQLite, AOI (KMZ), CRS                     <- tahap 1b
features/   deteksi & matching fitur                                            <- tahap 2
sfm/        pose awal, triangulasi, bundle adjustment                           <- tahap 3
geo/        georeferensi, GCP, transformasi CRS                                 <- tahap 4
dense/      dense matching → DSM 2.5D                                           <- tahap 5
ortho/      ortorektifikasi, mosaik, seamline, patch editor                     <- tahap 6
report/     report akurasi, metadata, form serah terima                         <- tahap 7
ui/         aplikasi Qt                                                         <- paralel, mulai setelah tahap 3
```

## Folder proyek (rencana)
```
NamaProyek.seamline/
  project.db        # SQLite: foto, QC, GCP, parameter, log langkah
  photos/           # salinan/tautan foto
  work/             # fitur, match, pose (cache bisa dihapus)
  products/         # ortofoto.tif, dsm.tif, dst.
  handover/         # report + metadata + form serah terima
```

## Aturan teknis
- Setiap langkah mencatat parameter dan versi ke `project.db` (jejak audit, bahan report).
- Langkah berat bisa dilanjutkan setelah berhenti (cache di `work/`).
- Tidak ada panggilan jaringan di kode inti.
