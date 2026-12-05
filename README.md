# Einkaufsliste · Scanner · Vorrat

Statische Web-App (`index.html`) – Einkaufsliste mit Preisen, Barcode-Scanner, Lebensmittelvorrat.
Daten liegen nur im Browser des Nutzers.

## Kaufland-Preise
`kaufland-preise.json` ist ein Wochen-Snapshot der öffentlichen Angebotsseite
<https://filiale.kaufland.de/angebote/uebersicht.html> (nur Angebotspreise, Standard-Filiale der Website).
Aktualisieren: `python3 update-kaufland.py`, danach committen und pushen.
