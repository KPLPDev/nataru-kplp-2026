#!/usr/bin/env python3
"""Ambil posisi AIS KN dari AISStream.io (gratis, perlu AISSTREAM_API_KEY) dan simpan ke data/ais.json.enc.

Pakai:  AISSTREAM_API_KEY=... DASHBOARD_PASSWORD=... python3 scripts/fetch_ais.py [menit_dengar]
- Mendengar aliran AIS selama N menit (bawaan 20) untuk MMSI KN di nataru.json (ships[].d.mmsi).
- Menyimpan posisi terakhir tiap MMSI, dan per tanggal (WIB) posisi yang paling dekat dengan pukul 12.00 WIB.
- Berkas lama didekripsi dulu lalu digabung, jadi riwayat siang hari tetap ada.
Perlu: pip install websockets cryptography
"""
import asyncio, datetime, json, os, sys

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


def main():
    key, pw = os.environ.get("AISSTREAM_API_KEY"), os.environ.get("DASHBOARD_PASSWORD")
    if not key or not pw:
        print("AISSTREAM_API_KEY atau DASHBOARD_PASSWORD belum diatur; AIS dilewati"); return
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

    asyncio.run(listen(key, mmsis, minutes, got))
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
           "sumber": "AISStream.io", "mmsi": len(mmsis), "pos": pos, "noon": noon}
    open(OUT, "w").write(encrypt(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), pw))
    print("Tertulis data/ais.json.enc:", len(pos), "KN")


if __name__ == "__main__":
    main()
