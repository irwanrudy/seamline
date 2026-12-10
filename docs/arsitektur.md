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
project/    folder proyek + database SQLite, AOI (KMZ), CRS                     <- ada (1b)
features/   pasangan foto (GPS), SIFT, matching + verifikasi RANSAC            <- ada (tahap 2)
sfm/        track, pasangan awal, PnP, triangulasi, bundle adjustment           <- ada awal (tahap 3)
geo/        georeferensi (GCP/GPS), titik cek, transformasi similaritas         <- ada awal (tahap 4)
dense/      stereo SGBM antar pasangan → titik dense → grid DSM 2.5D            <- ada awal (tahap 5)
ortho/      ortorektifikasi dari DSM, mosaik, seamline, patch                   <- ada awal (tahap 6)
export/     ekspor GeoTIFF/COG ortofoto + DSM                                   <- tahap 7
ui/         aplikasi Qt                                                         <- paralel, mulai setelah tahap 3
```

## Folder proyek (rencana)
```
NamaProyek.seamline/
  project.db        # SQLite: foto, QC, GCP, parameter, log langkah
  photos/           # salinan/tautan foto
  work/             # fitur, match, pose (cache bisa dihapus)
  products/         # ortofoto.tif, dsm.tif, dst.
```

## Aturan teknis
- Setiap langkah mencatat parameter dan versi ke `project.db` (jejak audit).
- Langkah berat bisa dilanjutkan setelah berhenti (cache di `work/`).
- Tidak ada panggilan jaringan di kode inti.

## Catatan teknis SfM
- Intrinsik kamera diambil dari XMP DJI (`CalibratedFocalLength`, `CalibratedOpticalCenter*`), bukan dioptimasi: pada jalur lurus dengan kamera sejajar, fokus dan skala kedalaman saling meniadakan (diuji pada data sintetis: fokus salah tetap menghasilkan reprojection error sama). Kalibrasi diri baru masuk akal bila ada jalur silang atau kamera miring.
- Hasil SfM berskala sembarang. Skala dan CRS baru ditentukan di tahap 4 (GPS foto bila ada, atau GCP).

## Format CSV georeferensi
- `gcp.csv`: `nama,x,y,z` koordinat lapangan di CRS proyek (pemisah `,` `;` atau tab; koma desimal diterima).
- `pick.csv`: `gcp,foto,px,py` piksel GCP di foto asli (minimal 2 foto per GCP). Nanti diisi oleh antarmuka klik GCP.
- GPS foto saja tidak cukup untuk satu jalur lurus: posisi kamera segaris sehingga rotasi tak tertentu. Aplikasi menolak dan meminta GCP atau jalur silang.
