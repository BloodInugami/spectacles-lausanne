"""Théâtre Vidy-Lausanne (vidy.ch).

Site Next.js : les données sont dans <script id="__NEXT_DATA__">, avec des blocs
Gutenberg sérialisés en JSON à l'intérieur. La page Saison liste les spectacles
avec leurs publics (« jeune-public ») ; chaque fiche donne minAge et une ligne
par représentation avec un niveau de disponibilité (high/low/none/soon…).
"""
import json
import re

from commun import (Spectacle, Representation, telecharger, texte, age_depuis,
                    DISPO, COMPLET, PAS_OUVERT)

NOM = "Vidy"
BASE = "https://vidy.ch"
# Valeurs vues dans le CSS du site : card-calendar-availability-{free,high,low,none,soon}
NIVEAUX = {"free": DISPO, "high": DISPO, "low": DISPO, "none": COMPLET, "soon": PAS_OUVERT}


def donnees_next(page):
    brut = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page, re.S).group(1)
    return json.loads(brut)


def parcourir(o, visiter):
    """Parcourt le JSON, y compris les chaînes qui contiennent elles-mêmes du JSON."""
    if isinstance(o, dict):
        visiter(o)
        for v in o.values():
            parcourir(v, visiter)
    elif isinstance(o, list):
        for v in o:
            parcourir(v, visiter)
    elif isinstance(o, str) and o[:1] in "{[":
        try:
            parcourir(json.loads(o), visiter)
        except ValueError:
            pass


def recuperer():
    saison = donnees_next(telecharger(f"{BASE}/fr/saison/"))
    trouves = {}

    def visiter(o):
        lien = str(o.get("link", ""))
        publics = o.get("publics") or {}
        ids = [n.get("id") for n in publics.get("nodes", [])] if isinstance(publics, dict) else []
        if lien.startswith("/fr/evenement/") and "jeune-public" in ids:
            trouves[lien] = o

    parcourir(saison, visiter)
    return [lire_fiche(lien, info) for lien, info in trouves.items()]


def lire_fiche(lien, info):
    url = BASE + lien
    donnees = donnees_next(telecharger(url))
    ages, lignes = [], []

    def visiter(o):
        if "minAge" in o and o["minAge"]:
            ages.append(o["minAge"])
        rows = o.get("rows")
        if isinstance(rows, list) and rows and isinstance(rows[0], dict) and "availability" in rows[0]:
            lignes.extend(rows)

    parcourir(donnees, visiter)
    age_min, age_max = age_depuis(ages[0] if ages else "")
    image = (info.get("image") or {}).get("node") or {}
    sp = Spectacle(
        source="vidy", ident=lien.strip("/").split("/")[-1],
        titre=texte(info.get("title", "")), lieu=NOM, url=url,
        age_min=age_min, age_max=age_max,
        periode=texte(info.get("datesString", "")),
        billetterie=url,
        image=BASE + image["src"] if image.get("src") else "",
    )
    vus = set()
    for r in lignes:
        if r["date"] in vus:
            continue
        vus.add(r["date"])
        statut = NIVEAUX.get(r.get("availability"), COMPLET)
        if r.get("availability_date"):
            sp.ouverture = f"Ouverture billetterie : {r['availability_date']}"
        sp.representations.append(Representation(
            debut=r["date"].replace(" ", "T"), statut=statut,
            niveau=r.get("availability"), lien=r.get("ticket_link") or url))
    sp.representations.sort(key=lambda r: r.debut)
    return sp
