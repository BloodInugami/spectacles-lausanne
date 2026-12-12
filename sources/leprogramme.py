"""Agenda « Spectacle pour enfant / famille » de leprogramme.ch (canton de Vaud).

Sert de filet pour toutes les salles sans lecteur dédié. L'agenda ne publie pas
les places restantes : les représentations sont marquées INCONNU et le spectacle
apparaît « à vérifier ». On ne garde que les villes listées dans config.json
(Lausanne et alentours) ; le dédoublonnage avec les autres sources se fait dans lancer.py.
"""
import re
from datetime import datetime

from sources import billetteries
from commun import Spectacle, Representation, telecharger, texte, age_depuis, normaliser, INCONNU

BASE = "https://vd.leprogramme.ch/spectacle-enfants"
MOIS = {m: i for i, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}
DATE = r"(\d+)(?:er)?\s+(" + "|".join(MOIS) + r")\s+(\d{4})"


def recuperer(villes):
    premiere = telecharger(BASE)
    pages = max([int(p) for p in re.findall(r"spectacle-enfants\?page=(\d+)", premiere)] or [1])
    html_pages = [premiere] + [telecharger(f"{BASE}?page={p}") for p in range(2, pages + 1)]
    villes = {v.lower() for v in villes}

    resultats = {}
    for page in html_pages:
        for carte in re.finditer(r'<a href="([^"]+)" class="card card-spectacle[^"]*">(.*?)</a>', page, re.S):
            url, contenu = carte.groups()
            titre = texte(re.search(r'<h5 class="card-title">(.*?)</h5>', contenu, re.S).group(1))
            infos = re.search(r'<p class="card-text">(.*?)</p>', contenu, re.S).group(1)
            quand, _, ou = infos.partition("<br>")
            quand, ou = texte(quand), texte(ou)
            salle, _, ville = ou.rpartition(", ")
            if ville.lower() not in villes:
                continue
            desc = re.search(r'<p class="card-description">(.*?)</p>', contenu, re.S)
            desc = texte(desc.group(1)) if desc else ""
            age_min, age_max = age_depuis(desc[:80])
            image = re.search(r'<img src="([^"]+)"', contenu)
            # l'agenda a une fiche par date : on regroupe par titre et salle
            ident = f"{normaliser(titre)}@{normaliser(salle or ville)}"
            sp = Spectacle(
                source="leprogramme", ident=ident, titre=titre, lieu=salle or ville, url=url,
                age_min=age_min, age_max=age_max, periode=quand,
                billetterie=url, image=image.group(1) if image else "",
            )
            sp.representations = [Representation(debut=d, statut=INCONNU, lien=url) for d in dates(quand)]
            # même spectacle à plusieurs dates : l'agenda peut le lister plusieurs fois
            if sp.cle in resultats:
                resultats[sp.cle].representations += sp.representations
            else:
                resultats[sp.cle] = sp
    for sp in resultats.values():
        try:
            billetteries.enrichir(sp)
        except Exception:
            pass   # billetterie illisible : le spectacle reste « à vérifier »
    return list(resultats.values())


def dates(quand):
    """'Du 9 au 13 Décembre 2026' / 'Le 12 Décembre 2026 à 17:00 et 20:30' -> dates ISO (début et fin)."""
    q = quand.lower()
    trouvees = re.findall(DATE, q)
    if not trouvees:
        return []
    jour_fin, mois_fin, an_fin = trouvees[-1]
    fin = datetime(int(an_fin), MOIS[mois_fin], int(jour_fin))
    debut_m = re.match(r"du (\d+)(?:er)?\s+(?:(" + "|".join(MOIS) + r")\s+)?(?:(\d{4})\s+)?au", q)
    heure = re.search(r"à (\d\d):(\d\d)", q)
    h, mi = (int(heure.group(1)), int(heure.group(2))) if heure else (23, 59)
    if debut_m:
        j, m, a = debut_m.groups()
        debut = datetime(int(a or fin.year), MOIS[m] if m else fin.month, int(j))
        if debut > fin:   # « Du 30 décembre au 2 janvier 2027 »
            debut = debut.replace(year=debut.year - 1)
        # la date de fin à 23h59 garde le spectacle visible jusqu'à son dernier jour
        return [debut.replace(hour=h, minute=mi).isoformat(), fin.replace(hour=23, minute=59).isoformat()]
    return [fin.replace(hour=h, minute=mi).isoformat()]
