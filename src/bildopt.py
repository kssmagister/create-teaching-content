"""bildopt.py -- nicht-destruktive Bildoptimierung fuer den PDF-Build.

Typst bettet Bilder in Originalaufloesung ein; grosse Fotos blaehen das PDF auf
(ein 7-MB-PNG bleibt ein 7-MB-PNG im Dokument). Diese Stufe schreibt eine
verkleinerte/neu komprimierte *Build-Kopie* nach out/, waehrend das Original in
units/<unit>/images/ unberuehrt bleibt.

Politik (konservativ, druckscharf):
  - Laengste Kante auf max_px begrenzen (Default 2000 px ~= 300 dpi bei A4-Breite).
  - JPEG-Quelle                      -> JPEG (quality, optimize, progressive).
  - PNG mit *echter* Transparenz     -> bleibt PNG (Alpha wird gebraucht).
  - PNG opak, wenige Farben (Diagramm/Karte/Screenshot) -> bleibt PNG
                                        (JPEG wuerde an scharfen Kanten/Text ringen).
  - PNG opak, viele Farben (Foto)    -> JPEG (grosser Gewinn; fotografische
                                        Flaechen tragen keine feinen Glyphen).
  - Andere Formate / fehlendes Pillow -> verbatim kopiert.
Das Ergebnis wird nur behalten, wenn es kleiner ist als das Original; sonst wird
das Original verbatim kopiert. Jeder Fehler faellt auf verbatim zurueck, damit
der Build an einem einzelnen Bild nie scheitert.
"""
from pathlib import Path
import shutil

MAX_PX = 2000
JPEG_Q = 85
# Unter dieser Groesse lohnt die Neukodierung meist nicht -> nur bei Ueberbreite.
SKIP_UNDER_BYTES = 150 * 1024
# Opakes PNG mit mehr eindeutigen Farben als dies gilt als Foto -> JPEG.
# Flache Diagramme/Karten/Screenshots bleiben darunter und somit PNG.
DIAGRAM_MAX_COLORS = 16384


def optimize_image(src, out_dir, stem, max_px=MAX_PX, jpeg_q=JPEG_Q, log=print):
    """Schreibt eine PDF-optimierte Kopie von *src* nach *out_dir* unter dem
    Basisnamen *stem* (Endung richtet sich nach dem Zielformat). Gibt den reinen
    Dateinamen der geschriebenen Datei zurueck."""
    src = Path(src)
    verbatim = stem + src.suffix.lower()

    def _verbatim():
        shutil.copyfile(src, out_dir / verbatim)
        return verbatim

    ext = src.suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png"):
        return _verbatim()
    try:
        orig_bytes = src.stat().st_size
    except OSError:
        return _verbatim()

    try:
        from PIL import Image, ImageOps
    except Exception:
        return _verbatim()

    try:
        with Image.open(src) as im:
            im.load()
            im = ImageOps.exif_transpose(im)  # EXIF-Drehung einbrennen
            longest = max(im.size)
            oversized = longest > max_px
            # Kleine, nicht ueberbreite Bilder: nicht anfassen.
            if not oversized and orig_bytes < SKIP_UNDER_BYTES:
                return _verbatim()
            if oversized:
                scale = max_px / longest
                im = im.resize((max(1, round(im.size[0] * scale)),
                                max(1, round(im.size[1] * scale))), Image.LANCZOS)

            keep_png = False
            if ext == ".png":
                # 1) Echte Transparenz? (Alpha-Kanal, der nicht durchweg opak ist)
                real_alpha = False
                if im.mode in ("RGBA", "LA"):
                    real_alpha = im.getchannel("A").getextrema()[0] < 255
                elif im.mode == "P" and "transparency" in im.info:
                    real_alpha = True
                if real_alpha:
                    keep_png = True
                else:
                    # 2) Opak: Foto (viele Farben) -> JPEG; wenige Farben -> PNG.
                    colors = im.convert("RGB").getcolors(maxcolors=DIAGRAM_MAX_COLORS)
                    keep_png = colors is not None

            if keep_png:
                out_name = stem + ".png"
                im.save(out_dir / out_name, format="PNG", optimize=True)
            else:
                out_name = stem + ".jpg"
                im.convert("RGB").save(out_dir / out_name, format="JPEG",
                                       quality=jpeg_q, optimize=True, progressive=True)
    except Exception as e:
        log(f"  [Hinweis] Bild '{src.name}' nicht optimiert ({type(e).__name__}) - Original verwendet.")
        return _verbatim()

    # Nur behalten, wenn kleiner als das Original.
    try:
        opt_bytes = (out_dir / out_name).stat().st_size
    except OSError:
        return _verbatim()
    if opt_bytes >= orig_bytes:
        if out_name != verbatim:
            (out_dir / out_name).unlink(missing_ok=True)
        return _verbatim()

    log(f"  Bild '{src.name}': {orig_bytes/1024:.0f} KB -> {out_name} "
        f"{opt_bytes/1024:.0f} KB ({100*opt_bytes/orig_bytes:.0f} %)")
    return out_name
