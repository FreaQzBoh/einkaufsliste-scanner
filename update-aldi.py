#!/usr/bin/env python3
"""ALDI-Nord-Angebote (aktuelle + nächste Woche) und Normalpreise aus dem Sortiment der öffentlichen Website.

Quelle: https://www.aldi-nord.de/  (robots.txt erlaubt die Seiten; Disallow-Pfade werden nicht abgerufen)
  * Angebote:      /angebote.html (aktuelle Woche) und /angebote-vorschau.html (nächste Woche)
  * Normalpreise:  /sortiment/<Gruppe>/<Kategorie>.html – die Seiten liefern die Produktdaten samt aktuellem
                   ALDI-Preis fertig im HTML (Next.js-Seitendaten). Die Liste der Kategorien kommt aus der
                   Sitemap der Seite (/sitemaps/.aldi-nord-sitemap-pages.xml).
Kein Login, kein Cookie, keine private API, keine Umgehung einer Sperre. ALDI Nord hat deutschlandweit einheitliche
Preise; eine Filiale muss nicht gewählt werden (Bocholt liegt im ALDI-Nord-Gebiet).
ALDI-Produktseiten nennen keine EAN, deshalb wird bei ALDI über den Namen zugeordnet.

Aufruf:  python3 update-aldi.py [--out aldi.json] [--no-regular]
"""
import argparse, html, json, re, sys, time, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = "https://www.aldi-nord.de"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"
SKIP_PATH = ("sortiment-highlights", "aldi-eigenmarken", "gutscheine-guthabenkarten")
# Sortiment-Gruppe (URL) -> Anzeige-Kategorie
GROUPS = {
    "weihnachten-silvester": "Weihnachten", "vegane-produkte": "Vegan", "bio-produkte": "Bio",
    "obst-gemuese": "Obst & Gemüse", "backwaren-aufstriche-cerealien": "Brot, Aufstrich & Cerealien",
    "snacks-suessigkeiten": "Snacks & Süßes", "eis-kuchen-desserts": "Eis, Kuchen & Desserts",
    "milchprodukte": "Milchprodukte", "fleisch-wurst": "Fleisch & Wurst", "fisch-meeresfruechte": "Fisch",
    "vorraete": "Vorräte", "fertiggerichte": "Fertiggerichte", "getraenke-heissgetraenke": "Getränke",
    "alkoholische-getraenke": "Alkohol", "kosmetik-pflege": "Kosmetik & Pflege", "babybedarf": "Baby",
    "haushalt": "Haushalt", "tierbedarf-tierfutter": "Tierbedarf", "ostern": "Ostern", "grillen": "Grillen",
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def next_data(page):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise RuntimeError("Seitendaten nicht gefunden (Seitenaufbau geändert?)")
    return json.loads(m[1])


def walk_products(o, out):
    """Sammelt alle Produktdatensätze (objectID + currentPrice); eingebettete JSON-Strings werden geöffnet."""
    if isinstance(o, dict):
        if "objectID" in o and "currentPrice" in o:
            out[str(o["objectID"])] = o
        for v in o.values():
            walk_products(v, out)
    elif isinstance(o, list):
        for v in o:
            walk_products(v, out)
    elif isinstance(o, str) and o[:1] in "[{" and "objectID" in o:
        try:
            walk_products(json.loads(o), out)
        except Exception:
            pass


def img_id(rec):
    for a in rec.get("assets") or []:
        if a.get("type") == "primary" and a.get("url"):
            return a["url"].split("/aldinord/")[-1].split("?")[0]
    return ""


def base_text(price):
    bp = (price.get("basePrice") or [None])[0]
    if not bp or bp.get("basePriceValue") is None:
        return ""
    sc = {"kg": "1 kg", "Liter": "1 l", "l": "1 l", "100 g": "100 g", "100 ml": "100 ml"}.get(bp.get("basePriceScale"), bp.get("basePriceScale") or "")
    return f"{sc} = {bp['basePriceValue']:.2f}"


def ts_date(ts):
    return datetime.fromtimestamp(ts, ZoneInfo("Europe/Berlin")).strftime("%Y-%m-%d")


def offers_from_page(page, week):
    data = next_data(page)
    api = data["props"]["pageProps"]["apiData"]
    api = json.loads(api) if isinstance(api, str) else api
    res = None
    for entry in api:
        if isinstance(entry, list) and entry and entry[0] == "OFFER_GET":
            res = entry[1]["res"]
    if not res:
        raise RuntimeError("OFFER_GET fehlt")
    cat_of, end_of = {}, {}
    for c in res.get("categories", []):
        for blk in c.get("content", []):
            for pid in blk.get("productIds") or []:
                cat_of.setdefault(str(pid), re.sub(r"^(Frische-Aktion: |Ab \w+\.: )", "", blk.get("title") or ""))
                end_of.setdefault(str(pid), c.get("endDate") or "")
    out = []
    for pid, rec in (res.get("algoliaDataMap") or {}).items():
        if not rec.get("isAvailable", True) and not rec.get("isComingSoon"):
            continue
        promos = rec.get("promotionPrices") or [dict(rec["currentPrice"], validFromLocalDate=ts_date(rec["currentPrice"]["validFrom"]), validUntilLocalDate=ts_date(rec["currentPrice"]["validUntil"]))]
        for pr in promos:
            price = pr.get("priceValue")
            if not isinstance(price, (int, float)) or price <= 0:
                continue
            strike = (pr.get("strikePrice") or {}).get("strikePriceValue")
            promo = (pr.get("priceTagLabels") or {}).get("promoText1") or ""
            m = re.search(r"(\d+)\s*%", promo)
            disc = int(m[1]) if m else (round((strike - price) / strike * 100) if strike else 0)
            vf = pr.get("validFromLocalDate") or ts_date(pr["validFrom"])
            vt = pr.get("validUntilLocalDate") or ts_date(pr["validUntil"])
            if (datetime.strptime(vt, "%Y-%m-%d") - datetime.strptime(vf, "%Y-%m-%d")).days > 31:
                # unplausibel langer Aktionszeitraum -> Enddatum der Aktionswoche laut Seite verwenden, sonst überspringen
                vt = end_of.get(pid) or ""
                if not vt or vt < vf:
                    continue
            unit = (rec.get("salesUnit") or "").strip()
            short = (rec.get("shortDescription") or "").strip()
            o = {"id": f"aldi-{pid}@{vf}@{vt}", "name": (rec.get("name") or "").strip(), "brand": (rec.get("brandName") or "").strip(),
                 "unit": ", ".join(x for x in (short, unit) if x), "price": round(float(price), 2),
                 "basePrice": base_text(pr), "disc": disc, "validFrom": vf, "validTo": vt,
                 "cat": cat_of.get(pid) or ((rec.get("hierarchicalCategories") or {}).get("lvl0") or [""])[0],
                 "img": img_id(rec), "week": week}
            if strike:
                o["oldPrice"] = round(float(strike), 2)
            if rec.get("depositValue"):
                o["deposit"] = rec["depositValue"]
            if o["name"]:
                out.append(o)
    return out


def regular_pages():
    xml = fetch(ROOT + "/sitemaps/.aldi-nord-sitemap-pages.xml")
    urls = re.findall(r"<loc>([^<]+)</loc>", xml)
    leafs = [u for u in urls if re.fullmatch(re.escape(ROOT) + r"/sortiment/([^/]+)/([^/]+)\.html", u)
             and not any(s in u for s in SKIP_PATH)]
    return sorted(set(leafs))


def regular_prices(pause=1.0):
    now_ts = time.time()
    out, pages, failed = {}, regular_pages(), 0
    for i, url in enumerate(pages):
        if i:
            time.sleep(pause)
        try:
            recs = {}
            walk_products(next_data(fetch(url)), recs)
        except Exception:
            failed += 1
            continue
        group = re.search(r"/sortiment/([^/]+)/", url)[1]
        for pid, rec in recs.items():
            cp = rec.get("currentPrice") or {}
            if rec.get("promotionPrices") or (cp.get("strikePrice")):
                continue  # Aktionsvariante, kein Normalpreis
            p = cp.get("priceValue")
            if not isinstance(p, (int, float)) or p <= 0 or not rec.get("isAvailable", True):
                continue
            if cp.get("validUntil") and cp["validUntil"] < now_ts:
                continue
            if pid in out:
                continue
            out[pid] = {"name": (rec.get("name") or "").strip(), "brand": (rec.get("brandName") or "").strip(),
                        "qty": (rec.get("salesUnit") or "").strip(), "price": round(float(p), 2),
                        "since": ts_date(cp["validFrom"]) if cp.get("validFrom") else "",
                        "basePrice": base_text(cp), "cat": GROUPS.get(group, group), "img": img_id(rec),
                        "url": (ROOT + "/produkt/" + rec["productSlug"] + ".html") if rec.get("productSlug") else ""}
    if pages and failed > len(pages) * 0.3:
        raise RuntimeError(f"zu viele fehlgeschlagene Kategorieseiten ({failed}/{len(pages)})")
    return [v for v in out.values() if v["name"]], len(pages), failed


def run(with_regular=True):
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    offers = offers_from_page(fetch(ROOT + "/angebote.html"), "current")
    time.sleep(1)
    try:
        offers += offers_from_page(fetch(ROOT + "/angebote-vorschau.html"), "next")
    except Exception as e:
        print("Hinweis: nächste Woche nicht lesbar:", e, file=sys.stderr)
    seen, uniq = set(), []
    for o in offers:
        if o["id"] in seen:
            continue
        seen.add(o["id"])
        uniq.append(o)
    if len(uniq) < 50:
        raise RuntimeError(f"nur {len(uniq)} ALDI-Angebote gefunden")
    d = {"store": "aldi", "checkedAt": now, "offers": uniq}
    if with_regular:
        try:
            reg, npages, failed = regular_prices()
            d["regular"] = reg
            d["regularInfo"] = {"pages": npages, "failed": failed}
        except Exception as e:
            d["regularError"] = str(e)[:200]
            print("Hinweis: Normalpreise nicht erneuert:", e, file=sys.stderr)
    return d


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="aldi.json")
    ap.add_argument("--no-regular", action="store_true")
    a = ap.parse_args()
    d = run(not a.no_regular)
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {len(d['offers'])} ALDI-Nord-Angebote, {len(d.get('regular', []))} Normalpreise -> {a.out}")
