#!/usr/bin/env python3
"""Erzeugt kaufland-preise.json aus der öffentlichen Kaufland-Angebotsseite.

Quelle: https://filiale.kaufland.de/angebote/uebersicht.html (öffentliche Seite, in der
robots.txt erlaubt). Die Seite liefert die Angebote der aktuellen und der nächsten Woche
als JSON-Block (window.SSR[...]) direkt im HTML mit aus. Es wird KEIN Login, KEIN Cookie,
KEIN privater API-Schlüssel und keine Umgehung einer Sperre benutzt.
www.kaufland.de (Online-Shop/Marktplatz) sperrt Skripte und wird bewusst NICHT abgefragt.

Aufruf:   python3 update-kaufland.py            # schreibt kaufland-preise.json neben das Skript
          python3 update-kaufland.py --out x.json --html gespeicherte-seite.html
Nur Python-Standardbibliothek. Bricht ohne Überschreiben ab, wenn die Daten unplausibel sind.
"""
import argparse, html, json, os, re, sys, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

URL = "https://filiale.kaufland.de/angebote/uebersicht.html"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"
HERE = os.path.dirname(os.path.abspath(__file__))


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def extract_ssr(page):
    """Holt das eingebettete OfferTemplate-JSON aus dem HTML."""
    i = page.find('{"component":"OfferTemplate"')
    if i < 0:
        raise RuntimeError("Angebots-JSON nicht gefunden (Seitenaufbau geändert?)")
    obj, _ = json.JSONDecoder().raw_decode(page[i:])
    return obj["props"]


def clean(s):
    s = html.unescape(s or "")
    s = s.replace("\u2028", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def num(s):
    """'1.59*' -> 1.59 ; 'UVP 56.99' -> None ; None -> None"""
    if s is None:
        return None
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*\*?\s*", str(s))
    return round(float(m.group(1).replace(",", ".")), 2) if m else None


def ean_ok(code):
    if not re.fullmatch(r"\d{12,13}", code):
        return False
    c = code.zfill(13)
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(c[:12]))
    return (10 - s % 10) % 10 == int(c[12])


def ean_from_image(url):
    """Die Produktbilder heißen oft <GTIN>_DE_P-1 oder DE<KL-Nr>-P-<GTIN>."""
    name = (url or "").rsplit("/", 1)[-1].split("?")[0]
    for m in re.finditer(r"(?<!\d)(\d{12,13})(?!\d)", name):
        if ean_ok(m.group(1)):
            return m.group(1).zfill(13)
    return ""


def build(props, checked_at):
    cycles = props["offerData"]["cycles"]
    products, seen = [], {}
    region = ""
    for ci, cyc in enumerate(cycles):
        for cat in cyc["categories"]:
            dn = clean(cat.get("displayName"))
            m = re.match(r"(?:Ab \w+\.: )?Neues aus deinem (Kaufland .+)$", dn)
            if m and not region:
                region = m.group(1)
            is_main = bool(cat.get("main"))
            for o in cat["offers"]:
                price = o.get("price")
                if not isinstance(price, (int, float)) or price <= 0:
                    continue
                key = (o["offerId"], o.get("salesFrom"), o.get("salesTo"))
                if key in seen:
                    # Rubrik bevorzugen, die eine echte Warengruppe (main) ist
                    if is_main and not seen[key]["_main"]:
                        seen[key]["cat"] = dn
                        seen[key]["_main"] = True
                    continue
                title = clean(o.get("title"))
                sub = clean(o.get("subtitle"))
                detail = clean(o.get("detailTitle"))
                name = clean(f"{title} {sub}") or detail
                if not name or name.startswith("*Mit Kaufland Card"):
                    name = clean(f"{title} {sub}") or title or sub
                if not name:
                    continue
                old_raw = clean(o.get("formattedOldPrice"))
                base = clean(o.get("formattedBasePrice") or o.get("basePrice")).strip("()")
                p = {
                    "id": f"{o['offerId']}@{o.get('salesFrom','')}@{o.get('salesTo','')}",
                    "name": name,
                    "brand": title if sub else "",
                    "unit": clean(o.get("unit")),
                    "price": round(float(price), 2),
                    "oldPrice": num(old_raw),
                    "oldPriceText": old_raw if old_raw and num(old_raw) is None else "",
                    "basePrice": base,
                    "cardPrice": num(o.get("loyaltyFormattedPrice")),
                    "label": o.get("label") or "",
                    "validFrom": o.get("salesFrom") or o.get("dateFrom"),
                    "validTo": o.get("salesTo") or o.get("dateTo"),
                    "ean": ean_from_image(o.get("listImage")),
                    "desc": clean(o.get("detailDescription"))[:160],
                    "cat": dn,
                    "_main": is_main,
                }
                seen[key] = p
                products.append(p)
    for p in products:
        p.pop("_main", None)
        if not p["oldPriceText"]:
            del p["oldPriceText"]
        if p["cardPrice"] is None:
            del p["cardPrice"]
        if p["oldPrice"] is None:
            del p["oldPrice"]
        if not p["ean"]:
            del p["ean"]
        if not p["basePrice"]:
            del p["basePrice"]
        if not p["brand"]:
            del p["brand"]
    products.sort(key=lambda p: (p["validFrom"] or "", p["name"].lower()))
    return {
        "format": 1,
        "source": URL,
        "sourceNote": "Öffentliche Kaufland-Angebotsseite (aktuelle + nächste Woche). Nur Angebotspreise, keine Regalpreise.",
        "region": (region + " (Standard-Filiale der Website)") if region else "Standard-Filiale der Website",
        "checkedAt": checked_at,
        "checkedDate": checked_at[:10],
        "weeks": props.get("weekData", {}),
        "count": len(products),
        "withEan": sum(1 for p in products if p.get("ean")),
        "products": products,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "kaufland-preise.json"))
    ap.add_argument("--html", help="statt Abruf eine gespeicherte Seite einlesen (Test)")
    ap.add_argument("--min", type=int, default=300, help="Mindestanzahl Produkte, sonst Abbruch")
    a = ap.parse_args()
    page = open(a.html, encoding="utf-8").read() if a.html else fetch(URL)
    props = extract_ssr(page)
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    data = build(props, now)
    if data["count"] < a.min:
        sys.exit(f"Abbruch: nur {data['count']} Produkte (< {a.min}); {a.out} bleibt unverändert.")
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, a.out)
    vf = sorted({p["validFrom"] for p in data["products"]})
    vt = sorted({p["validTo"] for p in data["products"]})
    print(f"OK: {data['count']} Angebote ({data['withEan']} mit EAN) -> {a.out}")
    print(f"    gültig {vf[0]} … {vt[-1]}, Region: {data['region']}, Stand {data['checkedAt']}")


if __name__ == "__main__":
    main()
