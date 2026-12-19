#!/usr/bin/env python3
"""Email pengingat ke UPT: daftar KN yang belum melapor hari ini, satu email per UPT.

Pakai:  python3 scripts/notify_upt.py --zona WIB|WITA|WIT [--mode dry|test|live] [--tanggal YYYY-MM-DD]
Env:    DASHBOARD_PASSWORD, DATA_KEY (baca data terenkripsi)
        SMTP_USER, SMTP_PASS (Gmail: kata sandi aplikasi), SMTP_HOST (bawaan smtp.gmail.com), SMTP_PORT (587)
        SMTP_FROM_NAME (bawaan "Posko Nataru KPLP"), SMTP_TEST_TO (alamat penerima untuk mode test)

Mode:
  dry   tidak mengirim apa pun; hanya mencetak JUMLAH (tanpa alamat atau nomor, karena log Actions publik)
  test  semua email dikirim ke SMTP_TEST_TO, subjek diberi [UJI] dan menyebut UPT tujuan sebenarnya
  live  email dikirim ke alamat kantor UPT (hanya jika diaktifkan di workflow)
Isi email memuat nama dan nomor HP Nakhoda untuk UPT-nya sendiri; tidak ada yang dicetak ke log.
"""
import argparse, base64, datetime, json, os, random, re, smtplib, ssl, sys, time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from fetch_tally import open_private  # noqa: E402

FORM = "https://tally.so/r/q5V9Wk"
SITE = "https://kplpdev.github.io/nataru-kplp-2026/"
OFFSET = {"WIB": 7, "WITA": 8, "WIT": 9}


def zona(pv):
    pv = pv or ""
    if re.search(r"Papua|Maluku", pv): return "WIT"
    if re.search(r"Bali|Nusa Tenggara|Sulawesi|Gorontalo|Kalimantan (Selatan|Timur|Utara)", pv): return "WITA"
    return "WIB"


def decrypt_pw(path, pw):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    o = json.load(open(path, encoding="utf-8")); b = base64.b64decode
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=b(o["salt"]), iterations=o["it"]).derive(pw.encode())
    return json.loads(AESGCM(key).decrypt(b(o["iv"]), b(o["ct"]), None).decode())


def fmt_tgl(d):
    bl = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
    y, m, dd = d.split("-")
    return f"{int(dd)} {bl[int(m) - 1]} {y}"


def susun(zn, tanggal):
    pw = os.environ.get("DASHBOARD_PASSWORD")
    if not pw or not os.environ.get("DATA_KEY"):
        raise SystemExit("DASHBOARD_PASSWORD dan DATA_KEY wajib diatur")
    nat = json.load(open(os.path.join(ROOT, "nataru.json"), encoding="utf-8"))
    rows = decrypt_pw(os.path.join(ROOT, "data", "laporan.json.enc"), pw)["rows"]
    kapal = open_private("kapal.src.enc") or {}
    mail = open_private("upt_email.src.enc") or {}
    key = {s["tu"] + "|" + s["tl"]: i for i, s in enumerate(nat["ships"]) if s.get("tu")}
    lapor, last = set(), {}
    for r in rows:
        i = key.get(r["u"] + "|" + r["kp"])
        if i is None: continue
        if r["d"] == tanggal: lapor.add(i)
        if i not in last or last[i]["at"] < r["at"]: last[i] = r
    out = []
    for u in nat["upts"]:
        if zona(u.get("pv")) != zn or u["n"] not in mail: continue
        belum = [i for i in u["s"] if not nat["ships"][i].get("nonaktif") and i not in lapor]
        if not belum: continue
        baris = []
        for i in belum:
            s = nat["ships"][i]; l = last.get(i, {})
            nk = l.get("nk") or s.get("nk") or "-"
            hp = l.get("hp") or (kapal.get(str(i)) or {}).get("hp") or "-"
            st = f"laporan terakhir {fmt_tgl(l['d'])}" if l else "belum pernah melapor"
            baris.append(f"- {s['n']} (Kelas {s['k']}) · Nakhoda: {nk} · HP/WA: {hp} · {st}")
        out.append({"upt": u["n"], "to": mail[u["n"]], "n": len(belum), "baris": baris})
    return out


def badan(upt, tanggal, baris):
    return (f"Yth. Kepala {upt},\n\n"
            f"Berdasarkan data dashboard siang ini, {len(baris)} Kapal Negara Patroli di wilayah kerja Bapak/Ibu belum mengisi "
            f"laporan harian Waspam Nataru 2026/2027 untuk tanggal {fmt_tgl(tanggal)}:\n\n" + "\n".join(baris) +
            f"\n\nMohon Nakhoda atau petugas UPT segera mengisi form berikut (satu formulir per kapal per hari):\n{FORM}\n\n"
            f"Dashboard Posko: {SITE}\n\n"
            "Apabila laporan sudah diisi, abaikan pesan ini; data diperbarui berkala.\n\n"
            "Terima kasih.\nPosko Terpadu Nataru KPLP\n"
            "(Pesan otomatis. Mohon tidak membalas ke alamat pengirim ini.)\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zona", required=True, choices=list(OFFSET))
    ap.add_argument("--mode", default="dry", choices=["dry", "test", "live"])
    ap.add_argument("--tanggal")
    ap.add_argument("--maks", type=int, default=0, help="batasi jumlah email (0 = semua)")
    ap.add_argument("--jeda", type=float, default=3.0, help="jeda rata-rata antar email (detik)")
    a = ap.parse_args()
    tz = datetime.timezone(datetime.timedelta(hours=OFFSET[a.zona]))
    tanggal = a.tanggal or datetime.datetime.now(tz).strftime("%Y-%m-%d")
    daftar = susun(a.zona, tanggal)
    if a.maks: daftar = daftar[:a.maks]
    print(f"Zona {a.zona}, tanggal {tanggal}: {len(daftar)} UPT punya KN belum lapor ({sum(x['n'] for x in daftar)} KN). Mode {a.mode}.")
    if a.mode == "dry" or not daftar: return
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    if not user or not pw: raise SystemExit("SMTP_USER dan SMTP_PASS belum diatur")
    test_to = os.environ.get("SMTP_TEST_TO")
    if a.mode == "test" and not test_to: raise SystemExit("Mode test butuh SMTP_TEST_TO")
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "587"))
    nama = os.environ.get("SMTP_FROM_NAME", "Posko Nataru KPLP")
    ok = gagal = 0
    with smtplib.SMTP(host, port, timeout=60) as sm:
        if os.environ.get("SMTP_STARTTLS", "1") != "0": sm.starttls(context=ssl.create_default_context())  # "0" hanya untuk uji lokal
        sm.login(user, pw)
        for x in daftar:
            m = EmailMessage()
            m["From"] = formataddr((nama, user)); m["Date"] = formatdate(localtime=False); m["Message-ID"] = make_msgid(domain=user.split("@")[-1])
            subj = f"Pengingat laporan Nataru {fmt_tgl(tanggal)}: {x['n']} KN belum lapor ({x['upt']})"
            if a.mode == "test":
                m["To"] = test_to; m["Subject"] = "[UJI] " + subj
                m.set_content(f"[MODE UJI] Email ini seharusnya dikirim ke: {x['to']}\n\n" + badan(x["upt"], tanggal, x["baris"]))
            else:
                m["To"] = x["to"]; m["Subject"] = subj
                m.set_content(badan(x["upt"], tanggal, x["baris"]))
            try:
                sm.send_message(m); ok += 1
            except Exception as e:  # satu alamat gagal tidak menghentikan yang lain
                gagal += 1; print("Gagal kirim:", type(e).__name__)
            time.sleep(max(0.5, random.uniform(0.6, 1.4) * a.jeda))
    print(f"Selesai: {ok} terkirim, {gagal} gagal.")
    if gagal and not ok: raise SystemExit(1)


if __name__ == "__main__":
    main()
