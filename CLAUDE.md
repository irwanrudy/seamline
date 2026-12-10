# CLAUDE.md

Seamline: aplikasi offline pengolah foto udara (ortofoto + DSM) untuk staf GIS di site. Mesin fotogrametri ditulis sendiri. Baca `README.md` (cara pakai, batasan) dan `docs/` (konsep, arsitektur, roadmap) sebelum mengubah apa pun.

## Pemilik proyek
Irwan paham konsep GIS/fotogrametri tetapi tidak fasih coding. Jelaskan keputusan teknis dengan bahasa sederhana, ambil keputusan teknis kecil sendiri, dan tanyakan hanya pilihan yang mengubah tujuan. Bahasa: Indonesia santai (kode, nama perintah CLI, dokumen, dan pesan commit memakai bahasa Indonesia).

## Perintah
```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                    # ±1,5 menit; tes foto nyata memakai data/foto dan dilewati bila tak ada
pytest tests/test_geo.py  # jalankan hanya yang relevan saat iterasi
seamline --help
```

## Prinsip yang tidak boleh dilanggar
- **Offline-first:** tidak ada panggilan jaringan di kode inti. Data CRS datang dari pyproj/GDAL yang terpasang.
- **CRS bebas:** jangan mengunci ke UTM/EPSG tertentu; terima EPSG, WKT, atau string PROJ.
- **Output wajib:** ortofoto + DSM. Paket serah terima (report, metadata Excel, form) sengaja **ditunda**; jangan dikerjakan tanpa diminta.
- **Mesin sendiri:** jangan menggantikan SfM/dense/orto dengan pembungkus Metashape/ODM. Pustaka umum (OpenCV, SciPy, rasterio) boleh. Metashape/ODM hanya tolok ukur.
- Setiap langkah mencatat parameter ke `project.db` (jejak audit) lewat `Project.log`.

## Struktur kode (`src/seamline/`)
`photos/` EXIF+QC · `project/` SQLite, CRS, AOI · `features/` pasangan, SIFT, matching · `sfm/` SfM + bundle adjustment · `geo/` georeferensi + GCP · `dense/` SGBM + DSM · `ortho/` mosaik + patch · `export_geo/` GeoTIFF/COG · `cli.py` semua perintah.

## Hal-hal yang tidak jelas dari kode (jangan ulangi kesalahan lama)
- **Intrinsik kamera tidak dioptimasi secara default** (`refine_intrinsics=False`): pada jalur lurus dengan kamera sejajar, fokus dan skala kedalaman saling meniadakan (terbukti di data sintetis). Intrinsik diambil dari XMP DJI (`CalibratedFocalLength`). Aktifkan hanya untuk jalur silang/kamera miring.
- **EXIF GPS DJI bisa berisi 0/0 (NaN)** dan harus dianggap kosong; foto uji di `data/foto` memang begitu. Jangan menganggap `lat/lon` selalu valid; cek `PhotoMeta.has_gps`.
- **GPS foto saja tidak cukup untuk georeferensi satu jalur lurus** (posisi kamera segaris); `fit_similarity` sengaja menolak. Butuh GCP atau jalur silang.
- **Urutan pipeline:** `georef` sebelum `dsm`/`orto`/`ekspor`. `dsm.npz` menyimpan flag `georeferenced` dan transformasi `A,b` (ruang SfM ↔ koordinat DSM) yang dipakai `orto`; ulangi `dsm` dan `orto` bila georef berubah.
- **Stereo SGBM butuh epipolar horizontal:** `dense/stereo.py` memutar kerangka kamera (sumbu z) agar garis dasar horizontal. Tanpa itu pada jalur terbang vertikal-di-gambar, disparitas salah.
- **Skala SfM sembarang** (jarak antar kamera ≈ 1 unit). Skala nyata baru ada setelah georef.
- Pengujian dengan foto nyata hanya 4 foto; angka kualitas yang ada (RMS 0,85 px, DSM selaras titik jarang) adalah konsistensi internal, **bukan akurasi**. Jangan mengklaim akurasi tanpa pembanding Metashape/GCP lapangan.

## Konvensi
- Tambah tes untuk perilaku baru. Gunakan data sintetis dengan kebenaran yang diketahui bila memungkinkan (lihat `tests/test_sfm.py`, `tests/test_ortho.py`), dan tes foto nyata hanya untuk integrasi.
- Perbarui `docs/roadmap.md` (status tahap), `docs/arsitektur.md` (catatan teknis), dan `README.md` (perintah/opsi/batasan) bila perilaku berubah.
- Dataset besar: gunakan Git LFS (lihat `data/README.md`); jangan commit file > 100 MB.
- Jujur soal batasan: tulis apa yang belum diuji.

## Prioritas berikutnya (lihat `docs/roadmap.md`)
1. Validasi dengan dataset nyata (±100–300 foto, ber-GPS, plus hasil Metashape dan GCP) dan bandingkan orto/DSM/georef.
2. Skalakan ke ratusan foto: profiling, lalu pindahkan hot-spot (matching, BA, dense) ke C++ (Ceres/OpenCV), CUDA opsional; render orto per tile.
3. UI Qt (PySide6): viewer, klik GCP di foto, gambar patch seamline.
4. Kualitas orto: penanganan oklusi, penyamaan warna, seamline mengikuti objek (graph-cut).
5. Setelah itu baru paket serah terima dan pengganti logbook.
