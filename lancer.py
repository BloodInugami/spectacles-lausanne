#!/usr/bin/env python3
"""Passe sur toutes les sources, compare avec l'état précédent, alerte, génère la page.

Usage : ./lancer.py [--rapide] [--sans-alerte] [--sans-navigateur] [--page-seulement]
"""
import json
import os
import shutil
import subprocess
import sys
import traceback
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from commun import Spectacle, json_dump, normaliser, OUVERT, BIENTOT, PASSE, A_VERIFIER, DISPO, COMPLET
from sources import petit_theatre, marionnettes, vidy, leprogramme, navigateur, billetteries, cinemas
from commun import Representation, choisir_prix
import page

ICI = Path(__file__).resolve().parent
# Lecteurs dédiés d'abord (ils connaissent les places), l'agenda en dernier comme filet
SOURCES = {
    "petit-theatre": lambda cfg, ctx: petit_theatre.recuperer(ctx["a_relire"]),
    "marionnettes": lambda cfg, ctx: marionnettes.recuperer(ctx["a_relire"], ctx["prix_connus"]),
    "vidy": lambda cfg, ctx: vidy.recuperer(),
    "leprogramme": lambda cfg, ctx: leprogramme.recuperer(cfg["villes"]),
    "cinemas": lambda cfg, ctx: cinemas.recuperer(),
}
# Passage rapide (toutes les heures en journée) : seulement les sources où les places bougent vite
# et sont publiées précisément ; les autres sont reprises du dernier passage complet
RAPIDES = ("petit-theatre", "marionnettes")
SUR_GITHUB = bool(os.environ.get("GITHUB_ACTIONS"))
# Une source peut produire des spectacles sous plusieurs noms (un par cinéma)
PRODUITS = {"cinemas": ("cityclub", "cinematheque", "cinerive")}


def de_la_source(s, nom):
    return s.source in PRODUITS.get(nom, (nom,))
# Salles déjà suivies par un lecteur dédié : on ignore leurs entrées dans l'agenda
SALLES_SUIVIES = ("petit theatre", "marionnettes de lausanne", "vidy")
ETAT = ICI / "donnees" / "etat.json"
# Heure de la dernière lecture réussie de chaque source. Fichier à part, enregistré à chaque passage
# même si aucun spectacle n'a changé : c'est lui qui donne l'heure affichée sur le site.
VERIFICATIONS = ICI / "donnees" / "verifications.json"
JOURNAL = ICI / "donnees" / "alertes.log"
SORTIE = ICI / "site" / "index.html"


def pour_nous(sp, cfg):
    """Garde les spectacles adaptés à un enfant entre age_enfant_min et age_enfant_max."""
    if any(m in sp.titre.lower() for m in cfg.get("mots_exclus", [])):
        return False
    if sp.age_min is None:
        return True   # âge inconnu : on garde, mieux vaut trop que pas assez
    if sp.age_max is not None:
        # tranche annoncée (« 3–7 ans ») : on garde si elle contient au moins un âge de la fourchette
        return sp.age_min <= cfg["age_enfant_max"] and sp.age_max >= cfg["age_enfant_min"]
    # « dès X ans » : X entre age_spectacle_min et age_enfant_max
    return cfg["age_spectacle_min"] <= sp.age_min <= cfg["age_enfant_max"]


def sans_doublons(spectacles):
    """Retire de l'agenda ce que les lecteurs dédiés couvrent déjà (même salle ou même titre)."""
    titres = {normaliser(s.titre) for s in spectacles if s.source != "leprogramme"}
    garder = []
    for s in spectacles:
        if s.source == "leprogramme":
            salle = s.lieu.lower().replace("é", "e")
            morceaux = {normaliser(m) for m in s.titre.split("|")} | {normaliser(s.titre.split("(")[0])}
            if any(x in salle for x in SALLES_SUIVIES) or morceaux & titres:
                continue
        garder.append(s)
    return garder


def avec_navigateur(spectacles, ancien, cfg, maintenant, lire=True):
    """Places du 2.21 et de l'Arsenic : lues au navigateur tous les N jours, sinon reprises du cache."""
    cache = (ancien or {}).get("navigateur", {"maj": None, "resultats": {}})
    urls = sorted({s.billetterie for s in spectacles if navigateur.concerne(s.billetterie)})
    nouvelles = [u for u in urls if u not in cache["resultats"]]
    age = (maintenant - datetime.fromisoformat(cache["maj"])).days if cache["maj"] else None
    if lire and urls and (age is None or age >= cfg.get("navigateur_tous_les_n_jours", 3) or nouvelles) \
            and navigateur.disponible() and "--sans-navigateur" not in sys.argv:
        lus = navigateur.lire(urls)
        instant = maintenant.isoformat(timespec="minutes")
        # « maj » : dernière tentative ; « verifie » : dernière fois où toutes les pages ont été lues
        cache = {"maj": instant,
                 "verifie": instant if len(lus) == len(urls) else cache.get("verifie", cache["maj"]),
                 "resultats": {**cache["resultats"],
                               **{u: {"reps": [vars(r) for r in reps], "tarifs": tarifs}
                                  for u, (reps, tarifs) in lus.items()}}}
    for s in spectacles:
        lu = cache["resultats"].get(s.billetterie)
        if isinstance(lu, list):   # ancien format du cache (sans tarifs)
            lu = {"reps": lu, "tarifs": []}
        if lu and lu["reps"]:
            s.representations = [Representation(**r) for r in lu["reps"]]
        if lu and lu.get("tarifs"):
            s.prix_adulte, s.prix_enfant = choisir_prix(lu["tarifs"])
    return cache


def charger_etat():
    if ETAT.exists():
        return json.loads(ETAT.read_text())
    return None


def charger_verifications(etat):
    """{source: heure ISO de la dernière lecture réussie}."""
    if VERIFICATIONS.exists():
        return json.loads(VERIFICATIONS.read_text())
    return {n: etat["maj"] for n in SOURCES if n not in etat.get("erreurs", {})} if etat else {}


def alerte_places(motif, s):
    dates = ", ".join(datetime.fromisoformat(r.debut).strftime("%d.%m %Hh%M")
                      for r in s.futures() if r.statut == "dispo")[:120]
    return (f"{motif} : {s.titre}", f"{s.age_texte} · {s.lieu}\n{dates}", s.billetterie or s.url)


def liberations(ancien, spectacles, maintenant):
    """Dates qui étaient complètes au passage précédent et ont de nouveau des places.

    Renvoie (toutes les libérations encore valables, celles détectées aujourd'hui).
    Une libération disparaît quand la date redevient complète ou est passée.
    """
    if ancien is None:
        return [], []
    avant = {}
    for cle, v in ancien["spectacles"].items():
        for r in v["donnees"].get("representations", []):
            avant[(cle, r["debut"])] = r["statut"]
    deja = {(l["cle"], l["debut"]): l for l in ancien.get("liberations", [])}
    toutes, nouvelles = [], []
    for s in spectacles:
        if s.genre == "cinema":
            continue
        for r in s.futures(maintenant):
            if r.statut != DISPO:
                continue
            k = (s.cle, r.debut)
            if k in deja:
                toutes.append(deja[k])
            elif avant.get(k) == COMPLET:
                l = {"cle": s.cle, "debut": r.debut, "detecte": maintenant.date().isoformat()}
                toutes.append(l)
                nouvelles.append(l)
    return toutes, nouvelles


def alertes_pour(ancien, spectacles, nouvelles_liberations=()):
    """Alertes ntfy, volontairement limitées à deux cas (le reste se consulte sur le site) :
    - une billetterie qui ouvre (spectacle annoncé qui passe en vente, ou nouveau spectacle déjà en vente) ;
    - une date complète qui a de nouveau des places.
    Renvoie une liste de (titre, message, lien), une notification par spectacle.
    """
    if ancien is None:
        return []   # premier passage : tout est déjà sur le site
    alertes = []
    for s in spectacles:
        if s.statut() != OUVERT or s.genre == "cinema":   # pas d'alerte pour le cinéma
            continue
        avant = ancien["spectacles"].get(s.cle, {}).get("statut")
        if avant in (BIENTOT, None):
            alertes.append(alerte_places("Billetterie ouverte", s))

    par_spectacle = {}
    for l in nouvelles_liberations:
        par_spectacle.setdefault(l["cle"], []).append(l["debut"])
    for s in spectacles:
        if s.cle in par_spectacle:
            dates = ", ".join(datetime.fromisoformat(d).strftime("%d.%m %Hh%M") for d in sorted(par_spectacle[s.cle]))
            alertes.append((f"Place libérée : {s.titre}", f"{s.age_texte} · {s.lieu}\n{dates}", s.billetterie or s.url))
    return alertes


def notifier(alertes, cfg):
    JOURNAL.parent.mkdir(exist_ok=True)
    with JOURNAL.open("a") as j:
        for titre, msg, lien in alertes:
            j.write(f"{datetime.now():%Y-%m-%d %H:%M} | {titre} | {msg.replace(chr(10), ' ')} | {lien or ''}\n")
            if cfg.get("notification_bureau") and shutil.which("notify-send"):
                subprocess.run(["notify-send", "-a", "Spectacles Lausanne", "-i", "applications-games",
                                titre, msg], check=False)
            if cfg.get("ntfy_topic"):
                # publication JSON : les accents passent sans souci (pas dans les en-têtes HTTP)
                corps = {"topic": cfg["ntfy_topic"], "title": titre, "message": msg, "tags": ["performing_arts"]}
                if lien:
                    corps["click"] = lien
                    corps["actions"] = [{"action": "view", "label": "Réserver", "url": lien}]
                req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(corps).encode("utf-8"),
                                             headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=20)
                except Exception as e:
                    j.write(f"  ! ntfy en échec : {e}\n")


def main():
    cfg = json.loads((ICI / "config.json").read_text())
    # le canal ntfy vaut un mot de passe : sur GitHub il vient d'un secret, pas du dépôt public
    cfg["ntfy_topic"] = os.environ.get("NTFY_TOPIC") or cfg.get("ntfy_topic")
    if "--page-seulement" in sys.argv:
        # le PC a poussé un nouvel état : GitHub n'a qu'à refaire la page
        SORTIE.parent.mkdir(exist_ok=True)
        etat = charger_etat()
        SORTIE.write_text(page.generer(etat, cfg, charger_verifications(etat)))
        return
    ancien = charger_etat()
    maintenant = datetime.now()
    rapide = "--rapide" in sys.argv and ancien is not None
    anciens = {} if ancien is None else {k: Spectacle.depuis_dict(v["donnees"]) for k, v in ancien["spectacles"].items()}
    vus_avant = set((ancien or {}).get("vus", []))
    ctx = {
        # en passage rapide : les spectacles retenus, et ceux jamais vus (nouveautés)
        "a_relire": (lambda cle: cle in anciens or cle not in vus_avant) if rapide else None,
        "prix_connus": {k: (s.prix_adulte, s.prix_enfant) for k, s in anciens.items()
                        if s.prix_adulte is not None} if rapide else None,
    }

    verifications = charger_verifications(ancien)
    spectacles, erreurs = [], {}
    for nom, module in SOURCES.items():
        # leprogramme.ch refuse toujours les serveurs de GitHub : on n'y retourne pas (politesse),
        # on garde l'agenda lu par le PC et on relit seulement les places sur les billetteries
        agenda_du_pc = nom == "leprogramme" and SUR_GITHUB and ancien is not None
        if (rapide and nom not in RAPIDES) or agenda_du_pc:
            repris = [s for s in anciens.values() if de_la_source(s, nom)]
            if agenda_du_pc and not rapide:
                for s in repris:
                    try:
                        billetteries.rafraichir(s)
                    except Exception:
                        pass
            spectacles += repris
            if nom in ancien.get("erreurs", {}):
                erreurs[nom] = ancien["erreurs"][nom]
            continue
        try:
            lus = module(cfg, ctx)
            if not lus and any(de_la_source(s, nom) and s.futures(maintenant) for s in anciens.values()):
                # la page a répondu mais on n'y reconnaît plus rien : ce n'est pas une vérification réussie
                raise RuntimeError("aucun spectacle lu alors qu'il y en avait au passage précédent")
            spectacles += lus
            if nom == "cinemas" and cinemas.pannes:
                # les autres cinémas sont à jour, celui en panne garde ses séances précédentes
                erreurs[nom] = "\n".join(cinemas.pannes.values())
                spectacles += [s for s in anciens.values() if s.source in cinemas.pannes]
            else:
                verifications[nom] = maintenant.isoformat(timespec="minutes")
        except Exception:
            erreurs[nom] = traceback.format_exc(limit=3)
            # source en panne : on reprend ses spectacles de la veille pour ne pas
            # les perdre (et ne pas les re-signaler comme nouveaux demain)
            if ancien:
                repris = [s for s in anciens.values() if de_la_source(s, nom)]
                # l'agenda bloque les serveurs de GitHub : on relit quand même les places
                # directement sur les billetteries déjà connues
                for s in repris:
                    if nom == "leprogramme":
                        try:
                            billetteries.rafraichir(s)
                        except Exception:
                            pass
                spectacles += repris

    vus = sorted(vus_avant | {s.cle for s in spectacles})   # y compris les spectacles écartés (âge…)
    spectacles = [s for s in sans_doublons(spectacles) if pour_nous(s, cfg)]
    cache_navigateur = avec_navigateur(spectacles, ancien, cfg, maintenant, lire=not rapide)
    spectacles = [s for s in spectacles if s.statut() != PASSE]

    liberees, nouvelles_liberations = liberations(ancien, spectacles, maintenant)
    alertes = alertes_pour(ancien, spectacles, nouvelles_liberations)
    if "--sans-alerte" not in sys.argv:
        notifier(alertes, cfg)

    premiers = {} if ancien is None else {k: v.get("premier_vu") for k, v in ancien["spectacles"].items()}
    etat = {
        "maj": maintenant.isoformat(timespec="minutes"),
        "vus": vus,
        "erreurs": erreurs,
        "navigateur": cache_navigateur,
        "liberations": liberees,
        "spectacles": {s.cle: {"statut": s.statut(), "premier_vu": premiers.get(s.cle) or maintenant.date().isoformat(),
                               "donnees": s.vers_dict()} for s in spectacles},
    }
    # rien de neuf à part l'heure : on garde l'ancien fichier (pas de commit inutile chaque heure)
    if ancien is not None and {**etat, "maj": None} == {**ancien, "maj": None}:
        etat["maj"] = ancien["maj"]
    else:
        ETAT.parent.mkdir(exist_ok=True)
        ETAT.write_text(json_dump(etat))
    VERIFICATIONS.write_text(json_dump(verifications) + "\n")
    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(page.generer(etat, cfg, verifications))

    print(f"{'Passage rapide : ' if rapide else ''}{len(spectacles)} spectacles, {sum(s.statut() == OUVERT for s in spectacles)} avec des places, "
          f"{len(alertes)} alerte(s), sources en panne : {', '.join(erreurs) or 'aucune'}")
    for nom, tb in erreurs.items():
        print(f"--- {nom}\n{tb}", file=sys.stderr)


if __name__ == "__main__":
    main()
