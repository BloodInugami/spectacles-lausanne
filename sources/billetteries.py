"""Lecture des places sur les billetteries vers lesquelles pointe l'agenda.

Pour chaque spectacle de leprogramme.ch, on suit le lien « billets » de sa fiche :
- toute page qui publie des données schema.org Event avec offers.availability
  (c'est le cas d'Infomaniak : Montbenon, BCV Concert Hall, saison ZigZag…) ;
- les fiches de l'Opéra de Lausanne (un bouton « Billetterie » ou « Complet » par date).
Sinon les places restent inconnues, mais le bouton Réserver mène au moins au bon site.

On ne lit que ce que les pages publient ouvertement (pas d'API à clé).
"""
import json
import re
from datetime import datetime

from commun import Representation, telecharger, texte, choisir_prix, DISPO, COMPLET, PAS_OUVERT

# Liens de la fiche agenda qui ne sont pas des billetteries
IGNORES = r"leprogramme|cdnjs|facebook|instagram|twitter|google|linkedin|whatsapp|youtube|apple\.com|pinterest|tiktok|x\.com"
SCHEMA = {
    "InStock": DISPO, "LimitedAvailability": DISPO, "OnlineOnly": DISPO, "InStoreOnly": DISPO,
    "SoldOut": COMPLET, "OutOfStock": COMPLET, "Discontinued": COMPLET,
    "PreOrder": PAS_OUVERT, "PreSale": PAS_OUVERT,
}
MOIS = {m: i for i, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}


def montant(x):
    return f"{float(x):g}"


def enrichir(sp):
    """Complète un spectacle de l'agenda : lien de billetterie, fourchette de prix et, si possible, places."""
    page = telecharger(sp.url)
    # « Tarif(s) : de chf 10 à 30.- » : une fourchette, sans dire qui paie quoi
    tarif = re.search(r"Tarif\(s\)\s*:\s*(?:de\s*)?chf\s*([\d.]+?)(?:\.-)?(?:\s*à\s*([\d.]+?))?\.?-", texte(page), re.I)
    if tarif:
        bas, haut = tarif.groups()
        sp.prix_texte = f"de {montant(bas)} à {montant(haut)} CHF" if haut else f"{montant(bas)} CHF"
    liens = [l for l in re.findall(r'href="(https?://[^"]+)"', page) if not re.search(IGNORES, l)]
    if not liens:
        return
    sp.billetterie = liens[0].replace("&amp;", "&")
    rafraichir(sp)


def rafraichir(sp):
    """Relit les places sur la billetterie déjà connue (sans repasser par l'agenda)."""
    lien = sp.billetterie
    if not lien or "leprogramme.ch" in lien:
        return
    page = telecharger(lien)
    reps = depuis_schema_org(page, lien) or (depuis_opera(page, lien) if "opera-lausanne.ch" in lien else [])
    if reps:
        sp.representations = reps
    prix_du_lieu(sp, page, lien)


def prix_du_lieu(sp, page, lien):
    """Prix adulte / enfant quand la page du lieu les détaille."""
    t = texte(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", "", page))
    if "cpo-ouchy.ch" in lien:
        # « 15CHF Tarif unique 9CHF Cultissime 8CHF Grand 8 5CHF Passculture »
        tarifs = [(l.strip(), float(p)) for p, l in re.findall(r"(\d+)\s*CHF\s+([A-Za-zÀ-ÿ' ]+?)(?=\s*\d+\s*CHF|\s+Jeune|$)", t)]
        sp.prix_adulte, sp.prix_enfant = choisir_prix(tarifs)
    elif "opera-lausanne.ch" in lien:
        m = re.search(r"CHF\s*:\s*([\d.]+)\s*-\s*([\d.]+)", t)
        if m:
            sp.prix_texte = f"de {montant(m.group(1))} à {montant(m.group(2))} CHF selon la catégorie de place"
        age = re.search(r"\bAge\s+(\d+)\b", t)
        if age and sp.age_min is None:
            sp.age_min = float(age.group(1))


def depuis_schema_org(page, lien):
    reps = {}
    for bloc in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            donnees = json.loads(bloc)
        except ValueError:
            continue
        for ev in donnees if isinstance(donnees, list) else [donnees]:
            if not isinstance(ev, dict) or "Event" not in str(ev.get("@type", "")) or not ev.get("startDate"):
                continue
            offres = ev.get("offers") or {}
            offres = offres if isinstance(offres, list) else [offres]
            dispos = [str(o.get("availability", "")).rsplit("/", 1)[-1] for o in offres if isinstance(o, dict)]
            statuts = [SCHEMA[d] for d in dispos if d in SCHEMA]
            if not statuts:
                continue
            statut = DISPO if DISPO in statuts else PAS_OUVERT if PAS_OUVERT in statuts else COMPLET
            debut = ev["startDate"][:19]   # heure locale, on retire le fuseau
            reps[debut] = Representation(debut=debut, statut=statut, lien=lien)
    return sorted(reps.values(), key=lambda r: r.debut)


def depuis_opera(page, lien):
    reps = []
    for bloc in page.split('<div class="date-booking date-booking--aside">')[1:]:
        bloc = bloc.split('<div class="content__')[0]   # s'arrêter avant la suite de la page
        jour = re.search(r'date-booking__number">(\d+)<', bloc)
        mois = re.search(r'date-booking__month">(\w+) (\d{4})<', bloc)
        heure = re.search(r'date-booking__time">(\d\d):(\d\d)<', bloc)
        if not (jour and mois and heure) or mois.group(1).lower() not in MOIS:
            continue
        debut = datetime(int(mois.group(2)), MOIS[mois.group(1).lower()], int(jour.group(1)),
                         int(heure.group(1)), int(heure.group(2)))
        bouton = re.search(r'<a href="([^"]+)" class="btn date-booking__button[^>]*>(.*?)</a>', bloc, re.S)
        complet = "complet" in texte(bloc).lower()
        statut = COMPLET if complet else DISPO if bouton else PAS_OUVERT
        reps.append(Representation(debut=debut.isoformat(), statut=statut,
                                   lien=bouton.group(1).replace("&amp;", "&") if bouton else lien))
    return reps
