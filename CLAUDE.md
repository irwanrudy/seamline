# Seamline

## Aturan dasar repo

Repo ini mengikuti aturan umum di **`irwanrudy/claude-rules`** (https://github.com/irwanrudy/claude-rules, file `CLAUDE.md`). Di awal setiap sesi, aktifkan tiga plugin berikut:

1. **Superpowers** (`superpowers@anthropic-plugin-directory`): pakai skill `using-superpowers` sebagai dasar workflow.
2. **Ponytail** (`ponytail@ponytail`): pakai skill `ponytail` untuk tugas koding. Perubahan sekecil mungkin yang tetap menyelesaikan tugas.
3. **Caveman**: lihat bagian Gaya jawaban di bawah.

Pengaturan plugin dan hook SessionStart ada di `.claude/settings.json`. Jika plugin belum terpasang di mesin, pasang sekali: `claude plugin marketplace add DietrichGebert/ponytail`, lalu `claude plugin install ponytail@ponytail` dan `claude plugin install superpowers@anthropic-plugin-directory`.

## Gaya jawaban

Selalu aktifkan skill `caveman:caveman` di awal setiap sesi dan pertahankan sampai pengguna berkata "stop caveman" atau "normal mode". Jawab dalam Bahasa Indonesia, singkat, jawaban dulu, tanpa basa-basi. Isi teknis tetap lengkap.
