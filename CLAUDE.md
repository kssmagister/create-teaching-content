# CLAUDE.md – Projektkontext create-teaching-content

## Was ist dieses Projekt?

Ein lokales/serverseitiges System, das aus gesammelten Quellen **druckfertige
Unterrichtseinheiten** als PDF erzeugt. Prinzip („File Contract"): Ein LLM
erzeugt nur die *Struktur* (`editorial.json`), deterministischer Code rendert
daraus mit **Typst** ein durchpaginiertes PDF.

```
sources/ (Rohmaterial)  →  [LLM: editorial.json]  →  build.py  →  Typst  →  PDF
                            (Struktur/Didaktik)       (deterministisch)
```

**GitHub:** `git@github.com:kssmagister/create-teaching-content` (privat).
Entwicklung läuft auf dem **Ubuntu-Server** (Docker nativ). Server = Quelle der
Wahrheit; andere Kopien nur via `git pull` nachziehen.

---

## Tech-Stack

- **Python 3.12** (Steuerung, Markdown→Typst-Konverter, Schema-Validierung)
- **Typst** (Satz/Rendering, ein Binary; Fonts in `assets/fonts/` gebündelt)
- **FastAPI + uvicorn** (Web-Schicht: Units/Dateien verwalten, Build, PDF)
- **Docker** (`Dockerfile` + `docker-compose.yml`), Single-User hinter Tailscale
- Keine JS-Build-Kette; die UI ist eine statische Seite mit Vanilla-JS.

---

## Verzeichnisstruktur

```
create-teaching-content/
├── build.py                 ← CLI: editorial.json → PDF (validieren, Bilder, Typst)
├── agent.py                 ← CLI: sources/ → editorial.json (Claude-API, gestuft)
├── ingest.py                ← CLI: sources/* → Markdown (Docling, OCR); eigenes Image
├── export.py                ← CLI: editorial.json → DOCX/EPUB/ODT (Pandoc, im Haupt-Container)
├── check.py                 ← CLI: Rauchtest – baut Units, prüft PDF-Text gegen editorial.json
├── tests/fixtures/vollstaendig/ ← Test-Unit mit allen Blocktypen (für check.py)
├── schema/editorial.schema.json  ← Schema v2 (Reader-Modell), versioniert
├── src/
│   ├── markup.py            ← Markdown→Typst (Escaping via Konvertierung, KEIN Sanitizer)
│   ├── schaubild.py         ← Schaubild: Strukturprüfung + Textfassung (Alt-Text, Export)
│   └── validate.py          ← jsonschema-Validierung (optional)
├── templates/theme.typ      ← Layout: Cover, Rubriken, Callouts, Abbildung/Tabelle,
│                               Quellenkasten, AFB-Aufgabenbox, Glossar, Bibliografie
├── prompts/                 ← editorial.md (Editorial-Agent), worksheet.md, cover.md
├── assets/fonts/            ← Newsreader/Spectral/Libre Franklin (SIL OFL) + Lizenzen
├── assets/typst-packages/   ← gebündelte @preview-Pakete (fletcher, cetz, oxifmt)
├── server/
│   ├── app.py               ← FastAPI: /api/units, upload, editorial, build, pdf
│   └── static/index.html    ← Tablet-taugliche Oberfläche
├── units/<unit>/
│   ├── editorial.json       ← generierter Content (Schema v2)
│   ├── sources/             ← Rohmaterial (LLM-Input, wird NICHT gerendert)
│   ├── sources/_originals/  ← von ingest.py archivierte Rohdateien (PDF/DOCX/…)
│   ├── images/              ← Abbildungen (im JSON per Dateiname referenziert)
│   └── out/                 ← generiert (main-*.typ, *.pdf); gitignored
├── Dockerfile · docker-compose.yml · .env.example  ← Haupt-Container (schlank)
├── Dockerfile.ingest · requirements-ingest.txt      ← separates Docling-Image
└── README.md · PRD.md
```

---

## Schema v2 (Reader-Modell)

`editorial.json` mit `schema_version` `"2.0"`, deutsche ASCII-Keys. Felder:

- `meta` (titel, fach, stufe, dauer?, haupttext_titel?, titelseite?{bild?, kicker?, zeilen[]?, autor?, klasse?, email?})
  (`haupttext_titel` = eigene Rubrik-Überschrift statt „Haupttext"; bleibt wie
  die Titelseite beim erneuten Generieren erhalten)
  (agent.py: LLM liefert `cover_zeilen` → `titelseite.zeilen`; von Hand gesetzte
  Titelseiten-Felder bleiben beim erneuten Generieren erhalten)
- `lernziele` (kognitiv[], fertigkeiten[]?, metakognitiv[]?)
- `lernziele_schueler[]?` – 5–7 Ziele in einfacher Sprache (Du-Form, ergänzen
  „Nach dieser Einheit kannst du …"); eigener Kasten im Lernziele-Layout,
  in der Teile-Auswahl abwählbar; agent.py erzeugt sie in Stufe D (nach dem Haupttext)
- `lehrerhinweis?` (text, kernpunkte[]?) – nur in der Lehrerversion
- `evidenzbasis?` (prinzipien[]?, studien[]{studie, prinzip, effektstaerke?, anwendung?, **geprueft**})
- `vorwissen?` (text) · `einleitung?` (text)
- `haupttext[]` – geordnete Blöcke, `typ`: `text` | `quelle` | `figur` | `tabelle` | `zeitleiste` | `schaubild`
  (`figur` mit `alt` = Alternativtext; fehlt er, dient die Beschriftung als Ersatz)
  (`zeitleiste`: eintraege[]{datum, jahr?, ereignis, beleg?, beleg_gefunden?};
  `beleg` = wörtliches Quellenzitat, `agent.py` prüft es mechanisch gegen
  `sources/` und setzt `beleg_gefunden`; Belege nur in der Lehrerversion,
  nicht gefundene mit ⚠; `build.py` warnt bei unsortierten `jahr`-Werten)
  (`schaubild`: knoten[]{id, text, zeile, spalte, stil?} im Raster + kanten[]{von, nach,
  text?, art?, gestrichelt?, biegung?}; Rendering mit fletcher, Alt-Text automatisch
  aus der Struktur; `src/schaubild.py` prüft tote Kanten, doppelte Positionen und
  gerade Kanten, die durch andere Knoten laufen)
- `verstaendnisfragen[]?` (ohne AFB/Lösung)
- `aufgaben[]?` ({afb: 1|2|3, text, loesung?})
- `glossar[]?` ({begriff, definition}) · `bibliografie[]?` · `schlagwoerter[]?`

**Dramaturgie im PDF:** Cover → Überblick (Lernziele + Lernziele für Schüler + Inhaltsverzeichnis) →
[Lehrerhinweise] → Vorwissen → Einleitung → Haupttext → Verständnisfragen →
Aufgaben → Glossar → [Lösungen] → Bibliografie + Bild-/Tabellenverzeichnis.

---

## Bauen & Betreiben

```bash
# CLI
python build.py units/<unit> [--variant teacher|student] [--solutions] [--open] [--no-compile]

# Web-Schicht lokal
uvicorn server.app:app --reload            # http://127.0.0.1:8000

# Container (Server)
docker compose up -d --build               # http://<server-im-tailnet>:8000

# Ingestion (separates, schweres Docling-Image; nicht Teil von "up")
docker compose --profile ingest run --rm ingest python ingest.py units/<unit> [--force]

# Export (Pandoc, im Haupt-Container)
python export.py units/<unit> [--format docx|epub|odt] [--variant teacher|student] [--solutions] [--open]

# Rauchtest (nach Änderungen an build.py/theme.typ/src/): alle Units + Test-Fixture
docker exec ctc python check.py [units/<unit> ...]
```

`--variant` (Lehrer/Schüler) und `--solutions` (Lösungs-Anhang) sind frei
kombinierbar; der Dateiname kodiert die Variante (z. B. `…-teacher-loesung.pdf`).
`--ohne lernziele,glossar,…` (build.py **und** export.py) lässt Teile weg;
Schlüssel in `src/teile.py`, Dateiname erhält dann `-auswahl`. Im UI:
Ausgabe → „Inhalt" (Auswahl pro Unit im localStorage gemerkt).

**UI-Editor:** Reiter „Inhalt" hat einen Formularmodus (Standard) und einen
JSON-Modus. Das Formular schreibt bei jeder Eingabe bereinigtes, formatiertes
JSON (leere optionale Felder weg, Schlüssel in Dramaturgie-Reihenfolge) in
den versteckten Editor; gespeichert wird wie bisher per PUT. Neue
Blocktypen/Felder brauchen daher auch eine Darstellung in `renderForm()`
(`server/static/index.html`); unbekannte Blocktypen erscheinen als JSON-Feld.

---

## Konventionen

- **Sichtbare Texte** (UI, PDF, Fehlermeldungen): echte Umlaute (ä, ö, ü, ß).
- **Code-Interna** (Variablen, Keys, Kommentare): ASCII (ae, oe, ue).
- **Commit-Messages auf Deutsch**, mit echten Umlauten.
- Typst-Fonts immer via `--font-path assets/fonts`, Pakete via
  `--package-cache-path assets/typst-packages` (macht build.py automatisch; kein
  Download zur Laufzeit). Neue Pakete dort ablegen, siehe README im Ordner.
- **Barrierefreiheit:** build.py kompiliert mit `--pdf-standard ua-1` (PDF/UA-1).
  Typst bricht ab bei fehlendem Alt-Text oder übersprungenen Überschriften-Ebenen.
  Hierarchie: Ebene 1 = Rubrik (`#rubrik`, nummeriert) bzw. `#abschnitt`
  (unnummeriert: Inhalt, Lehrerhinweise, Bibliografie, Verzeichnisse);
  Markdown-Überschriften normalisiert `markup.py` relativ auf Ebene 2+.
  Notausgang: `build.py --no-pdfua`.
- **Neuer Blocktyp/neues Feld:** Schema, `agent.py`, `build.py`/`theme.typ`,
  `export.py`, das Formular in `server/static/index.html` (`renderForm()`)
  **und** `check.py` (`erwartungen()`) anpassen und die Test-Unit
  `tests/fixtures/vollstaendig` ergänzen; danach `check.py` laufen lassen.

---

## Wichtige Fakten / Fallstricke

- **Kein Escaping-Problem via `json()`:** Per Typst `json()` eingelesene Strings
  sind Textinhalt → Sonderzeichen (`_ * # < >`) erscheinen literal, kein Crash.
  Für Markdown-*Formatierung* konvertiert `markup.py` sauber nach Typst
  (konvertieren statt maskieren). Ein „Regex-Sanitizer" ist unnötig.
- **Kein Fakten-Check.** LLM-Texte immer gegenlesen (Geschichte/Latein). Der
  Editorial-Prompt erzwingt Grounding auf `sources/`, garantiert aber nichts.
- **Evidenzbasis:** `geprueft: true` wird ohne Warnhinweis gedruckt, sonst ⚠.
- **Urheberrecht:** Nutzer ist kantonale Lehrperson → Gesamtverträge decken den
  Unterrichtsgebrauch. `bibliografie`/Bildquellen dienen der Attribution.
- **Secrets:** `.env` (gitignored) für `ANTHROPIC_API_KEY` und `HOST_PROJECT_DIR`;
  `.env.example` als Vorlage.
- **Docker-Socket gemountet (`ctc` → `/var/run/docker.sock`):** ermöglicht den
  Ingest-Button im UI (Sibling-Container-Start), gibt dem Container damit aber
  faktisch root-äquivalente Kontrolle über den Host-Docker. Nur vertretbar,
  weil Single-User-Tool hinter Tailscale ohne öffentlichen Zugriff.

---

## Status & nächster Schritt

**Fertig & verifiziert:** Schema v2 + Reader-Layout, Fonts gebündelt, CLI-Build,
Docker-Container, FastAPI-Web-Schicht (Upload/Build/Download, Schema-Validierung).

**Schritt 3 (`agent.py`, LLM-Automatisierung) ist fertig:** modulare Prompts
(Lernziele → Vorwissen/Einleitung → Haupttext → Aufgaben → Glossar/Bibliografie),
`kontext.json` als geteilter Zustand (Grounding gegen Halluzination), Claude-API
Backend, Endpoint `POST /api/units/{unit}/generate` + Button in der UI.

**`ingest.py` (sources/ → Markdown via Docling) ist ebenfalls fertig:** eigenes,
schweres Docker-Image (`Dockerfile.ingest`, Compose-Profil `ingest`, bewusst
getrennt vom schlanken Haupt-Container), OCR für Scans/Fotos, mehr Formate
(PDF/DOCX/PPTX/XLSX/HTML). **Im UI per Button** (Endpoint
`POST /api/units/{unit}/ingest`) – der Webserver startet dafür `ingest.py`
als Sibling-Container über den gemounteten Host-Docker-Socket
(Docker-outside-of-Docker, `HOST_PROJECT_DIR` aus `.env` für korrekte
Host-Pfade bei Bind-Mounts). Terminal-Fallback: `docker compose --profile
ingest run --rm ingest python ingest.py units/<unit>`.

**`export.py` (editorial.json → DOCX/EPUB/ODT via Pandoc) ist ebenfalls
fertig:** läuft im Haupt-Container (Pandoc ist ein schlankes Binary, anders
als Docling); baut die gleiche Dramaturgie wie `build.py` als Markdown und
kompiliert damit. **Im UI per Button** (Endpoint
`POST /api/units/{unit}/export`, Download über `GET .../out/{name}`).

**Roadmap danach:** Slides via Typst `touying`, Latein-Vokabelabgleich.
