# Data uji

Tempat dataset nyata untuk menyetel dan membandingkan hasil Seamline dengan Metashape.

```
data/
  foto/         foto drone (JPG) dari satu misi
  aoi/          AOI .kmz/.kml
  tolok_ukur/   hasil Metashape: ortofoto.tif, dsm.tif (dikecilkan bila besar)
```

## Cara upload
File besar (JPG/TIF/KMZ) dilacak dengan **Git LFS** (lihat `.gitattributes`), jadi pasang dulu di laptop:

```bash
git lfs install
git checkout -b dataset-uji
# salin file ke data/foto, data/aoi, data/tolok_ukur
git add data && git commit -m "Tambah dataset uji" && git push -u origin dataset-uji
```

Cukup subset kecil (±50–100 foto yang tumpang-tindih). Jangan upload ke `main` langsung.
Foto site dan koordinatnya bisa sensitif: pastikan repo private.
