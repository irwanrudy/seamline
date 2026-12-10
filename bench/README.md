# Benchmark sintetis

Dataset sintetis untuk mengukur waktu, memori puncak, dan galat DSM tanpa menunggu data lapangan.

```bash
python bench/synth.py /tmp/s100 --nx 10 --ny 10        # 100 foto, medan 360 x 360 m (13 ha)
python bench/run.py /tmp/s100 /tmp/w100 --json hasil.json
```

- `synth.py` membuat medan (bukit + bangunan kotak 3–12 m), tekstur multi-skala, dan foto nadir 2000x1500 piksel
  dari jalur zig-zag (overlap 80% sepanjang jalur, 70% antar jalur) dengan EXIF GPS dan XMP bergaya DJI,
  sehingga seluruh CLI jalan apa adanya. Kebenaran dasar tinggi medan disimpan di `truth.npz`.
- `run.py` menjalankan tahap `baru, impor, fitur, sfm, georef, dsm, orto, ekspor`, tiap tahap di proses sendiri,
  lalu melaporkan waktu, RSS puncak, dan galat DSM terhadap kebenaran dasar (georeferensi dari GPS foto).

Batasan dataset ini (jangan dibaca sebagai akurasi nyata):

- tanpa oklusi: dinding bangunan "tersapu", bukan tersembunyi;
- cahaya seragam, tanpa distorsi lensa, tanpa blur/gerak;
- GPS bersigma 0,3 m dan tidak bias; foto nadir sempurna;
- tekstur acak kaya fitur, lebih mudah dicocokkan daripada lahan nyata (aspal, atap seragam, vegetasi homogen);
- galat DSM "RMSE" dibesarkan oleh tepi bangunan; MAD dan p95 lebih mewakili permukaan menerus.
