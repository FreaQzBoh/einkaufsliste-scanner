#!/usr/bin/env python3
"""EDEKA-Angebote der Woche für bestimmte Märkte aus den öffentlichen Marktseiten.

Quelle: https://www.edeka.de/maerkte/<Markt-ID>/angebote/  (öffentliche Seite, robots.txt erlaubt sie).
Die Seite liefert die Angebote des Marktes fertig als HTML aus (Name, Preis, ggf. App-Preis, Grundpreis,
Gültigkeitszeitraum, Bild). Kein Login, kein Cookie, keine private API, keine Umgehung einer Sperre.
EDEKA zeigt dort nur die laufende Woche; die nächste erscheint erst, wenn der Markt sie veröffentlicht.

Märkte (Standard: Bocholt, PLZ 46397):
  070305  EDEKA Frericks, Moltkestraße 11, 46397 Bocholt
  070562  EDEKA Elskamp, Robert-Koch-Ring 34, 46397 Bocholt-Stenern
Die Markt-ID steht in der Adresse der Marktseite (edeka.de/maerkte/<ID>/) – andere Märkte: --markets 123456,...

Aufruf:  python3 update-edeka.py [--markets 070305,070562] [--out edeka.json]
"""
import argparse, html, json, re, sys, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = "https://www.edeka.de/maerkte/{id}/angebote/"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"
DEFAULT_MARKETS = ["070305", "070562"]
IMG_PREFIX = "https://offer-images.api.edeka/"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def num(s):
    return round(float(s.replace(",", ".")), 2)


def parse_market(page):
    """-> (markt_name, gültig_von, gültig_bis, [angebot,...])"""
    title = clean((re.search(r"<title>(.*?)</title>", page, re.S) or [0, ""])[1])
    m = re.search(r"Gültig vom (\d\d)\.(\d\d)\.(\d{4}) bis zum (\d\d)\.(\d\d)\.(\d{4})", clean(page))
    vf = f"{m[3]}-{m[2]}-{m[1]}" if m else ""
    vt = f"{m[6]}-{m[5]}-{m[4]}" if m else ""
    dialogs = {}
    for d in re.finditer(r'<dialog id="dialog-(angebot-[0-9a-f-]+)"(.*?)</dialog>', page, re.S):
        dialogs[d[1]] = d[2]
    out = []
    for a in re.finditer(r"<article\b(.*?)</article>", page, re.S):
        body = a[1]
        te = re.search(r'data-tracking-event="([^"]*)"', body)
        if not te or "promotion_item_name" not in te[1]:
            continue
        try:
            j = json.loads(html.unescape(te[1]))[1]
        except Exception:
            continue
        if j.get("promotion_type") != "OFFER":
            continue
        ref = re.search(r'href="#(angebot-[0-9a-f-]+)"', body)
        dlg = dialogs.get(ref[1], "") if ref else ""
        txt = re.sub(r'data-tracking-event="[^"]*"', "", body)
        fest = re.search(r"Festpreis von ([\d.,]+)\s*€", txt)
        rab = re.search(r"Rabattierter Preis von ([\d.,]+)\s*€ \(Insgesamt -(\d+)% Rabatt\)", txt)
        app = re.search(r"App Preis von ([\d.,]+)\s*€", txt)
        price = num((fest or rab)[1]) if (fest or rab) else None
        if price is None:
            continue
        app_price = num(app[1]) if app else None
        disc = int(rab[2]) if rab else 0
        pm = re.search(r"<p[^>]*>(.*?)</p>", txt, re.S)
        desc = clean(pm[1]) if pm else ""
        dtxt = re.sub(r'data-tracking-event="[^"]*"', "", dlg)
        base = ""
        bm = re.search(r"Grundpreis(?: ohne App)?:\s*([^<]*?)(?:<|$)", dtxt)
        if bm:
            base = clean(bm[1])
        low = re.search(r"Niedrigster Gesamtpreis der letzten 30 Tage:\s*([\d.,]+)\s*€", dtxt)
        im = re.search(r'<img[^>]*src="([^"]+)"', txt)
        img = ""
        if im and im[1].startswith(IMG_PREFIX):
            img = im[1][len(IMG_PREFIX):].split("?")[0]
        exp = (j.get("promotion_item_expiration_date") or "")[:10]
        name = clean(j.get("promotion_item_name"))
        if not name:
            continue
        o = {
            "name": name, "brand": clean(j.get("promotion_item_brand")), "unit": desc,
            "price": price, "basePrice": base, "disc": disc,
            "validFrom": vf, "validTo": exp or vt, "cat": clean(j.get("promotion_item_category")),
            "img": img,
        }
        if app_price is not None:
            o["appPrice"] = app_price
        if low:
            o["low30"] = num(low[1])
        out.append(o)
    return title, vf, vt, out


def run(markets):
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    merged, info = {}, []
    for i, mid in enumerate(markets):
        if i:
            time.sleep(1.5)
        try:
            title, vf, vt, offers = parse_market(fetch(BASE.format(id=mid)))
        except Exception as e:
            info.append({"id": mid, "error": str(e)[:120]})
            continue
        info.append({"id": mid, "name": title.replace("Angebote ", "", 1), "validFrom": vf, "validTo": vt, "count": len(offers)})
        for o in offers:
            key = (o["name"].lower(), o["unit"].lower(), o["price"], o.get("appPrice"), o["validTo"])
            e = merged.setdefault(key, dict(o, mk=[]))
            e["mk"].append(mid)
    offers = list(merged.values())
    if not offers:
        raise RuntimeError("keine EDEKA-Angebote gefunden: " + json.dumps(info, ensure_ascii=False))
    for n, o in enumerate(offers):
        o["id"] = f"edeka-{n}-{o['validTo']}"
    return {"store": "edeka", "checkedAt": now, "markets": info, "offers": offers}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--markets", default=",".join(DEFAULT_MARKETS))
    ap.add_argument("--out", default="edeka-angebote.json")
    a = ap.parse_args()
    d = run([m.strip() for m in a.markets.split(",") if m.strip()])
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {len(d['offers'])} EDEKA-Angebote aus {len(d['markets'])} Märkten -> {a.out}")
    for m in d["markets"]:
        print("   ", m)
