"""FastAPI-Schicht: Units/Dateien verwalten, Build ausloesen, PDF liefern.

Bewusst duenn und Single-User (hinter Tailscale, keine Auth). Der Build
delegiert an build.py (Subprozess), damit die gesamte Render-Logik wiederverwendet wird.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
UNITS = ROOT / "units"
SCHEMA = ROOT / "schema" / "editorial.schema.json"
STATIC = Path(__file__).resolve().parent / "static"

sys.path.insert(0, str(ROOT))
from src.validate import validate  # noqa: E402
from src.markup import split_haupttext_md  # noqa: E402
from src import teile as tl  # noqa: E402

app = FastAPI(title="create-teaching-content")

INGEST_IMAGE = "create-teaching-content-ingest"
EXPORT_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "epub": "application/epub+zip",
    "odt": "application/vnd.oasis.opendocument.text",
    "html": "text/html; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

SLUG = re.compile(r"^[A-Za-z0-9._-]+$")
EDITORIAL_SKELETON = {
    "schema_version": "2.0",
    "meta": {"titel": "Neue Einheit", "fach": "", "stufe": ""},
    "lernziele": {"kognitiv": ["..."]},
    "haupttext": [{"typ": "text", "text": "..."}],
}


def _unit_dir(unit: str, create: bool = False) -> Path:
    if not SLUG.match(unit):
        raise HTTPException(400, "Ungültiger Unit-Name (nur A-Z, a-z, 0-9, . _ -).")
    d = UNITS / unit
    if create:
        d.mkdir(parents=True, exist_ok=True)
        return d
    if not d.is_dir():
        raise HTTPException(404, f"Unit '{unit}' nicht gefunden.")
    return d


def _safe_name(name: str) -> str:
    name = Path(name).name  # kein Pfad
    name = re.sub(r"[^A-Za-z0-9._ \-]", "_", name).strip()
    if not name:
        raise HTTPException(400, "Ungültiger Dateiname.")
    return name


def _list(dirpath: Path):
    return sorted(p.name for p in dirpath.glob("*") if p.is_file()) if dirpath.is_dir() else []


def _meta(d: Path) -> dict:
    """Kurzinfo aus editorial.json fuer die Oberflaeche (Titel, Fach, Stufe ...)."""
    try:
        data = json.loads((d / "editorial.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    meta = data.get("meta") or {}
    return {k: meta.get(k) for k in ("titel", "fach", "stufe", "dauer") if meta.get(k)}


def _outputs(d: Path) -> list:
    out = d / "out"
    if not out.is_dir():
        return []
    files = [p for p in out.glob("*") if p.is_file() and p.suffix.lstrip(".") in EXPORT_MEDIA_TYPES
             and p.name.startswith(d.name + "-")]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime} for p in files]


# ---- Seite -------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


# ---- Health ------------------------------------------------------------
@app.get("/api/health")
def health():
    ok, ver = False, None
    try:
        r = subprocess.run(["typst", "--version"], capture_output=True, text=True)
        ok, ver = r.returncode == 0, r.stdout.strip()
    except FileNotFoundError:
        pass
    return {"typst": ok, "typst_version": ver}


# ---- Teile-Auswahl -------------------------------------------------------
@app.get("/api/teile")
def list_teile():
    return [{"key": k, "label": lbl} for k, lbl in tl.TEILE]


def _ohne(payload: dict) -> list:
    """Teile-Auswahl aus dem Request (Liste weggelassener Teile) pruefen."""
    ohne = payload.get("ohne") or []
    if not isinstance(ohne, list):
        raise HTTPException(400, "ohne muss eine Liste sein.")
    try:
        return sorted(tl.parse_ohne(",".join(map(str, ohne))))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---- Units -------------------------------------------------------------
@app.get("/api/units")
def list_units():
    out = []
    if UNITS.is_dir():
        for d in sorted(UNITS.iterdir()):
            if d.is_dir():
                out.append({"name": d.name, "has_editorial": (d / "editorial.json").exists(),
                            "meta": _meta(d)})
    return out


@app.post("/api/units")
def create_unit(payload: dict = Body(...)):
    name = payload.get("name", "").strip()
    if not SLUG.match(name):
        raise HTTPException(400, "Ungültiger Unit-Name.")
    d = UNITS / name
    if d.exists():
        raise HTTPException(409, "Unit existiert bereits.")
    d.mkdir(parents=True)
    (d / "sources").mkdir()
    (d / "images").mkdir()
    (d / "editorial.json").write_text(
        json.dumps(EDITORIAL_SKELETON, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "name": name}


@app.get("/api/units/{unit}")
def unit_detail(unit: str):
    d = _unit_dir(unit)
    return {
        "name": unit,
        "sources": _list(d / "sources"),
        "images": _list(d / "images"),
        "pdfs": [p.name for p in sorted((d / "out").glob("*.pdf"))] if (d / "out").is_dir() else [],
        "has_editorial": (d / "editorial.json").exists(),
        "meta": _meta(d),
        "outputs": _outputs(d),
    }


# ---- editorial.json ----------------------------------------------------
@app.get("/api/units/{unit}/editorial", response_class=HTMLResponse)
def get_editorial(unit: str):
    d = _unit_dir(unit)
    f = d / "editorial.json"
    return HTMLResponse(f.read_text(encoding="utf-8") if f.exists() else "{}",
                        media_type="application/json")


@app.put("/api/units/{unit}/editorial")
def put_editorial(unit: str, payload: dict = Body(...)):
    d = _unit_dir(unit)
    try:
        data = payload if isinstance(payload, dict) else json.loads(payload)
    except (ValueError, TypeError):
        raise HTTPException(400, "Kein gültiges JSON.")
    errors, warnings = validate(data, SCHEMA)
    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings}
    (d / "editorial.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "warnings": warnings}


# ---- Fertiger Haupttext (Markdown-Upload) -------------------------------
@app.post("/api/units/{unit}/haupttext")
async def upload_haupttext(unit: str, file: UploadFile):
    """Ersetzt den `haupttext` in editorial.json durch ein bereits fertig
    gegliedertes Markdown-Dokument (z. B. selbst verfasster Text statt
    LLM-Generierung). Ueberschriften (#) werden zu Blockgrenzen, alle anderen
    Teile (Lernziele, Vorwissen, ...) bleiben unangetastet."""
    d = _unit_dir(unit)
    raw = (await file.read()).decode("utf-8", errors="replace")
    sections = split_haupttext_md(raw)
    if not sections:
        raise HTTPException(400, "Datei ist leer.")

    ed_path = d / "editorial.json"
    prev = ed_path.read_text(encoding="utf-8") if ed_path.exists() else None
    data = json.loads(prev) if prev else dict(EDITORIAL_SKELETON)
    data["haupttext"] = [{"typ": "text", "text": s} for s in sections]

    errors, warnings = validate(data, SCHEMA)
    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings}

    if prev is not None:
        (d / "editorial.json.bak").write_text(prev, encoding="utf-8")
    ed_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "bloecke": len(sections), "warnings": warnings}


# ---- Datei-Upload ------------------------------------------------------
@app.post("/api/units/{unit}/upload")
async def upload(unit: str, kind: str, files: list[UploadFile]):
    if kind not in ("sources", "images"):
        raise HTTPException(400, "kind muss 'sources' oder 'images' sein.")
    d = _unit_dir(unit)
    target = d / kind
    target.mkdir(exist_ok=True)
    saved = []
    for f in files:
        name = _safe_name(f.filename or "datei")
        (target / name).write_bytes(await f.read())
        saved.append(name)
    return {"ok": True, "saved": saved}


@app.delete("/api/units/{unit}/file")
def delete_file(unit: str, kind: str, name: str):
    if kind not in ("sources", "images"):
        raise HTTPException(400, "kind muss 'sources' oder 'images' sein.")
    d = _unit_dir(unit)
    p = d / kind / _safe_name(name)
    if p.exists():
        p.unlink()
    return {"ok": True}


# ---- LLM-Generierung (Schritt 3: agent.py) ------------------------------
@app.post("/api/units/{unit}/generate")
def generate(unit: str):
    d = _unit_dir(unit)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(400, "ANTHROPIC_API_KEY ist nicht gesetzt (.env pruefen).")
    if not _list(d / "sources"):
        raise HTTPException(400, "Keine Dateien in sources/ - zuerst Rohmaterial hochladen.")
    cmd = [sys.executable, str(ROOT / "agent.py"), f"units/{unit}"]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    log = (res.stdout + res.stderr).strip()
    ok = res.returncode == 0 and (d / "editorial.json").exists()
    editorial = (d / "editorial.json").read_text(encoding="utf-8") if ok else None
    return {"ok": ok, "log": log, "editorial": editorial}


# ---- Build -------------------------------------------------------------
@app.post("/api/units/{unit}/build")
def build(unit: str, payload: dict = Body(default={})):
    d = _unit_dir(unit)
    variant = payload.get("variant", "teacher")
    solutions = bool(payload.get("solutions", False))
    if variant not in ("teacher", "student"):
        raise HTTPException(400, "variant muss 'teacher' oder 'student' sein.")
    ohne = _ohne(payload)
    cmd = [sys.executable, str(ROOT / "build.py"), f"units/{unit}", "--variant", variant]
    if solutions:
        cmd.append("--solutions")
    if ohne:
        cmd += ["--ohne", ",".join(ohne)]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    suffix = tl.datei_suffix(variant, solutions, ohne)
    pdf = f"{unit}-{suffix}.pdf"
    ok = res.returncode == 0 and (d / "out" / pdf).exists()
    return {
        "ok": ok,
        "pdf": pdf if ok else None,
        "log": (res.stdout + res.stderr).strip(),
    }


@app.get("/api/units/{unit}/pdf/{name}")
def get_pdf(unit: str, name: str, inline: bool = False):
    d = _unit_dir(unit)
    p = d / "out" / _safe_name(name)
    if not p.exists() or p.suffix != ".pdf":
        raise HTTPException(404, "PDF nicht gefunden.")
    return FileResponse(p, media_type="application/pdf", filename=name,
                        content_disposition_type="inline" if inline else "attachment")


@app.get("/api/units/{unit}/image/{name}")
def get_image(unit: str, name: str):
    """Vorschau fuer Bilder aus images/ (Thumbnails, Titelseiten-Vorschau)."""
    d = _unit_dir(unit)
    p = d / "images" / _safe_name(name)
    if not p.is_file():
        raise HTTPException(404, "Bild nicht gefunden.")
    return FileResponse(p)


# ---- Ingestion (ingest.py, Docling per Docker-outside-of-Docker) -------
@app.post("/api/units/{unit}/ingest")
def ingest_unit(unit: str):
    """Startet ingest.py als Sibling-Container ueber den gemounteten
    Docker-Socket (Docling laeuft bewusst in einem separaten, schweren
    Image, siehe docker-compose.yml/Dockerfile.ingest). Der Mount-Pfad muss
    Host-absolut sein, da der Docker-Daemon Bind-Mounts gegen den Host
    aufloest, nicht gegen die Sicht dieses Containers."""
    d = _unit_dir(unit)
    if not _list(d / "sources"):
        raise HTTPException(400, "Keine Dateien in sources/ - zuerst Rohmaterial hochladen.")
    host_dir = os.environ.get("HOST_PROJECT_DIR")
    if not host_dir:
        raise HTTPException(500, "HOST_PROJECT_DIR ist nicht gesetzt (.env pruefen).")
    cmd = ["docker", "run", "--rm", "-v", f"{host_dir}/units:/app/units",
           INGEST_IMAGE, "python", "ingest.py", f"units/{unit}"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        raise HTTPException(500, "'docker' nicht gefunden (Docker-CLI fehlt im Image).")
    except subprocess.TimeoutExpired:
        return {"ok": False, "log": "Zeitlimit (10 Min.) ueberschritten."}
    return {"ok": res.returncode == 0, "log": (res.stdout + res.stderr).strip()}


# ---- Export (export.py, Pandoc) -----------------------------------------
@app.post("/api/units/{unit}/export")
def export_unit(unit: str, payload: dict = Body(default={})):
    d = _unit_dir(unit)
    fmt = payload.get("format", "docx")
    variant = payload.get("variant", "teacher")
    solutions = bool(payload.get("solutions", False))
    if fmt not in ("docx", "epub", "odt"):
        raise HTTPException(400, "format muss 'docx', 'epub' oder 'odt' sein.")
    if variant not in ("teacher", "student"):
        raise HTTPException(400, "variant muss 'teacher' oder 'student' sein.")
    ohne = _ohne(payload)
    cmd = [sys.executable, str(ROOT / "export.py"), f"units/{unit}",
           "--format", fmt, "--variant", variant]
    if solutions:
        cmd.append("--solutions")
    if ohne:
        cmd += ["--ohne", ",".join(ohne)]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    suffix = tl.datei_suffix(variant, solutions, ohne)
    name = f"{unit}-{suffix}.{fmt}"
    ok = res.returncode == 0 and (d / "out" / name).exists()
    return {"ok": ok, "file": name if ok else None, "log": (res.stdout + res.stderr).strip()}


# ---- Foliensatz (slides.py, MARP) ---------------------------------------
@app.post("/api/units/{unit}/slides")
def slides_unit(unit: str, payload: dict = Body(default={})):
    """Baut einen MARP-Foliensatz (HTML). Fehlt das Feld `folien` in
    editorial.json (oder regenerate=true), wird es zuvor via agent.py --folien
    aus der bestehenden Einheit destilliert (ein Claude-Aufruf)."""
    d = _unit_dir(unit)
    ed_path = d / "editorial.json"
    if not ed_path.exists():
        raise HTTPException(400, "Keine editorial.json - zuerst Inhalt erzeugen.")
    try:
        data = json.loads(ed_path.read_text(encoding="utf-8"))
    except ValueError:
        raise HTTPException(400, "editorial.json ist kein gültiges JSON.")
    if not data.get("haupttext"):
        raise HTTPException(400, "editorial.json hat keinen Haupttext - zuerst Inhalt erzeugen.")

    regenerate = bool(payload.get("regenerate", False))
    log = ""
    if regenerate or not data.get("folien"):
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise HTTPException(400, "ANTHROPIC_API_KEY ist nicht gesetzt (.env pruefen).")
        gen = subprocess.run([sys.executable, str(ROOT / "agent.py"), f"units/{unit}", "--folien"],
                             cwd=ROOT, capture_output=True, text=True)
        log = (gen.stdout + gen.stderr).strip()
        if gen.returncode != 0:
            return {"ok": False, "file": None, "log": log or "Folien-Generierung fehlgeschlagen."}

    res = subprocess.run([sys.executable, str(ROOT / "slides.py"), f"units/{unit}"],
                         cwd=ROOT, capture_output=True, text=True)
    log = (log + "\n" + (res.stdout + res.stderr)).strip()
    name = f"{unit}-slides.html"
    ok = res.returncode == 0 and (d / "out" / name).exists()
    return {"ok": ok, "file": name if ok else None, "log": log}


@app.get("/api/units/{unit}/out/{name}")
def get_out_file(unit: str, name: str):
    """Download fuer export.py-Ausgaben (DOCX/EPUB/ODT); PDFs bleiben ueber
    /pdf/{name} erreichbar."""
    d = _unit_dir(unit)
    p = d / "out" / _safe_name(name)
    ext = p.suffix.lstrip(".")
    if not p.exists() or ext not in EXPORT_MEDIA_TYPES:
        raise HTTPException(404, "Datei nicht gefunden.")
    # HTML/Markdown inline ausliefern (Folien-Vorschau im iframe); Office-Formate
    # als Download. Der Download-Link im UI traegt zusaetzlich das Attribut download.
    inline = ext in ("html", "md")
    return FileResponse(p, media_type=EXPORT_MEDIA_TYPES[ext], filename=name,
                        content_disposition_type="inline" if inline else "attachment")


# ---- content-studio-Hub: Transkripte als Quelle ------------------------
HUB_URL = os.environ.get("CS_API_URL", "").rstrip("/")
HUB_KEY = os.environ.get("CS_API_KEY", "")


def _hub_get(path: str, timeout: float = 60.0):
    """GET gegen den content-studio-Hub (mit X-API-Key). Fehler -> HTTPException."""
    if not HUB_URL:
        raise HTTPException(503, "content-studio ist nicht konfiguriert (CS_API_URL fehlt).")
    req = urllib.request.Request(HUB_URL + path)
    if HUB_KEY:
        req.add_header("X-API-Key", HUB_KEY)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise HTTPException(502, "content-studio lehnt den Zugriff ab (CS_API_KEY falsch?).")
        raise HTTPException(502, f"content-studio-Fehler: HTTP {e.code}.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(504, f"content-studio nicht erreichbar: {type(e).__name__}.")


@app.get("/api/hub/transcripts")
def hub_transcripts(q: str = "", limit: int = 25):
    """Transkripte aus content-studio: mit q eine semantische Suche, sonst die
    neuesten. Einheitliche Form fuer die Auswahl-UI."""
    limit = max(1, min(limit, 50))
    q = (q or "").strip()
    if q:
        hits = _hub_get(f"/search?q={urllib.parse.quote(q)}&limit={limit}")
        return [{
            "id": h.get("transcript_id"), "title": h.get("title") or "(ohne Titel)",
            "app": h.get("app"), "provider": h.get("provider"),
            "snippet": h.get("snippet") or "", "score": h.get("score"),
            "created_at": h.get("created_at"), "chars": None,
        } for h in hits]
    rows = _hub_get(f"/transcripts?limit={limit}")
    return [{
        "id": t.get("id"), "title": t.get("title") or "(ohne Titel)",
        "app": t.get("app"), "provider": t.get("provider"),
        "snippet": "", "score": None,
        "created_at": t.get("created_at"), "chars": t.get("chars"),
    } for t in rows]


@app.post("/api/units/{unit}/from-transcript")
def from_transcript(unit: str, payload: dict = Body(...)):
    """Holt ein Transkript aus content-studio und legt es als Quelle
    (sources/<titel>.md) in der Einheit ab -- danach normaler generate-Lauf."""
    d = _unit_dir(unit)
    tid = str(payload.get("id") or "").strip()
    if not tid:
        raise HTTPException(400, "transcript id fehlt.")
    t = _hub_get(f"/transcripts/{urllib.parse.quote(tid)}")
    text = (t.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Transkript hat keinen Text.")
    title = str(t.get("title") or payload.get("title") or tid).strip()
    app_tag = t.get("app") or "content-studio"
    src_url = t.get("source_url") or ""
    base = _safe_name(title)[:80] or "transkript"
    src_dir = d / "sources"
    src_dir.mkdir(exist_ok=True)
    name = f"{base}.md"
    i = 2
    while (src_dir / name).exists():
        name = f"{base} ({i}).md"
        i += 1
    herkunft = f"app={app_tag}" + (f", {src_url}" if src_url else "")
    body = f"# {title}\n\n<!-- Quelle: content-studio ({herkunft}) -->\n\n{text}\n"
    (src_dir / name).write_text(body, encoding="utf-8")
    return {"ok": True, "saved": name, "chars": len(text), "title": title}


# Gebuendelte Fonts (dieselben wie im PDF) fuer die Oberflaeche
FONTS = ROOT / "assets" / "fonts"
if FONTS.is_dir():
    app.mount("/fonts", StaticFiles(directory=FONTS), name="fonts")

# Statische Assets (optional, falls spaeter benoetigt)
if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
