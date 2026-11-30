"""Teile-Auswahl fuer build.py/export.py: welche Rubriken ins Dokument kommen.

Standard: alles. Mit --ohne lassen sich einzelne Teile weglassen, z. B.
    python build.py units/<unit> --ohne lernziele,glossar
Das Titelblatt ist immer dabei; Loesungen steuert weiterhin --solutions.
"""

# (Schluessel, Anzeige) in der Reihenfolge der Dramaturgie
TEILE = [
    ("lernziele", "Lernziele"),
    ("lernziele_schueler", "Lernziele für Schüler"),
    ("inhaltsverzeichnis", "Inhaltsverzeichnis"),
    ("lehrerhinweise", "Lehrerhinweise"),
    ("vorwissen", "Vorwissen"),
    ("einleitung", "Einleitung"),
    ("haupttext", "Haupttext"),
    ("verstaendnisfragen", "Verständnisfragen"),
    ("aufgaben", "Aufgaben"),
    ("glossar", "Glossar"),
    ("bibliografie", "Bibliografie"),
    ("verzeichnisse", "Bild-/Tabellenverzeichnis"),
]
SCHLUESSEL = [k for k, _ in TEILE]


def parse_ohne(text):
    """'a,b' -> {'a', 'b'}; unbekannte Schluessel -> ValueError."""
    ohne = {t.strip().lower() for t in (text or "").split(",") if t.strip()}
    unbekannt = ohne - set(SCHLUESSEL)
    if unbekannt:
        raise ValueError(f"Unbekannte Teile: {', '.join(sorted(unbekannt))} "
                         f"(erlaubt: {', '.join(SCHLUESSEL)})")
    return ohne


def datei_suffix(variant, solutions, ohne):
    """Dateinamen-Suffix: teacher | teacher-loesung | ...-auswahl (bei Teilauswahl)."""
    return variant + ("-loesung" if solutions else "") + ("-auswahl" if ohne else "")


def haupttext_titel(meta):
    return (meta.get("haupttext_titel") or "").strip() or "Haupttext"
