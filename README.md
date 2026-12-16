# Spectacles enfants à Lausanne

Recense les spectacles jeune public (4–9 ans, à Lausanne et dans les communes voisines) et alerte quand des places sont disponibles.
Alertes sur le téléphone via ntfy (canal dans `config.json`).

- `./lancer.py` : passe sur les sources, met à jour `donnees/etat.json`, génère `site/index.html`, envoie les alertes.
  `--sans-alerte` pour tester sans notifier.
- `config.json` : tranche d'âge, villes retenues pour l'agenda, mots exclus (bébé…), canal ntfy, notifications bureau.
- Deux mises à jour quotidiennes qui partagent `donnees/etat.json` (donc pas d'alerte en double) :
  - GitHub Actions à 7h, lancé par cron-job.org (`.github/workflows/mise-a-jour.yml`), publie https://bloodinugami.github.io/spectacles-lausanne/ ;
    leprogramme.ch bloque les serveurs de GitHub : l'agenda y est repris de l'état, places relues sur les billetteries.
    GitHub sautait ou retardait ses horaires internes (retirés) : les passages sont lancés de l'extérieur par cron-job.org
    (appel `workflow_dispatch`, entrée `mode` = `complet` à 7h, `rapide` à 7h23-22h23), avec une clé GitHub limitée à
    « Actions » sur ce dépôt (à renouveler chaque année). La mise en ligne de la page est retentée deux fois si elle échoue.
  - Le PC vers 8h : timer systemd `spectacles-lausanne.timer` → `synchroniser.sh` (pull, mise à jour complète, push) ;
    le push déclenche la republication de la page. Rattrapé au démarrage si le PC était éteint.
  `journalctl --user -u spectacles-lausanne -n 20` pour voir le dernier passage.
- Passage rapide (`--rapide`) chaque heure 7h23-22h23 chez GitHub (via cron-job.org) : seulement le Petit Théâtre et les Marionnettes,
  et seulement les spectacles retenus ou nouveaux ; le reste vient du dernier passage complet.
  `etat.json` n'est réécrit que s'il a vraiment changé.
- Le même passage rapide existe sur le PC (8h53 à 21h53, timer `spectacles-lausanne-rapide.timer` →
  `synchroniser.sh --rapide`), car GitHub peut retarder ou sauter ses passages programmés. Il est sauté si un autre
  passage est en cours, si le PC a vérifié il y a moins de 45 min ou si GitHub l'a fait dans l'heure (`github_recent.py`).
- Les passages du PC attendent le retour d'Internet (5 min au plus, utile à la sortie de veille) ; sans Internet, le complet
  est relancé 10 min plus tard (`Restart=on-failure` dans le service), le rapide attend l'heure suivante.
- `donnees/verifications.json` : heure de la dernière lecture **réussie** de chaque source, commitée à chaque passage.
  C'est l'heure affichée sur le site (début du passage) ; une source en panne garde son ancienne heure,
  et la page avertit au-delà de 26 h.
- `donnees/alertes.log` : historique des alertes.

## Politesse envers les sites

- `robots.txt` respecté (chemins interdits, `Crawl-delay` × 1,5 ; 3 s minimum entre deux pages d'un même site).
- Au premier refus (401/403/429), on ne retourne plus sur ce site jusqu'au passage suivant ; la page garde les données d'avant.
- GitHub ne va jamais sur leprogramme.ch (refus permanent) : il garde l'agenda lu par le PC.
- Identification honnête (User-Agent avec l'adresse du dépôt), départ des passages horaires décalé au hasard.
- Pas de contournement : pas de faux navigateur, pas de changement d'IP. leprogramme.ch bloque GitHub, il est lu depuis le PC.

## Alertes (ntfy)

Volontairement limitées à deux cas, le reste se consulte sur le site :
- **Billetterie ouverte** : un spectacle annoncé passe en vente, ou un nouveau spectacle apparaît déjà en vente.
- **Place libérée** : une date qui était complète au passage précédent a de nouveau des places
  (aussi listée dans l'onglet « Places libérées » du site).

## Sources (`sources/`)

| Fichier | Site | Places |
|---|---|---|
| `petit_theatre.py` | lepetittheatre.ch | nombre exact (`data-stock` des boutons) |
| `marionnettes.py` | marionnettes-lausanne.ch + billetterie Mapado | nombre exact (`bookableStock`) |
| `vidy.py` | vidy.ch (spectacles étiquetés « Jeune public ») | niveau high/low/none/soon |
| `leprogramme.py` | vd.leprogramme.ch/spectacle-enfants, toutes les autres salles | inconnues (« à vérifier ») |

L'agenda sert de filet : ses entrées déjà couvertes par un lecteur dédié (même salle ou même titre) sont ignorées.
Pour chaque spectacle de l'agenda, `billetteries.py` suit le lien de billetterie et lit les places quand la page
les publie : données schema.org (Infomaniak : Montbenon, BCV Concert Hall, ZigZag…) et fiches de l'Opéra.
Le 2.21 et l'Arsenic n'affichent leurs dates que dans un navigateur : `navigateur.py` les lit avec Playwright
(Chromium sans écran) tous les 3 jours (`navigateur_tous_les_n_jours`), le résultat est gardé en cache dans etat.json.
En local, Playwright est dans `.venv` (créé avec `uv venv` ; le timer utilise ce Python).
Restent « à vérifier » : CPO (réservation par formulaire), Ticketcorner (bloque les robots, on ne contourne pas), OCL.

| `cinemas.py` | P'tit CityClub (Pully), Ciné-familles de la Cinémathèque (Capitole), P'tites Planète(s) de Cinérive (Vevey, Montreux) | séances (CityClub : réservable / complet) |

Le cinéma a son onglet sur le site et ne déclenche pas d'alerte ntfy.
Âge : « dès X ans » est gardé si 4 ≤ X ≤ 9 ; une tranche (« 3–7 ans », ou âge suggéré des cinémas) si elle croise 4–9.

Chaque source expose `recuperer()` qui renvoie une liste de `Spectacle` (voir `commun.py`).
Si une source plante (ou ne renvoie plus rien), ses données d'avant sont conservées et la page affiche un bandeau.
