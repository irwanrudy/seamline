# Seamline

Aplikasi desktop **offline** untuk mengolah foto udara (drone DJI/Autel hobi) menjadi **ortofoto** dan **DSM**, untuk staf GIS di site dengan area kecil (≤ 100 ha). Tujuannya menggantikan alur Agisoft Metashape + logbook Excel dengan satu aplikasi yang mesin fotogrametrinya dibuat sendiri.

> Status: seluruh alur sudah ada dalam bentuk awal (foto → QC → fitur → SfM → georef → DSM → orto + patch → ekspor GeoTIFF/COG), diuji pada 4 foto. Belum divalidasi terhadap Metashape dan belum diskalakan ke ratusan foto. Tahap berikutnya ada di [docs/roadmap.md](docs/roadmap.md).

## Pakai (tahap 1)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
seamline qc /path/ke/folder_foto --xlsx hasil_qc.xlsx
pytest
```

Proyek (CRS bebas, mis. 32748 atau WKT apa pun):

```bash
seamline baru lokasi_a.seamline "Lokasi A" --crs 32748
seamline impor lokasi_a.seamline /path/ke/foto
seamline fitur lokasi_a.seamline            # deteksi fitur + matching antar foto
seamline sfm lokasi_a.seamline              # pose kamera + titik 3D (skala bebas)
seamline georef lokasi_a.seamline --gcp gcp.csv --pick pick.csv --cek G5   # atau tanpa opsi bila foto ber-GPS
seamline dsm lokasi_a.seamline              # dense + DSM (georeferensi dipakai bila sudah ada)
seamline orto lokasi_a.seamline             # ortofoto + seamline otomatis (products/orto_*.png)
seamline patch tambah lokasi_a.seamline --foto 2 --poligon "x,y x,y x,y"   # edit seamline, lalu jalankan orto lagi
seamline ekspor lokasi_a.seamline            # products/ortofoto.tif + dsm.tif (COG, CRS proyek)
seamline aoi lokasi_a.seamline aoi.kmz      # tampil luas (ha) bila CRS terproyeksi
seamline crs lokasi_a.seamline              # lihat CRS
```

QC mengecek: foto blur, terlalu gelap/terang, tanpa GPS, posisi duplikat, serta memperkirakan GSD dan overlap dari EXIF/XMP.

## Dokumen

- [docs/konsep.md](docs/konsep.md): masalah, pengguna, alur kerja, prinsip desain
- [docs/arsitektur.md](docs/arsitektur.md): modul, stack, format data proyek
- [docs/roadmap.md](docs/roadmap.md): tahap 1–7 dan cara mengukur hasil
