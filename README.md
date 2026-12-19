# Dashboard Pengawasan Nataru KPLP 2026/2027

Situs statis: peta Leaflet R1–R6 dengan lapisan cuaca BMKG, status KN, kejadian menonjol, kalender Posko, kartu KN lengkap (data Nataru, foto, Nakhoda, data kapal KPLP Maritime Directory), dan laporan WhatsApp per rute.

Semua data laporan disimpan terenkripsi (AES-GCM) di `data/*.enc`; browser mendekripsinya setelah kata sandi dimasukkan. Kata sandi dan API key hanya ada di Secrets repo.

## Alur data
- **Tally** → `scripts/fetch_tally.py` (GitHub Actions, tiap 5 menit, dan seketika lewat relay webhook di `relay/tally-ke-github.gs`).
- **AIS** → `scripts/fetch_ais.py` (AISStream.io, pukul 11.40 WIB selama 40 menit untuk posisi 12.00 WIB, plus beberapa kali sehari).
- **Cuaca** → dibaca langsung oleh browser dari API terbuka BMKG Maritim (`maritim.bmkg.go.id/marine2026-data`).
- **Data kapal privat** (HP Nakhoda, senjata api) → `data/private/kapal.src.enc` (kunci `DATA_KEY`) diubah workflow menjadi `data/kapal.json.enc`.

## Secrets (Settings > Secrets and variables > Actions)
| Secret | Wajib | Isi |
|---|---|---|
| `DASHBOARD_PASSWORD` | ya | kata sandi dashboard |
| `DATA_KEY` | ya | kunci data privat (diberikan sekali oleh penyusun) |
| `TALLY_API_KEY` | untuk data terkini | Tally > Settings > API keys |
| `AISSTREAM_API_KEY` | opsional | aisstream.io (gratis) |

Uji lokal: `DASHBOARD_PASSWORD=uji DATA_KEY=... python3 scripts/fetch_tally.py --seed && python3 scripts/fetch_tally.py --kapal`, lalu `python3 -m http.server`.
