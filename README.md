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
| ALDI Nord | `aldi-nord.de/angebote.html` + `angebote-vorschau.html` | `aldi-nord.de/sortiment/…` (Händler-Website) + Community |

Community-Normalpreise: [Open Prices](https://prices.openfoodfacts.org) (Open Food Facts, ODbL) – Preise aus Kassenzetteln/Preisschildern in ganz Deutschland, jeweils mit Datum; keine offiziellen Händlerpreise.

Aktualisieren: `python3 update-kaufland.py` (Einstiegspunkt; ruft `update-edeka.py`, `update-aldi.py`, `update-openprices.py` auf; scheitert ein Markt, bleiben dessen letzte Daten erhalten).
Markt-IDs stehen oben in `update-kaufland.py` (`CONFIG`). Danach committen und pushen. Web-App und Android-App laden die Datei von hier.
