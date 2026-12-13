#!/usr/bin/env python3
"""Code de sortie 0 si GitHub a lu les sites dans l'heure (ou est en train de le faire), 1 sinon.

Sert au passage rapide du PC, pour ne pas solliciter les théâtres deux fois.
L'état ne suffit pas pour le savoir : il n'est pas réécrit quand rien n'a changé.
"""
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

URL = ("https://api.github.com/repos/BloodInugami/spectacles-lausanne"
       "/actions/workflows/mise-a-jour.yml/runs?per_page=30")


def a_verifie(runs, maintenant):
    for r in runs:
        if r["event"] == "push":   # simple republication de la page, aucun site lu
            continue
        if r["status"] == "completed" and r["conclusion"] != "success":
            continue
        debut = datetime.fromisoformat(r["run_started_at"].replace("Z", "+00:00"))
        if maintenant - debut < timedelta(hours=1):
            return True
    return False


if __name__ == "__main__":
    try:
        with urllib.request.urlopen(URL, timeout=20) as rep:
            runs = json.load(rep)["workflow_runs"]
    except Exception as e:
        print(f"GitHub injoignable ({e}) : on vérifie depuis le PC", file=sys.stderr)
        sys.exit(1)
    sys.exit(0 if a_verifie(runs, datetime.now(timezone.utc)) else 1)
