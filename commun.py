"""Outils partagés : téléchargement, modèle de données, petites aides de parsing."""
import html
import json
import re
import time
import unicodedata
import urllib.request
from dataclasses import dataclass, field, asdict
from datetime import datetime

UA = "Mozilla/5.0 (X11; Linux x86_64) spectacles-lausanne/1.0 (usage personnel)"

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


def telecharger(url, essais=3):
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception:
            if i == essais - 1:
                raise
            time.sleep(3 * (i + 1))


def texte(fragment):
    """HTML -> texte brut sur une ligne."""
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def normaliser(t):
    """Pour comparer des titres : minuscules, sans accents ni ponctuation."""
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", t)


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
    image: str = ""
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
