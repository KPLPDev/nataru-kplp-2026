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
import argparse, base64, datetime, html, json, os, random, re, smtplib, ssl, sys, time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from fetch_tally import open_private  # noqa: E402

FORM = "https://tally.so/r/q5V9Wk"
ASET = os.path.join(ROOT, "scripts", "email_assets")
TTD = "Pengendalian Operasi Nasional Kapal Negara Patroli KPLP"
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
    for i, s in enumerate(nat["ships"]):  # nama UPT lama di form Tally (sebelum diganti) tetap dikenali
        for t in nat["upts"][s["u"]].get("ta", []): key.setdefault(t + "|" + s["tl"], i)
    for i, s in enumerate(nat["ships"]):  # nama KN lama (sebelum berganti nomor) tetap dikenali
        for al in s.get("al", []) or []: key[s["tu"] + "|" + al] = i
    lapor, last = set(), {}
    for r in rows:
        i = key.get(r["u"] + "|" + r["kp"])
        if i is None: continue
        if r["d"] == tanggal: lapor.add(i)
        if i not in last or last[i]["at"] < r["at"]: last[i] = r
    out = []
    for u in nat["upts"]:
        if zona(u.get("pv")) != zn: continue
        belum = [i for i in u["s"] if not nat["ships"][i].get("nonaktif") and i not in lapor]
        if not belum: continue
        baris = []
        for i in belum:
            s = nat["ships"][i]; l = last.get(i, {})
            em = next((r["em"].strip() for r in sorted((r for r in rows if key.get(r["u"] + "|" + r["kp"]) == i and r.get("em", "").strip()), key=lambda r: r["at"], reverse=True)), "")
            baris.append({"kn": s["n"], "k": s["k"], "nk": l.get("nk") or s.get("nk") or "-",
                          "hp": l.get("hp") or (kapal.get(str(i)) or {}).get("hp") or "-",
                          "em": em if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", em) else "", "st": f"laporan terakhir {fmt_tgl(l['d'])}" if l else "belum pernah melapor"})
        out.append({"upt": u["n"], "to": mail.get(u["n"]), "n": len(belum), "baris": baris})
    return out


def teks(upt, tanggal, baris, nak=False):
    b = [f"- {x['kn']} (Kelas {x['k']}) · Nakhoda: {x['nk']} · HP/WA: {x['hp']} · {x['st']}" for x in baris]
    sapa = "Yth. Bapak/Ibu Nakhoda," if nak else f"Yth. Kepala {upt},"
    inti = (f"Berdasarkan data siang ini, {len(baris)} Kapal Negara Patroli yang Bapak/Ibu nakhodai belum mengisi " if nak else
            f"Berdasarkan data siang ini, {len(baris)} Kapal Negara Patroli di wilayah kerja Bapak/Ibu belum mengisi ")
    ajak = "Mohon segera mengisi form berikut" if nak else "Mohon Nakhoda atau petugas UPT segera mengisi form berikut"
    return (f"{sapa}\n\n{inti}"
            f"laporan harian Waspam Nataru 2026/2027 untuk tanggal {fmt_tgl(tanggal)}:\n\n" + "\n".join(b) +
            f"\n\n{ajak} (satu formulir per kapal per hari):\n{FORM}\n\n"
            "Apabila laporan sudah diisi, abaikan pesan ini.\n\n"
            f"Hormat kami,\n{TTD}\nDirektorat Kesatuan Pengawasan Laut dan Pelayaran\nDirektorat Jenderal Perhubungan Laut\nKementerian Perhubungan\n\n"
            "(Pesan pengingat otomatis dari Posko Nataru. Balas email ini bila ada nomor Nakhoda yang berubah atau UPT tidak lagi ingin menerima pengingat.)\n")


def html_email(upt, tanggal, baris, uji_ke=None, nak=False):
    """Email HTML bergaya dashboard dan deck DJPL: navy, aksen merah-biru Coast Guard, subjudul amber, kartu putih."""
    e = html.escape
    NAVY, RED, BLUE, AMBER, SLATE, BG = "#0B1F3A", "#C8102E", "#1F3F99", "#F2B33D", "#13202E", "#EEF2F6"
    F = "font-family:'Segoe UI',Barlow,Arial,sans-serif"
    rows = ""
    for j, x in enumerate(baris):
        hp = x["hp"]; tel = re.sub(r"[^\d+]", "", hp)
        hp_h = f'<a href="tel:{e(tel)}" style="color:{BLUE};text-decoration:none">{e(hp)}</a>' if tel else e(hp)
        bg = "#FFFFFF" if j % 2 == 0 else "#F5F8FB"
        rows += (f'<tr style="background:{bg}"><td style="padding:10px 12px;border-bottom:1px solid #DDE3E8;{F};font-size:14px;color:{SLATE}">'
                 f'<b>{e(x["kn"])}</b><br><span style="font-size:12px;color:#5B6B7A">Kelas {e(x["k"])} · {e(x["st"])}</span></td>'
                 f'<td style="padding:10px 12px;border-bottom:1px solid #DDE3E8;{F};font-size:14px;color:{SLATE}">{e(x["nk"])}<br>'
                 f'<span style="font-size:13px">{hp_h}</span></td></tr>')
    sapa_h = "Yth. Bapak/Ibu <b>Nakhoda</b>," if nak else f"Yth. Kepala <b>{e(upt)}</b>,"
    wil_h = "yang Bapak/Ibu nakhodai" if nak else "di wilayah kerja Bapak/Ibu"
    ajak_h = "Mohon segera mengisi form laporan" if nak else "Mohon Nakhoda atau petugas UPT segera mengisi form laporan"
    ban = (f'<tr><td style="background:{AMBER};padding:8px 20px;{F};font-size:13px;color:{NAVY}"><b>[MODE UJI]</b> Seharusnya dikirim ke: {e(uji_ke)}</td></tr>' if uji_ke else "")
    ikon = "".join(f'<td style="padding:0 3px;vertical-align:bottom"><img src="cid:kelas{k}" width="{w}" alt="Kelas {r}" style="display:block;border:0"></td>'
                   for k, w, r in ((5, 36, "V"), (4, 40, "IV"), (3, 46, "III"), (2, 52, "II"), (1, 58, "I")))
    return f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:{BG}"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG}"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#FFFFFF;border-radius:10px;overflow:hidden">
{ban}
<tr><td style="background:{NAVY};padding:16px 20px"><table role="presentation" cellpadding="0" cellspacing="0"><tr>
<td style="padding-right:10px"><img src="cid:kemenhub" height="42" alt="Kemenhub" style="display:block;border:0"></td>
<td style="padding-right:14px"><img src="cid:kplp" height="42" alt="Dit. KPLP" style="display:block;border:0"></td>
<td style="{F};color:#FFFFFF;font-size:12px;line-height:1.35">Kementerian Perhubungan<br>Direktorat Jenderal Perhubungan Laut<br><b>Direktorat Kesatuan Pengawasan Laut dan Pelayaran</b></td></tr></table></td></tr>
<tr><td style="background:{RED};height:3px;line-height:3px;font-size:0">&nbsp;</td></tr>
<tr><td style="background:{NAVY};padding:18px 20px 20px">
<div style="{F};color:{AMBER};font-size:13px;font-weight:600;letter-spacing:.06em;text-transform:uppercase">Pengingat laporan harian</div>
<div style="{F};color:#FFFFFF;font-size:24px;font-weight:700;line-height:1.2;margin-top:4px">Waspam Nataru 2026/2027</div>
<div style="{F};color:#C9D6E6;font-size:14px;margin-top:4px">{e(fmt_tgl(tanggal))} · {e(upt)}</div></td></tr>
<tr><td style="padding:22px 20px 6px;{F};font-size:15px;line-height:1.55;color:{SLATE}">
{sapa_h}<br><br>Berdasarkan data siang ini, <b style="color:{RED}">{len(baris)} Kapal Negara Patroli</b> {wil_h} belum mengisi laporan harian Waspam Nataru untuk tanggal {e(fmt_tgl(tanggal))}:</td></tr>
<tr><td style="padding:10px 20px 4px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #DDE3E8;border-radius:8px;overflow:hidden">
<tr style="background:{NAVY}"><td style="padding:8px 12px;{F};font-size:12px;font-weight:600;color:{AMBER};text-transform:uppercase;letter-spacing:.05em">Kapal Negara</td><td style="padding:8px 12px;{F};font-size:12px;font-weight:600;color:{AMBER};text-transform:uppercase;letter-spacing:.05em">Nakhoda · HP/WA</td></tr>
{rows}</table></td></tr>
<tr><td style="padding:14px 20px 4px;{F};font-size:15px;line-height:1.55;color:{SLATE}">{ajak_h} (satu formulir per kapal per hari):</td></tr>
<tr><td align="left" style="padding:10px 20px 6px"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td style="background:{RED};border-radius:8px"><a href="{FORM}" style="display:inline-block;padding:12px 22px;{F};font-size:15px;font-weight:700;color:#FFFFFF;text-decoration:none">Isi form laporan</a></td></tr></table></td></tr>
<tr><td style="padding:6px 20px 0;{F};font-size:13px;color:#5B6B7A">Apabila laporan sudah diisi, abaikan pesan ini.</td></tr>
<tr><td style="padding:22px 20px 18px;{F};font-size:14px;line-height:1.5;color:{SLATE}">Hormat kami,<br>
<div style="margin-top:6px;padding-left:10px;border-left:3px solid {RED}"><b style="font-size:15px;color:{NAVY}">{TTD}</b><br>
<span style="color:#5B6B7A">Direktorat Kesatuan Pengawasan Laut dan Pelayaran<br>Direktorat Jenderal Perhubungan Laut · Kementerian Perhubungan</span></div></td></tr>
<tr><td style="background:{BG};padding:10px 20px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td style="{F};font-size:11px;color:#5B6B7A;vertical-align:bottom;padding-bottom:8px">Pesan pengingat otomatis dari Posko Nataru. Balas email ini bila ada nomor Nakhoda yang berubah atau UPT tidak ingin menerima pengingat.</td>
<td align="right"><table role="presentation" cellpadding="0" cellspacing="0"><tr>{ikon}</tr></table></td></tr></table></td></tr>
<tr><td style="background:{BLUE};height:4px;line-height:4px;font-size:0">&nbsp;</td></tr>
</table></td></tr></table></body></html>"""


def pasang(m, html_str, plain):
    m.set_content(plain)
    m.add_alternative(html_str, subtype="html")
    body = m.get_body(("html",))
    for cid, f in (("kemenhub", "kemenhub.png"), ("kplp", "kplp.png"), *[(f"kelas{k}", f"kelas{k}.png") for k in range(1, 6)]):
        with open(os.path.join(ASET, f), "rb") as fh:
            body.add_related(fh.read(), "image", "png", cid=f"<{cid}>")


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
    semua = susun(a.zona, tanggal)
    # Alamat instansi (dephub/kemenhub) dilewati: hanya email dari database yang dikirimi (keputusan Mas, 19 Des 2026)
    skip = tuple(d.strip().lower() for d in os.environ.get("NOTIFY_SKIP_DOMAINS", "dephub.go.id,kemenhub.go.id").split(",") if d.strip())
    pakai = lambda t: bool(t) and not (skip and t.lower().endswith(skip))
    # 1) Email Nakhoda/penginput (dari kolom email di form Tally), satu email per alamat, didahulukan
    per_em = {}
    for x in semua:
        for b in x["baris"]:
            if b["em"] and pakai(b["em"]): per_em.setdefault(b["em"].lower(), {"upt": x["upt"], "baris": []})["baris"].append(b)
    antrean = [{"jenis": "nak", "to": em, "upt": v["upt"], "n": len(v["baris"]), "baris": v["baris"]} for em, v in per_em.items()]
    # 2) Email kantor UPT
    dilewati = [x for x in semua if x["to"] and not pakai(x["to"])]
    antrean += [dict(x, jenis="upt") for x in semua if pakai(x["to"])]
    if dilewati: print(f"Dilewati karena alamat instansi: {len(dilewati)} UPT ({sum(x['n'] for x in dilewati)} KN).")
    if a.maks: antrean = antrean[:a.maks]
    nn = sum(1 for x in antrean if x["jenis"] == "nak")
    print(f"Zona {a.zona}, tanggal {tanggal}: {len(antrean) - nn} UPT punya KN belum lapor ({sum(x['n'] for x in antrean if x['jenis'] == 'upt')} KN) dan {nn} email Nakhoda. Mode {a.mode}.")
    if a.mode == "dry" or not antrean: return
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
        for x in antrean:
            nak = x["jenis"] == "nak"
            m = EmailMessage()
            m["From"] = formataddr((nama, user)); m["Date"] = formatdate(localtime=False); m["Message-ID"] = make_msgid(domain=user.split("@")[-1])
            m["Reply-To"] = formataddr((nama, user)); m["Auto-Submitted"] = "auto-generated"
            m["List-Unsubscribe"] = f"<mailto:{user}?subject=Berhenti%20pengingat%20Nataru>"
            subj = (f"Pengingat laporan Nataru {fmt_tgl(tanggal)}: {', '.join(b['kn'] for b in x['baris'][:3])} belum lapor" if nak
                    else f"Pengingat laporan Nataru {fmt_tgl(tanggal)}: {x['n']} KN belum lapor ({x['upt']})")
            if a.mode == "test":
                m["To"] = test_to; m["Subject"] = "[UJI " + datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).strftime("%H:%M") + "] " + subj  # jam WIB agar tidak menumpuk di satu percakapan Gmail
                pasang(m, html_email(x["upt"], tanggal, x["baris"], uji_ke=x["to"], nak=nak),
                       f"[MODE UJI] Email ini seharusnya dikirim ke: {x['to']}\n\n" + teks(x["upt"], tanggal, x["baris"], nak))
            else:
                m["To"] = x["to"]; m["Subject"] = subj
                pasang(m, html_email(x["upt"], tanggal, x["baris"], nak=nak), teks(x["upt"], tanggal, x["baris"], nak))
            try:
                sm.send_message(m); ok += 1
            except Exception as e:  # satu alamat gagal tidak menghentikan yang lain
                gagal += 1; print("Gagal kirim:", type(e).__name__)
            time.sleep(max(0.5, random.uniform(0.6, 1.4) * a.jeda))
    print(f"Selesai: {ok} terkirim, {gagal} gagal.")
    if gagal and not ok: raise SystemExit(1)


if __name__ == "__main__":
    main()
