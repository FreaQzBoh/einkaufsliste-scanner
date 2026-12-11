#!/usr/bin/env python3
"""Normalpreise (keine Angebote) für Märkte in Deutschland aus Open Prices (Kaufland, Edeka, ALDI SÜD, Netto).

Quelle: https://prices.openfoodfacts.org (Open Food Facts / Open Prices, öffentliche API, ohne Konto,
Daten unter ODbL). Community-Preise aus Kassenzetteln und Preisschildern – keine offiziellen Kaufland-Preise.
Es werden nur echte Datensätze übernommen (Produkt-Barcode, Datum, EUR, Kaufland-Markt in DE, nicht als Aktionspreis
markiert, Preis je Packung). Es wird nichts geschätzt oder ergänzt.

Wird von update-kaufland.py aufgerufen; einzeln:  python3 update-openprices.py [--out regular.json]
"""
import argparse, json, re, sys, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

API = "https://prices.openfoodfacts.org/api/v1/prices"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"
SOURCE = "https://prices.openfoodfacts.org"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


# Suchbegriff (osm_name enthält) und Prüfung, ob der Markt wirklich zur Kette gehört
CHAINS = {
    "kaufland": {"like": "Kaufland", "match": lambda n, b: n.startswith("kaufland")},
    "edeka": {"like": "Edeka", "match": lambda n, b: n.startswith(("edeka", "e center", "e-center"))},
    # Name oder Marke muss ausdrücklich "Süd" nennen (Märkte der anderen ALDI-Gruppe werden ausgeschlossen)
    "aldisued": {"like": "Aldi", "match": lambda n, b: n.startswith("aldi") and any(x in (n + " " + b) for x in ("süd", "sued", "south")) and "nord" not in (n + " " + b)},
    "netto": {"like": "Netto", "match": lambda n, b: (n.startswith("netto") or b.startswith("netto")) and not any(x in n for x in ("dansk", "danmark", "stavenhagen-"))},
}


def fetch_all(chain="kaufland", max_pages=60, pause=1.0):
    items, page = [], 1
    while page <= max_pages:
        q = urllib.parse.urlencode({
            "location__osm_name__like": CHAINS[chain]["like"],
            "location__osm_address_country_code": "DE",
            "order_by": "-date", "size": 100, "page": page})
        d = get(f"{API}?{q}")
        items.extend(d.get("items", []))
        if page >= int(d.get("pages") or 1):
            break
        page += 1
        time.sleep(pause)
    return items


def build(items, checked_at, chain="kaufland"):
    seen_total = len(items)
    best, stats = {}, {"discounted": 0, "nodate": 0, "noeur": 0, "perunit": 0, "nocode": 0, "nobrand": 0}
    obs = {}
    for it in items:
        code = (it.get("product_code") or "").strip()
        loc = it.get("location") or {}
        if not code or it.get("type") not in (None, "PRODUCT"):
            stats["nocode"] += 1
            continue
        nm = str(loc.get("osm_name") or loc.get("osm_brand") or "").lower()
        br = str(loc.get("osm_brand") or "").lower()
        if not CHAINS[chain]["match"](nm, br):
            stats["nobrand"] += 1
            continue
        if it.get("price_is_discounted"):
            stats["discounted"] += 1  # Aktionspreise gehören nicht zu den Normalpreisen
            continue
        if not it.get("date"):
            stats["nodate"] += 1
            continue
        if it.get("currency") != "EUR" or not isinstance(it.get("price"), (int, float)) or it["price"] <= 0:
            stats["noeur"] += 1
            continue
        if it.get("price_per") not in (None, "UNIT"):
            stats["perunit"] += 1  # z. B. Preis je kg, nicht je Packung
            continue
        o = obs.setdefault(code, [])
        o.append(it)
        cur = best.get(code)
        if cur is None or (it["date"], it["id"]) > (cur["date"], cur["id"]):
            best[code] = it
    out = []
    for code, it in best.items():
        p = it.get("product") or {}
        loc = it.get("location") or {}
        name = (p.get("product_name") or it.get("product_name") or "").strip()
        if not name:
            continue
        if chain == "aldisued" and re.search(r"aldi\s*n(or|o)rd", name, re.I):
            continue  # Produktname gehört zur anderen ALDI-Gruppe (Kassenbon-Verwechslung) -> nicht übernehmen
        proof = it.get("proof") or {}
        prices = [o["price"] for o in obs[code]]
        out.append({
            "ean": code,
            "name": name,
            "brand": (p.get("brands") or "").split(",")[0].strip(),
            "qty": (p.get("quantity") or "").strip(),
            "price": round(float(it["price"]), 2),
            "date": it["date"],
            "city": loc.get("osm_address_city") or "",
            "n": len(prices),
            "min": round(min(prices), 2),
            "max": round(max(prices), 2),
            "proof": (proof.get("type") or "").lower(),
        })
    out.sort(key=lambda r: (r["name"].lower(), r["ean"]))
    dates = sorted(r["date"] for r in out)
    return {
        "source": SOURCE,
        "sourceNote": "Open Prices (Open Food Facts), Community-Preise aus Kassenzetteln/Preisschildern in Märkten in Deutschland, ODbL. Keine offiziellen Preise der Händler.",
        "checkedAt": checked_at,
        "apiRecords": seen_total,
        "skipped": stats,
        "count": len(out),
        "stores": len({(it.get("location") or {}).get("id") for it in best.values()}),
        "oldest": dates[0] if dates else "",
        "newest": dates[-1] if dates else "",
        "items": out,
    }


def run(chain="kaufland"):
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    return build(fetch_all(chain), now, chain)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="normalpreise.json")
    ap.add_argument("--chain", default="kaufland", choices=sorted(CHAINS))
    a = ap.parse_args()
    d = run(a.chain)
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {d['count']} Normalpreise aus {d['apiRecords']} Datensätzen, {d['stores']} Märkte, {d['oldest']} … {d['newest']} -> {a.out}")
