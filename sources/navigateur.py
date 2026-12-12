"""Billetteries qui n'affichent leurs dates que dans un vrai navigateur (2.21, Arsenic).

On ouvre la page publique dans Chromium sans écran et on lit ce qu'une visiteuse verrait.
C'est plus lourd que le reste : lancer.py ne l'appelle qu'une fois tous les 3 jours
(config « navigateur_tous_les_n_jours ») et garde le dernier résultat entre-temps.
Si Playwright n'est pas installé, on ne fait rien : les spectacles restent « à vérifier ».
"""
import re
from datetime import date, datetime

from commun import Representation, politesse, DISPO, COMPLET

MOTIFS = (r"theatre221\.ch/events/", r"arsenic\.ch/(?:en/)?spectacle/")
MOIS_COURTS = {"janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7,
               "août": 8, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "déc": 12, "dec": 12}
EPUISE = re.compile(r"complet|sold|épuisé|full|disabled|unavailable", re.I)


def concerne(url):
    return any(re.search(m, url or "") for m in MOTIFS)


def disponible():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def lire(urls):
    """Renvoie {url: (représentations, tarifs)} ; tarifs = [(libellé, prix)…], vide si non affichés.
    Une page illisible est simplement absente du résultat."""
    from playwright.sync_api import sync_playwright
    resultats = {}
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        page = navigateur.new_page(locale="fr-CH")
        for url in urls:
            try:
                politesse(url)   # même délai qu'ailleurs (robots.txt du site, avec marge)
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                if "theatre221.ch" in url:
                    resultats[url] = (deux_vingt_et_un(page, url), tarifs_ticketack(page))
                else:
                    resultats[url] = (arsenic(page, url), [])
            except Exception:
                continue
        navigateur.close()
    return resultats


def deux_vingt_et_un(page, url):
    page.wait_for_selector(".dates-wrapper .date", state="attached", timeout=20000)
    badges = page.eval_on_selector_all(".dates-wrapper .date", """els => els.map(e => ({
        ymd: e.dataset.ymd, texte: e.textContent, classes: e.className}))""")
    reps = []
    for b in badges:
        heure = re.search(r"(\d\d):(\d\d)", b["texte"])
        if not b.get("ymd") or not heure:
            continue
        debut = f"{b['ymd']}T{heure.group(1)}:{heure.group(2)}:00"
        statut = COMPLET if EPUISE.search(b["texte"] + " " + b["classes"]) else DISPO
        reps.append(Representation(debut=debut, statut=statut, lien=url))
    return reps


def tarifs_ticketack(page):
    """Formulaire de réservation : « 0 x Tarif plein : 25.00 CHF », « 0 x Enfant (4 à 13 ans) : 10.00 CHF »."""
    try:
        t = " ".join(page.eval_on_selector(".pricings-form", "e => e.textContent").split())
    except Exception:
        return []
    # certains tarifs ont une description (avec ses propres « : » et « CHF ») avant le prix et le bouton « + »
    return [(l.strip(), float(p)) for l, p in re.findall(r"\d+\s*x\s*([^:]{2,80}?)\s*:[^+]*?([\d.]+)\s*CHF\s*\+", t)]


def arsenic(page, url):
    page.wait_for_selector(".reservation-content-item", state="attached", timeout=20000)
    items = page.eval_on_selector_all(".reservation-content-item", "els => els.map(e => e.textContent)")
    reps = {}
    for t in items:
        t = " ".join(t.split())
        m = re.search(r"(\d{1,2})\s+([a-zéû]+)\.?\s+(\d\d):(\d\d)", t.lower())
        mois = MOIS_COURTS.get(m.group(2)[:4]) or MOIS_COURTS.get(m.group(2)[:3]) if m else None
        if not mois:
            continue
        # l'année n'est pas affichée : on prend la prochaine occurrence de cette date
        annee = date.today().year
        if date(annee, mois, int(m.group(1))) < date.today().replace(day=1):
            annee += 1
        debut = datetime(annee, mois, int(m.group(1)), int(m.group(3)), int(m.group(4))).isoformat()
        statut = COMPLET if EPUISE.search(t) else DISPO
        reps[debut] = Representation(debut=debut, statut=statut, lien=url)
    return sorted(reps.values(), key=lambda r: r.debut)
