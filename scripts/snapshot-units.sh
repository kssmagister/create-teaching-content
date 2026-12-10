#!/bin/sh
# Auto-Snapshot der Unterrichtseinheiten (units/) ins ctc-Repo.
# Hintergrund: git laeuft NICHT im ctc-Container -> dieser Host-Cron sichert die
# authored Inhalte (editorial.json, sources/, images/) versioniert UND off-site
# (GitHub gh-ctc). Generiertes (out/, *.pdf, *.bak, kontext.json) ist via
# .gitignore ausgeschlossen. Regenerate-Laeufe sind damit jederzeit wiederherstellbar.
#
# Cron (Host, danru): */15 6-22 * * * /home/danru/projects/create-teaching-content/scripts/snapshot-units.sh >> /home/danru/projects/create-teaching-content/logs/units-snapshot.log 2>&1
set -e
REPO=/home/danru/projects/create-teaching-content
cd "$REPO" || exit 1
git add -A -- units/
if git diff --cached --quiet -- units/; then exit 0; fi   # nichts geaendert
git commit -q -m "units: Auto-Snapshot $(date '+%Y-%m-%d %H:%M')" -- units/
git push -q origin master 2>/dev/null || true             # best effort; lokaler Commit schuetzt auch ohne Netz
