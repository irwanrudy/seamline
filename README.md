# Seamline

Aplikasi **offline** untuk mengolah foto udara (drone DJI/Autel hobi) menjadi **ortofoto** dan **DSM**, ditujukan untuk staf GIS di site dengan area kecil (≤ 100 ha). Mesin fotogrametrinya ditulis sendiri dari nol (bukan membungkus Metashape/ODM). Tujuan jangka panjang: menggantikan alur Agisoft Metashape di kantor dengan satu aplikasi yang berjalan di laptop biasa tanpa internet.

> **Status: prototipe awal (v0.1.0).** Seluruh alur sudah ada dan jalan lewat baris perintah, tetapi baru diuji pada 4 foto DJI dan data sintetis. Belum dibandingkan dengan Metashape, belum diskalakan ke ratusan foto, dan belum punya antarmuka grafis. Baca bagian [Batasan](#batasan-yang-perlu-diketahui) sebelum dipakai untuk pekerjaan nyata.

## Isi

- [Fitur](#fitur)
- [Instalasi](#instalasi)
- [Alur kerja langkah demi langkah](#alur-kerja-langkah-demi-langkah)
- [Referensi perintah](#referensi-perintah)
- [Format file](#format-file)
- [Isi folder proyek](#isi-folder-proyek)
- [Cara kerja mesin](#cara-kerja-mesin)
- [Batasan yang perlu diketahui](#batasan-yang-perlu-diketahui)
- [Struktur repo dan pengembangan](#struktur-repo-dan-pengembangan)
- [Dokumen lain](#dokumen-lain)

## Fitur

| Tahap | Perintah | Hasil |
|---|---|---|
| Cek foto | `qc`, `impor` | EXIF/XMP DJI, deteksi foto blur, gelap/terang, tanpa GPS, posisi duplikat; perkiraan GSD dan overlap; ekspor Excel |
| Proyek | `baru`, `crs`, `aoi` | Satu folder proyek dengan database SQLite; CRS bebas (EPSG atau WKT); AOI dari KML/KMZ |
| Fitur dan matching | `fitur` | Fitur SIFT, pasangan foto dipilih lewat GPS, pencocokan diverifikasi geometri (RANSAC) |
| Pose kamera | `sfm` | Posisi dan orientasi tiap kamera, titik 3D jarang, bundle adjustment |
| Georeferensi | `georef` | Skala dan koordinat dari GCP (dengan titik cek) atau dari GPS foto |
| DSM | `dsm` | Dense matching (SGBM) lalu grid DSM 2,5D |
| Ortofoto | `orto`, `patch` | Ortorektifikasi dari DSM, mosaik dengan seamline otomatis, edit seamline lewat patch |
| Ekspor | `ekspor` | `ortofoto.tif` dan `dsm.tif` sebagai Cloud Optimized GeoTIFF, CRS pilihan |

Prinsip desain: offline-first, CRS tidak dikunci, satu proyek satu folder, setiap langkah tercatat di database proyek, dan output wajib hanya ortofoto + DSM.

## Instalasi

Butuh Python 3.10 atau lebih baru. Internet hanya diperlukan **sekali** untuk mengunduh paket; setelah terpasang, semuanya berjalan tanpa internet (data CRS PROJ dan GDAL ikut terpasang bersama paket).

```bash
git clone https://github.com/irwanrudy/seamline.git
cd seamline
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
seamline --help
```

Paket yang terpasang: NumPy, SciPy, Pillow, OpenCV (headless), pyproj, rasterio (GDAL), openpyxl, pytest. Tidak butuh GPU; semua proses berjalan di CPU.

Untuk memasang di laptop tanpa internet: siapkan `pip download -d paket ".[dev]"` di komputer yang online, salin folder `paket`, lalu `pip install --no-index --find-links paket -e .`.

## Alur kerja langkah demi langkah

Contoh lengkap untuk satu lokasi. Ganti `32748` dengan CRS yang kamu pakai (EPSG apa pun, termasuk TM-3 lokal seperti `23830`, atau teks WKT).

```bash
# 1. Cek foto dulu (tanpa membuat proyek). Tambah --xlsx untuk simpan ke Excel.
seamline qc /data/lokasi_a/foto --xlsx qc_lokasi_a.xlsx

# 2. Buat proyek dan masukkan foto + AOI
seamline baru lokasi_a.seamline "Lokasi A" --crs 32748
seamline impor lokasi_a.seamline /data/lokasi_a/foto
seamline aoi lokasi_a.seamline /data/lokasi_a/aoi.kmz      # menampilkan luas (ha)

# 3. Fitur, pose kamera, titik 3D
seamline fitur lokasi_a.seamline
seamline sfm lokasi_a.seamline

# 4. Georeferensi (pilih salah satu)
seamline georef lokasi_a.seamline --gcp gcp.csv --pick pick.csv --cek G5
seamline georef lokasi_a.seamline                          # memakai GPS foto

# 5. DSM, ortofoto, lalu ekspor
seamline dsm lokasi_a.seamline
seamline orto lokasi_a.seamline
seamline ekspor lokasi_a.seamline
```

Hasil ada di `lokasi_a.seamline/products/`: `ortofoto.tif`, `dsm.tif`, dan pratinjau `orto_preview.png` serta `orto_seamline.png` (garis seamline merah).

**Mengedit seamline** (setara draw patch di Agisoft): lihat `orto_seamline.png`, tentukan poligon di area yang jelek, pilih foto sumber yang bagus, lalu:

```bash
seamline patch tambah lokasi_a.seamline --foto 2 --poligon "700010,9300050 700020,9300050 700020,9300040 700010,9300040"
seamline orto lokasi_a.seamline       # render ulang dengan patch
seamline ekspor lokasi_a.seamline
seamline patch daftar lokasi_a.seamline
seamline patch hapus lokasi_a.seamline --id 1
```

Penting:
- **Urutan wajib:** `georef` harus dijalankan **sebelum** `dsm`/`orto`/`ekspor` bila ingin hasil berkoordinat. Jika georef dijalankan sesudahnya, ulangi `dsm` dan `orto`.
- Tanpa georeferensi, DSM dan orto memakai koordinat lokal berskala sembarang. `ekspor` memberi peringatan dan menulis file tanpa CRS.
- Nomor `--foto` adalah urutan foto di proyek, dimulai dari 0, diurutkan menurut path file.
- Koordinat poligon patch memakai sistem koordinat DSM/orto (satuan CRS proyek bila sudah georeferensi).

## Referensi perintah

| Perintah | Opsi | Keterangan |
|---|---|---|
| `qc <folder>` | `--xlsx file`, `--cepat` | Cek foto tanpa proyek. `--cepat` melewati analisis piksel (blur/eksposur) |
| `baru <folder> <nama>` | `--crs` | Buat proyek baru; CRS boleh diisi nanti |
| `impor <proyek> <foto>` | `--cepat` | Baca EXIF dan QC semua foto (JPG/TIF) lalu simpan ke proyek |
| `crs <proyek> [kode]` | | Lihat atau atur CRS (EPSG, WKT, string PROJ) |
| `aoi <proyek> <file>` | | Impor poligon AOI dari KML/KMZ; menghitung luas bila CRS terproyeksi |
| `fitur <proyek>` | `--tetangga N` (8) | Deteksi fitur dan cocokkan pasangan; tiap foto dipasangkan dengan N tetangga GPS terdekat |
| `sfm <proyek>` | | Rekonstruksi pose kamera dan titik 3D |
| `georef <proyek>` | `--gcp`, `--pick`, `--cek` | Georeferensi dari GCP atau (tanpa opsi) dari GPS foto |
| `dsm <proyek>` | `--skala` (0,25), `--sel`, `--lokal` | Dense matching dan DSM. `--skala` = skala foto untuk dense; `--sel` = ukuran sel; `--lokal` mengabaikan georeferensi |
| `orto <proyek>` | `--sel`, `--feather` (3) | Ortofoto dan seamline. Sel bawaan = sel DSM / 4. `--feather` = lebar penghalusan seamline (piksel) |
| `patch tambah/daftar/hapus <proyek>` | `--foto`, `--poligon`, `--id` | Kelola patch seamline |
| `ekspor <proyek>` | `--tujuan folder`, `--biasa` | Tulis GeoTIFF/COG. `--biasa` = GeoTIFF tanpa COG |

## Format file

**`gcp.csv`**: koordinat GCP hasil ukur lapangan, di CRS proyek.

```csv
nama,x,y,z
G1,700123.45,9300210.10,45.20
G2,700310.80,9300188.65,47.05
```

Pemisah boleh koma, titik koma, atau tab; koma desimal diterima. Judul kolom boleh `nama/name/id`, `x/e/easting`, `y/n/northing`, `z/h/elevation`.

**`pick.csv`**: posisi tiap GCP di foto (piksel di foto asli), minimal di 2 foto per GCP.

```csv
gcp,foto,px,py
G1,DJI_0002.JPG,3120.5,1844.0
G1,DJI_0003.JPG,2790.0,1650.2
```

Sementara ini piksel dicatat manual atau lewat alat lain; antarmuka klik GCP menyusul bersama UI. `--cek G5,G6` menandai titik cek yang tidak dipakai untuk menghitung transformasi sehingga RMSE-nya menjadi ukuran akurasi independen. Minimal 3 GCP tidak segaris untuk fit.

## Isi folder proyek

```
lokasi_a.seamline/
  project.db        # SQLite: foto, QC, AOI, CRS, hasil matching, patch, log tiap langkah
  work/             # cache: fitur, matching, sfm.npz, georef.json, dsm.npz, ortho.npz (aman dihapus)
  products/         # ortofoto.tif, dsm.tif, orto_preview.png, orto_seamline.png
```

Foto asli tidak disalin; proyek menyimpan path-nya. Jangan memindahkan foto setelah impor, atau impor ulang.

## Cara kerja mesin

1. **EXIF/XMP:** membaca GPS, tinggi relatif, sudut gimbal, dan kalibrasi kamera DJI (`CalibratedFocalLength`). GPS yang kosong (0/0) dianggap tidak ada.
2. **Fitur dan matching:** SIFT (RootSIFT) pada foto yang diperkecil; rasio Lowe, mutual check, lalu RANSAC (MAGSAC) pada matriks fundamental.
3. **SfM inkremental:** track fitur, pasangan awal dari matriks esensial, registrasi foto dengan PnP, triangulasi, bundle adjustment (SciPy, sparse). Intrinsik kamera diambil dari XMP DJI dan **tidak dioptimasi**: pada jalur lurus dengan kamera sejajar, fokus dan skala kedalaman saling meniadakan.
4. **Georeferensi:** transformasi similaritas 3D (Umeyama) dari ruang SfM ke koordinat dunia memakai GCP, atau posisi GPS kamera. Dilaporkan RMSE titik kontrol dan titik cek.
5. **DSM:** rektifikasi pasangan foto berurutan, stereo SGBM, fusi median ke grid, lubang kecil diisi.
6. **Ortofoto:** tiap sel grid diproyeksikan ke setiap foto memakai DSM; sel diambil dari foto yang paling dekat ke titik tengah (paling tegak lurus), batas antar foto di-feather. Patch memaksa poligon tertentu dari satu foto.
7. **Ekspor:** GeoTIFF/COG lewat GDAL (ortofoto RGB + alpha, DSM float32 dengan nodata -9999).

Detail teknis dan alasan keputusan ada di [docs/arsitektur.md](docs/arsitektur.md).

## Batasan yang perlu diketahui

- **Skala:** sudah diuji sampai 100 foto sintetis (13 ha, 2000x1500 piksel) di laptop 4 inti: sekitar 4,5 menit end-to-end, memori puncak 3,1 GB (rincian di [bench/README.md](bench/README.md)). Itu foto kecil; foto DJI 20 MP dan ratusan foto belum diuji, dan waktu serta memori akan jauh lebih besar. Kode masih Python di CPU (bagian berat direncanakan pindah ke C++, opsional CUDA). Ortofoto sudah diproses per tile, tetapi hasil akhir (ortofoto dan label) masih ditampung utuh di memori, sehingga area besar dengan sel kecil akan membatasi.
- **Akurasi belum divalidasi.** Belum ada perbandingan terhadap Metashape/ODM pada dataset yang sama, dan georeferensi belum diuji dengan GCP lapangan sungguhan. Angka yang ada (galat reproyeksi 0,85 px, DSM selaras dengan titik jarang SfM) hanya konsistensi internal.
- **GPS foto saja tidak cukup** untuk satu jalur terbang lurus (posisi kamera segaris, rotasi tak tertentu); aplikasi menolak dan meminta GCP atau jalur silang.
- **Dense matching sederhana:** pasangan foto berurutan tanpa filter konsistensi antar pasangan; hasil di area luas lebih kasar daripada Metashape, dan tepi bisa berisik.
- **Ortofoto:** belum menangani oklusi (objek tinggi bisa tampak sedikit condong di pinggir foto), belum menyamakan warna antar foto, dan seamline belum menghindari objek otomatis.
- **Belum ada antarmuka grafis.** Menandai GCP dan menggambar patch masih lewat CSV dan perintah.
- **Belum ada** pembuatan paket serah terima (report akurasi, metadata Excel, form serah terima); sengaja ditunda. Satu-satunya ekspor Excel saat ini adalah hasil QC foto.
- **Kamera:** intrinsik diambil dari XMP DJI; kamera lain tanpa metadata itu memakai perkiraan dari fokus setara 35 mm. Kalibrasi diri belum tersedia.
- Hasil ekspor belum diuji dibuka di ArcGIS; sudah diuji baca-balik dengan GDAL.

## Struktur repo dan pengembangan

```
src/seamline/
  photos/      EXIF/XMP, QC
  project/     proyek SQLite, CRS, AOI KML/KMZ
  features/    pasangan foto, SIFT, matching
  sfm/         model kamera, SfM, bundle adjustment
  geo/         georeferensi, GCP
  dense/       stereo SGBM, grid DSM
  ortho/       ortorektifikasi, mosaik, patch
  export_geo/  GeoTIFF/COG
  export.py    Excel QC
  cli.py       antarmuka baris perintah
tests/         tes otomatis (pytest)
bench/         dataset sintetis dan benchmark waktu/memori/galat DSM (lihat bench/README.md)
data/          dataset uji (foto, aoi, tolok_ukur); lihat data/README.md
docs/          konsep, arsitektur, roadmap
```

Menjalankan tes (sekitar 1,5 menit, sebagian memakai foto uji di `data/foto`):

```bash
pytest
```

Dataset uji: 4 foto DJI (FC6510) di `data/foto/` dengan EXIF GPS kosong. Dataset besar dianjurkan memakai Git LFS (lihat `data/README.md`).

## Dokumen lain

- [docs/konsep.md](docs/konsep.md): masalah, pengguna, alur kantor yang ingin digantikan, prinsip desain
- [docs/arsitektur.md](docs/arsitektur.md): modul, stack, format data, catatan teknis
- [docs/roadmap.md](docs/roadmap.md): tahap 1–7, status, dan cara mengukur hasil
