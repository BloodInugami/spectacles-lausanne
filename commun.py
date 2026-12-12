"""Outils partagés : téléchargement, modèle de données, petites aides de parsing."""
import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, asdict
from datetime import datetime

UA = "spectacles-lausanne/1.0 (veille personnelle, une famille ; +https://github.com/BloodInugami/spectacles-lausanne)"

# Politesse envers les sites : on suit leur robots.txt, avec de la marge
MARGE = 1.5            # Crawl-delay demandé × 1,5
DELAI_MINIMUM = 3.0    # secondes entre deux pages d'un même site, même sans consigne
_robots = {}           # domaine -> (délai, [chemins interdits])
_dernier_acces = {}    # domaine -> instant de la dernière requête
_en_retrait = set()    # domaines qui ont refusé (403/429) : on n'y retourne pas avant le prochain passage


class SiteEnRetrait(Exception):
    """Le site a refusé ou interdit l'accès : on le laisse tranquille."""

# Statut d'une représentation
DISPO = "dispo"
COMPLET = "complet"
PAS_OUVERT = "pas_ouvert"
INCONNU = "inconnu"        # source qui ne publie pas les places (agenda)

# Statut global d'un spectacle (calculé à partir des représentations)
OUVERT = "ouvert"          # au moins une représentation future avec des places
TOUT_COMPLET = "complet"   # billetterie ouverte mais plus rien
BIENTOT = "bientot"        # billetterie pas encore ouverte
PASSE = "passe"            # toutes les dates sont passées
A_VERIFIER = "a_verifier"  # places inconnues, à vérifier sur le site du lieu


def _brut(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def regles(domaine):
    """(délai à respecter, chemins interdits) d'après le robots.txt du site, section « User-agent: * »."""
    if domaine not in _robots:
        delai, interdits = DELAI_MINIMUM, []
        try:
            robots = _brut(f"https://{domaine}/robots.txt")
        except Exception:
            robots = ""
        pour_tous = False
        for ligne in robots.splitlines():
            cle, _, valeur = ligne.split("#")[0].partition(":")
            cle, valeur = cle.strip().lower(), valeur.strip()
            if cle == "user-agent":
                pour_tous = valeur == "*"
            elif pour_tous and cle == "crawl-delay":
                try:
                    delai = max(delai, float(valeur) * MARGE)
                except ValueError:
                    pass
            elif pour_tous and cle == "disallow" and valeur:
                interdits.append(valeur)
        _robots[domaine] = (delai, interdits)
        _dernier_acces[domaine] = time.monotonic()
    return _robots[domaine]


def politesse(url):
    """À appeler avant chaque page : vérifie robots.txt et attend le délai du site."""
    morceaux = urllib.parse.urlsplit(url)
    domaine, chemin = morceaux.netloc, morceaux.path or "/"
    if domaine in _en_retrait:
        raise SiteEnRetrait(domaine)
    delai, interdits = regles(domaine)
    if any(chemin.startswith(i.rstrip("$*")) for i in interdits):
        raise SiteEnRetrait(f"{url} interdit par robots.txt")
    attente = _dernier_acces.get(domaine, 0) + delai - time.monotonic()
    if attente > 0:
        time.sleep(attente)
    _dernier_acces[domaine] = time.monotonic()


def telecharger(url):
    """Télécharge une page poliment : délai du site, et au premier refus on se retire du site."""
    politesse(url)
    try:
        return _brut(url)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            _en_retrait.add(urllib.parse.urlsplit(url).netloc)
            raise SiteEnRetrait(f"{url} : refus {e.code}") from e
        if e.code < 500:
            raise
    except urllib.error.URLError:
        pass
    # erreur serveur ou réseau : une seule nouvelle tentative, après une pause
    time.sleep(30)
    politesse(url)
    return _brut(url)


def texte(fragment):
    """HTML -> texte brut sur une ligne."""
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def normaliser(t):
    """Pour comparer des titres : minuscules, sans accents ni ponctuation."""
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", t)


def choisir_prix(tarifs, age=6):
    """[(libellé, prix)…] -> (prix adulte, prix enfant pour cet âge).

    Adulte : « plein », « normal », « adulte », sinon le plus cher hors tarif de soutien.
    Enfant : un tarif « enfant » dont la tranche d'âge contient `age`, sinon le premier « enfant ».
    """
    if not tarifs:
        return None, None
    bas = [(l.lower(), p) for l, p in tarifs]
    adulte = next((p for l, p in bas if re.search(r"plein|normal|adulte|unique", l)), None)
    if adulte is None:
        adulte = max((p for l, p in bas if "soutien" not in l), default=None)
    enfant = None
    for l, p in bas:
        if "enfant" not in l and "jeune" not in l or "adulte" in l:
            continue   # « Tarif adulte pour événement enfants » est un tarif adulte
        m = re.search(r"(\d+)\s*(?:à|-|–)\s*(\d+)\s*ans", l)
        if m and int(m.group(1)) <= age <= int(m.group(2)):
            enfant = p
            break
        m = re.search(r"(?:moins de|jusqu.à)\s*(\d+)", l)
        if m and age < int(m.group(1)) + (1 if "jusqu" in l else 0):
            enfant = p
            break
        if enfant is None and not re.search(r"\d+\s*ans", l):
            enfant = p
    if any("unique" in l for l, _ in bas) and enfant is None:
        enfant = adulte
    return adulte, enfant


def age_depuis(txt):
    """'Dès 6 ans' -> (6, None) ; '0 à 3 ans' -> (0, 3) ; 'Dès 2,5 ans' -> (2.5, None)."""
    if not txt:
        return None, None
    t = txt.lower().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:à|-|–)\s*(\d+(?:\.\d+)?)\s*ans", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"d[èe]s\s*(\d+(?:\.\d+)?)\s*an", t)
    if m:
        return float(m.group(1)), None
    return None, None


@dataclass
class Representation:
    debut: str              # ISO 8601, heure locale
    statut: str             # DISPO / COMPLET / PAS_OUVERT
    places: int | None = None   # nombre exact si connu
    niveau: str | None = None   # indication qualitative (Vidy : low/high…)
    lien: str | None = None


@dataclass
class Spectacle:
    source: str
    ident: str              # identifiant stable dans la source
    titre: str
    lieu: str
    url: str
    age_min: float | None = None
    age_max: float | None = None
    periode: str = ""       # texte lisible « Du … au … »
    duree: str = ""
    ouverture: str = ""     # « Ouverture billetterie : janvier 2027 »
    billetterie: str = ""   # lien général de réservation
    prix_adulte: float | None = None   # CHF, tarif plein
    prix_enfant: float | None = None   # CHF, tarif pour un enfant de 6 ans
    prix_texte: str = ""    # quand on n'a qu'une fourchette : « de 10 à 30 CHF »
    image: str = ""
    genre: str = "spectacle"   # ou « cinema » (onglet à part, pas d'alerte)
    representations: list[Representation] = field(default_factory=list)

    @property
    def cle(self):
        return f"{self.source}:{self.ident}"

    @property
    def age_texte(self):
        if self.age_min is None:
            return "âge non précisé"
        a = f"{self.age_min:g}".replace(".", ",")
        return f"{a}–{self.age_max:g} ans" if self.age_max else f"dès {a} ans"

    def futures(self, maintenant=None):
        maintenant = maintenant or datetime.now()
        return [r for r in self.representations if datetime.fromisoformat(r.debut) >= maintenant]

    def statut(self, maintenant=None):
        fut = self.futures(maintenant)
        if self.representations and not fut:
            return PASSE
        if any(r.statut == INCONNU for r in fut):
            return A_VERIFIER
        if any(r.statut == DISPO for r in fut):
            return OUVERT
        # pas de dates publiées : on considère que ça n'est pas encore en vente
        if not fut or all(r.statut == PAS_OUVERT for r in fut):
            return BIENTOT
        return TOUT_COMPLET

    def vers_dict(self):
        d = asdict(self)
        d["cle"] = self.cle
        return d

    @staticmethod
    def depuis_dict(d):
        d = dict(d)
        d.pop("cle", None)
        d["representations"] = [Representation(**r) for r in d.get("representations", [])]
        return Spectacle(**d)


def json_dump(o):
    return json.dumps(o, ensure_ascii=False, indent=1)
