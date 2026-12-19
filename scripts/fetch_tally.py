#!/usr/bin/env python3
"""Ambil laporan harian KN dari Tally, buang nomor HP, tulis data/laporan.json, laporan.csv, ringkasan.json.

Pakai:  TALLY_API_KEY=... python3 scripts/fetch_tally.py
Uji:    python3 scripts/fetch_tally.py --from-file contoh_respons.json
Hanya pustaka standar Python. Nomor HP (pelapor dan Nakhoda) tidak pernah ditulis ke keluaran.
"""
import csv, datetime, json, os, sys, urllib.request, urllib.error, time

FORM = "q5V9Wk"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data")

# Daftar putih kolom: hanya label ini yang dibawa. Label HP sengaja tidak ada.
LABELS = {
    "d": "Tanggal laporan", "u": "UPT", "kp": "Kapal Negara", "st": "Status KN hari ini",
    "kt": "Kondisi teknis kapal", "pos": "Posisi atau lokasi siaga kapal",
    "aw": "Jumlah awak di kapal (orang)", "bbm": "Sisa BBM di kapal (liter)",
    "kd": "Kendala kesiapan", "rt": "Perairan atau rute patroli", "j1": "Jam mulai patroli",
    "j2": "Jam selesai patroli", "nm": "Jarak tempuh (NM)", "bp": "Pemakaian BBM (liter)",
    "ku": "Jumlah kapal yang dipantau atau diperiksa", "cu": "Kondisi cuaca dan gelombang",
    "tm": "Temuan atau pelanggaran", "_kj": "Apakah ada kejadian menonjol hari ini?",
    "jk": "Jenis kejadian", "wk": "Waktu kejadian", "lk": "Lokasi atau posisi kejadian",
    "kr": "Kronologi singkat, jumlah korban, dan tindakan awal",
    "mcc": "Sudah dilaporkan ke MCC Hubla?", "nk": "Nama Nakhoda", "pl": "Nama pelapor dan jabatan",
}
TRIM = {"kd": 300, "tm": 300, "kr": 600}
COLS = ["id", "at", "d", "u", "kp", "st", "kt", "pos", "aw", "bbm", "kd", "rt", "j1", "j2", "nm", "bp",
        "ku", "cu", "tm", "kj", "jk", "wk", "lk", "kr", "mcc", "nk", "pl"]


def http_json(url, key):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key, "Accept": "application/json",
                                               "User-Agent": "nataru-dashboard-sync"})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < 3:
                time.sleep(5 * (i + 1)); continue
            raise SystemExit(f"Tally API gagal: HTTP {e.code}")
        except urllib.error.URLError as e:
            if i < 3:
                time.sleep(5 * (i + 1)); continue
            raise SystemExit(f"Tally API gagal: {e.reason}")


def fetch_all(key):
    pages, page = [], 1
    while page <= 40:
        d = http_json(f"https://api.tally.so/forms/{FORM}/submissions?page={page}&limit=500&filter=completed", key)
        pages.append(d)
        if not d.get("hasMore"): break
        page += 1
    return pages


def flat(v):
    if isinstance(v, list): return ", ".join(str(x) for x in v)
    if v is None: return ""
    if isinstance(v, dict): return ""
    return str(v)


def parse(pages):
    rows = {}
    for p in pages:
        d = p.get("data", p)
        qlabel, qopt = {}, {}
        for q in d.get("questions", []):
            qlabel[q["id"]] = q.get("label") or q.get("title")
            # Tally REST: jawaban pilihan bisa berupa UUID opsi; peta ke teksnya
            qopt[q["id"]] = {f.get("uuid"): f.get("title") for f in q.get("fields", []) if f.get("uuid")}
        for s in d.get("submissions", []):
            if s.get("isCompleted") is False: continue
            r = {}
            for a in s.get("responses", []):
                lab = qlabel.get(a.get("questionId"))
                if not lab: continue
                ans = a.get("answer")
                opts = qopt.get(a.get("questionId"), {})
                if isinstance(ans, list) and ans and all(isinstance(x, str) and x in opts for x in ans):
                    ans = [opts[x] for x in ans]
                elif isinstance(ans, list) and ans and isinstance(ans[0], str) and a.get("formattedAnswer") and ans[0] not in opts and len(ans[0]) == 36:
                    ans = a["formattedAnswer"]
                r[lab] = ans
            g = lambda k: flat(r.get(LABELS[k]))
            row = {"id": s["id"], "at": s["submittedAt"]}
            for k in LABELS:
                if k == "_kj": continue
                v = g(k)
                row[k] = v[:TRIM[k]] if k in TRIM else v
            row["d"] = row["d"][:10] or row["at"][:10]
            row["kj"] = g("_kj").lower().startswith("ya")
            rows[row["id"]] = row
    return sorted(rows.values(), key=lambda r: (r["d"], r["at"]))


def stat(t):
    t = (t or "").lower()
    if not t: return "belum"
    if "patroli" in t: return "patroli"
    if "perbaikan" in t or "tidak siap" in t: return "perbaikan"
    return "siaga"


def summary(rows):
    nat = json.load(open(os.path.join(ROOT, "nataru.json"), encoding="utf-8"))
    ships = [s for s in nat["ships"] if not s.get("nonaktif")]
    key = {s["tu"] + "|" + s["tl"]: s for s in nat["ships"] if s.get("tu")}
    byday = {}
    for r in rows:
        s = key.get(r["u"] + "|" + r["kp"])
        if not s: continue
        byday.setdefault(r["d"], {})[s["pl"]] = (r, s)  # rows terurut: yang terakhir menang
    out = {}
    for d, m in sorted(byday.items()):
        c = {"patroli": 0, "siaga": 0, "perbaikan": 0}
        kj = []
        for r, s in m.values():
            c[stat(r["st"])] += 1
            if r["kj"]: kj.append({"kn": s["n"], "upt": r["u"], "jenis": r["jk"], "lokasi": r["lk"], "mcc": r["mcc"]})
        belum = [s["n"] for s in ships if s["pl"] not in m]
        out[d] = {"melapor": len(m), "kn_aktif": len(ships), **c, "belum_lapor": len(belum),
                  "kejadian_menonjol": kj, "daftar_belum_lapor": belum}
    return out


def write(rows, source):
    os.makedirs(OUT, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # tulis ulang hanya bila isi berubah, agar riwayat git tidak penuh
    old = {}
    try: old = json.load(open(os.path.join(OUT, "laporan.json"), encoding="utf-8"))
    except Exception: pass
    if old.get("rows") == rows:
        print("Tidak ada perubahan:", len(rows), "laporan"); return False
    doc = {"generatedAt": now, "form": FORM, "count": len(rows), "keterangan": source, "rows": rows}
    with open(os.path.join(OUT, "laporan.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "laporan.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(COLS)
        for r in rows: w.writerow([("ya" if r[c] else "tidak") if c == "kj" else r.get(c, "") for c in COLS])
    with open(os.path.join(OUT, "ringkasan.json"), "w", encoding="utf-8") as f:
        json.dump({"generatedAt": now, "perHari": summary(rows)}, f, ensure_ascii=False, indent=1)
    print("Tertulis:", len(rows), "laporan")
    return True


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--from-file":
        pages = [json.load(open(sys.argv[2], encoding="utf-8"))]
        src = "contoh/awal dari berkas"
    else:
        key = os.environ.get("TALLY_API_KEY")
        if not key: raise SystemExit("TALLY_API_KEY belum diatur")
        pages, src = fetch_all(key), "Tally API"
    write(parse(pages), src)
