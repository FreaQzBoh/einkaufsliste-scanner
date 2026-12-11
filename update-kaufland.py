#!/usr/bin/env python3
"""Aktualisiert kaufland-preise.json für ALLE Märkte (Kaufland, EDEKA, ALDI SÜD, Netto) – Einstiegspunkt der Wochen-Routine.

    python3 update-kaufland.py            # schreibt kaufland-preise.json neben das Skript

Der Dateiname bleibt aus Kompatibilität bestehen (Routine, App und ältere APK lesen genau diese Datei).
Jeder Markt wird für sich abgerufen; scheitert einer, bleiben dessen letzte Daten (mit altem Stand) erhalten und die
anderen werden trotzdem aktualisiert. Ausgabe: Zusammenfassung je Markt.

Quellen (nur öffentliche Seiten, kein Login/Cookie, keine private API, keine Umgehung von Sperren):
  Kaufland   https://filiale.kaufland.de/angebote/uebersicht.html   (Angebote; Standard-Filiale der Website)
  EDEKA      update-edeka.py   -> edeka.de/maerkte/<ID>/angebote/   (Märkte in Bocholt, siehe CONFIG)
  ALDI SÜD   keine abrufbaren Angebotsdaten (aldi-sued.de sperrt automatische Abrufe: Access Denied)
  Netto      keine abrufbaren Angebotsdaten (netto-online.de sperrt Abrufe, netto.de zeigt Angebote nur als Prospektbilder)
  Handelshof update-handelshof.py -> handelshof.de/angebote/bocholt (Großhandel für Gewerbekunden; Top-Artikel = Angebote,
             DNP = Dauerniedrigpreise als Normalpreise; Open Prices hat keine Handelshof-Märkte; Preisbasis netto/brutto unbekannt)
  Normalpreise der Community (Open Prices, ODbL): update-openprices.py je Kette

Neuen Markt hinzufügen: Eintrag in CONFIG["stores"] ergänzen (Name, Farbe, optional offers-Skript und openprices-Kette)
und – falls es ein eigenes Skript gibt – ein Skript schreiben, das {"offers":[...]} als JSON liefert (siehe update-edeka.py).
"""
import argparse, html, json, os, re, subprocess, sys, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://filiale.kaufland.de/angebote/uebersicht.html"
UA = "Mozilla/5.0 (compatible; Einkaufsliste-Preis-Snapshot/1.0; privat, 1 Abruf pro Woche)"

# ---------------------------------------------------------------------------------------------------------------
# KONFIGURATION – hier Märkte/IDs ändern (PLZ 46397 Bocholt)
# ---------------------------------------------------------------------------------------------------------------
CONFIG = {
    "stores": {
        "kaufland": {
            "name": "Kaufland", "color": "#e10915", "builtin": "kaufland", "openprices": "kaufland",
            # Wunschmarkt: Kaufland Bocholt, Welfenstraße 21 (Filial-ID DE4083). Die Website wählt die Filiale nur per
            # Browser-Skript über einen internen Feed; der wird NICHT benutzt. Abgerufen wird die Standard-Filiale.
            "wishMarket": {"id": "DE4083", "name": "Kaufland Bocholt, Welfenstraße 21, 46395 Bocholt"},
        },
        "edeka": {
            "name": "EDEKA", "color": "#0a5ba8", "script": "update-edeka.py", "openprices": "edeka",
            "markets": ["070305", "070562"],  # EDEKA Frericks (Moltkestr. 11) + EDEKA Elskamp (Robert-Koch-Ring 34), beide 46397 Bocholt
        },
        "aldisued": {
            "name": "ALDI SÜD", "color": "#00a0e1", "openprices": "aldisued",
            "note": "Keine Angebotsdaten: aldi-sued.de sperrt automatische Abrufe (Access Denied). Nur Normalpreise aus Community-Daten.",
        },
        "netto": {
            "name": "Netto", "color": "#e6b800", "openprices": "netto",
            "note": "Keine Angebotsdaten: netto-online.de sperrt automatische Abrufe (Access Denied), netto.de zeigt Angebote nur als Prospektbilder. Nur Normalpreise aus Community-Daten.",
        },
        "handelshof": {
            "name": "Handelshof", "color": "#d4001a", "script": "update-handelshof.py",
            "markets": ["bocholt"],  # Handelshof Bocholt, Dingdener Straße 203 (Cash & Carry, nur für Gewerbekunden)
            "b2b": True,
            "note": "Großhandel (Cash & Carry): Verkauf nur an Gewerbetreibende mit Einkaufsausweis. Die Handelshof-Seite nennt nicht, ob die Preise netto (ohne MwSt) oder brutto sind – die Preise sind unverändert übernommen und werden nicht mit Supermarktpreisen verglichen. Angebote: nur die „Top-Artikel“ der Woche (Prospekte sind PDF/Bilder und werden nicht gelesen). Normalpreise: nur die Dauerniedrigpreise der Seite.",
        },
    },
    "min_offers": {"kaufland": 300, "edeka": 30, "handelshof": 3},
}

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



def kaufland_build(props, checked_at):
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
                img = (o.get("listImage") or "")
                img = img.split("/schwarz/", 1)[1] if "/schwarz/" in img else ""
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
                    "disc": int(o["discount"]) if isinstance(o.get("discount"), (int, float)) else 0,
                    "label": o.get("label") or "",
                    "validFrom": o.get("salesFrom") or o.get("dateFrom"),
                    "validTo": o.get("salesTo") or o.get("dateTo"),
                    "ean": ean_from_image(o.get("listImage")),
                    "desc": clean(o.get("detailDescription"))[:160],
                    "cat": dn,
                    "img": img,
                    "_main": is_main,
                }
                seen[key] = p
                products.append(p)
    for p in products:
        p.pop("_main", None)
        for k in ("oldPriceText", "basePrice", "brand", "ean", "img", "cardPrice", "oldPrice"):
            if p.get(k) in ("", None):
                p.pop(k, None)
        if not p["disc"]:
            p.pop("disc")
    products.sort(key=lambda p: (p["validFrom"] or "", p["name"].lower()))
    return products, region, props.get("weekData", {})


def kaufland_run():
    props = extract_ssr(fetch(URL))
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    products, region, weeks = kaufland_build(props, now)
    return {"checkedAt": now, "offers": products, "region": region, "weeks": weeks}


# ---------------------------------------------------------------------------------------------------------------
# Einheitliche Warengruppen (für den Filter der App; die Händler benennen ihre Rubriken sehr unterschiedlich)
# ---------------------------------------------------------------------------------------------------------------
GROUPS = ["Obst & Gemüse", "Fleisch, Fisch & Wurst", "Milch, Käse & Eier", "Brot & Backwaren", "Getränke",
          "Süßes & Snacks", "Tiefkühl & Fertiggerichte", "Vorrat & Konserven", "Drogerie & Haushalt", "Tierbedarf", "Sonstiges"]
OG, FL, MI, BR, GE, SU, TK, VO, DR, TI, SO = GROUPS

KEYWORDS = [  # Reihenfolge = Priorität
    (VO, r"grundsauce|sauce zu braten|bratensauce|bratensoße|antipasti|balsamico|aceto\b|backpulver|pflanzenöl|rapsöl|speiseöl|sonnenblumenöl"),
    (TI, r"hundefutter|katzenfutter|katzen|hunde|tiernahrung|tierfutter|whiskas|pedigree|sheba|felix|vogelfutter|wildvogel|nager|tierbedarf|katzenstreu"),
    (DR, r"shampoo|duschgel|dusche|zahnpasta|zahnbürste|zahncreme|mundspül|waschmittel|spülmittel|weichspüler|toilettenpapier|küchenrolle|taschentuch|windel|deo\b|deodorant|handcreme|gesichtscreme|körperlotion|seife|rasier|tampon|damenbinde|reiniger|müllbeutel|müllsäcke|spülmaschinen|geschirrspül|haarspray|haarfarbe|haarkur|pflegespül|lippen|kosmetik|sonnencreme|feuchttücher|alufolie|frischhaltefolie|backpapier|gefrierbeutel|haushaltsreiniger|wc-|entkalker|badreiniger"),
    (GE, r"wasser\b|mineralwasser|saft\b|säfte|limo|(?<!cho)cola|fanta|sprite|schorle|biere?\b|pils|radler|weizen\b|wein\b|rotwein|weißwein|rosé|sekt\b|prosecco|champagner|vodka|wodka|whisk|gin\b|rum\b|likör|spirituos|korn\b|brandy|cognac|aperol|glühwein|kaffee|espresso|cappuccino|\btee\b|teebeutel|energy|getränk|drink\b|smoothie|nektar|eistee|iced tea|kakaogetränk|tonic|ginger|malz|kapseln|pads"),
    (FL, r"muschel|fleisch|hack\b|hackfleisch|schnitzel|steak|wurst\b|würstchen|bratwurst|schinken|salami|speck\b|hähnchen|hühnchen|huhn|pute|geflügel|lachs|fisch|thunfisch|garnele|filet|rind|schwein|gulasch|kotelett|aufschnitt|leberwurst|mett\b|brät|keule|schenkel|wiener|bockwurst|frikadelle|gyros|rouladen|braten\b|rippchen|nackensteak|forelle|hering|matjes|krabben"),
    (MI, r"zottarella|milch|joghurt|jogurt|quark|käse|butter\b|sahne|\beier\b|\bei\b|mozzarella|gouda|edamer|frischkäse|schmand|margarine|skyr|kefir|buttermilch|camembert|parmesan|feta|halloumi|schlagsahne|crème fraîche|creme fraiche|bergkäse|emmentaler|rahm|ghee|harzer"),
    (BR, r"\bbrot\b|brötchen|toast\b|croissant|baguette|brezel|laugen|vollkornbrot|knäcke|ciabatta|fladenbrot|brioche|backwaren|aufbackbrötchen|zopf"),
    (TK, r"tiefkühl|\btk\b|pizza|pommes|fischstäbchen|lasagne|nuggets|eiscreme|speiseeis|\beis\b|crepes|baguette-|backofen|mikrowelle|fertiggericht|knödel|kroketten|rösti|schlemmer|tiefgekühlt|tiefgefroren|gnocchi"),
    (SU, r"schokolade|schoko|praline|keks|gummibär|fruchtgummi|bonbon|chips\b|riegel|erdnuss|nüsse|nuss\b|knabber|lebkuchen|stollen|gebäck|kuchen|weihnachtsmann|nikolaus|popcorn|cracker|salzgebäck|marzipan|dragee|waffel|spekulatius|süßigkeit|pudding|lakritz|tafel|dominosteine|printen|christstollen|tortilla|snack|kaugummi|nougat|konfekt|toffee|müsliriegel|trockenfrüchte|mandel|studentenfutter"),
    (VO, r"nudel|spaghetti|penne|pasta\b|reis\b|mehl\b|zucker|salz\b|\böl\b|olivenöl|essig|ketchup|senf\b|mayo|soße|sauce|konserve|dose\b|bohnen|linsen|mais\b|müsli|cornflakes|haferflocken|marmelade|konfitüre|honig|nutella|aufstrich|suppe|gewürz|pesto|passata|brühe|backmischung|couscous|püree|sauerkraut|ravioli|eintopf|erbsen|kichererbsen|tomatenmark|hefe\b|backpulver|puddingpulver|sirup|gelee|kompott|mus\b|mark\b|cerealien|porridge|vorrat|thunfisch in|sardinen|hering in|oliven|kapern|tahini|sojasauce"),
    (OG, r"apfel|äpfel|birne|banane|orange|mandarine|clementine|zitrone|limette|traube|beere|tomate|gurke|paprika|salat\b|kartoffel|zwiebel|karotte|möhre|brokkoli|blumenkohl|kohl\b|pilz|champignon|avocado|ananas|mango|kiwi|spargel|lauch|knoblauch|ingwer|radieschen|rucola|spinat|zucchini|aubergine|kürbis|obst|gemüse|melone|nektarine|pfirsich|pflaume|kräuter|petersilie|basilikum|sellerie|fenchel|rosenkohl|rote bete|kohlrabi|mais-|feldsalat|datteln|granatapfel|physalis|maronen|grapefruit|pomelo|trauben"),
]
KEYWORDS = [(g, re.compile(p)) for g, p in KEYWORDS]
# Rubrik des Händlers (Teilstring, klein) -> Gruppe; nur wenn die Stichwörter nichts ergeben
CAT_FALLBACK = [
    ("obst", OG), ("gemüse", OG), ("fleisch", FL), ("fisch", FL), ("wurst", FL), ("molkerei", MI), ("milch", MI), ("käse", MI),
    ("brot", BR), ("getränk", GE), ("spirituosen", GE), ("alkohol", GE), ("tiefkühl", TK), ("gekühlte", TK), ("fertiggericht", TK),
    ("eis, kuchen", SU), ("knabber", SU), ("naschen", SU), ("snacks", SU), ("süß", SU), ("kaffee, tee", SU),
    ("konserve", VO), ("haltbare", VO), ("grundnahrung", VO), ("vorräte", VO), ("feinkost", VO),
    ("tiernahrung", TI), ("tierbedarf", TI), ("drogerie", DR), ("kosmetik", DR), ("haushalt", DR), ("baby", DR),
]
# Rubriken, bei denen die Händlerzuordnung eindeutig ist und Vorrang vor Stichwörtern hat
CAT_STRICT = {"obst & gemüse": OG, "obst, gemüse, pflanzen": OG, "fleisch & wurst": FL, "fleisch, geflügel, wurst": FL,
              "molkerei & käse": MI, "molkereiprodukte, fette": MI, "tiefkühl": TK, "tiefkühlkost": TK, "knabbern & naschen": SU,
              "tiernahrung": TI, "drogerie": DR, "milchprodukte": MI, "fisch": FL}


def classify(name, desc, storecat):
    sc = (storecat or "").lower().strip()
    if sc in CAT_STRICT:
        g = CAT_STRICT[sc]
        # Pflanzen & Blumen aus „Obst, Gemüse, Pflanzen“ nicht als Gemüse führen
        if g == OG and re.search(r"stern|orchid|tanne|blume|strauß|pflanze|topf|kranz|gesteck|tulpe|amaryllis|weihnachtsbaum", (name or "").lower()):
            return SO
        return g
    text = f"{name or ''} {desc or ''}".lower()
    for g, rx in KEYWORDS:
        if rx.search(text):
            return g
    for key, g in CAT_FALLBACK:
        if key in sc:
            return g
    return SO


# ---------------------------------------------------------------------------------------------------------------
# Zusammenbau
# ---------------------------------------------------------------------------------------------------------------
def run_child(script, extra, timeout=1500):
    """Startet ein Teil-Skript, das --out <Datei> schreibt, und liest dessen JSON."""
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="kl-", suffix=".json")
    os.close(fd)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, script), "--out", tmp] + extra,
                           capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout).strip() else f"Exit {r.returncode}")
        with open(tmp, encoding="utf-8") as f:
            return json.load(f)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def load_prev(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def date_range(items, a="validFrom", b="validTo"):
    fs = sorted(x[a] for x in items if x.get(a))
    ts = sorted(x[b] for x in items if x.get(b))
    return (fs[0] if fs else ""), (ts[-1] if ts else "")


def prev_offers(prev, sid):
    return list(prev.get("products", [])) if sid == "kaufland" else list((prev.get("others") or {}).get(sid, []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "kaufland-preise.json"))
    ap.add_argument("--html", help="Kaufland: statt Abruf eine gespeicherte Seite einlesen (Test)")
    ap.add_argument("--only", help="nur diese Märkte aktualisieren (Komma-getrennt), z. B. edeka")
    ap.add_argument("--no-regular", action="store_true", help="Normalpreise (Open Prices) nicht neu abrufen")
    a = ap.parse_args()
    now = datetime.now(ZoneInfo("Europe/Berlin")).replace(microsecond=0).isoformat()
    prev = load_prev(a.out)
    prev_stores = prev.get("stores", {})
    only = set(x.strip() for x in a.only.split(",")) if a.only else None
    stores_cfg = CONFIG["stores"]
    offers, st, regular, reg_info, log, ok_any = {}, {}, {}, {}, [], False
    kl_meta = {"region": prev.get("region", ""), "weeks": prev.get("weeks", {}),
               "checkedAt": prev.get("checkedAt", ""), "checkedDate": prev.get("checkedDate", "")}

    for sid, cfg in stores_cfg.items():
        info = {"name": cfg["name"], "color": cfg.get("color", "#888")}
        if cfg.get("note"):
            info["note"] = cfg["note"]
        if "wishMarket" in cfg:
            info["wishMarket"] = cfg["wishMarket"]
        if cfg.get("b2b"):
            info["b2b"] = True
        want = (only is None or sid in only)
        prev_info = prev_stores.get(sid, {})
        if not (cfg.get("builtin") or cfg.get("script")):
            offers[sid] = []
            info.update(status="no-offers", offerCount=0)
            st[sid] = info
            continue
        if not want:
            offers[sid] = prev_offers(prev, sid)
            info.update({k: prev_info.get(k) for k in ("status", "checkedAt", "markets", "region", "validFrom", "validTo", "error", "offerCount") if k in prev_info})
            st[sid] = info
            continue
        try:
            if cfg.get("builtin") == "kaufland":
                if a.html:
                    props = extract_ssr(open(a.html, encoding="utf-8").read())
                    products, region, weeks = kaufland_build(props, now)
                    res = {"checkedAt": now, "offers": products, "region": region, "weeks": weeks}
                else:
                    res = kaufland_run()
            else:
                extra = ["--markets", ",".join(cfg["markets"])] if cfg.get("markets") else []
                res = run_child(cfg["script"], extra)
            lst = res["offers"]
            if len(lst) < CONFIG["min_offers"].get(sid, 1):
                raise RuntimeError(f"nur {len(lst)} Angebote (< {CONFIG['min_offers'].get(sid, 1)}), Daten unplausibel")
            for o in lst:
                o["cat"] = classify(o.get("name"), o.get("desc") or o.get("unit"), o.get("cat"))
            offers[sid] = lst
            vf, vt = date_range(lst)
            info.update(status="ok", checkedAt=res["checkedAt"], offerCount=len(lst), validFrom=vf, validTo=vt)
            if sid == "kaufland":
                kl_meta.update(region=(res["region"] + " (Standard-Filiale der Website)") if res["region"] else "Standard-Filiale der Website",
                               weeks=res["weeks"], checkedAt=res["checkedAt"], checkedDate=res["checkedAt"][:10])
                info["region"] = kl_meta["region"]
            if res.get("markets"):
                info["markets"] = res["markets"]
            if res.get("regular") is not None:
                regular.setdefault(sid, {})["official"] = (res["regular"], res["checkedAt"], res.get("regularInfo", {}), res.get("regularSource", ""))
            elif res.get("regularError"):
                log.append(f"WARNUNG {cfg['name']}: Normalpreise (Sortiment) nicht erneuert: {res['regularError']}")
            ok_any = True
            log.append(f"OK    {cfg['name']}: {len(lst)} Angebote, gültig {vf} … {vt}")
        except Exception as e:
            offers[sid] = prev_offers(prev, sid)
            info.update(status="stale", error=str(e)[:300], offerCount=len(offers[sid]),
                        checkedAt=prev_info.get("checkedAt") or prev.get("checkedAt", ""))
            for k in ("markets", "validFrom", "validTo", "region"):
                if k in prev_info:
                    info[k] = prev_info[k]
            log.append(f"FEHLER {cfg['name']}: {e} -> {len(offers[sid])} Angebote vom {info['checkedAt'][:10] or '?'} behalten")
        st[sid] = info

    # --- Normalpreise: offiziell (falls ein Markt-Skript "regular" liefert) + Community (Open Prices) ------------------------
    prev_reg = prev.get("regular") or {}
    prev_ri = prev.get("regularInfo") or {}
    for sid, cfg in stores_cfg.items():
        items, ri = [], {}
        # 1) offizielle Normalpreise des Händlers
        off = regular.get(sid, {}).get("official")
        if off:
            for r in off[0]:
                r["src"] = "official"
                r["date"] = off[1][:10]
                r["cat"] = classify(r["name"], r.get("qty") or "", r.get("cat"))
            items += off[0]
            ri["official"] = {"count": len(off[0]), "checkedAt": off[1], "source": off[3], **off[2]}
        else:
            keep = [r for r in prev_reg.get(sid, []) if r.get("src") == "official"]
            if keep:
                items += keep
                ri["official"] = prev_ri.get(sid, {}).get("official", {"count": len(keep)})
                ri["official"]["stale"] = True
        # 2) Community-Preise
        chain = cfg.get("openprices")
        got = False
        if chain and not a.no_regular and (only is None or sid in only):
            try:
                op = run_child("update-openprices.py", ["--chain", chain])
                for r in op["items"]:
                    r["src"] = "community"
                    r["cat"] = classify(r["name"], r.get("qty"), "")
                items += op["items"]
                ri["community"] = {"count": op["count"], "checkedAt": op["checkedAt"], "oldest": op["oldest"], "newest": op["newest"],
                                   "marketsInData": op["stores"], "apiRecords": op["apiRecords"], "source": op["source"]}
                got = True
                ok_any = True
                log.append(f"OK    {cfg['name']} Normalpreise (Community): {op['count']} aus {op['apiRecords']} Datensätzen, {op['stores']} Märkte, {op['oldest']} … {op['newest']}")
            except Exception as e:
                log.append(f"FEHLER {cfg['name']} Normalpreise (Community): {e}")
        if chain and not got:
            keep = [r for r in prev_reg.get(sid, []) if r.get("src") == "community"]
            if keep:
                items += keep
                ri["community"] = dict(prev_ri.get(sid, {}).get("community", {"count": len(keep)}), stale=True)
        if items:
            regular[sid] = items
            reg_info[sid] = ri
        else:
            regular.pop(sid, None)
    for sid in list(regular):
        if isinstance(regular[sid], dict):  # offizielle Normalpreise ohne Folgeliste (sollte nicht vorkommen)
            regular.pop(sid)

    if not ok_any:
        sys.exit("Abbruch: kein Markt konnte aktualisiert werden; " + a.out + " bleibt unverändert.\n" + "\n".join(log))
    products = offers.get("kaufland", [])
    data = {
        "format": 2,
        "source": URL,
        "sourceNote": "Öffentliche Seiten von Kaufland und EDEKA (Angebote) sowie Open Prices (Community-Normalpreise). Angebotspreise sind keine Regalpreise.",
        "region": kl_meta["region"],
        "checkedAt": kl_meta["checkedAt"],
        "checkedDate": kl_meta["checkedDate"],
        "generatedAt": now,
        "weeks": kl_meta["weeks"],
        "count": len(products),
        "withEan": sum(1 for p in products if p.get("ean")),
        "products": products,
        "groups": GROUPS,
        "stores": st,
        "others": {sid: lst for sid, lst in offers.items() if sid != "kaufland" and lst},
        "regular": regular,
        "regularInfo": reg_info,
    }
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, a.out)
    print(f"Geschrieben: {a.out}  ({os.path.getsize(a.out)//1024} KB, Stand {now})")
    for l in log:
        print("  " + l)
    for sid, r in regular.items():
        c = sum(1 for x in r if x.get("src") == "community")
        print(f"  Normalpreise {stores_cfg[sid]['name']}: {len(r)} (Community {c}, offiziell {len(r)-c})")


if __name__ == "__main__":
    main()
