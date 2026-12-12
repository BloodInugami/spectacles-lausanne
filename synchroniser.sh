#!/bin/sh
# Mise à jour depuis le PC : lancée chaque jour par le timer systemd.
# Le PC peut lire leprogramme.ch (qui bloque GitHub) ; il pousse l'état, GitHub republie la page.
set -e
cd "$(dirname "$0")"
git pull --rebase --quiet
.venv/bin/python lancer.py
git add donnees/etat.json
git diff --cached --quiet || git commit --quiet -m "Mise à jour depuis le PC du $(date +%F)"
# si GitHub a poussé entre-temps, on garde la version du PC (elle seule lit l'agenda)
git push --quiet || { git pull --rebase -X theirs --quiet && git push --quiet; }
