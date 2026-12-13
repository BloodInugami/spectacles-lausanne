"""Séances de cinéma pensées pour les enfants, de Lausanne à Vevey.

- CityClub Pully : rubrique « P'tit CityClub » (une fiche par film, une ligne par séance avec « Réserver »).
- Cinémathèque suisse (Capitole, Lausanne) : cycles « Ciné-familles ».
- Cinérive (Astor à Vevey, Hollywood à Montreux) : séances « P'tites Planète(s) » pour les 3-6 ans.

Âges : les cinémas suisses notent « âge légal / âge suggéré » (« 0/6 ans », « 7 (7) ») ;
on retient l'âge suggéré comme âge minimum.
"""
import re
from datetime import date, datetime

from commun import Spectacle, Representation, telecharger, texte, normaliser, DISPO, COMPLET, INCONNU

MOIS = {m: i for i, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}


pannes = {}   # {cinéma: erreur} du dernier appel à recuperer()


def recuperer():
    films = []
    pannes.clear()
    for lire in (cityclub, cinematheque, cinerive):
        try:
            films += lire()
        except Exception as e:
            pannes[lire.__name__] = f"{lire.__name__} : {e!r}"   # un cinéma illisible ne prive pas des deux autres
    if len(pannes) == 3:
        raise RuntimeError("aucun cinéma lisible : " + " ; ".join(pannes.values()))
    return films


def prochaine_date(jour, mois, annee=None):
    """L'année est souvent absente : une date passée de plus de 4 mois est celle de l'an prochain,
    une date passée récente est simplement passée (elle sera écartée)."""
    if annee:
        return date(annee, mois, jour)
    aujourdhui = date.today()
    d = date(aujourdhui.year, mois, jour)
    return date(d.year + 1, mois, jour) if (aujourdhui - d).days > 120 else d


def cinema(source, ident, titre, lieu, url, **kw):
    return Spectacle(source=source, ident=ident, titre=titre, lieu=lieu, url=url, genre="cinema", **kw)


# --- CityClub Pully ---------------------------------------------------------------------------

def cityclub():
    liste = telecharger("https://www.cityclubpully.ch/?rubrique=le-ptit-cityclub")
    liste = liste[liste.rfind('id="prog-resultats"'):]
    films = []
    for article in re.findall(r'<article class="film">(.*?)</article>', liste, re.S):
        lien = re.search(r'<h3><a href="([^"]+)">(.*?)</a></h3>', article, re.S)
        if not lien:
            continue
        url, titre = lien.group(1), texte(lien.group(2))
        meta = texte((re.search(r'<p class="meta">(.*?)</p>', article, re.S) or [None, ""])[1])
        ages = re.search(r"(\d+)/(\d+) ans", meta)
        image = re.search(r'<img src="([^"]+)"', article)
        sp = cinema("cityclub", url.rstrip("/").split("/")[-1], titre, "CityClub Pully", url,
                    age_min=float(ages.group(2)) if ages else None,
                    duree=(re.search(r"\d+h\d*|\d+ min", meta) or [""])[0],
                    image=image.group(1).replace("&amp;", "&") if image else "",
                    billetterie=url, prix_adulte=10.0, prix_enfant=10.0,
                    prix_texte="10 CHF par entrée, 5 CHF dès le deuxième enfant")
        fiche = telecharger(url)
        bloc = fiche[fiche.find("fiche-seances"):]
        bloc = bloc[:bloc.find("</ul>")]
        for li in re.findall(r"<li>(.*?)</li>", bloc, re.S):
            quand = re.search(r'class="quand">\s*\w+\s+(\d+)\s+(\w+)(?:\s+(\d{4}))?\s*·\s*<b>(\d+)h(\d*)</b>', li)
            if not quand or quand.group(2).lower() not in MOIS:
                continue
            j, m, a, h, mi = quand.groups()
            d = prochaine_date(int(j), MOIS[m.lower()], int(a) if a else None)
            resa = re.search(r'<a class="btn" href="([^"]+)">\s*Réserver', li)
            statut = COMPLET if "complet" in texte(li).lower() else DISPO if resa else INCONNU
            sp.representations.append(Representation(
                debut=datetime(d.year, d.month, d.day, int(h), int(mi or 0)).isoformat(), statut=statut,
                lien=resa.group(1).replace("&amp;", "&") if resa else url))
        films.append(sp)
    return films


# --- Cinémathèque suisse ----------------------------------------------------------------------

def cinematheque():
    base = "https://live.cinematheque.ch"
    accueil = telecharger(base + "/")
    cycles = sorted(set(re.findall(r'\?category=(\d+-cine-familles[a-z-]*)', accueil)))
    films, images = {}, {}
    for cycle in cycles:
        page = re.sub(r"(?s)<(script|style|svg)[^>]*>.*?</\1>", "", telecharger(f"{base}/?category={cycle}"))
        # l'affiche est dans un lien vers le film, séparé du titre
        for slug, img in re.findall(r'<a href="/films/([^"]+)"[^>]*>\s*<div[^>]*>\s*<img\s+src="(/pictures/[^"]+)"', page):
            images.setdefault(slug, base + img)
        for bloc in page.split('<a href="/films/')[1:]:
            slug = bloc.split('"')[0]
            h3 = re.search(r"<h3[^>]*>\s*<a[^>]*>(.*?)</a>", bloc, re.S)
            if not h3:
                continue
            t = texte(bloc[:6000].split('<a href="/films/')[0])
            age = re.search(r"\b(\d{1,2}) \((\d{1,2})\)", t)
            sp = films.get(slug) or cinema(
                "cinematheque", slug, texte(h3.group(1)), "Cinémathèque (Capitole)", f"{base}/films/{slug}",
                age_min=float(age.group(2)) if age else None,
                duree=(re.search(r"\b(\d+)'", t) or [""])[0].replace("'", " min"),
                image=images.get(slug, ""), billetterie=f"{base}/films/{slug}",
                prix_adulte=15.0, prix_enfant=7.0)   # tarifs du Capitole : plein 15, enfant (moins de 12 ans) 7
            for j, m, h, mi in re.findall(r"\b(\d{1,2}) (" + "|".join(MOIS) + r") (\d\d):(\d\d)", t):
                d = prochaine_date(int(j), MOIS[m])
                debut = datetime(d.year, d.month, d.day, int(h), int(mi)).isoformat()
                if all(r.debut != debut for r in sp.representations):
                    sp.representations.append(Representation(debut=debut, statut=INCONNU, lien=sp.url))
            films[slug] = sp
    return list(films.values())


# --- Cinérive (Vevey) -------------------------------------------------------------------------

def cinerive():
    base = "https://cinerive.com"
    evenements = telecharger(base + "/fr/evenements")
    pages = sorted(set(re.findall(r'href="(?:https://cinerive\.com)?(/fr/PtitesPlanetes/[^"]+)"', evenements)))
    films = {}
    for chemin in pages:
        page = telecharger(base + chemin)
        # <title> : « P'TITES PLANÈTE(S) | JOYEUSE JUNGLE ! | Cinérive »
        morceaux = [m.strip() for m in texte(re.search(r"<title>(.*?)</title>", page, re.S).group(1)).split("|")]
        titre = morceaux[1] if len(morceaux) > 2 else chemin.split("/")[-1]
        titre = titre.capitalize() if titre.isupper() else titre
        image = re.search(r'<img[^>]+src="(/sites/default/files/styles/header_[^"]+)"', page)
        cle = normaliser(titre)
        sp = films.get(cle) or cinema(
            "cinerive", cle, titre, "Cinérive (Vevey, Montreux)", base + chemin,
            age_min=3.0, age_max=6.0, billetterie=base + chemin, prix_adulte=10.0, prix_enfant=10.0,
            image=base + image.group(1).replace("&amp;", "&") if image else "")
        # une séance = « Vevey - Astor <jour> <date> … lien Show/<id> … HH:MM » ; on ignore Monthey et Orbe
        for m in re.finditer(r'href="(https://ticketonline\.cinerive\.com/Cinerive/Show/\d+)"', page):
            avant = texte(page[max(0, m.start() - 900):m.start()])
            apres = texte(page[m.end():m.end() + 400])
            lieu_date = re.findall(r"(\w+) - \w+ \w+ (\d{1,2}) (\w+) (\d{4})", avant)
            heure = re.search(r"(\d\d):(\d\d)", apres)
            if not lieu_date or not heure or lieu_date[-1][0] not in ("Vevey", "Montreux") \
                    or lieu_date[-1][2].lower() not in MOIS:
                continue
            _, j, mo, a = lieu_date[-1]
            debut = datetime(int(a), MOIS[mo.lower()], int(j), int(heure.group(1)), int(heure.group(2))).isoformat()
            if all(r.debut != debut for r in sp.representations):
                sp.representations.append(Representation(debut=debut, statut=INCONNU, lien=m.group(1)))
        if sp.representations:
            films[cle] = sp
    return list(films.values())
