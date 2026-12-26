#!/usr/bin/env python3
"""Ambil laporan harian KN dari Tally dan tulis data/*.enc (terenkripsi kata sandi dashboard).

Pakai:  TALLY_API_KEY=... DASHBOARD_PASSWORD=... python3 scripts/fetch_tally.py
Tanpa TALLY_API_KEY: DATA_KEY=... DASHBOARD_PASSWORD=... python3 scripts/fetch_tally.py --seed
  (memakai salinan awal terenkripsi di data/private/tally_awal.src.enc)
Uji:    python3 scripts/fetch_tally.py --from-file contoh_respons.json --plain
Data kapal privat (HP nakhoda, senjata api): data/private/kapal.src.enc (DATA_KEY) -> data/kapal.json.enc.
HP pelapor tidak pernah dibawa. HP nakhoda dan foto hanya ada di berkas terenkripsi.
"""
import csv, datetime, json, os, re, sys, urllib.request, urllib.error, time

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
    "hp": "Nomor HP/WhatsApp Nakhoda", "em": "Email Nakhoda (opsional)",
}
FOTO = "Dokumentasi kegiatan atau kejadian"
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
            # label boleh diberi keterangan, misalnya "Jam mulai patroli (waktu setempat)"
            qlabel[q["id"]] = re.sub(r"\s*\((waktu|jam) setempat[^)]*\)\s*$", "", q.get("label") or q.get("title") or "", flags=re.I) or None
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
            fu = r.get(FOTO)
            row = {"id": s["id"], "at": s["submittedAt"]}
            for k in LABELS:
                if k == "_kj": continue
                v = g(k)
                row[k] = v[:TRIM[k]] if k in TRIM else v
            row["d"] = row["d"][:10] or row["at"][:10]
            row["kj"] = g("_kj").lower().startswith("ya")
            if isinstance(fu, list):
                ff = [{"n": f.get("name", ""), "u": f["url"], "t": f.get("mimeType", "")} for f in fu
                      if isinstance(f, dict) and str(f.get("url", "")).startswith("https://")]
                if ff: row["fu"] = ff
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
    for s in nat["ships"]:
        for al in s.get("al", []):
            key.setdefault(s["tu"] + "|" + al, s)
    for s in nat["ships"]:  # laporan lama yang tercatat di UPT keliru (tua = label UPT lama)
        for tu in s.get("tua", []):
            key.setdefault(tu + "|" + s["tl"], s)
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


def encrypt(text, password):
    """PBKDF2-SHA256 (250rb iterasi) + AES-256-GCM; format dibaca browser lewat WebCrypto."""
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    salt, iv, it = os.urandom(16), os.urandom(12), 250000
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, text.encode("utf-8"), None)
    b = lambda x: base64.b64encode(x).decode()
    return json.dumps({"v": 1, "it": it, "salt": b(salt), "iv": b(iv), "ct": b(ct)})


def write(rows, source):
    import hashlib, io
    os.makedirs(OUT, exist_ok=True)
    pw = os.environ.get("DASHBOARD_PASSWORD")
    plain = "--plain" in sys.argv
    if not pw and not plain:
        raise SystemExit("DASHBOARD_PASSWORD belum diatur (data hanya ditulis terenkripsi). Pakai --plain untuk uji lokal.")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    h = hashlib.sha256((json.dumps(rows, sort_keys=True, ensure_ascii=False) + "|" +
                        hashlib.sha256((pw or "").encode()).hexdigest()).encode()).hexdigest()
    hp = os.path.join(OUT, ".hash")
    if os.path.exists(hp) and open(hp).read().strip() == h:
        print("Tidak ada perubahan:", len(rows), "laporan"); return False
    doc = {"generatedAt": now, "form": FORM, "count": len(rows), "keterangan": source, "rows": rows}
    laporan = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n"); w.writerow(COLS + ["foto"])
    for r in rows: w.writerow([("ya" if r[c] else "tidak") if c == "kj" else r.get(c, "") for c in COLS] + [len(r.get("fu", []))])
    ring = json.dumps({"generatedAt": now, "perHari": summary(rows)}, ensure_ascii=False, indent=1)
    files = {"laporan.json": laporan, "laporan.csv": "\ufeff" + buf.getvalue(), "ringkasan.json": ring}
    for name, text in files.items():
        for ext in ("", ".enc"):
            try: os.remove(os.path.join(OUT, name + ext))
            except FileNotFoundError: pass
        if pw:
            open(os.path.join(OUT, name + ".enc"), "w").write(encrypt(text, pw))
        else:
            open(os.path.join(OUT, name), "w", encoding="utf-8", newline="").write(text)
    open(hp, "w").write(h)
    print("Tertulis:", len(rows), "laporan", "(terenkripsi)" if pw else "(TEKS BIASA, hanya uji)")
    return True


def open_private(name):
    """Buka berkas data/private/*.src.enc dengan secret DATA_KEY (AES-256-GCM, kunci acak 32 byte base64)."""
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    k = os.environ.get("DATA_KEY")
    if not k: return None
    o = json.load(open(os.path.join(OUT, "private", name), encoding="utf-8"))
    return json.loads(AESGCM(base64.b64decode(k.strip())).decrypt(base64.b64decode(o["iv"]), base64.b64decode(o["ct"]), None))


def write_kapal():
    """Data kapal privat (HP nakhoda dari data saat ini, jumlah senjata api dan HMG) -> data/kapal.json.enc."""
    import hashlib
    pw = os.environ.get("DASHBOARD_PASSWORD")
    src = os.path.join(OUT, "private", "kapal.src.enc")
    if not pw or not os.environ.get("DATA_KEY") or not os.path.exists(src):
        print("Data kapal privat dilewati (DATA_KEY atau DASHBOARD_PASSWORD belum ada)"); return
    h = hashlib.sha256(open(src, "rb").read() + hashlib.sha256(pw.encode()).digest()).hexdigest()
    hp = os.path.join(OUT, ".kapal_hash")
    if os.path.exists(hp) and open(hp).read().strip() == h and os.path.exists(os.path.join(OUT, "kapal.json.enc")):
        print("Data kapal tidak berubah"); return
    data = open_private("kapal.src.enc")
    open(os.path.join(OUT, "kapal.json.enc"), "w").write(encrypt(json.dumps(data, ensure_ascii=False, separators=(",", ":")), pw))
    open(hp, "w").write(h)
    print("Tertulis: data kapal privat", len(data), "kapal")


if __name__ == "__main__":
    if "--kapal" in sys.argv:
        write_kapal(); raise SystemExit(0)
    if "--seed" in sys.argv:
        seed = open_private("tally_awal.src.enc")
        if seed is None: raise SystemExit("DATA_KEY belum diatur")
        write(parse([seed]), "salinan awal (belum ada TALLY_API_KEY)"); raise SystemExit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--from-file":
        pages = [json.load(open(sys.argv[2], encoding="utf-8"))]
        src = "contoh/awal dari berkas"
    else:
        key = os.environ.get("TALLY_API_KEY")
        if not key: raise SystemExit("TALLY_API_KEY belum diatur")
        pages, src = fetch_all(key), "Tally API"
    write(parse(pages), src)
