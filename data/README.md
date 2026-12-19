# Kamus data laporan harian KN

Dibuat otomatis oleh `scripts/fetch_tally.py` dari form Tally `q5V9Wk`. Jangan diedit tangan. Nomor HP pelapor dan Nakhoda tidak pernah disalin ke sini.

Berkas: `ringkasan.json` (per tanggal), `laporan.json` dan `laporan.csv` (semua laporan; satu laporan per baris, laporan KN yang sama di hari yang sama bisa lebih dari satu, ambil `at` terbaru).

| Kolom | Isi |
|---|---|
| id | ID kiriman Tally |
| at | waktu kirim (UTC, ISO 8601) |
| d | tanggal laporan (YYYY-MM-DD) |
| u | UPT |
| kp | Kapal Negara, format "KN.P.xxx · Kelas N" |
| st | status KN: Patroli, Siaga di dermaga, Dalam perbaikan / tidak siap operasi |
| kt | kondisi teknis (Laik operasi, Laik dengan keterbatasan, dst.) |
| pos | posisi atau lokasi siaga |
| aw, bbm | jumlah awak, sisa BBM (liter) |
| kd | kendala kesiapan |
| rt, j1, j2, nm, bp, ku, cu, tm | rute patroli, jam mulai, jam selesai, jarak (NM), BBM terpakai, kapal dipantau, cuaca, temuan |
| kj | ada kejadian menonjol (true/false; "ya"/"tidak" di CSV) |
| jk, wk, lk, kr, mcc | jenis, waktu, lokasi, kronologi kejadian; sudah lapor MCC Hubla |
| nk | nama Nakhoda |
| pl | nama pelapor dan jabatan |
