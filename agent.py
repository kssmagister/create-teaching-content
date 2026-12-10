#!/usr/bin/env python3
"""agent.py -- LLM-Automatisierung: sources/ -> editorial.json (Schema v2).

Modulare Prompts statt eines Monolithen: Lernziele -> Vorwissen/Einleitung ->
Haupttext -> Aufgaben -> Glossar/Bibliografie. Jede Stufe baut auf dem bereits
generierten Zustand auf (kontext.json), damit sich z.B. Aufgaben auf den
tatsaechlich erzeugten Haupttext beziehen (Grounding gegen Halluzination).

Ablauf:
  1. Rohmaterial aus units/<unit>/sources/ einlesen (txt/md direkt, docx/pdf via
     eingebautem Parser; andere Formate werden uebersprungen und gemeldet).
  2. Fuenf gestufte Claude-Aufrufe, jeweils mit Structured Outputs
     (output_config.format) fuer garantiert valides JSON je Stufe.
  3. Ergebnis wird laufend nach kontext.json geschrieben und am Ende als
     editorial.json gespeichert (vorherige Version -> editorial.json.bak).
  4. Menschliches Fakten-Gate bleibt: Ergebnis wird im UI zur Pruefung
     angezeigt, bevor gebaut wird.

Nutzung:
  python agent.py units/002-kreuzzuege-2g
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

import anthropic
from pypdf import PdfReader

from src import schaubild as sb

ROOT = Path(__file__).resolve().parent
MODEL = "claude-opus-4-8"
MAX_SOURCE_CHARS = 150_000  # Kostenschutz; 1M-Kontextfenster erlaubt mehr, ist aber selten noetig.

REGELN = """\
Feste Regeln (Grounding - gegen Halluzination):
1. Gib ausschliesslich gueltiges JSON zurueck, das exakt dem vorgegebenen Schema entspricht.
2. Beziehe dich ausschliesslich auf die angehaengten Quellen. Erfinde keine Fakten, Daten,
   Namen oder Zahlen. Was nicht in den Quellen steht, kommt nicht hinein.
3. Sprache auf gymnasialem Niveau; keine Floskeln ("In einer Welt von...",
   "Zusammenfassend laesst sich sagen...").
4. Markdown in Textfeldern ist erlaubt (**fett**, *kursiv*, Listen, ## Zwischentitel).
5. Echte Umlaute (ae->ä, oe->ö, ue->ü, ss->ß) in allen sichtbaren Texten verwenden.
"""


def _safe_read_docx(path: Path) -> str:
    """Extrahiert Fliesstext aus .docx via ZIP/XML (keine Zusatzabhaengigkeit)."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"<w:br/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    import html
    text = html.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _safe_read_pdf(path: Path) -> str:
    """Extrahiert Fliesstext aus .pdf via pypdf. Bei gescannten/reinen Bild-PDFs
    liefert dies wenig oder keinen Text (kein OCR) - das wird per Warnung gemeldet."""
    reader = PdfReader(str(path))
    pages = [p.extract_text() or "" for p in reader.pages]
    text = "\n\n".join(pages).strip()
    if len(text) < 200:
        print(f"  [Warnung] '{path.name}': kaum Text extrahiert ({len(text)} Zeichen) - "
              f"vermutlich ein gescanntes/Bild-PDF ohne Textebene. Ggf. Word-Original hochladen.")
    return text


def read_sources(unit: Path) -> str:
    """Liest alles aus sources/ als Klartext ein; meldet nicht unterstuetzte Formate."""
    src_dir = unit / "sources"
    if not src_dir.is_dir():
        return ""
    parts = []
    for f in sorted(src_dir.glob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() in (".txt", ".md"):
            parts.append(f"--- Quelle: {f.name} ---\n{f.read_text(encoding='utf-8', errors='replace')}")
        elif f.suffix.lower() == ".docx":
            parts.append(f"--- Quelle: {f.name} ---\n{_safe_read_docx(f)}")
        elif f.suffix.lower() == ".pdf":
            parts.append(f"--- Quelle: {f.name} ---\n{_safe_read_pdf(f)}")
        else:
            print(f"  [Hinweis] '{f.name}': Format wird von agent.py noch nicht gelesen (spaeter ingest.py). Uebersprungen.")
    text = "\n\n".join(parts)
    if len(text) > MAX_SOURCE_CHARS:
        print(f"  [Hinweis] Quellen gekuerzt: {len(text)} -> {MAX_SOURCE_CHARS} Zeichen (Kostenschutz).")
        text = text[:MAX_SOURCE_CHARS]
    return text


def _call(client, system, user, schema, max_tokens=8000):
    with client.messages.stream(
        model=MODEL,
        max_tokens=max_tokens,
        thinking={"type": "adaptive"},
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
        system=system,
        messages=[{"role": "user", "content": user}],
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude hat die Anfrage abgelehnt (stop_reason=refusal).")
    if response.stop_reason == "max_tokens":
        raise RuntimeError(f"Antwort bei max_tokens={max_tokens} abgeschnitten - agent.py mit hoeherem max_tokens fuer diese Stufe erneut versuchen.")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


# ---- Stufe A: Meta + Lernziele ------------------------------------------
SCHEMA_A = {
    "type": "object",
    "properties": {
        "meta": {
            "type": "object",
            "properties": {
                "titel": {"type": "string"},
                "fach": {"type": "string"},
                "stufe": {"type": "string", "description": "z.B. 'Gymnasium (Sek II)'"},
                "dauer": {"type": "string", "description": "z.B. '4-5 Lektionen'"},
                "cover_zeilen": {"type": "array", "items": {"type": "string"}, "description": "max. 3 kurze Zeilen fuers Cover"},
            },
            "required": ["titel", "fach", "stufe", "dauer", "cover_zeilen"],
            "additionalProperties": False,
        },
        "lernziele": {
            "type": "object",
            "properties": {
                "kognitiv": {"type": "array", "items": {"type": "string"}},
                "fertigkeiten": {"type": "array", "items": {"type": "string"}},
                "metakognitiv": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["kognitiv", "fertigkeiten", "metakognitiv"],
            "additionalProperties": False,
        },
    },
    "required": ["meta", "lernziele"],
    "additionalProperties": False,
}


def stufe_meta_lernziele(client, quellen):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker fuer eine Unterrichtsmaterial-Reihe "
        "am Gymnasium (Sek II).\n" + REGELN
    )
    user = (
        "Erzeuge `meta` (titel, fach, stufe, dauer, cover_zeilen) und `lernziele` "
        "(kognitiv/fertigkeiten/metakognitiv) fuer eine Unterrichtseinheit auf Basis "
        "der folgenden Quellen.\n\n" + quellen
    )
    return _call(client, system, user, SCHEMA_A, max_tokens=6000)


# ---- Stufe B: Lehrerhinweis + Vorwissen + Einleitung ---------------------
SCHEMA_B = {
    "type": "object",
    "properties": {
        "lehrerhinweis": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Markdown; didaktische Begruendung fuer die Lehrkraft"},
                "kernpunkte": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["text", "kernpunkte"],
            "additionalProperties": False,
        },
        "vorwissen": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Markdown; Advance Organizer"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "einleitung": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Markdown"}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    "required": ["lehrerhinweis", "vorwissen", "einleitung"],
    "additionalProperties": False,
}


def stufe_einleitung(client, quellen, kontext):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker fuer eine Unterrichtsmaterial-Reihe "
        "am Gymnasium (Sek II).\n" + REGELN
    )
    user = (
        f"Titel/Lernziele dieser Einheit (bereits festgelegt):\n{json.dumps({'meta': kontext['meta'], 'lernziele': kontext['lernziele']}, ensure_ascii=False, indent=2)}\n\n"
        "Erzeuge dazu: `lehrerhinweis` (didaktische Begruendung + Kernpunkte, NUR fuer "
        "die Lehrkraft), `vorwissen` (Advance Organizer, aktiviert Vorwissen der "
        "Lernenden) und `einleitung` (Hinfuehrung zum Thema).\n\nQuellen:\n\n" + quellen
    )
    return _call(client, system, user, SCHEMA_B, max_tokens=8000)


# ---- Stufe C: Haupttext ---------------------------------------------------
_BLOCK_TEXT = {"type": "object", "properties": {"typ": {"const": "text"}, "text": {"type": "string"}},
               "required": ["typ", "text"], "additionalProperties": False}
_BLOCK_QUELLE = {"type": "object", "properties": {
    "typ": {"const": "quelle"}, "autor": {"type": "string"}, "titel": {"type": "string"}, "text": {"type": "string"}},
    "required": ["typ", "text"], "additionalProperties": False}
_BLOCK_FIGUR = {"type": "object", "properties": {
    "typ": {"const": "figur"}, "bild": {"type": "string", "description": "Dateiname aus der Liste verfuegbarer Bilder"},
    "beschriftung": {"type": "string"},
    "alt": {"type": "string", "description": "Alternativtext fuer Screenreader: was ist auf dem Bild zu sehen (1-2 Saetze)"},
    "quelle": {"type": "string"}, "breite": {"type": "string"}},
    "required": ["typ", "bild", "beschriftung", "alt"], "additionalProperties": False}
_BLOCK_TABELLE = {"type": "object", "properties": {
    "typ": {"const": "tabelle"}, "beschriftung": {"type": "string"},
    "kopf": {"type": "array", "items": {"type": "string"}},
    "zeilen": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}},
    "required": ["typ", "kopf", "zeilen"], "additionalProperties": False}
_BLOCK_ZEITLEISTE = {"type": "object", "properties": {
    "typ": {"const": "zeitleiste"}, "beschriftung": {"type": "string"},
    "eintraege": {"type": "array", "items": {"type": "object", "properties": {
        "datum": {"type": "string", "description": "Anzeige, z.B. '1291' oder 'um 800 v. Chr.'"},
        "jahr": {"type": "integer", "description": "Sortierjahr, v. Chr. negativ"},
        "ereignis": {"type": "string", "description": "kurz, eine Zeile"},
        "beleg": {"type": "string", "description": "woertliches Kurzzitat aus den Quellen, das Datum und Ereignis stuetzt"}},
        "required": ["datum", "jahr", "ereignis", "beleg"], "additionalProperties": False}}},
    "required": ["typ", "beschriftung", "eintraege"], "additionalProperties": False}
_BLOCK_SCHAUBILD = {"type": "object", "properties": {
    "typ": {"const": "schaubild"}, "beschriftung": {"type": "string"},
    "knoten": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string", "description": "eindeutiger Kurzname, z.B. 'leg'"},
        "text": {"type": "string", "description": "max. ca. 6 Woerter, \\n fuer Zeilenumbruch"},
        "zeile": {"type": "integer", "description": "Rasterzeile 0-7, 0 = oben"},
        "spalte": {"type": "integer", "description": "Rasterspalte 0-4, 0 = links"},
        "stil": {"type": "string", "enum": ["standard", "betont", "neutral"]}},
        "required": ["id", "text", "zeile", "spalte", "stil"], "additionalProperties": False}},
    "kanten": {"type": "array", "items": {"type": "object", "properties": {
        "von": {"type": "string"}, "nach": {"type": "string"},
        "text": {"type": "string", "description": "max. ca. 3 Woerter, leer lassen wenn ueberfluessig"},
        "art": {"type": "string", "enum": ["pfeil", "doppelpfeil", "linie"]},
        "gestrichelt": {"type": "boolean"},
        "biegung": {"type": "integer", "description": "Kruemmung in Grad (-90..90), 0 = gerade"}},
        "required": ["von", "nach", "text", "art", "gestrichelt", "biegung"], "additionalProperties": False}}},
    "required": ["typ", "beschriftung", "knoten", "kanten"], "additionalProperties": False}

SCHEMA_C = {
    "type": "object",
    "properties": {
        "haupttext": {
            "type": "array",
            "items": {"anyOf": [_BLOCK_TEXT, _BLOCK_QUELLE, _BLOCK_FIGUR, _BLOCK_TABELLE, _BLOCK_ZEITLEISTE, _BLOCK_SCHAUBILD]},
        },
    },
    "required": ["haupttext"],
    "additionalProperties": False,
}


def stufe_haupttext(client, quellen, kontext, bilder):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker fuer eine Unterrichtsmaterial-Reihe "
        "am Gymnasium (Sek II).\n" + REGELN + """
Blocktypen fuer `haupttext`:
- {typ: "text", text}                                    Fliesstext, ## fuer Zwischentitel
- {typ: "quelle", autor?, titel?, text}                   woertliches Zitat/Primaerquelle
- {typ: "figur", bild, beschriftung, alt, quelle?, breite?}  bild = Dateiname aus verfuegbaren Bildern
- {typ: "tabelle", beschriftung?, kopf[], zeilen[][]}      Uebersichtstabelle
- {typ: "zeitleiste", beschriftung, eintraege[{datum, jahr, ereignis, beleg}]}
                                                          Chronologie
- {typ: "schaubild", beschriftung, knoten[{id, text, zeile, spalte, stil}],
   kanten[{von, nach, text, art, gestrichelt, biegung}]}    Struktur-/Beziehungsdiagramm

Baue eine sinnvolle Dramaturgie mit mehreren Textbloecken (## Zwischentitel je
Abschnitt). Nutze `figur` nur mit einem Dateinamen aus der Liste der
verfuegbaren Bilder. `alt` ist der Alternativtext fuer Screenreader: beschreibe
sachlich, was zu sehen ist (nicht die Beschriftung wiederholen). Du siehst die
Bilder nicht - leite `alt` nur aus Dateiname und Quellen ab und bleibe vorsichtig
allgemein, statt Details zu erfinden. Nutze `tabelle` fuer Uebersichten, wenn die Quellen das
hergeben (z.B. Vergleiche).

`zeitleiste` fuer Chronologien (mind. 3 datierte Ereignisse in den Quellen;
hoechstens eine pro Einheit, ca. 4-12 Eintraege, chronologisch sortiert).
Jeder Eintrag braucht einen `beleg`: ein WOERTLICHES, zusammenhaengendes
Kurzzitat (5-25 Woerter) aus den Quellen, in dem Datum und Ereignis stehen -
exakt abgeschrieben, ohne Auslassungen. Es wird maschinell gegen die Quellen
geprueft. Datum ohne Beleg in den Quellen -> Eintrag weglassen.

`schaubild` nur, wenn die Quellen eine klare Struktur hergeben (z.B.
Gewaltenteilung, Staendeordnung, Ursache-Wirkung, Verwaltungsaufbau);
hoechstens eines pro Einheit. Alle Elemente und Beziehungen muessen in den
Quellen stehen. Layout-Regeln (Raster aus zeile/spalte, jede Zelle hoechstens
ein Knoten):
- 3-10 Knoten, hoechstens 4 Spalten (0-3) und 5 Zeilen (0-4); Knotentext kurz.
- Hierarchien von oben nach unten (oberste Instanz in Zeile 0, mittig).
- Kanten nur zwischen benachbarten Zellen oder so, dass die gerade Linie durch
  KEINE andere belegte Zelle laeuft; sonst Knoten umstellen.
- Hin- und Rueckpfeil zwischen zwei Knoten: zwei Kanten mit biegung 20.
  Sonst biegung 0 (gekruemmte Linien kreuzen leicht andere Knoten).
- stil "betont" fuer den zentralen Knoten, "neutral" fuer Nebensaechliches,
  sonst "standard". gestrichelt fuer indirekte/schwache Beziehungen."""
    )
    bilder_hinweis = (
        "Verfuegbare Bilder (nur diese Dateinamen fuer `bild` verwenden): "
        + (", ".join(bilder) if bilder else "keine hochgeladen - keine figur-Bloecke erzeugen.")
    )
    user = (
        f"Titel/Lernziele/Einleitung dieser Einheit:\n"
        f"{json.dumps({'meta': kontext['meta'], 'lernziele': kontext['lernziele'], 'einleitung': kontext['einleitung']}, ensure_ascii=False, indent=2)}\n\n"
        f"{bilder_hinweis}\n\nErzeuge den `haupttext` (geordnete Bloecke) auf Basis "
        "der folgenden Quellen:\n\n" + quellen
    )
    return _call(client, system, user, SCHEMA_C, max_tokens=32000)


# ---- Stufe D: Verstaendnisfragen + Aufgaben -------------------------------
SCHEMA_D = {
    "type": "object",
    "properties": {
        "lernziele_schueler": {"type": "array", "items": {"type": "string"},
                               "description": "5-7 Lernziele in einfacher Sprache, Du-Form, ergaenzen 'Nach dieser Einheit kannst du ...'"},
        "verstaendnisfragen": {"type": "array", "items": {"type": "string"}},
        "aufgaben": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "afb": {"type": "integer", "enum": [1, 2, 3]},
                    "text": {"type": "string"},
                    "loesung": {"type": "string", "description": "Erwartungshorizont"},
                },
                "required": ["afb", "text", "loesung"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["lernziele_schueler", "verstaendnisfragen", "aufgaben"],
    "additionalProperties": False,
}


def stufe_aufgaben(client, kontext):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker fuer eine Unterrichtsmaterial-Reihe "
        "am Gymnasium (Sek II).\n" + REGELN + """
AFB = Anforderungsbereich (I-III, hier 1/2/3): I reproduzieren, II
reorganisieren/analysieren, III werten/beurteilen. Erzeuge mindestens je eine
Aufgabe pro AFB. Verstaendnisfragen sind niederschwellig (ohne AFB, ohne Loesung).
`lernziele_schueler`: 5-7 Lernziele zu den grundlegenden Themen des Haupttexts,
in einfacher Sprache direkt an die Schuelerinnen und Schueler gerichtet. Jedes
Ziel ergaenzt den Satzanfang "Nach dieser Einheit kannst du ..." (also z. B.
"erklären, warum ..."), ist kurz (eine Zeile), nutzt ein klares Verb und
kommt ohne Fachjargon aus (Fachbegriffe nur, wenn sie im Haupttext erklaert werden).
Beziehe dich AUSSCHLIESSLICH auf den unten angehaengten Haupttext - kein
Allgemeinwissen, keine erfundenen Fakten."""
    )
    user = (
        "Erzeuge `lernziele_schueler`, `verstaendnisfragen` und `aufgaben` zu diesem Haupttext:\n\n"
        + json.dumps(kontext["haupttext"], ensure_ascii=False, indent=2)
    )
    return _call(client, system, user, SCHEMA_D, max_tokens=10000)


# ---- Stufe E: Glossar + Bibliografie + Schlagwoerter ----------------------
SCHEMA_E = {
    "type": "object",
    "properties": {
        "glossar": {"type": "array", "items": {
            "type": "object", "properties": {"begriff": {"type": "string"}, "definition": {"type": "string"}},
            "required": ["begriff", "definition"], "additionalProperties": False}},
        "bibliografie": {"type": "array", "items": {
            "type": "object", "properties": {
                "autor": {"type": "string"}, "titel": {"type": "string"}, "jahr": {"type": "string"},
                "ort": {"type": "string"}, "verlag": {"type": "string"}, "url": {"type": "string"}},
            "required": ["titel"], "additionalProperties": False}},
        "schlagwoerter": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["glossar", "bibliografie", "schlagwoerter"],
    "additionalProperties": False,
}


def stufe_glossar(client, quellen, kontext):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker fuer eine Unterrichtsmaterial-Reihe "
        "am Gymnasium (Sek II).\n" + REGELN + """
`bibliografie` NUR aus tatsaechlich in den Quellen genannten oder eindeutig
identifizierbaren Werken - erfinde keine Publikationen. Falls unklar, nenne
das Rohmaterial selbst als Eintrag."""
    )
    user = (
        f"Haupttext dieser Einheit:\n{json.dumps(kontext['haupttext'], ensure_ascii=False, indent=2)}\n\n"
        "Erzeuge dazu `glossar` (zentrale Fachbegriffe), `bibliografie` und "
        "`schlagwoerter`. Quellen (fuer Bibliografie-Hinweise):\n\n" + quellen
    )
    return _call(client, system, user, SCHEMA_E, max_tokens=8000)


def _norm(t: str) -> str:
    """Fuer den Belegabgleich: Typografie und Leerraum vereinheitlichen."""
    t = t.replace("\u00ad", "")  # weiches Trennzeichen
    t = re.sub(r"-\s*\n\s*", "", t)  # Silbentrennung am Zeilenende
    for a, b in (("„", '"'), ("“", '"'), ("”", '"'), ("«", '"'), ("»", '"'),
                 ("‚", "'"), ("‘", "'"), ("’", "'"), ("–", "-"), ("—", "-")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip().lower()


def pruefe_zeitleisten_belege(bloecke: list, quellen: str) -> list:
    """Setzt `beleg_gefunden` je Zeitleisten-Eintrag (Zitat woertlich in den
    Quellen?). Gibt Warnungen fuer nicht gefundene Belege zurueck."""
    q = _norm(quellen)
    warnungen = []
    for blk in bloecke:
        if blk.get("typ") != "zeitleiste":
            continue
        for e in blk["eintraege"]:
            teile = [_norm(t) for t in re.split(r"\.\.\.|…|\[\s*\.\.\.\s*\]", e.get("beleg", ""))]
            teile = [t.strip(' "\'') for t in teile if t.strip(' "\'')]
            e["beleg_gefunden"] = bool(teile) and all(t in q for t in teile)
            if not e["beleg_gefunden"]:
                warnungen.append(f"Zeitleiste: Beleg fuer '{e.get('datum')}: {e.get('ereignis')}' "
                                 "nicht woertlich in den Quellen gefunden - bitte pruefen.")
    return warnungen


def generate_editorial(unit: Path, log=print) -> dict:
    client = anthropic.Anthropic()
    quellen = read_sources(unit)
    if not quellen.strip():
        raise RuntimeError(f"Keine lesbaren Quellen in {unit / 'sources'} gefunden.")
    bilder = sorted(p.name for p in (unit / "images").glob("*") if p.is_file()) if (unit / "images").is_dir() else []

    kontext_path = unit / "kontext.json"
    kontext = {"schema_version": "2.0"}

    def speichere():
        kontext_path.write_text(json.dumps(kontext, ensure_ascii=False, indent=2), encoding="utf-8")

    log("  [1/5] Meta + Lernziele ...")
    kontext.update(stufe_meta_lernziele(client, quellen))
    speichere()

    log("  [2/5] Lehrerhinweis + Vorwissen + Einleitung ...")
    kontext.update(stufe_einleitung(client, quellen, kontext))
    speichere()

    log("  [3/5] Haupttext ...")
    kontext.update(stufe_haupttext(client, quellen, kontext, bilder))
    speichere()

    for w in pruefe_zeitleisten_belege(kontext["haupttext"], quellen):
        log(f"  [Warnung] {w}")
    for blk in kontext["haupttext"]:
        if blk.get("typ") == "schaubild":
            for k in blk.get("kanten", []):  # leere Labels nicht drucken
                if not k.get("text"):
                    k.pop("text", None)
            for w in sb.pruefe(blk)[1]:
                log(f"  [Warnung] {w}")
    speichere()

    log("  [4/5] Lernziele fuer Schueler + Verstaendnisfragen + Aufgaben ...")
    kontext.update(stufe_aufgaben(client, kontext))
    speichere()

    log("  [5/5] Glossar + Bibliografie + Schlagwoerter ...")
    kontext.update(stufe_glossar(client, quellen, kontext))
    speichere()

    return kontext


def uebernimm_titelseite(data: dict, bisher: dict) -> None:
    """LLM-Feld meta.cover_zeilen -> meta.titelseite.zeilen (Schema v2).
    Von Hand gestaltete Titelseiten-Felder (bild, kicker, autor, ...) der
    bisherigen editorial.json bleiben erhalten."""
    meta = data["meta"]
    zeilen = meta.pop("cover_zeilen", None)
    titelseite = dict(bisher.get("meta", {}).get("titelseite", {}))
    if zeilen:
        titelseite["zeilen"] = zeilen[:4]
    if titelseite:
        meta["titelseite"] = titelseite
    # Selbst formulierte Haupttext-Ueberschrift ebenfalls behalten.
    ht_titel = bisher.get("meta", {}).get("haupttext_titel")
    if ht_titel:
        meta["haupttext_titel"] = ht_titel


# ---- Stufe F: Praesentationsfolien (MARP) ---------------------------------
# Separate, bedarfsgesteuerte Stufe (nicht Teil des Standard-Durchlaufs):
# destilliert die FERTIGE editorial.json in slide-taugliche Struktur. Bleibt
# auf der ctc-Linie - das LLM erzeugt nur Struktur (`folien`), slides.py
# rendert deterministisch nach MARP. Aufruf: agent.py units/<unit> --folien.
_FOLIE_ABSCHNITT = {"type": "object", "properties": {
    "typ": {"const": "abschnitt"}, "titel": {"type": "string", "description": "Abschnittstrenner"},
    "untertitel": {"type": "string"}},
    "required": ["typ", "titel"], "additionalProperties": False}
_FOLIE_INHALT = {"type": "object", "properties": {
    "typ": {"const": "inhalt"}, "titel": {"type": "string"},
    "stichpunkte": {"type": "array", "items": {"type": "string"}, "description": "kurze Bullets, kein Fliesstext"},
    "notizen": {"type": "string", "description": "Sprechernotizen (optional)"}},
    "required": ["typ", "titel", "stichpunkte"], "additionalProperties": False}
_FOLIE_ZITAT = {"type": "object", "properties": {
    "typ": {"const": "zitat"}, "text": {"type": "string"}, "quelle": {"type": "string"},
    "notizen": {"type": "string"}},
    "required": ["typ", "text"], "additionalProperties": False}
_FOLIE_FIGUR = {"type": "object", "properties": {
    "typ": {"const": "figur"}, "bild": {"type": "string", "description": "Dateiname aus der Liste verfuegbarer Bilder"},
    "titel": {"type": "string"}, "bildunterschrift": {"type": "string"}, "notizen": {"type": "string"}},
    "required": ["typ", "bild"], "additionalProperties": False}

SCHEMA_F = {
    "type": "object",
    "properties": {
        "folien": {"type": "array", "items": {
            "anyOf": [_FOLIE_ABSCHNITT, _FOLIE_INHALT, _FOLIE_ZITAT, _FOLIE_FIGUR]}},
    },
    "required": ["folien"],
    "additionalProperties": False,
}


def stufe_folien(client, kontext, bilder):
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker und gestaltest eine Beamer-Praesentation "
        "(MARP) zu einer bereits fertigen Unterrichtseinheit.\n" + REGELN + """
Du destillierst die Einheit in einen Foliensatz. Folientypen:
- {typ:"abschnitt", titel, untertitel?}          Kapitel-/Abschnittstrenner
- {typ:"inhalt", titel, stichpunkte[], notizen?}  Titel + 3-6 KURZE Bullets
- {typ:"zitat", text, quelle?, notizen?}          praegnante Quelle/Primaerzitat
- {typ:"figur", bild, titel?, bildunterschrift?, notizen?}  bild = Dateiname aus der Liste

Regeln fuer gute Folien:
- EINE Kernidee pro Folie. Stichpunkte sind kurz (Faustregel max. 8 Woerter),
  3-6 pro Folie, KEIN Fliesstext, keine ganzen Saetze abschreiben.
- Folge der Dramaturgie des Haupttexts; setze `abschnitt`-Folien als Trenner
  vor groesseren Themenbloecken.
- Nutze `figur` fuer hoechstens 3 der aussagekraeftigsten Bilder (nur
  Dateinamen aus der Liste), `zitat` fuer ein markantes Quellenzitat.
- `notizen` sind optionale Sprechernotizen fuer die Lehrkraft (1-2 Saetze),
  erscheinen NICHT auf der Folie.
- Stuetze dich AUSSCHLIESSLICH auf die unten angehaengten Einheits-Inhalte -
  destilliere nur, erfinde nichts dazu.
- STRIKTES Budget: das Array `folien` hat INSGESAMT hoechstens 18 Eintraege,
  ALLE Typen zusammengezaehlt (abschnitt + inhalt + figur + zitat), Zielbereich
  12-16. Mehr als 18 gilt als Fehler - zaehle beim Erstellen mit. Das gilt auch
  fuer umfangreiche Einheiten. Es ist eine Praesentation, kein Ersatz fuer den
  Reader: waehle bewusst aus und LASS Details weg. Verteile das Budget ueber
  ALLE Themenbloecke bis zum Schluss (nicht den Anfang ausfuehrlich und das Ende
  knapp). Plane vorab die ~15 Folien, die die Einheit tragen. Verdichte: eine
  Folie kann einen ganzen Abschnitt zusammenfassen; splitte nicht jeden Abschnitt
  in mehrere Folien. Hoechstens 3 `abschnitt`-Trenner (nur vor groesseren
  Themenbloecken).
- Erzeuge KEINE Titelfolie und KEINE Lernziel-/Agenda-Folie - die werden
  automatisch vorangestellt. Beginne direkt mit dem Inhalt."""
    )
    bilder_hinweis = (
        "Verfuegbare Bilder (nur diese Dateinamen fuer `bild` verwenden): "
        + (", ".join(bilder) if bilder else "keine - keine figur-Folien erzeugen.")
    )
    inhalt = {k: kontext[k] for k in ("meta", "lernziele_schueler", "haupttext",
                                      "verstaendnisfragen") if kontext.get(k)}
    user = (
        f"{bilder_hinweis}\n\nErzeuge den Foliensatz `folien` zu dieser Einheit:\n\n"
        + json.dumps(inhalt, ensure_ascii=False, indent=2)
    )
    return _call(client, system, user, SCHEMA_F, max_tokens=12000)


def verdichte_folien(client, folien, ziel_max=16):
    """Zweite Stufe NUR bei zu vielen Folien: reduziert eine bestehende Liste.
    Das Modell honoriert Zahl-Obergrenzen beim Generieren schlecht, befolgt aber
    eine Reduktions-Aufgabe ('kuerze diese Liste auf N') zuverlaessig."""
    system = (
        "Du bist Fachdidaktikerin/Fachdidaktiker und verdichtest einen bestehenden "
        "Beamer-Foliensatz (MARP).\n" + REGELN + """
Folientypen bleiben gleich: abschnitt / inhalt / zitat / figur."""
    )
    user = (
        f"Der folgende Foliensatz hat {len(folien)} Folien - das ist zu viel. "
        f"Verdichte ihn auf HOECHSTENS {ziel_max} Folien (Zielbereich 12-16): fasse "
        "inhaltlich verwandte Folien zusammen und streiche Nebensaechliches. BEHALTE "
        "die Reihenfolge, die Abdeckung bis zum Schluss der Einheit und die wichtigsten "
        "figur-/zitat-Folien. Erfinde nichts dazu. Gib die reduzierte, vollstaendige "
        "Folienliste im selben Format zurueck:\n\n"
        + json.dumps({"folien": folien}, ensure_ascii=False, indent=2)
    )
    return _call(client, system, user, SCHEMA_F, max_tokens=12000)["folien"]


def generate_folien(unit: Path, log=print) -> dict:
    """Ergaenzt `folien` in einer bestehenden editorial.json (sichert .bak)."""
    ed_path = unit / "editorial.json"
    if not ed_path.exists():
        raise RuntimeError(f"{ed_path} nicht gefunden - zuerst Inhalt generieren.")
    data = json.loads(ed_path.read_text(encoding="utf-8"))
    if not data.get("haupttext"):
        raise RuntimeError("editorial.json hat keinen Haupttext - zuerst Inhalt generieren.")
    bilder = sorted(p.name for p in (unit / "images").glob("*") if p.is_file()) \
        if (unit / "images").is_dir() else []

    client = anthropic.Anthropic()
    log("  Folien destillieren ...")
    data["folien"] = stufe_folien(client, data, bilder)["folien"]
    if len(data["folien"]) > 18:
        log(f"  {len(data['folien'])} Folien -> verdichte auf hoechstens 16 ...")
        data["folien"] = verdichte_folien(client, data["folien"])

    (unit / "editorial.json.bak").write_text(ed_path.read_text(encoding="utf-8"), encoding="utf-8")
    ed_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"  {len(data['folien'])} Folien ergaenzt; bisherige editorial.json -> editorial.json.bak")
    return data


def main():
    ap = argparse.ArgumentParser(description="Generiert editorial.json aus units/<unit>/sources/ via Claude-API.")
    ap.add_argument("unit")
    ap.add_argument("--folien", action="store_true",
                    help="Nur die Praesentationsfolien (Feld `folien`) aus der bestehenden editorial.json erzeugen.")
    args = ap.parse_args()

    unit = Path(args.unit).resolve()
    if not unit.is_dir():
        sys.exit(f"FEHLER: {unit} nicht gefunden.")

    if args.folien:
        generate_folien(unit)
        print(f"\nFertig: Folien in {unit / 'editorial.json'} ergaenzt.")
        print("Bitte im UI pruefen, bevor der Foliensatz gebaut wird.")
        return

    data = generate_editorial(unit)

    ed_path = unit / "editorial.json"
    bisher = {}
    if ed_path.exists():
        try:
            bisher = json.loads(ed_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            pass
    uebernimm_titelseite(data, bisher)

    from src.validate import validate
    fehler, _ = validate(data, ROOT / "schema" / "editorial.schema.json")
    for f in fehler:
        print(f"  [Warnung] Schema: {f}")

    if ed_path.exists() and ed_path.read_text(encoding="utf-8").strip() not in ("", "{}"):
        (unit / "editorial.json.bak").write_text(ed_path.read_text(encoding="utf-8"), encoding="utf-8")
        print("  Bisherige editorial.json gesichert nach editorial.json.bak")

    ed_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFertig: {ed_path}")
    print("Bitte im UI pruefen (Fakten-Check!), bevor gebaut wird.")


if __name__ == "__main__":
    main()
