# Data uji

Tempat dataset nyata untuk menyetel dan membandingkan hasil Seamline dengan Metashape.

```
data/
  foto/         foto drone (JPG) dari satu misi
  aoi/          AOI .kmz/.kml
  tolok_ukur/   hasil Metashape: ortofoto.tif, dsm.tif (dikecilkan bila besar)
```

## Cara upload
Dataset kecil (puluhan MB) disimpan sebagai file git biasa. Bila membesar (>~500 MB), aktifkan **Git LFS** dengan membuka komentar di `.gitattributes`, lalu di laptop:

```bash
git lfs install
git checkout -b dataset-uji
# salin file ke data/foto, data/aoi, data/tolok_ukur
git add data && git commit -m "Tambah dataset uji" && git push -u origin dataset-uji
```

Cukup subset kecil (±50–100 foto yang tumpang-tindih). Jangan upload ke `main` langsung.
Foto site dan koordinatnya bisa sensitif: pastikan repo private.

## Isi saat ini
- `foto/DJI_0002..0005.JPG`: 4 foto mentah DJI FC6510 (5472x3648, nadir, tinggi relatif ±150 m, GSD ±4,1 cm/px). EXIF GPS kosong (0/0); hanya XMP ketinggian + orientasi gimbal yang terisi.
