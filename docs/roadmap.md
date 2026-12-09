# Roadmap

Tiap tahap selesai bila lolos tes otomatis dan dibandingkan dengan Metashape/ODM pada dataset yang sama.

| # | Tahap | Hasil | Ukuran selesai |
|---|---|---|---|
| 1 | Baca foto, EXIF, QC | `seamline qc`, Excel QC | ✅ ada; bandingkan GSD/overlap dengan report Agisoft |
| 1b | Proyek & AOI | folder proyek, SQLite, impor KMZ, pilih CRS | Buka proyek, daftar foto tersimpan, AOI tampil |
| 2 | Feature matching | fitur + pasangan foto (pakai GPS untuk memilih tetangga) | Jumlah match per pasangan ≈ Metashape tie points |
| 3 | SfM + bundle adjustment | pose kamera, titik jarang, kalibrasi | Reprojection error < 1 px; pose ≈ Metashape |
| 4 | Georeferensi + GCP | collect GCP, transformasi ke CRS pilihan, optimasi | RMSE GCP/checkpoint ≈ Metashape |
| 5 | Dense → DSM 2.5D | `dsm.tif` | Selisih DSM vs Metashape/ODM dalam toleransi GSD |
| 6 | Ortorektifikasi + mosaik + seamline | `ortofoto.tif`, editor draw patch, update orto | Visual tanpa garis sambungan nyata; selisih dengan Metashape |
| 7 | Ekspor + serah terima | GeoTIFF/COG, report akurasi, metadata Excel, form serah terima | Paket serah terima lengkap dari satu klik |

UI Qt dibangun bertahap setelah tahap 3 (viewer foto/peta, collect GCP, editor patch).

## Yang dibutuhkan dari Irwan
- Satu dataset nyata kecil (±100–300 foto) beserta hasil Metashape-nya (orto, DSM, report) sebagai tolok ukur.
- Contoh logbook Excel, metadata total, dan form serah terima (boleh data disamarkan) untuk bentuk tabel ekspor.
- Contoh KMZ AOI.
