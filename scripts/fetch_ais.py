#!/usr/bin/env python3
"""Ambil posisi AIS KN dan simpan ke data/ais.json.enc.

Dua sumber, boleh dipakai bersamaan (posisi paling baru yang menang):
- openwaters.io (REST, tanpa kunci): satu permintaan per MMSI ke /v1/vessels/{mmsi}, diulang tiap 5 menit.
  Bersihkan dengan AIS_OPENWATERS=0. Header User-Agent diatur lewat OPENWATERS_UA (bawaan: nama klien generik).
- AISStream.io (WebSocket, gratis, perlu AISSTREAM_API_KEY) bila kuncinya ada.
- VesselFinder API (berbayar, kredit per posisi) bila VESSELFINDER_KEY ada: satu panggilan per putaran, hanya posisi
  yang lebih baru dari 6 jam (interval=360) agar kredit hemat. Kolom SRC (TER/SAT) dicatat di log dan di posisi.

Pakai:  DASHBOARD_PASSWORD=... [AISSTREAM_API_KEY=...] python3 scripts/fetch_ais.py [menit]
- Mengumpulkan posisi selama N menit (bawaan 20) untuk MMSI KN di nataru.json (ships[].d.mmsi).
- Menyimpan posisi terakhir tiap MMSI, dan per tanggal (WIB) posisi yang paling dekat dengan pukul 12.00 WIB.
- Berkas lama didekripsi dulu lalu digabung, jadi riwayat siang hari tetap ada.
Perlu: pip install websockets cryptography
"""
import asyncio, datetime, json, os, sys, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from fetch_tally import encrypt  # noqa: E402

OUT = os.path.join(ROOT, "data", "ais.json.enc")
URL = "wss://stream.aisstream.io/v0/stream"
BBOX = [[[-12.5, 92.0], [8.0, 142.0]]]  # seluruh perairan Indonesia
WIB = datetime.timezone(datetime.timedelta(hours=7))


def decrypt(o, pw):
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    b = base64.b64decode
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=b(o["salt"]), iterations=o["it"]).derive(pw.encode())
    return AESGCM(key).decrypt(b(o["iv"]), b(o["ct"]), None).decode()


def parse_t(s):
    # contoh: "2026-12-19 05:01:22.123456789 +0000 UTC"
    try:
        return datetime.datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return datetime.datetime.now(datetime.timezone.utc)


OW_BASE = "https://ais.openwaters.io/v1/vessels/"
OW_UA = os.environ.get("OPENWATERS_UA") or "nataru-ais-poller/1.0"


def _to_dt(v):
    """Waktu dari epoch (detik/milidetik) atau teks ISO 8601 -> datetime UTC; None bila tidak terbaca."""
    try:
        if isinstance(v, (int, float)):
            return datetime.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, datetime.timezone.utc)
        if isinstance(v, str) and v.strip():
            t = datetime.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    except Exception:
        pass
    return None


def parse_openwaters(j, mm):
    """Jawaban /v1/vessels/{mmsi} (Feature, FeatureCollection, atau objek datar) -> catatan posisi atau None."""
    f = j
    if isinstance(j, dict) and j.get("type") == "FeatureCollection":
        fs = j.get("features") or []
        f = fs[0] if fs else None
    if not isinstance(f, dict):
        return None
    pr = f.get("properties") if isinstance(f.get("properties"), dict) else f
    c = (f.get("geometry") or {}).get("coordinates") if isinstance(f.get("geometry"), dict) else None
    if isinstance(c, (list, tuple)) and len(c) >= 2:
        lo, la = c[0], c[1]
    else:
        la = pr.get("lat", pr.get("latitude")); lo = pr.get("lon", pr.get("lng", pr.get("longitude")))
    t = None
    for k in ("seen", "time", "timestamp", "last_seen", "updated"):
        t = _to_dt(pr.get(k))
        if t: break
    if not isinstance(la, (int, float)) or not isinstance(lo, (int, float)) or abs(la) > 90 or abs(lo) > 180 or not t:
        return None
    return {"m": mm, "la": round(la, 5), "lo": round(lo, 5), "t": t, "sog": pr.get("sog"), "cog": pr.get("cog"),
            "nm": str(pr.get("name") or "").strip()}


def poll_openwaters(mmsis, minutes, got):
    """Tanya posisi terakhir tiap MMSI; ulangi tiap 5 menit sampai waktu habis (batas anonim 120 permintaan/menit)."""
    end = time.time() + minutes * 60
    seen, rnd = set(), 0
    shape_logged = False
    while True:
        rnd += 1
        ok = nf = bad = 0
        for mm in mmsis:
            if time.time() > end + 60: break
            req = urllib.request.Request(OW_BASE + mm, headers={"User-Agent": OW_UA, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    j = json.loads(r.read().decode("utf-8", "replace"))
                g = parse_openwaters(j, mm)
                if g:
                    ok += 1
                    if (mm, g["t"]) not in seen:
                        seen.add((mm, g["t"])); got.append({**g, "src": "openwaters"})
                else:
                    bad += 1
                    if not shape_logged:  # hanya bentuk jawaban (nama kolom), tanpa isi
                        shape_logged = True
                        print("Bentuk jawaban openwaters tak dikenal:", type(j).__name__, sorted(j)[:12] if isinstance(j, dict) else "")
            except urllib.error.HTTPError as e:
                if e.code == 404: nf += 1
                elif e.code == 429:
                    wait = int(e.headers.get("Retry-After") or 30)
                    print("openwaters 429; menunggu", wait, "detik"); time.sleep(min(wait, 90))
                else:
                    bad += 1; print("openwaters HTTP", e.code, "untuk satu MMSI")
                    if e.code in (400, 401, 403): break  # ditolak (mis. User-Agent); tak ada gunanya lanjut
            except Exception as e:
                bad += 1; print("openwaters galat:", type(e).__name__)
            time.sleep(0.8)
        print(f"openwaters putaran {rnd}: {ok} posisi, {nf} tak dikenal, {bad} gagal dari {len(mmsis)} MMSI")
        now = datetime.datetime.now(datetime.timezone.utc)
        ages = [(now - g["t"]).total_seconds() / 3600 for g in got if g.get("src") == "openwaters" and g["t"] is not None]
        if ages:  # hanya sebaran umur posisi (jam), tanpa data kapal
            print("Umur posisi (jam): <1:", sum(a < 1 for a in ages), "| 1-6:", sum(1 <= a < 6 for a in ages),
                  "| 6-24:", sum(6 <= a < 24 for a in ages), "| >24:", sum(a >= 24 for a in ages), "| terbaru:", round(min(ages), 2))
        if time.time() + 300 > end: break
        time.sleep(300)


VF_URL = "https://api.vesselfinder.com/vessels"


def parse_vf(it, want):
    """Satu objek jawaban VesselFinder ({"AIS": {...}}) -> catatan posisi atau None."""
    a = it.get("AIS") if isinstance(it, dict) else None
    if not isinstance(a, dict): return None
    mm = str(a.get("MMSI", ""))
    la, lo = a.get("LATITUDE"), a.get("LONGITUDE")
    try:
        t = datetime.datetime.strptime(str(a.get("TIMESTAMP", "")).replace(" UTC", "").strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None
    if mm not in want or not isinstance(la, (int, float)) or not isinstance(lo, (int, float)) or abs(la) > 90 or abs(lo) > 180:
        return None
    return {"m": mm, "la": round(la, 5), "lo": round(lo, 5), "t": t, "sog": a.get("SPEED"), "cog": a.get("COURSE"),
            "nm": str(a.get("NAME") or "").strip(), "src": "vesselfinder-" + str(a.get("SRC") or "?").lower()}


def poll_vesselfinder(key, mmsis, got):
    """Satu putaran ke VesselFinder API (1 kredit per posisi yang dikembalikan; tanpa hasil gratis)."""
    want, n, srcs = set(mmsis), 0, {}
    for k in range(0, len(mmsis), 30):
        url = f"{VF_URL}?userkey={key}&format=json&interval=360&mmsi=" + ",".join(mmsis[k:k + 30])
        try:
            req = urllib.request.Request(url, headers={"User-Agent": OW_UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            print("vesselfinder HTTP", e.code)
            if e.code in (401, 402, 403): break  # kunci salah atau kredit habis
            continue
        except Exception as e:
            print("vesselfinder galat:", type(e).__name__); continue
        if not isinstance(data, list):
            print("vesselfinder: bentuk jawaban tak dikenal:", type(data).__name__); continue
        for it in data:
            g = parse_vf(it, want)
            if g:
                n += 1; srcs[g["src"]] = srcs.get(g["src"], 0) + 1; got.append(g)
        time.sleep(1)
    print("vesselfinder:", n, "posisi", srcs or "")


async def listen(key, mmsis, minutes, got):
    import websockets
    want = set(mmsis)
    sub = {"APIKey": key, "BoundingBoxes": BBOX,
           "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"]}
    if len(mmsis) <= 50:  # batas AISStream; lebih dari itu disaring di sini
        sub["FiltersShipMMSI"] = mmsis
    end = asyncio.get_event_loop().time() + minutes * 60
    while asyncio.get_event_loop().time() < end:
        try:
            async with websockets.connect(URL, open_timeout=30, ping_interval=20) as ws:
                await ws.send(json.dumps(sub))
                while True:
                    left = end - asyncio.get_event_loop().time()
                    if left <= 0: return
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=left)
                    except asyncio.TimeoutError:
                        return
                    m = json.loads(raw)
                    if "error" in m:
                        print("AISStream:", m["error"]); return
                    md = m.get("MetaData", {})
                    body = next(iter((m.get("Message") or {}).values()), {}) or {}
                    la, lo = md.get("latitude", body.get("Latitude")), md.get("longitude", body.get("Longitude"))
                    mm = str(md.get("MMSI", body.get("UserID", "")))
                    if mm not in want or la is None or lo is None or abs(la) > 90 or abs(lo) > 180: continue
                    got.append({"m": mm, "la": round(la, 5), "lo": round(lo, 5), "t": parse_t(md.get("time_utc", "")),
                                "sog": body.get("Sog"), "cog": body.get("Cog"), "nm": (md.get("ShipName") or "").strip()})
        except Exception as e:  # putus: sambung ulang sampai waktu habis
            print("Sambungan AIS terputus:", type(e).__name__)
            await asyncio.sleep(5)


async def collect(key, use_ow, mmsis, minutes, got, vfkey=None):
    jobs = []
    if key: jobs.append(listen(key, mmsis, minutes, got))
    if use_ow: jobs.append(asyncio.to_thread(poll_openwaters, mmsis, minutes, got))
    if jobs: await asyncio.gather(*jobs)
    if vfkey: await asyncio.to_thread(poll_vesselfinder, vfkey, mmsis, got)  # sekali di akhir, hemat kredit


def main():
    key, pw = os.environ.get("AISSTREAM_API_KEY"), os.environ.get("DASHBOARD_PASSWORD")
    use_ow = os.environ.get("AIS_OPENWATERS", "1") != "0"
    vfkey = os.environ.get("VESSELFINDER_KEY")
    if not pw or not (key or use_ow or vfkey):
        print("DASHBOARD_PASSWORD belum diatur atau tidak ada sumber AIS; AIS dilewati"); return
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 20
    nat = json.load(open(os.path.join(ROOT, "nataru.json"), encoding="utf-8"))
    mmsis = sorted({s["d"]["mmsi"] for s in nat["ships"] if s.get("d", {}).get("mmsi")})
    if not mmsis:
        print("Tidak ada MMSI"); return
    old = {"pos": {}, "noon": {}}
    if os.path.exists(OUT):
        try: old = json.loads(decrypt(json.load(open(OUT)), pw))
        except Exception as e: print("Berkas AIS lama tidak terbaca, mulai baru:", type(e).__name__)
    got = []

    asyncio.run(collect(key, use_ow, mmsis, minutes, got, vfkey))
    print("Pesan posisi diterima:", len(got), "dari", len({g["m"] for g in got}), "KN")
    pos, noon = old.get("pos", {}), old.get("noon", {})
    for g in got:
        t = g.pop("t")
        g["at"] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        mm = g.pop("m")
        if mm not in pos or pos[mm]["at"] < g["at"]: pos[mm] = g
        tw = t.astimezone(WIB)
        d = tw.strftime("%Y-%m-%d")
        diff = abs((tw - tw.replace(hour=12, minute=0, second=0, microsecond=0)).total_seconds())
        if diff <= 3 * 3600:  # hanya 09.00 sampai 15.00 WIB yang dihitung sebagai posisi siang
            cur = noon.setdefault(d, {}).get(mm)
            if not cur or cur["dif"] > diff: noon[d][mm] = {**g, "dif": int(diff)}
    for d in sorted(noon)[:-30]: noon.pop(d)  # simpan 30 hari terakhir
    if not got and os.path.exists(OUT):
        print("Tidak ada posisi baru; berkas tidak diubah"); return
    doc = {"generatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sumber": " + ".join(x for x, on in (("openwaters.io", use_ow), ("AISStream.io", bool(key)), ("VesselFinder", bool(vfkey))) if on), "mmsi": len(mmsis), "pos": pos, "noon": noon}
    open(OUT, "w").write(encrypt(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), pw))
    print("Tertulis data/ais.json.enc:", len(pos), "KN")


if __name__ == "__main__":
    main()
