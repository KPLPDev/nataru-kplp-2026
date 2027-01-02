#!/usr/bin/env python3
"""Ringkas prakiraan BMKG Maritim untuk SEMUA wilayah perairan ke data/cuaca.json (publik, tidak rahasia).

Sumber terbuka: https://maritim.bmkg.go.id/marine2026-data/ (meta/wilmetos.min.geojson + perairan/{ID}.json).
Per wilayah dan per tanggal WIB: [gelombang min, gelombang maks, angin maks, hembusan maks, cuaca terburuk, arah angin dominan].
Hanya pustaka standar Python.
"""
import concurrent.futures as cf, datetime, json, os, time, urllib.request, urllib.error, collections

BASE = "https://maritim.bmkg.go.id/marine2026-data/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "cuaca.json")
WIB = datetime.timezone(datetime.timedelta(hours=7))
RANK = ["cerah", "cerah berawan", "berawan", "berawan tebal", "udara kabur", "asap", "kabut",
        "hujan ringan", "hujan sedang", "hujan lebat", "hujan petir"]


def rank(w):
    w, r = (w or "").lower(), -1
    for i, x in enumerate(RANK):
        if x in w: r = i
    return r


BLOCKED = []


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "nataru-dashboard/1.0", "Accept": "application/json"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.headers.get("cf-mitigated") == "challenge":
                BLOCKED.append(path)
                return None  # Cloudflare menantang server ini; mengulang tidak berguna
            time.sleep(2 * (i + 1))
        except (urllib.error.URLError, TimeoutError, ValueError):
            time.sleep(2 * (i + 1))
    return None


def summarize(f):
    by = collections.defaultdict(list)
    for e in (f.get("forecast_day1") or []) + (f.get("forecast_day2-4") or []):
        try:
            t = datetime.datetime.strptime(e["time"][:16], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
        except Exception:
            continue
        by[t.astimezone(WIB).strftime("%Y-%m-%d")].append(e)
    out = {}
    for d, es in by.items():
        num = lambda k: [float(x.get(k) or 0) for x in es]
        frm = collections.Counter(x.get("wind_from") for x in es).most_common(1)[0][0]
        wx = max(es, key=lambda x: rank(x.get("weather"))).get("weather")
        out[d] = [round(min(num("wave_height")), 2), round(max(num("wave_height")), 2), round(max(num("wind_speed"))),
                  round(max(num("wind_gust"))), wx, frm]
    return out


def main():
    g = get("meta/wilmetos.min.geojson")
    if not g:
        if BLOCKED:
            # BMKG memasang tantangan Cloudflare untuk alamat server GitHub. data/cuaca.json lama dipertahankan.
            print("::warning::BMKG Maritim menolak server GitHub (Cloudflare challenge, HTTP 403). data/cuaca.json tidak diperbarui.")
            return
        raise SystemExit("Daftar wilayah BMKG tidak terbaca")
    ids = {f["properties"]["ID_MAR"]: f["properties"].get("perairan", "") for f in g["features"] if f.get("properties", {}).get("ID_MAR")}
    areas, issued = {}, collections.Counter()
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for code, f in zip(ids, ex.map(lambda c: get("perairan/" + c + ".json"), ids)):
            if not f: continue
            areas[code] = {"nm": f.get("name") or ids[code], "d": summarize(f)}
            issued[f.get("issued", "")] += 1
    if len(areas) < len(ids) * 0.5: raise SystemExit(f"Terlalu sedikit wilayah terbaca: {len(areas)}/{len(ids)}")
    doc = {"generatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "issued": issued.most_common(1)[0][0], "sumber": "BMKG Maritim", "kolom": ["hmin", "hmax", "angin_maks_kt", "hembusan_maks_kt", "cuaca_terburuk", "arah_angin"],
           "areas": areas}
    old = None
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding="utf-8"))
        except Exception: pass
    if old and old.get("issued") == doc["issued"] and old.get("areas") == areas:
        print("Prakiraan BMKG tidak berubah"); return
    json.dump(doc, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("Tertulis data/cuaca.json:", len(areas), "wilayah, terbit", doc["issued"])


if __name__ == "__main__":
    main()
