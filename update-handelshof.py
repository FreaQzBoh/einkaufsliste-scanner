#!/usr/bin/env python3
"""Handelshof-Angebote (Cash & Carry, EDEKA Foodservice) für einen Markt aus der öffentlichen Marktseite.

Quelle: https://www.handelshof.de/angebote/<markt>   (öffentlich, robots.txt erlaubt sie; Standard: bocholt)
  - Reiter "Top-Artikel"  -> Wochenangebote  (Handelshof nennt je Artikel kein Datum; die Kalenderwoche steht im Bildtitel,
                              z. B. "als Top-Artikel in KW50" -> gültig Montag bis Samstag dieser Woche)
  - Reiter "DNP"          -> Dauerniedrigpreise (kein Ablaufdatum) -> werden als Normalpreise (Händler-Website) geführt
Marktdaten (Adresse) aus https://www.handelshof.de/handelshof-in-meiner-naehe/<markt>.
Kein Login, kein Cookie, keine private API, keine Umgehung von Sperren, kein OCR der Prospekt-PDFs.

WICHTIG: Handelshof verkauft nur an Gewerbetreibende/Großverbraucher mit Einkaufsausweis. Die Seite sagt NICHT, ob die
Preise netto (ohne MwSt) oder brutto sind. Die Preise werden daher unverändert übernommen und in der App entsprechend
gekennzeichnet (nicht umgerechnet).

Aufruf:  python3 update-handelshof.py [--market bocholt] [--out handelshof.json]
"""
import argparse, html, json, re, sys, urllib.request
from datetime import datetime, date
from zoneinfo import ZoneInfo

BASE = "https://www.handelshof.de"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"
IMG_PREFIX = "/.imaging/focalpoint/block-1-1/400x"   # Bildpfad wird ohne Präfix gespeichert (App setzt https://www.handelshof.de + Präfix)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")).replace("\xa0", " "))).strip()


def parse_items(page):
    """-> [(tab, item)] in Seitenreihenfolge; tab = Titel des Reiters (Top-Artikel / DNP)."""
    pos = [(m.start(), "tab", html.unescape(m.group(1))) for m in re.finditer(r'<cmp-offer-teasers-tab\s+data-title="([^"]*)"', page)]
    pos += [(m.start(), "item", m.group(1)) for m in re.finditer(r"<cmp-offer-teasers-item data-config='(.*?)'\s*>", page, re.S)]
    pos.sort()
    tab, out = "", []
    for _, kind, val in pos:
        if kind == "tab":
            tab = val
            continue
        try:
            out.append((tab, json.loads(html.unescape(val))))
        except Exception:
            continue
    return out


def parse_week(item):
    """('2026-kw50-top-artikel-x.jpg' / 'in KW50') -> (Jahr, KW) oder None"""
    img = item.get("image") or {}
    src = ((img.get("srcs") or [{}])[0]).get("src", "")
    m = re.search(r"/(\d{4})-kw(\d{1,2})-", src)
    if m:
        return int(m[1]), int(m[2])
    m = re.search(r"KW\s?(\d{1,2})", img.get("title", ""))
    if m:
        return datetime.now(ZoneInfo("Europe/Berlin")).year, int(m[1])
    return None


def price_of(item):
    """Preis steht als Cent-Ganzzahl in data-config ('179' = 1,79 €), maschinenlesbar zusätzlich in schema.org (hier nur Cent)."""
    p = str(item.get("price") or "").strip()
    if not re.fullmatch(r"\d{1,6}", p):
        return None
    return round(int(p) / 100, 2)


def desc_of(item):
    d = item.get("description") or ""
    parts = [clean(x) for x in re.split(r"<br\s*/?>|</p>|<p>", d)]
    return " · ".join(x for x in parts if x)


def img_of(item):
    img = item.get("image") or {}
    for s in img.get("srcs") or []:
        src = s.get("src", "")
        i = src.find("/dam/")
        if i >= 0:
            return src[i:]
    return ""


def run(market="bocholt"):
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0)
    page = fetch(f"{BASE}/angebote/{market}")
    title = clean((re.search(r"<title>(.*?)</title>", page, re.S) or [0, ""])[1])
    if market.lower() not in title.lower():
        raise RuntimeError(f"Seite gehört nicht zum Markt {market}: {title!r}")
    items = parse_items(page)
    if not items:
        raise RuntimeError("Keine Angebote auf der Seite gefunden (Seitenaufbau geändert?)")
    offers, regular, seen = [], [], set()
    for tab, it in items:
        price = price_of(it)
        name = clean(it.get("title"))
        if price is None or price <= 0 or not name:
            continue
        unit = desc_of(it)
        img = img_of(it)
        if tab.lower().startswith("dnp") or it.get("variant") == "specialPrice":
            key = ("r", name, unit)
            if key in seen:
                continue
            seen.add(key)
            regular.append({"name": name, "qty": unit, "price": price, "ean": "", "proof": "dnp", "img": img})
            continue
        wk = parse_week(it)
        if not wk:
            continue
        monday = date.fromisocalendar(wk[0], wk[1], 1)
        saturday = date.fromisocalendar(wk[0], wk[1], 6)
        key = ("o", name, unit, wk)
        if key in seen:
            continue
        seen.add(key)
        offers.append({
            "id": f"handelshof-{market}-{wk[0]}kw{wk[1]:02d}-{len(offers)}",
            "name": name, "unit": unit, "price": price,
            "validFrom": monday.isoformat(), "validTo": saturday.isoformat(),
            "img": img,
        })
    # Marktdaten
    mname = f"Handelshof {market.capitalize()}"
    try:
        mp = fetch(f"{BASE}/handelshof-in-meiner-naehe/{market}")
        m = re.search(r'"address":"([^"]+)"', html.unescape(mp))
        if m:
            mname = f"Handelshof {market.capitalize()}, {m[1]}"
    except Exception:
        pass
    return {
        "checkedAt": now.isoformat(),
        "offers": offers,
        "regular": regular,
        "regularInfo": {"kind": "Dauerniedrigpreise (DNP)", "weeklyNote": "Handelshof-Seite nennt kein Datum je Artikel"},
        "regularSource": f"{BASE}/angebote/{market}",
        "markets": [{"id": market, "name": mname}],
        "source": f"{BASE}/angebote/{market}",
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="bocholt")
    ap.add_argument("--out", default="handelshof-angebote.json")
    ap.add_argument("--markets", help="(Kompatibilität) wie --market")
    a = ap.parse_args()
    d = run((a.markets or a.market).split(",")[0].strip())
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {len(d['offers'])} Handelshof-Angebote, {len(d['regular'])} Dauerniedrigpreise -> {a.out}")
    for o in d["offers"]:
        print("   ", o["validFrom"], o["validTo"], o["price"], o["name"], "|", o["unit"])
    for o in d["regular"]:
        print("    DNP", o["price"], o["name"], "|", o["qty"])
