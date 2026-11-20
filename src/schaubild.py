"""Hilfsfunktionen fuer den Blocktyp `schaubild` (Knoten + Kanten).

Gemeinsam genutzt von build.py (PDF) und export.py (DOCX/EPUB/ODT):
- pruefe(): strukturelle Fehler finden (doppelte IDs/Positionen, tote Kanten)
- beschreibe(): Textfassung fuer Alt-Text (PDF/UA) und Export
"""

MARKS = {
    ("pfeil", False): "->",
    ("pfeil", True): "-->",
    ("doppelpfeil", False): "<->",
    ("doppelpfeil", True): "<-->",
    ("linie", False): "-",
    ("linie", True): "--",
}


def marks(kante: dict) -> str:
    return MARKS.get((kante.get("art", "pfeil"), bool(kante.get("gestrichelt"))), "->")


def pruefe(blk: dict) -> tuple[list, list]:
    """Gibt (gueltige_kanten, warnungen) zurueck. Kanten mit unbekannten
    Knoten werden verworfen; doppelte IDs/Positionen nur gemeldet."""
    name = blk.get("beschriftung") or "ohne Beschriftung"
    warnungen = []
    ids, positionen = {}, {}
    for k in blk["knoten"]:
        if k["id"] in ids:
            warnungen.append(f"Schaubild '{name}': Knoten-ID '{k['id']}' doppelt.")
        ids[k["id"]] = k
        p = (k["zeile"], k["spalte"])
        if p in positionen:
            warnungen.append(f"Schaubild '{name}': '{k['id']}' und '{positionen[p]}' "
                             f"liegen auf derselben Position (Zeile {p[0]}, Spalte {p[1]}).")
        positionen[p] = k["id"]
    kanten = []
    for e in blk.get("kanten", []):
        fehlend = [x for x in (e["von"], e["nach"]) if x not in ids]
        if fehlend:
            warnungen.append(f"Schaubild '{name}': Kante {e['von']} -> {e['nach']} verweist auf "
                             f"unbekannte Knoten {fehlend} - weggelassen.")
            continue
        kanten.append(e)
        if not e.get("biegung"):
            for andere in _knoten_auf_strecke(ids[e["von"]], ids[e["nach"]], blk["knoten"]):
                warnungen.append(f"Schaubild '{name}': Kante {e['von']} -> {e['nach']} läuft durch "
                                 f"Knoten '{andere}' - Layout anpassen oder 'biegung' setzen.")
    return kanten, warnungen


def _knoten_auf_strecke(a: dict, b: dict, knoten: list) -> list:
    """IDs der Knoten, deren Rasterpunkt echt zwischen a und b auf der
    geraden Verbindung liegt (dort wuerde der Pfeil den Kasten kreuzen)."""
    ax, ay, bx, by = a["spalte"], a["zeile"], b["spalte"], b["zeile"]
    treffer = []
    for k in knoten:
        if k["id"] in (a["id"], b["id"]):
            continue
        kx, ky = k["spalte"], k["zeile"]
        kreuz = (bx - ax) * (ky - ay) - (by - ay) * (kx - ax)
        zwischen = min(ax, bx) <= kx <= max(ax, bx) and min(ay, by) <= ky <= max(ay, by)
        if kreuz == 0 and zwischen:
            treffer.append(k["id"])
    return treffer


def entzerre_gegenkanten(kanten: list) -> list:
    """Hin- und Rueckkante zwischen denselben Knoten (a->b und b->a) wuerden
    sich ueberlagern, wenn nicht beide gebogen sind. Dann bekommen beide
    biegung 20 (gleiches Vorzeichen = wegen der Gegenrichtung entgegengesetzte
    Seiten). Gibt Kopien zurueck; editorial.json bleibt unveraendert."""
    kanten = [dict(e) for e in kanten]
    for i, e in enumerate(kanten):
        for f in kanten[i + 1:]:
            if (e["von"], e["nach"]) == (f["nach"], f["von"]) and not (e.get("biegung") and f.get("biegung")):
                e["biegung"] = f["biegung"] = 20
    return kanten


def beschreibe(blk: dict, kanten: list | None = None) -> str:
    """Textfassung der Struktur, z. B. fuer Screenreader."""
    if kanten is None:
        kanten, _ = pruefe(blk)
    txt = {k["id"]: " ".join(k["text"].split()) for k in blk["knoten"]}
    teile = []
    if blk.get("beschriftung"):
        teile.append(f"Schaubild: {blk['beschriftung']}.")
    teile.append("Elemente: " + "; ".join(txt[k["id"]] for k in blk["knoten"]) + ".")
    bez = []
    for e in kanten:
        a, b = txt[e["von"]], txt[e["nach"]]
        art = e.get("art", "pfeil")
        if art == "pfeil":
            s = f"von {a} zu {b}"
        elif art == "doppelpfeil":
            s = f"wechselseitig zwischen {a} und {b}"
        else:
            s = f"Verbindung zwischen {a} und {b}"
        if e.get("text"):
            s += f" ({e['text']})"
        bez.append(s)
    if bez:
        teile.append("Beziehungen: " + "; ".join(bez) + ".")
    return " ".join(teile)
