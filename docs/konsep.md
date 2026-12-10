# Konsep Seamline

## Masalah
Staf GIS di site mengolah foto drone dengan Agisoft Metashape, lalu mencatat manual di logbook Excel dan metadata total Excel. Di site tidak ada internet (hanya kuota pribadi), laptop paling tinggi i7 gen10+ dengan GPU Intel atau Nvidia. Lisensi bukan kendala, tapi alurnya terpecah: banyak langkah manual, catatan terpisah dari data, dan hasil akhir disusun tangan.

## Pengguna
Staf GIS yang paham konsep fotogrametri (GCP, alignment, DEM, seamline) tapi bukan programmer. Area kerja kecil, maksimal sekitar 100 ha, ratusan sampai sedikit ribuan foto per misi.

## Alur kantor yang harus tercermin
1. AOI dari KMZ (hasil ArcMap) → area terbang
2. Terbang (Autel/DJI hobi) → foto + log
3. Proyek baru (setara *chunk*) → input foto
4. Alignment → collect GCP → optimasi
5. Mesh/dense → DEM (DSM)
6. Ortomosaik → **edit seamline dengan draw patch** → update orto
7. Ekspor hasil: ortofoto + DSM (GeoTIFF/COG). Paket serah terima (report, metadata Excel, form) ditunda dulu.

## Prinsip
- **Offline-first.** Semua jalan tanpa internet, termasuk data CRS (PROJ) yang dibundel.
- **Mesin sendiri.** Fotogrametri ditulis dari nol sebagai fitur utama; waktu panjang tidak masalah. Metashape/ODM dipakai hanya sebagai tolok ukur hasil.
- **CRS bebas.** Tidak ada CRS yang dikunci; pengguna memilih EPSG atau WKT sendiri.
- **Satu proyek = satu folder.** Foto, GCP, hasil, log, dan metadata ada di satu tempat, dengan database SQLite lokal.
- **Fokus sekarang:** ekspor ortofoto + DSM. Paket serah terima (report akurasi, metadata Excel, form serah terima) dan pengganti logbook ditunda ke fase berikutnya.
- **Output wajib:** ortofoto + DSM. Yang lain (DTM, kontur, mesh, point cloud) sesuai permintaan.
- **Bisa diverifikasi.** Tiap tahap diukur terhadap hasil Metashape/ODM pada dataset yang sama (RMSE GCP, selisih DSM, selisih orto).

## Di luar lingkup (untuk saat ini)
Paket serah terima, area besar (>100 ha), terrain berat dengan oblique/3D kota, multispektral, pemrosesan cloud, kolaborasi multi-user.
