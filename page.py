"""Génère la page HTML (un seul fichier autonome, lisible sur téléphone)."""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from commun import Spectacle, OUVERT, BIENTOT, A_VERIFIER, TOUT_COMPLET, DISPO

JOURS = "lun mar mer jeu ven sam dim".split()
NOMS_SOURCES = {"petit-theatre": "Petit Théâtre", "marionnettes": "Marionnettes", "vidy": "Vidy",
                "leprogramme": "Autres salles", "cinemas": "Cinémas"}
SECTIONS = [
    (OUVERT, "Places disponibles", "On peut réserver maintenant."),
    (A_VERIFIER, "Places à vérifier",
     "Repérés dans l'agenda leprogramme.ch, qui n'indique pas les places restantes. Une alerte partira à chaque nouveauté."),
    (BIENTOT, "Bientôt en vente", "Annoncés, billetterie pas encore ouverte : une alerte partira à l'ouverture."),
    # visible seulement dans l'onglet Favoris : un favori reste affiché même complet
    (TOUT_COMPLET, "Complet", "Une alerte partira si une date se libère."),
]
COURTS = {OUVERT: "✅ Places disponibles", A_VERIFIER: "❔ À vérifier", BIENTOT: "⏳ Bientôt en vente"}


def date_courte(iso):
    d = datetime.fromisoformat(iso)
    return f"{JOURS[d.weekday()]} {d:%d.%m} · {d:%H}h{d:%M}".replace("h00", "h")


def chf(x):
    return f"{x:g} CHF" if x else "gratuit"


def prix_txt(s):
    """Prix adulte et prix pour un enfant de 6 ans, sinon la fourchette connue."""
    a, e = s.prix_adulte, s.prix_enfant
    if a is not None and e is not None and a == e and s.genre == "cinema" and s.prix_texte:
        return s.prix_texte   # ex. « 10 CHF par entrée, 5 CHF dès le deuxième enfant »
    if a is not None and e is not None:
        return f"{chf(a)} par personne, enfant comme adulte" if a == e else f"Adulte {chf(a)} · Enfant (6 ans) {chf(e)}"
    if a is not None:
        return f"Adulte {chf(a)} · prix enfant : voir la billetterie"
    if s.prix_texte:
        return f"{s.prix_texte[:1].upper()}{s.prix_texte[1:]} (détail adulte / enfant sur la billetterie)"
    return ""


def carte(s, statut, liberees=None):
    """liberees : {debut: date de détection} des dates de ce spectacle qui se sont libérées."""
    liberees = liberees or {}
    fut = s.futures()
    dispo = [r for r in fut if r.statut == DISPO]
    if statut == OUVERT:
        pastilles = "".join(
            f'<a class="date{" liberee" if r.debut in liberees else ""}" href="{escape(r.lien or s.billetterie or s.url)}" '
            f'target="_blank" rel="noopener">'
            f'{"🔓 " if r.debut in liberees else ""}{date_courte(r.debut)}'
            f'{f"<small>{r.places} pl.</small>" if r.places is not None else ("<small>peu</small>" if r.niveau == "low" else "")}'
            f'</a>' for r in dispo)
        detail = f'<div class="dates">{pastilles}</div>'
        if liberees:
            quand = ", ".join(sorted({datetime.fromisoformat(d).strftime("%d.%m") for d in liberees.values()}))
            detail += f'<p class="note">🔓 Date(s) libérée(s), repérée(s) le {quand}</p>'
        if len(dispo) < len(fut):
            detail += f'<p class="note">{len(fut) - len(dispo)} autre(s) date(s) complète(s)</p>'
    elif s.genre == "cinema":
        # séances de cinéma : places rarement publiées, on liste les prochaines séances avec leur lien
        pastilles = "".join(
            f'<a class="date" href="{escape(r.lien or s.billetterie or s.url)}" target="_blank" rel="noopener">'
            f'{date_courte(r.debut)}</a>' for r in fut if r.statut != "complet")
        detail = f'<div class="dates">{pastilles}</div>'
    elif statut == A_VERIFIER:
        detail = ""
    elif statut == TOUT_COMPLET:
        detail = f'<p class="note">{len(fut)} date(s), toutes complètes</p>'
    else:
        detail = f'<p class="note">{escape(s.ouverture or "Date d’ouverture de la billetterie non communiquée")}</p>'

    tri = dispo[0].debut if dispo else (fut[0].debut if fut else "9999")
    meta = " · ".join(x for x in [escape(s.lieu), s.age_texte, escape(s.duree)] if x)
    image = f'<img src="{escape(s.image)}" alt="" loading="lazy">' if s.image else '<div class="img-vide"></div>'
    bouton = (f'<a class="btn" href="{escape(s.billetterie or s.url)}" target="_blank" rel="noopener">Réserver</a>'
              if statut == OUVERT else
              f'<a class="lien" href="{escape(s.url)}" target="_blank" rel="noopener">Infos et billets</a>'
              if statut == A_VERIFIER else
              f'<a class="lien" href="{escape(s.url)}" target="_blank" rel="noopener">Voir la fiche</a>')
    return f"""
    <article class="carte {statut}" data-cle="{escape(s.cle)}" data-lieu="{escape(s.lieu)}" data-tri="{tri}">
      <div class="visuel">
        {image}
        <button class="etoile" type="button" aria-pressed="false" aria-label="Ajouter aux favoris">☆</button>
      </div>
      <div class="corps">
        <h3><a href="{escape(s.url)}" target="_blank" rel="noopener">{escape(s.titre)}</a></h3>
        <p class="meta">{meta}</p>
        <p class="periode">{escape(s.periode)}</p>
        {f'<p class="prix">💰 {escape(prix_txt(s))}</p>' if prix_txt(s) else ''}
        {detail}
        {bouton}
      </div>
    </article>"""


def bloc_verifications(verifications, etat):
    """Heure de la dernière lecture réussie, par groupe de salles lues au même passage.

    data-verif (en ms) sert au script de la page, qui signale une vérification trop ancienne :
    la page est un fichier figé, elle ne peut pas savoir seule que les passages se sont arrêtés.
    """
    groupes = {}
    for nom, libelle in NOMS_SOURCES.items():
        groupes.setdefault(verifications.get(nom), []).append(libelle)
    lignes = []
    for quand, noms in sorted(groupes.items(), key=lambda g: g[0] or "", reverse=True):
        if quand:
            d = datetime.fromisoformat(quand)
            ms = int(d.replace(tzinfo=ZoneInfo("Europe/Zurich")).timestamp() * 1000)
            lignes.append(f'<li data-verif="{ms}"><b>{d:%d.%m.%Y à %H:%M}</b> : {escape(", ".join(noms))}</li>')
        else:
            lignes.append(f'<li><b>jamais</b> : {escape(", ".join(noms))}</li>')
    nav = etat.get("navigateur") or {}
    nav = nav.get("verifie") or nav.get("maj")
    if nav:
        lignes.append(f"<li><b>{datetime.fromisoformat(nav):%d.%m.%Y à %H:%M}</b> : places du 2.21 et de l’Arsenic "
                      f"(lues tous les 3 jours)</li>")
    return (f'<div class="verifs">Dernière vérification réussie :<ul>{"".join(lignes)}</ul></div>'
            '<p class="panne cache" id="retard"></p>')


def generer(etat, cfg, verifications):
    tout = [(Spectacle.depuis_dict(v["donnees"]), v["statut"]) for v in etat["spectacles"].values()]
    spectacles = [(s, st) for s, st in tout if s.genre != "cinema"]
    films = [(s, st) for s, st in tout if s.genre == "cinema" and st != TOUT_COMPLET]
    par_cle = {}
    for l in etat.get("liberations", []):
        par_cle.setdefault(l["cle"], {})[l["debut"]] = l["detecte"]

    def trier(cartes):
        return sorted(cartes, key=lambda h: h.split('data-tri="')[1][:19])

    # Onglet « Places libérées » : les spectacles dont une date complète s'est libérée
    lib = [(s, st) for s, st in spectacles if s.cle in par_cle and st == OUVERT]
    blocs = [f"""
  <section data-statut="liberees" data-vue="liberees">
    <h2>Places libérées <span class="compte">{len(lib)}</span></h2>
    <p class="aide">Des dates qui étaient complètes ont de nouveau des places (marquées 🔓). Elles quittent cette liste
      si elles redeviennent complètes.</p>
    <div class="grille">{''.join(trier(carte(s, st, par_cle[s.cle]) for s, st in lib))
      or '<p class="vide">Aucune place libérée pour le moment. Une alerte partira dès qu’une date complète se libère.</p>'}</div>
  </section>"""]
    for statut, titre, aide in SECTIONS:
        liste = [(s, st) for s, st in spectacles if st == statut]
        if not liste:
            continue
        cartes = trier(carte(s, st, par_cle.get(s.cle)) for s, st in liste)
        blocs.append(f"""
  <section data-statut="{statut}" data-vue="{'favoris' if statut == TOUT_COMPLET else 'tous favoris'}">
    <h2>{titre} <span class="compte">{len(liste)}</span></h2>
    <p class="aide">{aide}</p>
    <div class="grille">{''.join(cartes)}</div>
  </section>""")

    blocs.append(f"""
  <section data-statut="cinema" data-vue="cinema favoris">
    <h2>Cinéma pour enfants <span class="compte">{len(films)}</span></h2>
    <p class="aide">Séances pensées pour les enfants : P’tit CityClub (Pully), Ciné-familles de la Cinémathèque
      (Capitole), P’tites Planète(s) de Cinérive (Vevey, Montreux). Touchez une date pour réserver.</p>
    <div class="grille">{''.join(trier(carte(s, st) for s, st in films))
      or '<p class="vide">Aucune séance enfants annoncée pour le moment.</p>'}</div>
  </section>""")

    pannes = ""
    if etat.get("erreurs"):
        noms = ", ".join(NOMS_SOURCES.get(n, n) for n in etat["erreurs"])
        pannes = (f'<p class="panne">⚠️ Source(s) injoignable(s) lors du dernier passage : {noms}. '
                  f'On affiche les données d’avant la panne.</p>')
    # Filtre disponibilité : « Places disponibles » actif par défaut, c'est la question principale
    comptes = {st: sum(1 for _, x in spectacles if x == st) for st, _, _ in SECTIONS}
    puces_dispo = "".join(
        f'<button class="puce" data-filtre="statut" data-valeur="{st}" '
        f'aria-pressed="{"true" if st == OUVERT else "false"}">{COURTS[st]} <span>{comptes[st]}</span></button>'
        for st, _, _ in SECTIONS if st in COURTS and comptes[st])
    # Filtre par théâtre : liste déroulante (une rangée de boutons prendrait tout l'écran du téléphone)
    lieux = sorted({s.lieu for s, _ in tout}, key=str.lower)
    options = "".join(f'<option value="{escape(l)}">{escape(l)}</option>' for l in lieux)
    onglets = f"""
  <nav class="onglets">
    <a href="#" data-onglet="tous">Tous</a>
    <a href="#favoris" data-onglet="favoris">★ Favoris <span id="nb-favoris"></span></a>
    <a href="#liberees" data-onglet="liberees">🔓 Libérées <span>{len(lib)}</span></a>
    <a href="#cinema" data-onglet="cinema">🎬 Ciné <span>{len(films)}</span></a>
  </nav>"""
    filtres = f"""
  <div class="filtres" id="filtres-dispo" role="group" aria-label="Disponibilité">{puces_dispo}</div>
  <label class="theatre">Lieu
    <select id="lieu"><option value="">Tous les lieux</option>{options}</select>
  </label>
  <p class="resultat" id="resultat"></p>"""

    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spectacles enfants Lausanne</title>
<style>
:root {{
  --fond: #fbf7f2; --carte: #ffffff; --texte: #2b2622; --doux: #6f655d; --ligne: #eadfd3;
  --accent: #d9481e; --accent-texte: #fff; --vert: #1f7a4d; --vert-fond: #e3f3ea; --gris-fond: #f1ece6;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --fond: #1b1816; --carte: #26221f; --texte: #f1ebe5; --doux: #b0a59b; --ligne: #3a332e;
    --accent: #ff7a50; --accent-texte: #1b1816; --vert: #6fd3a0; --vert-fond: #1f3a2c; --gris-fond: #2f2a26;
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--fond); color: var(--texte);
  font: 16px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
header, main {{ max-width: 1100px; margin: 0 auto; padding: 0 16px; }}
header {{ padding-top: 28px; }}
h1 {{ font-size: clamp(1.5rem, 4vw, 2.1rem); margin: 0 0 4px; letter-spacing: -0.01em; }}
.sous-titre {{ color: var(--doux); margin: 0 0 16px; }}
.verifs {{ color: var(--doux); font-size: .88rem; margin: 0 0 14px; }}
.verifs ul {{ margin: 2px 0 0; padding-left: 18px; }}
.filtres {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }}
.puce span {{ opacity: .7; margin-left: 2px; }}
.theatre {{ display: flex; align-items: center; gap: 8px; font-size: .9rem; font-weight: 600; margin: 4px 0; }}
.theatre select {{ flex: 1; max-width: 320px; font: inherit; font-weight: 400; color: var(--texte);
  background: var(--carte); border: 1px solid var(--ligne); border-radius: 10px; padding: 7px 10px; }}
.resultat {{ color: var(--doux); font-size: .88rem; margin: 2px 0 0; }}
.puce {{ border: 1px solid var(--ligne); background: var(--carte); color: var(--texte);
  padding: 6px 12px; border-radius: 999px; font: inherit; font-size: .9rem; cursor: pointer; }}
.puce[aria-pressed="true"] {{ background: var(--texte); color: var(--fond); border-color: var(--texte); }}
.panne {{ background: #fff3cd; color: #5c4400; padding: 10px 12px; border-radius: 10px; }}
section {{ margin: 28px 0; }}
h2 {{ font-size: 1.25rem; margin: 0; display: flex; align-items: center; gap: 8px; }}
.compte {{ font-size: .8rem; background: var(--gris-fond); color: var(--doux); border-radius: 999px; padding: 1px 9px; }}
.aide {{ color: var(--doux); margin: 2px 0 14px; font-size: .92rem; }}
.grille {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }}
.carte {{ background: var(--carte); border: 1px solid var(--ligne); border-radius: 14px; overflow: hidden;
  display: flex; flex-direction: column; }}
.carte img, .img-vide {{ width: 100%; aspect-ratio: 16 / 9; object-fit: cover; background: var(--gris-fond); display: block; }}
.corps {{ padding: 12px 14px 14px; display: flex; flex-direction: column; gap: 4px; flex: 1; }}
h3 {{ margin: 0; font-size: 1.08rem; }}
h3 a {{ color: inherit; text-decoration: none; }}
.meta {{ margin: 0; color: var(--doux); font-size: .9rem; }}
.periode {{ margin: 0; font-size: .9rem; }}
.prix {{ margin: 2px 0 0; font-size: .9rem; }}
.note {{ margin: 6px 0 0; color: var(--doux); font-size: .88rem; }}
.dates {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
.date {{ background: var(--vert-fond); color: var(--vert); text-decoration: none; border-radius: 8px;
  padding: 4px 8px; font-size: .85rem; font-variant-numeric: tabular-nums; }}
.date small {{ margin-left: 6px; opacity: .8; }}
.btn {{ margin-top: auto; align-self: flex-start; background: var(--accent); color: var(--accent-texte);
  text-decoration: none; padding: 8px 14px; border-radius: 10px; font-weight: 600; margin-top: 12px; }}
.lien {{ margin-top: 10px; color: var(--accent); font-size: .9rem; }}
footer {{ max-width: 1100px; margin: 0 auto; padding: 16px 16px 40px; color: var(--doux); font-size: .85rem; }}
.cache {{ display: none !important; }}
.onglets {{ display: flex; gap: 2px; margin: 0 0 14px; border-bottom: 1px solid var(--ligne); overflow-x: auto;
  scrollbar-width: none; }}
.onglets a {{ padding: 8px 7px; font-size: .95rem; color: var(--doux); text-decoration: none; white-space: nowrap; font-weight: 600;
  border-bottom: 3px solid transparent; margin-bottom: -1px; }}
.onglets a[aria-current="page"] {{ color: var(--texte); border-bottom-color: var(--accent); }}
.onglets span {{ font-weight: 400; opacity: .7; }}
.visuel {{ position: relative; }}
.etoile {{ position: absolute; top: 8px; right: 8px; width: 40px; height: 40px; border-radius: 999px; border: 0;
  background: rgba(0,0,0,.45); color: #fff; font-size: 1.35rem; line-height: 1; cursor: pointer; }}
.etoile[aria-pressed="true"] {{ background: #f5b301; color: #2b2622; }}
.date.liberee {{ background: #fff0c2; color: #6b4a00; font-weight: 600; }}
.carte.complet img {{ filter: grayscale(.7); opacity: .75; }}
.vide {{ color: var(--doux); }}
</style>
</head>
<body>
<header>
  <h1>Spectacles enfants à Lausanne</h1>
  <p class="sous-titre">Pour les {cfg['age_enfant_min']}–{cfg['age_enfant_max']} ans</p>
  {bloc_verifications(verifications, etat)}
  {onglets}
  {filtres}
  {pannes}
</header>
<main>{''.join(blocs) or '<p>Aucun spectacle trouvé pour le moment.</p>'}</main>
<footer>Sources : lepetittheatre.ch, marionnettes-lausanne.ch (billetterie Mapado), vidy.ch, vd.leprogramme.ch (agenda enfants), cityclubpully.ch, cinematheque.ch, cinerive.com. Passage complet une fois par jour ; Petit Théâtre et Marionnettes revérifiés en journée quand c’est possible.</footer>
<script>
const puces = [...document.querySelectorAll('.puce')];
const lieu = document.getElementById('lieu');
const CLE_FAVORIS = 'spectacles-favoris';

// Favoris : gardés dans ce navigateur (pas de compte sur ce site)
function lireFavoris() {{
  try {{ return new Set(JSON.parse(localStorage.getItem(CLE_FAVORIS) || '[]')); }} catch (e) {{ return new Set(); }}
}}
let favoris = lireFavoris();
function ecrireFavoris() {{
  try {{ localStorage.setItem(CLE_FAVORIS, JSON.stringify([...favoris])); }} catch (e) {{}}
}}

function vue() {{
  const h = location.hash.replace('#', '');
  return ['favoris', 'liberees', 'cinema'].includes(h) ? h : 'tous';
}}
function actifs(groupe) {{
  return puces.filter(p => p.dataset.filtre === groupe && p.getAttribute('aria-pressed') === 'true')
              .map(p => p.dataset.valeur);
}}
function filtrer() {{
  const v = vue(), statuts = actifs('statut');
  document.querySelectorAll('.onglets a').forEach(a =>
    a.dataset.onglet === v ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  document.getElementById('filtres-dispo').classList.toggle('cache', v !== 'tous');
  const n_fav = document.getElementById('nb-favoris');
  n_fav.textContent = favoris.size ? favoris.size : '';
  let n = 0;
  document.querySelectorAll('section').forEach(s => {{
    const dansVue = s.dataset.vue.split(' ').includes(v);
    const okStatut = v !== 'tous' || statuts.length === 0 || statuts.includes(s.dataset.statut);
    s.querySelectorAll('.carte').forEach(c => {{
      const okLieu = lieu.value === '' || c.dataset.lieu === lieu.value;
      const okFav = v !== 'favoris' || favoris.has(c.dataset.cle);
      const visible = dansVue && okStatut && okLieu && okFav;
      c.classList.toggle('cache', !visible);
      if (visible) n++;
    }});
    const compte = s.querySelector('.compte');
    if (compte) compte.textContent = s.querySelectorAll('.carte:not(.cache)').length;
    const vide = s.querySelector('.vide');
    s.classList.toggle('cache', !dansVue || (!vide && !s.querySelector('.carte:not(.cache)')));
  }});
  document.querySelectorAll('.etoile').forEach(b => {{
    const on = favoris.has(b.closest('.carte').dataset.cle);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    b.textContent = on ? '★' : '☆';
    b.setAttribute('aria-label', on ? 'Retirer des favoris' : 'Ajouter aux favoris');
  }});
  const msg = document.getElementById('resultat');
  if (v === 'favoris' && favoris.size === 0) msg.textContent = 'Pas encore de favori : touche ☆ sur un spectacle.';
  else if (v === 'liberees' || v === 'cinema') msg.textContent = '';
  else msg.textContent = n === 0 ? 'Aucun spectacle avec ces filtres.' : `${{n}} spectacle${{n > 1 ? 's' : ''}}`;
}}
document.addEventListener('click', e => {{
  const b = e.target.closest('.etoile');
  if (!b) return;
  const cle = b.closest('.carte').dataset.cle;
  favoris.has(cle) ? favoris.delete(cle) : favoris.add(cle);
  ecrireFavoris();
  filtrer();
}});
puces.forEach(p => p.addEventListener('click', () => {{
  p.setAttribute('aria-pressed', p.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
  filtrer();
}}));
lieu.addEventListener('change', filtrer);
window.addEventListener('hashchange', filtrer);
filtrer();

// Plus de 26 h sans lecture réussie d'une salle : on le dit clairement
const enRetard = [...document.querySelectorAll('[data-verif]')].filter(l => Date.now() - l.dataset.verif > 26 * 3600e3);
if (enRetard.length) {{
  const r = document.getElementById('retard');
  r.textContent = '⚠️ Pas de vérification réussie depuis plus de 26 h : '
    + enRetard.map(l => l.textContent.split(' : ')[1]).join(', ') + '. Les places affichées ont pu changer.';
  r.classList.remove('cache');
}}
</script>
</body>
</html>
"""
