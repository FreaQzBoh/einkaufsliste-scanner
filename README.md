# Einkaufsliste · Scanner · Vorrat

Einkaufsliste mit Preisen, Barcode-Scanner, Lebensmittelvorrat und Preisübersicht (Deutsch). Daten bleiben nur auf dem Gerät.

- **Web/PWA:** https://freaqzboh.github.io/einkaufsliste-scanner/ – im Browser „Zum Startbildschirm hinzufügen“.
- **Android-App (APK):** unter *Releases* (`Einkaufsliste.apk`, immer die neueste: `/releases/latest/download/Einkaufsliste.apk`).

## Preise (Tab „Preise“)
`kaufland-preise.json` ist ein Wochen-Snapshot aus **öffentlichen Seiten** (kein Login, keine private API, keine Umgehung von Sperren):

| Markt | Angebote | Normalpreise |
|---|---|---|
| Kaufland | `filiale.kaufland.de/angebote/uebersicht.html` (Standard-Filiale der Website) | Community (Open Prices) |
| EDEKA | `edeka.de/maerkte/<ID>/angebote/` – EDEKA Frericks (070305) und EDEKA Elskamp (070562), Bocholt | Community (Open Prices) |
| ALDI SÜD | keine – `aldi-sued.de` sperrt automatische Abrufe (Access Denied), wird nicht umgangen | nur Community (Open Prices) |
| Netto | keine – `netto-online.de` sperrt automatische Abrufe, `netto.de` zeigt Angebote nur als Prospektbilder | nur Community (Open Prices) |
| Handelshof (Bocholt, Dingdener Str. 203) | `handelshof.de/angebote/bocholt` – „Top-Artikel“ der Woche (Gültigkeit aus der Kalenderwoche im Bildtitel, Mo–Sa) | `handelshof.de/angebote/bocholt` – nur die „Dauerniedrigpreise“ der Seite; Open Prices hat keine Handelshof-Märkte |

**Handelshof ist ein Großhandel** (nur für Gewerbekunden mit Einkaufsausweis). Die Seite nennt nicht, ob die Preise netto (ohne MwSt) oder brutto sind; sie werden unverändert übernommen, in der App gekennzeichnet und nie als automatischer Preisvorschlag mit Supermarktpreisen verglichen.

Community-Normalpreise: [Open Prices](https://prices.openfoodfacts.org) (Open Food Facts, ODbL) – Preise aus Kassenzetteln/Preisschildern in ganz Deutschland, jeweils mit Datum; keine offiziellen Händlerpreise.

Aktualisieren: `python3 update-kaufland.py` (Einstiegspunkt; ruft `update-edeka.py`, `update-handelshof.py`, `update-openprices.py` auf; scheitert ein Markt, bleiben dessen letzte Daten erhalten).
Markt-IDs stehen oben in `update-kaufland.py` (`CONFIG`). Danach committen und pushen. Web-App und Android-App laden die Datei von hier.
