# IKEA Availability für Home Assistant

[![hacs](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/nicolaimainiero/ikea-availability-ha/actions/workflows/validate.yaml/badge.svg)](https://github.com/nicolaimainiero/ikea-availability-ha/actions/workflows/validate.yaml)

Integration und Lovelace-Card, die den Bestand von IKEA-Produkten in frei wählbaren Einrichtungshäusern
anzeigt: als Tabelle mit Produktbild, Name, Artikelnummer und farbigem Bestands-Badge.

```
Produkt                         │ Berlin-Lichtenberg │ Tempelhof │ Vösendorf
[Bild] BILLY  Bücherregal …      │      ● 12          │   ● 3     │   ● 12
[Bild] KALLAX Regal …            │      ● 3           │   ● 0     │   ● 3
                                 │                    │ ab 18.12. │
```

- **Integration** (`custom_components/ikea_availability`): fragt IKEA regelmäßig ab und legt pro Produkt
  und Einrichtungshaus einen Sensor an (Zustand = Stückzahl). Einrichtung komplett über die Oberfläche.
- **Card** (`custom:ikea-availability-card`): wird von der Integration mitgeliefert und automatisch
  geladen. Sie liest nur die Sensoren, es braucht also keinen zusätzlichen Server, keinen Port und keine Ressource.

Die Abfragelogik ist ein Python-Port von
[ikea-availability-checker](https://github.com/ephigenia/ikea-availability-checker).

---

## Installation

### Über HACS (empfohlen)

1. **HACS → ⋮ → Benutzerdefinierte Repositories**
   - Repository: `https://github.com/nicolaimainiero/ikea-availability-ha`
   - Typ: **Integration**
2. *IKEA Availability* in HACS suchen, herunterladen.
3. Home Assistant neu starten.

### Manuell

Den Ordner `custom_components/ikea_availability` nach `/config/custom_components/` kopieren und Home Assistant
neu starten.

---

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → IKEA Availability**

| Feld | Bedeutung |
|---|---|
| Einrichtungshäuser | Auswahl aus allen IKEA-Häusern weltweit (Suche nach Stadt). Die Reihenfolge bestimmt die Spaltenreihenfolge der Card |
| Artikelnummern | Eine pro Feld, z. B. `002.638.50` (steht auf der Produktseite bei ikea.com). Punkte sind erlaubt |
| Abfrageintervall | Minuten zwischen zwei Abfragen (Standard 15, min. 5) |
| Name, Bild und Preis laden | Aus der öffentlichen Suche von ikea.com, im Land des ersten gewählten Hauses |

Später ändern: **IKEA Availability → Konfigurieren**. Entfernte Produkte und Häuser verschwinden mitsamt ihren
Sensoren. Mehrere Einträge (z. B. „Wohnzimmer“ und „Küche“) sind möglich.

### Sensoren

Pro Produkt entsteht ein Gerät (*IKEA BILLY*) mit je einem Sensor pro Haus, z. B. `sensor.ikea_billy_berlin_lichtenberg`.

| | |
|---|---|
| Zustand | Stückzahl im Haus |
| `probability` | `HIGH_IN_STOCK`, `LOW_IN_STOCK` oder `OUT_OF_STOCK` |
| `restock_date` | Voraussichtlich wieder verfügbar ab |
| `in_range` | Im Sortiment dieses Hauses |
| `home_delivery_in_range` | Lieferung möglich |
| `updated_at` | Stand der IKEA-Daten |
| `product_name`, `product_type`, `product_price`, `product_url`, `entity_picture` | Produktdetails |
| `product_id`, `store_id`, `store_name`, `country` | Zuordnung |

Damit gehen auch Automationen, z. B.:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.ikea_kallax_berlin_tempelhof
    above: 0
actions:
  - action: notify.mobile_app_handy
    data:
      message: "KALLAX ist in Tempelhof wieder da ({{ trigger.to_state.state }} Stück)."
```

---

## Card

Die Card ist nach der Installation sofort im Card-Picker verfügbar (*IKEA Availability Card*).
Ohne weitere Angaben zeigt sie alle Produkte und Häuser der Integration:

```yaml
type: custom:ikea-availability-card
```

Reihenfolge, Auswahl und Namen lassen sich in der Card festlegen:

```yaml
type: custom:ikea-availability-card
title: IKEA Verfügbarkeit
stores:
  - "324"
  - id: "421"
    name: Tempelhof          # eigener Spaltenname
products:
  - "002.638.50"             # BILLY
  - "20275814"               # KALLAX
  - id: "70275813"
    name: POÄNG Wohnzimmer   # überschreibt den Namen aus der Integration
show_price: true
```

| Option | Standard | Beschreibung |
|---|---|---|
| `products` | alle | Liste von Artikelnummern oder Objekten `{id, name, type, image, url, price}`. Reihenfolge = Zeilenreihenfolge |
| `stores` | alle | Liste von buCodes oder Objekten `{id, name}`. Reihenfolge = Spaltenreihenfolge |
| `title` | „IKEA Verfügbarkeit“ | Überschrift. `""` blendet sie aus |
| `show_image` | `true` | Produktbild anzeigen |
| `image_size` | `56` | Bildgröße in Pixeln |
| `show_type` | `true` | Produkttyp anzeigen (z. B. „Bücherregal“) |
| `show_article_number` | `true` | Artikelnummer anzeigen |
| `show_price` | `false` | Preis anzeigen |
| `show_stock_count` | `true` | Stückzahl im Badge anzeigen (sonst nur Farbpunkt) |
| `show_restock` | `true` | „Wieder ab …“ bei ausverkauften Artikeln |
| `show_updated` | `true` | Fußzeile mit Zeitstempel und Aktualisieren-Button |
| `language` | HA-Sprache | `de` oder `en` |

Produkte und Häuser, die in der Card stehen, aber nicht in der Integration eingerichtet sind, erscheinen als `?`.

| Anzeige | Bedeutung |
|---|---|
| 🟢 Zahl | Auf Lager |
| 🟠 Zahl | Geringer Bestand |
| 🔴 0 | Nicht auf Lager, ggf. mit „Wieder ab TT.MM.“ |
| — | Nicht im Sortiment dieses Hauses |
| ? | Keine Daten |

Ein Klick auf Bild oder Name öffnet die Produktseite bei IKEA, ein Klick auf ein Badge den Sensor-Dialog
mit Verlauf. Der Aktualisieren-Button stößt eine sofortige Abfrage an.

Datum und Uhrzeit („Aktualisiert: …“, „Wieder ab …“) folgen den Profileinstellungen des angemeldeten
Benutzers (Sprache, Datums- und Zeitformat, Zeitzone lokal/Server).

---

## Hinweise

- Die IKEA-Schnittstellen sind nicht offiziell. Ändert IKEA sie, muss `api.py` angepasst werden.
- Pro Land und Produkt wird eine Anfrage an IKEA gestellt; mehrere Häuser im selben Land kosten nichts extra.
- Die Store-Liste (`stores.json`) stammt aus ikea-availability-checker (MIT-Lizenz, siehe `NOTICE.md`).
- Dieses Projekt steht in keiner Verbindung zu IKEA.

### Umstieg von Version 1 (Add-on)

1. Add-on *IKEA Availability API* deinstallieren, ggf. den `rest:`-Sensor aus `configuration.yaml` entfernen.
2. Die alte Ressource `/local/ikea-availability-card.js` unter **Dashboards → Ressourcen** löschen.
3. Integration wie oben einrichten. In bestehenden Cards `api_url`, `entity` und `refresh_interval` entfernen.
   `products`, `stores` und alle `show_*`-Optionen funktionieren weiter.

## Entwicklung

```bash
scripts/install_test_deps.sh   # inkl. passendem home-assistant-frontend
pytest
```

Release: Version in `custom_components/ikea_availability/manifest.json` und `const.py` erhöhen und auf
GitHub ein Release mit dem Tag `vX.Y.Z` erstellen. HACS bietet das Update dann automatisch an.
