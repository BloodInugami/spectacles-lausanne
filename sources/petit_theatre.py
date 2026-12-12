"""Le Petit Théâtre de Lausanne (lepetittheatre.ch).

La page Programme liste les spectacles de la saison. Chaque fiche contient un
bouton par représentation avec data-stock (places restantes), data-is-bookable
et la date dans data-querystring. Quand la billetterie n'est pas ouverte, les
boutons affichent « Complet » mais la fiche porte « Ouverture billetterie : … ».
"""
import html
import re
from datetime import datetime

from commun import (Spectacle, Representation, telecharger, texte, age_depuis,
                    DISPO, COMPLET, PAS_OUVERT)

NOM = "Petit Théâtre"
BASE = "https://lepetittheatre.ch"


def recuperer():
    prog = telecharger(f"{BASE}/programme/")
    # On s'arrête aux « Saisons passées » pour ne garder que la saison en cours
    prog = prog.split("Saisons passées")[0]
    slugs = list(dict.fromkeys(re.findall(r'href="https://lepetittheatre\.ch/spectacle/([^/"?]+)/', prog)))
    return [lire_fiche(s) for s in slugs]


def lire_fiche(slug):
    url = f"{BASE}/spectacle/{slug}/"
    page = telecharger(url)
    titre = texte(re.search(r"<title>(.*?)</title>", page, re.S).group(1)).split(" – ")[0]

    entete = texte(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", "", page.split('class="main-content')[0]))
    periode = re.search(r"Du \d+ \w+(?: \d{4})? au \d+ \w+ \d{4}", entete)
    age_txt = re.search(r"Dès [\d,]+ ans?", entete) or re.search(r"\d+ à \d+ ans", entete)
    duree = re.search(r"(\d+ minutes(?: environ)?)", entete)
    ouverture = re.search(r"Ouverture billetterie\s*:\s*([^<\"]{3,40}?\d{4})", html.unescape(page))
    image = re.search(r'"@id":"#primaryimage","url":"([^"]+)"', page)

    age_min, age_max = age_depuis(age_txt.group(0) if age_txt else "")
    sp = Spectacle(
        source="petit-theatre", ident=slug, titre=titre, lieu=NOM, url=url,
        age_min=age_min, age_max=age_max,
        periode=periode.group(0) if periode else "",
        duree=duree.group(1) if duree else "",
        ouverture=f"Ouverture billetterie : {ouverture.group(1).strip()}" if ouverture else "",
        billetterie=url, image=image.group(1).replace("\\/", "/") if image else "",
    )

    for b in re.finditer(r"<button(.*?)>(.*?)</button>", page, re.S):
        attrs = dict(re.findall(r'data-([\w-]+)="([^"]*)"', b.group(1)))
        if "querystring" not in attrs or attrs.get("type", "").lower() not in ("publique", "mixte"):
            continue
        q = html.unescape(attrs["querystring"])
        m = re.search(r"_REP_DateETHeure=(\d\d)/(\d\d)/(\d{4}) (\d\d):(\d\d)", q)
        if not m:
            continue
        j, mo, a, h, mi = map(int, m.groups())
        debut = datetime(a, mo, j, h, mi).isoformat()
        stock = int(attrs.get("stock") or 0)
        # data-is-bookable n'est pas fiable : c'est le bouton actif « Je reserve » qui compte
        reservable = "btn--active" in b.group(1) and "reserv" in texte(b.group(2)).lower()
        if reservable and stock > 0:
            statut = DISPO
        elif sp.ouverture:
            statut = PAS_OUVERT
        else:
            statut = COMPLET
        sp.representations.append(Representation(debut=debut, statut=statut,
                                                 places=stock if reservable else None, lien=url))
    return sp
