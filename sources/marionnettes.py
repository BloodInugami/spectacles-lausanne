"""Théâtre des Marionnettes de Lausanne (marionnettes-lausanne.ch).

La page d'accueil liste la saison (titre, âge, durée, période). La billetterie
est sur Mapado : chaque page d'événement embarque un JSON (__NEXT_DATA__) avec
les dates et bookableStock. On fait correspondre les deux par titre.
"""
import json
import re
from datetime import date

from commun import (Spectacle, Representation, telecharger, texte, age_depuis, normaliser,
                    DISPO, COMPLET, PAS_OUVERT)

NOM = "Marionnettes"
SITE = "https://www.marionnettes-lausanne.ch/"
MAPADO = "https://billetterie-marionnettes-lausanne.mapado.com"
MOIS = {m: i for i, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}


def date_fr(t):
    m = re.search(r"(\d+)\s+(\w+)\s+(\d{4})", t)
    return date(int(m.group(3)), MOIS[m.group(2).lower()], int(m.group(1))) if m else None


def recuperer(a_relire=None, prix_connus=None):
    """a_relire(clé) -> bool : en passage rapide, on ne relit que les spectacles utiles.
    prix_connus : {clé: (adulte, enfant)} déjà lus, pour ne pas rouvrir chaque fiche."""
    accueil = telecharger(SITE)
    billetterie = telecharger(MAPADO + "/")
    evenements = {}
    for chemin in dict.fromkeys(re.findall(r'href="(/event/\d+-[^"]+)"', billetterie)):
        slug = re.sub(r"^/event/\d+-", "", chemin)
        evenements[normaliser(slug.replace("-", " "))] = MAPADO + chemin

    # Le spectacle en cours est dans un encadré à part, les autres dans une grille :
    # on découpe donc sur les <h2> et on retrouve la fiche par le titre.
    fiches = list(dict.fromkeys(re.findall(r'href="https://www\.marionnettes-lausanne\.ch/spectacle/([^/"]+)/"', accueil)))
    morceaux = re.split(r"<h2[^>]*>", accueil)
    resultats = []
    for avant, morceau in zip(morceaux, morceaux[1:]):
        titre = texte(morceau.split("</h2>")[0])
        infos = texte(morceau[:3000].split("<h2")[0])
        periode = re.search(r"Du \d+ \w+ \d{4} au \d+ \w+ \d{4}", infos)
        fin = date_fr(periode.group(0).split(" au ")[-1]) if periode else None
        if not fin or fin < date.today():
            continue
        age_min, age_max = age_depuis(infos)
        duree = re.search(r"(?:Env\. )?\d+ ?min\.?", infos)
        slug = next((s for s in fiches if normaliser(s).startswith(normaliser(titre))), normaliser(titre))
        image = re.findall(r'<img[^>]+src="([^"]+)"', avant)
        sp = Spectacle(
            source="marionnettes", ident=slug, titre=titre.capitalize() if titre.isupper() else titre,
            lieu=NOM, url=f"{SITE}spectacle/{slug}/" if slug in fiches else SITE,
            age_min=age_min, age_max=age_max, periode=periode.group(0),
            duree=duree.group(0) if duree else "",
            image=image[-1] if image else "",
        )
        if a_relire and not a_relire(sp.cle):
            continue
        lien = evenements.get(normaliser(titre))
        if lien:
            sp.billetterie = lien
            sp.representations = dates_mapado(lien)
        if prix_connus and sp.cle in prix_connus:
            sp.prix_adulte, sp.prix_enfant = prix_connus[sp.cle]
        elif sp.url != SITE:
            sp.prix_adulte, sp.prix_enfant = prix_fiche(sp.url)
        resultats.append(sp)
    return resultats


def prix_fiche(url):
    """« Prix d’entrée (enfant ou adulte): CHF 13.– » sur la fiche du spectacle."""
    t = texte(telecharger(url))
    m = re.search(r"Prix d.entrée\s*\(enfant ou adulte\)\s*:\s*CHF\s*(\d+)", t)
    if m:
        return float(m.group(1)), float(m.group(1))
    m = re.search(r"Prix d.entrée[^:]*:\s*CHF\s*(\d+)", t)
    return (float(m.group(1)), None) if m else (None, None)


def dates_mapado(url):
    page = telecharger(url)
    donnees = json.loads(re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page, re.S).group(1))
    dates = donnees["props"]["pageProps"]["entities"]["eventDates"]["hydra:member"]
    reps = []
    for d in dates:
        stock = d.get("bookableStock")
        if d.get("onSale") and stock:
            statut = DISPO
        elif d.get("status") in ("opened", "soldout") or stock == 0:
            statut = COMPLET
        else:
            statut = PAS_OUVERT
        debut = d["startDate"][:19]   # heure locale, on retire le fuseau
        reps.append(Representation(debut=debut, statut=statut, places=stock, lien=url))
    return sorted(reps, key=lambda r: r.debut)
