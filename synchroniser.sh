#!/bin/sh
# Mise à jour depuis le PC, lancée par les timers systemd :
#   ./synchroniser.sh           passage complet, une fois par jour
#   ./synchroniser.sh --rapide  passage rapide horaire, sauté si une vérification vient d'avoir lieu
# Le PC peut lire leprogramme.ch (qui bloque GitHub) ; il pousse l'état, GitHub republie la page.
set -e
cd "$(dirname "$0")"
TEMOIN=donnees/.dernier-passage   # date du dernier passage réussi sur ce PC

# un seul passage à la fois : le rapide renonce si un autre tourne, le complet attend son tour
exec 9>donnees/.verrou
if [ "$1" = "--rapide" ]; then
    flock -n 9 || { echo "Passage rapide sauté : un autre passage est en cours"; exit 0; }
    if [ -n "$(find "$TEMOIN" -mmin -45 2>/dev/null)" ]; then
        echo "Passage rapide sauté : le PC a vérifié il y a moins de 45 min"; exit 0
    fi
    if python3 github_recent.py; then
        echo "Passage rapide sauté : GitHub a vérifié dans l'heure"; exit 0
    fi
else
    flock 9
fi

git pull --rebase --quiet
.venv/bin/python lancer.py "$@"
touch "$TEMOIN"
git add donnees/etat.json donnees/verifications.json
git diff --cached --quiet || git commit --quiet -m "Mise à jour depuis le PC du $(date '+%F %H:%M')"
# si GitHub a poussé entre-temps, on garde la version du PC (elle seule lit l'agenda)
git push --quiet || { git pull --rebase -X theirs --quiet && git push --quiet; }
