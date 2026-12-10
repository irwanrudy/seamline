# Roadmap

Tiap tahap selesai bila lolos tes otomatis dan dibandingkan dengan Metashape/ODM pada dataset yang sama.

| # | Tahap | Hasil | Ukuran selesai |
|---|---|---|---|
| 1 | Baca foto, EXIF, QC | `seamline qc`, Excel QC | ✅ ada; bandingkan GSD/overlap dengan report Agisoft |
| 1b | Proyek & AOI | folder proyek, SQLite, impor KMZ, pilih CRS ✅ ada: `seamline baru/impor/aoi/crs`; foto, QC, AOI, CRS tersimpan di `project.db` |
| 2 | Feature matching | fitur + pasangan foto (pakai GPS untuk memilih tetangga) ✅ ada: `seamline fitur` (SIFT + rasio Lowe + mutual check + RANSAC). Foto uji berurutan: 1.268–1.662 inlier; loncat 1 foto: 253–316; loncat 2: 43. Belum dibandingkan dengan Metashape |
| 3 | SfM + bundle adjustment | pose kamera, titik jarang, kalibrasi ✅ awal ada: `seamline sfm` (track, pasangan awal, PnP, triangulasi, bundle adjustment SciPy). 4 foto uji: 4/4 terdaftar, 3.573 titik, RMS 0,85 px. Belum dibandingkan dengan Metashape; masih CPU Python (perlu C++/Ceres untuk ratusan foto) |
| 4 | Georeferensi + GCP | collect GCP, transformasi ke CRS pilihan, optimasi ✅ awal ada: `seamline georef` (similaritas 3D dari GCP, atau dari GPS foto; titik cek terpisah dengan RMSE X/Y/Z). Diuji pada data sintetis; belum diuji dengan GCP lapangan dan belum dibandingkan dengan Metashape. Belum ada: optimasi BA dengan GCP, antarmuka klik GCP di foto |
| 5 | Dense → DSM 2.5D | `dsm.tif` ✅ awal ada: `seamline dsm` (rektifikasi + SGBM per pasangan berurutan, fusi median ke grid, isi lubang kecil). 4 foto uji: 95% sel terisi, selaras dengan titik jarang SfM (MAD ±0,1% tinggi terbang). Belum dibandingkan dengan Metashape/ODM; belum ada fusi multi-pandangan/filter konsistensi antar pasangan; CPU saja |
| 6 | Ortorektifikasi + mosaik + seamline | `ortofoto.tif`, editor draw patch, update orto ✅ awal ada: `seamline orto` (ortorektifikasi dari DSM, seamline otomatis = foto terdekat nadir, feathering) dan `seamline patch tambah/daftar/hapus` (paksa poligon dari satu foto, tersimpan di proyek). Tes sintetis: tekstur tanah rata terekonstruksi dengan galat median < 3/255. 4 foto uji: seamline nyaris tak terlihat. Belum ada: penanganan oklusi (bangunan tinggi bisa 'condong'), koreksi warna antar foto, editor interaktif (menunggu UI), seamline mengikuti objek (graph-cut) |
| 7 | Ekspor hasil ✅ ada: `seamline ekspor` menulis `ortofoto.tif` (RGB + alpha) dan `dsm.tif` (float32, nodata -9999) sebagai COG, CRS proyek apa pun. Diuji dengan pembacaan balik (rasterio/GDAL): CRS, transformasi, nilai, overview. Belum diuji dibuka di ArcGIS/QGIS; hasil tanpa georeferensi diberi peringatan dan ditulis tanpa CRS |

### Skala dan benchmark (sintetis)
`bench/synth.py` + `bench/run.py`: 100 foto sintetis, 13 ha. Total 716 s (setelah perbaikan awal) menjadi 270 s: fitur 83 s, SfM 95 s, DSM 17 s, orto 56 s, ekspor 17 s; memori puncak 3,1 GB. Galat DSM terhadap kebenaran dasar (georef dari GPS): bias -0,10 m, MAD 0,14 m, p95 0,35 m. Perbaikan: bug RMS SfM (pengamatan buruk membuang titik yang salah; RMS 16 px menjadi 0,25 px), BA Schur pada subset titik, triangulasi inkremental, matching lewat perkalian matriks, DSM median vektor, ortofoto per tile. Belum: foto DJI penuh (20 MP), ratusan foto, keluaran ortofoto bertahap ke disk, dense multi-pasangan. Angka sintetis tidak menggantikan perbandingan dengan Metashape pada data nyata.

UI Qt dibangun bertahap setelah tahap 3 (viewer foto/peta, collect GCP, editor patch).

Ditunda: paket serah terima (report akurasi, metadata Excel, form serah terima) dan pengganti logbook.

## Yang dibutuhkan dari Irwan
- Satu dataset nyata kecil (±100–300 foto) beserta hasil Metashape-nya (orto, DSM) sebagai tolok ukur.
- Contoh KMZ AOI.
