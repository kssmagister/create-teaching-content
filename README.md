# create-teaching-content

Ein kleines, lokales System, das aus gesammelten Quellen (Web-Clippings, Texten)
**druckfertige Unterrichtseinheiten** als PDF erzeugt – inspiriert von der Idee
hinter „The Periodical", aber zugeschnitten auf Unterrichtsmaterial.

**Prinzip:** Ein LLM erzeugt nur die *Struktur* (`editorial.json`), der
deterministische Code rendert daraus mit **Typst** *ein* durchpaginiertes
Dokument. Diese Trennung („File Contract") macht Ergebnisse reproduzierbar und
per Git versionierbar.

```
sources/ (Rohmaterial)  ──►  [LLM: editorial.json]  ──►  build.py  ──►  Typst  ──►  PDF
                              (Struktur/Didaktik)         (deterministisch)
```

Das LLM verarbeitet das **Rohmaterial** in `sources/` und schreibt daraus die
strukturierte `editorial.json` (v2, Reader-Modell). `sources/` wird **nicht**
direkt gerendert – es ist der Input für den Editorial-Schritt.

---

## Ehrlicher Workflow (halb-manuell)

Es gibt **keinen** vollautomatischen Knopfdruck – über ein Web-Abo lässt sich
ein LLM nicht programmatisch aufrufen. Der Ablauf ist bewusst schlank:

1. **Material sammeln** → Quelltexte nach `units/<unit>/sources/` legen
   (Markdown/Text direkt; PDFs/DOCX/PPTX/HTML/Scans vorab mit `ingest.py`
   zu Markdown wandeln, siehe [Ingestion](#ingestion-ingestpy) unten).
2. **Editorial-Schritt** → Prompt aus [`prompts/editorial.md`](prompts/editorial.md)
   + Material in ein LLM geben, Ausgabe als `units/<unit>/editorial.json` speichern.
3. **Bilder** → allfällige Abbildungen nach `units/<unit>/images/` legen (im JSON
   nur mit Dateinamen referenziert).
4. **Bauen** → `python build.py units/<unit>`.
5. **Prüfen** → PDF gegenlesen (Fakten!), ggf. `editorial.json` anpassen, neu bauen.
6. **Versionieren** → `git add` + `git commit` (Snapshot der Einheit).

---

## Installation

**Typst** (Rendering, Pflicht):

```powershell
winget install --id Typst.Typst
# Alternativen: scoop install typst  |  cargo install typst-cli
```

**Python-Abhängigkeit** (nur Schema-Validierung, optional aber empfohlen):

```powershell
pip install -r requirements.txt
```

**Schriften:** Newsreader, Spectral und Libre Franklin (SIL OFL) sind bereits in
[`assets/fonts/`](assets/fonts/) gebündelt – `build.py` gibt Typst diesen Ordner
via `--font-path` mit, es ist also **nichts weiter zu installieren**. Details &
Lizenz: [`assets/fonts/README.md`](assets/fonts/README.md). (Ohne diese Fonts
würde Typst auf New Computer Modern bzw. DejaVu Sans zurückfallen.)

---

## Nutzung

```powershell
# Lehrerversion (mit Lehrerhinweisen + Evidenz-Box)
python build.py units/001-schweiz-2wk

# Schülerversion (ohne Lehrerteil)
python build.py units/001-schweiz-2wk --variant student

# Lösungs-Anhang einfügen (unabhängig von teacher/student kombinierbar)
python build.py units/001-schweiz-2wk --solutions

# PDF danach öffnen  /  nur .typ erzeugen (kein Typst nötig)
python build.py units/001-schweiz-2wk --open
python build.py units/001-schweiz-2wk --no-compile

# Nur ausgewählte Teile (gilt auch für export.py); Schlüssel siehe src/teile.py
python build.py units/001-schweiz-2wk --ohne lernziele,glossar,verzeichnisse
```

Ausgaben landen in `units/<unit>/out/` (per `.gitignore` ausgeschlossen).
Der Dateiname kodiert die Variante, z. B. `…-teacher-loesung.pdf`; mit `--ohne`
kommt `-auswahl` dazu. Die Rubrik-Überschrift des Haupttexts lässt sich über
`meta.haupttext_titel` selbst formulieren (Standard „Haupttext").

---

## Aufbau einer Unit

```
units/001-schweiz-2wk/
├── editorial.json        ← vom LLM erzeugt (Schema v2), gegen schema/ validiert
├── sources/              ← Rohmaterial (LLM-Input, wird NICHT gerendert)
├── images/               ← Abbildungen + optionales Titelbild (im JSON per Dateiname referenziert)
└── out/                  ← generiert (main-*.typ, *.pdf)
```

**Aufbau des erzeugten Hefts (Reader-Modell):** Cover → Überblick (Lernziele +
**Lernziele für Schüler** + automatisches **Inhaltsverzeichnis**, in beiden
Versionen) → [Lehrerhinweise,
nur Lehrerversion] → **Vorwissen → Einleitung → Haupttext** (Text, Quellen­kästen,
Abbildungen, Tabellen) → **Verständnisfragen → Aufgaben** (AFB I–III) →
**Glossar** → [Lösungen, nur mit `--solutions`] → **Bibliografie + Bild-/
Tabellenverzeichnis**. Rubriken sind nummeriert und beginnen auf neuer Seite.
Jeder Teil lässt sich per `--ohne` bzw. im UI (Ausgabe → „Inhalt") weglassen.

**Lernziele für Schüler:** `lernziele_schueler` enthält 5–7 Ziele zu den
Grundthemen des Haupttexts in einfacher Sprache (Du-Form, ergänzen „Nach dieser
Einheit kannst du …"). Sie stehen in einem eigenen Kasten im gleichen Layout
wie die Lernziele; `agent.py` erzeugt sie nach dem Haupttext.

**Inhaltsblöcke** definierst du in `editorial.json` (siehe
[`schema/editorial.schema.json`](schema/editorial.schema.json) und
[`prompts/editorial.md`](prompts/editorial.md)). `haupttext` ist eine geordnete
Liste von Blöcken der Typen `text`, `quelle`, `figur`, `tabelle`, `zeitleiste`, `schaubild`.

**Titelseite:** `meta.titelseite` mit `bild` (Dateiname in `images/`,
PNG/JPG/SVG, vollflächig), `kicker`, `zeilen` (max. 4), `autor`, `klasse`,
`email`. Ohne `bild` nutzt das Cover ein rein typografisches Layout.
`agent.py` füllt nur `zeilen`; von Hand gesetzte Felder bleiben beim erneuten
Generieren erhalten.

**Markdown in Textfeldern:** Überschriften (`## …`), Absätze, Listen, Zitate,
`**fett**`, `*kursiv*`, `` `Code` ``, `[Links](url)` werden nach Typst
konvertiert (inkl. korrektem Escaping – kein Sanitizer nötig).

**Typografie:** Fließtext in Spectral mit **Mediävalziffern** (`onum`),
Tabellen mit Versalziffern, Aufgaben serifenlos (Libre Franklin) in farbiger
AFB-Box – gemäß gängigen Empfehlungen für Unterrichtsmaterial.

---

## Server-Betrieb (Docker + Web-Oberfläche)

Für ortsunabhängigen Zugriff (Tablet, Browser) läuft das Projekt als Container
auf dem Ubuntu-Server – bewusst **Single-User hinter Tailscale**, ohne eigene
Benutzerverwaltung.

```bash
# auf dem Server
docker compose up -d --build
# Oberfläche: http://<server-im-tailnet>:8000
```

Der Container enthält Typst + die gebündelten Fonts; `./units` ist ein
**Volume** und bleibt ein Git-Repo auf dem Host (Snapshots überleben Rebuilds).
Docling bleibt bewusst draußen (sonst GB-Image) – dafür gibt es den separaten
`ingest`-Service, siehe [Ingestion](#ingestion-ingestpy).

**Die Web-Oberfläche kann:** Einheiten anlegen/auswählen · `sources/` und
`images/` per Upload verwalten · `editorial.json` bearbeiten – im
**Formular** (Abschnitte, Blöcke anfügen/verschieben, kein JSON nötig) oder
als JSON mit **Reparieren & formatieren** – **mit Live-Schema-Validierung** ·
PDF bauen (teacher/student/`--solutions`, Teile per Auswahl) · PDF
ansehen/herunterladen. Der Build läuft synchron (Typst < 1 s), daher ohne
Job-Queue.

**Lokal entwickeln (ohne Docker):**

```powershell
pip install -r requirements.txt
python -m uvicorn server.app:app --reload
# http://127.0.0.1:8000
```

**Sicherheit:** Der Port ist für den Zugriff über das private Tailnet gedacht –
nicht öffentlich exposen. Die LLM-Automatisierung (Claude-API, `agent.py`) ist
über den Button „Generieren" bzw. `POST /api/units/{unit}/generate` verfügbar;
der `ANTHROPIC_API_KEY` kommt aus `.env`.

---

## Grenzen – bitte lesen

Dieses Werkzeug erzeugt *Layout und Struktur*. Es ersetzt **keine**
fachliche/didaktische Prüfung:

- **Kein Fakten-Check.** LLM-Texte können sachlich falsch sein. Bei
  Sachfächern (Geschichte, Latein, Bio, …) **immer gegenlesen**. Der
  Editorial-Prompt erzwingt zwar Grounding auf `sources/`, garantiert aber keine
  Korrektheit.
- **Evidenzbasis mit Vorsicht.** LLMs erfinden Effektstärken/Studien. Im Schema
  gibt es `geprueft`-Flags; nur als ✓ markierte Angaben werden ohne Warnhinweis
  gedruckt, unmarkierte erscheinen mit ⚠. Hattie-Effektstärken sind zudem
  methodisch umstritten – nicht als Gütesiegel missbrauchen.
- **Urheberrecht.** Als Lehrperson an einer kantonalen Schule bist du über die
  Gesamtverträge für den Unterrichtsgebrauch abgesichert. Die `bibliografie`
  und die Quellenangaben bei Abbildungen dienen der korrekten Attribution; sie
  decken *deinen Klasseneinsatz*, nicht zwingend eine Weitergabe darüber hinaus.

---

## Ingestion (`ingest.py`)

Wandelt `units/<unit>/sources/*` (PDF, DOCX, PPTX, XLSX, HTML, Fotos/Scans)
mit **Docling** zu Markdown-Dateien, die man vor dem eigentlichen
Editorial-Schritt ansehen/korrigieren kann (zusätzliches Fakten-Gate). Docling
bringt OCR mit, funktioniert also auch bei gescannten PDFs/fotografierten
Seiten – anders als `agent.py`s eingebaute, einfache Parser.

**Im Web-Interface:** Button „sources/ konvertieren (ingest.py)" in der
Dateien-Karte. Der Webserver startet dafür `ingest.py` über den gemounteten
Docker-Socket als eigenen Container (Docling bleibt trotzdem im separaten,
schweren Image – siehe `docker-compose.yml`-Kommentar zum Socket-Mount).

Läuft bewusst in einem eigenen, schweren Docker-Image (Torch/OCR-Modelle),
nicht im Haupt-Container. Terminal-Fallback (z. B. auf einem System ohne
Docker-Socket-Zugriff):

```bash
docker compose --profile ingest run --rm ingest python ingest.py units/<unit>
```

Für jede konvertierbare Datei entsteht `sources/<name>.md`; das Original
wandert nach `sources/_originals/<name>` (bleibt im Git-Repo, wird von
`agent.py` aber nicht mehr gelesen – es sieht nur noch die bessere
Markdown-Version). Bereits konvertierte Dateien werden bei erneutem Lauf
übersprungen, `--force` erzwingt eine Neukonvertierung. Nicht unterstützte
Formate (z. B. ODT, RTF) werden übersprungen und gemeldet – dafür Pandoc
nutzen, siehe unten.

---

## Andere Ausgabeformate (`export.py`, Pandoc)

Neben PDF (Typst) gibt es weitere Formate über **Pandoc**. Im Web-Interface:
Format-Auswahl (DOCX/EPUB/ODT) + „Exportieren"-Button in der „PDF bauen"-
Karte, nutzt dieselbe Lehrer/Schüler-/Lösungen-Auswahl. Terminal-Fallback:

```bash
python export.py units/001-schweiz-2wk                          # DOCX (Standard)
python export.py units/001-schweiz-2wk --format epub
python export.py units/001-schweiz-2wk --format odt --variant student
python export.py units/001-schweiz-2wk --solutions --open
```

`export.py` baut aus `editorial.json` dieselbe Dramaturgie wie `build.py`
(Lernziele → Lernziele für Schüler → [Lehrerhinweise] → Vorwissen → Einleitung → Haupttext →
Verständnisfragen → Aufgaben → Glossar → [Lösungen] → Bibliografie) als
Markdown (`out/main-<variante>.md`, einsehbar/nachbearbeitbar) und ruft
anschliessend Pandoc auf. Pandoc ist im Container bereits enthalten (schlankes
natives Binary, anders als Docling).

---

## Rauchtest (`check.py`)

Baut jede Unit als Lehrerversion mit Lösungen und als Schülerversion (über
`build.py`, also inkl. Schema-Validierung und PDF/UA-1) und vergleicht den
Text im PDF mit `editorial.json`:

- **Muss vorkommen:** Titel, Rubriken, Zwischentitel, Textanfänge aller Blöcke,
  Aufgaben, Glossar, Zeitleisten, Schaubild-Knoten, Bibliografie; in der
  Lehrerversion zusätzlich Lehrerhinweise, Belege und Lösungen.
- **Darf nicht vorkommen (Schülerversion):** Lehrerhinweise, Lösungen,
  Zeitleisten-Belege.

Verglichen wird tolerant (nur Buchstaben/Ziffern), Silbentrennung und
Typografie stören also nicht. Ohne Argument prüft `check.py` alle `units/*`
und die Test-Unit `tests/fixtures/vollstaendig` (alle Blocktypen,
Sonderzeichen, seitenübergreifender Absatz).

```bash
docker exec ctc python check.py                       # alles
docker exec ctc python check.py units/001-schweiz-2wk # eine Unit
```

Exit-Code 0 = alles in Ordnung. Nach Änderungen an `build.py`,
`templates/theme.typ` oder `src/` laufen lassen.

---

## Warum Typst statt WeasyPrint?

Das Ausgangsdokument empfahl WeasyPrint (HTML+CSS→PDF). Auf Windows ist dessen
GTK/Pango/Cairo-Stack mühsam. Typst ist ein einzelnes Binary, plattform-
unabhängig, mit exzellenter Druck-Typografie und erzeugt von sich aus *ein*
durchgehend paginiertes Dokument.
