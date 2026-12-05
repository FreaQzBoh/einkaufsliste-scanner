# Einkaufsliste · Scanner · Vorrat

Einkaufsliste mit Preisen, Barcode-Scanner und Lebensmittelvorrat (Deutsch). Daten bleiben nur auf dem Gerät.

- **Web/PWA:** https://freaqzboh.github.io/einkaufsliste-scanner/ – im Browser „Zum Startbildschirm hinzufügen“.
- **Android-App (APK):** unter *Releases* (`Einkaufsliste.apk`).

## Kaufland-Preise
`kaufland-preise.json` ist ein Wochen-Snapshot der öffentlichen Angebotsseite
<https://filiale.kaufland.de/angebote/uebersicht.html> (nur Angebotspreise, Standard-Filiale der Website).
Aktualisieren: `python3 update-kaufland.py`, danach committen und pushen. Web-App und Android-App laden die Datei von hier.
