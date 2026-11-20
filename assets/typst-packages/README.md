# Gebündelte Typst-Pakete

Lokale Kopie der benötigten `@preview`-Pakete, damit der Build ohne Netz und
reproduzierbar läuft. `build.py` übergibt diesen Ordner per
`--package-cache-path` an Typst; Typst lädt dann nichts herunter.

| Paket | Version | Lizenz | Zweck |
|---|---|---|---|
| fletcher | 0.6.0 | MIT | Schaubilder (Knoten + Pfeile), Blocktyp `schaubild` |
| cetz | 0.5.3 | LGPL-3.0-or-later | Zeichen-Engine, Abhängigkeit von fletcher |
| oxifmt | 1.0.0 | MIT OR Apache-2.0 | Abhängigkeit von cetz |

Lizenztexte liegen jeweils im Paketordner (`LICENSE*`).

**Aktualisieren:** Version im `#import` in `templates/theme.typ` anheben, einmal
mit `typst compile --package-cache-path /tmp/pk …` kompilieren (lädt Paket und
Abhängigkeiten nach `/tmp/pk/preview/…`), den Inhalt hierher kopieren und alte
Versionen löschen.
