"""Génère la page HTML (un seul fichier autonome, lisible sur téléphone)."""
from datetime import datetime
from html import escape

from commun import Spectacle, OUVERT, TOUT_COMPLET, BIENTOT, A_VERIFIER, DISPO

JOURS = "lun mar mer jeu ven sam dim".split()
NOMS_SOURCES = {"petit-theatre": "Petit Théâtre", "marionnettes": "Marionnettes", "vidy": "Vidy",
                "leprogramme": "Autres salles"}
SECTIONS = [
    (OUVERT, "Places disponibles", "On peut réserver maintenant."),
    (A_VERIFIER, "Autres salles : places à vérifier",
     "Repérés dans l'agenda leprogramme.ch, qui n'indique pas les places restantes. Une alerte partira à chaque nouveauté."),
    (BIENTOT, "Bientôt en vente", "Annoncés, billetterie pas encore ouverte : une alerte partira à l'ouverture."),
    (TOUT_COMPLET, "Complet", "Pour mémoire. Une alerte partira si des places se libèrent."),
]
COURTS = {OUVERT: "✅ Places disponibles", A_VERIFIER: "❔ À vérifier", BIENTOT: "⏳ Bientôt en vente",
          TOUT_COMPLET: "⛔ Complet"}


def date_courte(iso):
    d = datetime.fromisoformat(iso)
    return f"{JOURS[d.weekday()]} {d:%d.%m} · {d:%H}h{d:%M}".replace("h00", "h")


def carte(s, statut):
    fut = s.futures()
    dispo = [r for r in fut if r.statut == DISPO]
    if statut == OUVERT:
        pastilles = "".join(
            f'<a class="date" href="{escape(r.lien or s.billetterie or s.url)}" target="_blank" rel="noopener">'
            f'{date_courte(r.debut)}'
            f'{f"<small>{r.places} pl.</small>" if r.places is not None else ("<small>peu</small>" if r.niveau == "low" else "")}'
            f'</a>' for r in dispo)
        detail = f'<div class="dates">{pastilles}</div>'
        if len(dispo) < len(fut):
            detail += f'<p class="note">{len(fut) - len(dispo)} autre(s) date(s) complète(s)</p>'
    elif statut == A_VERIFIER:
        detail = ""
    elif statut == BIENTOT:
        detail = f'<p class="note">{escape(s.ouverture or "Date d’ouverture de la billetterie non communiquée")}</p>'
    else:
        detail = f'<p class="note">{len(fut)} date(s), toutes complètes</p>'

    tri = dispo[0].debut if dispo else (fut[0].debut if fut else "9999")
    meta = " · ".join(x for x in [escape(s.lieu), s.age_texte, escape(s.duree)] if x)
    image = f'<img src="{escape(s.image)}" alt="" loading="lazy">' if s.image else '<div class="img-vide"></div>'
    bouton = (f'<a class="btn" href="{escape(s.billetterie or s.url)}" target="_blank" rel="noopener">Réserver</a>'
              if statut == OUVERT else
              f'<a class="lien" href="{escape(s.url)}" target="_blank" rel="noopener">Infos et billets</a>'
              if statut == A_VERIFIER else
              f'<a class="lien" href="{escape(s.url)}" target="_blank" rel="noopener">Voir la fiche</a>')
    return f"""
    <article class="carte {statut}" data-lieu="{escape(s.source)}" data-age="{s.age_min if s.age_min is not None else ''}" data-tri="{tri}">
      {image}
      <div class="corps">
        <h3><a href="{escape(s.url)}" target="_blank" rel="noopener">{escape(s.titre)}</a></h3>
        <p class="meta">{meta}</p>
        <p class="periode">{escape(s.periode)}</p>
        {detail}
        {bouton}
      </div>
    </article>"""


def generer(etat, cfg):
    spectacles = [(Spectacle.depuis_dict(v["donnees"]), v["statut"]) for v in etat["spectacles"].values()]
    maj = datetime.fromisoformat(etat["maj"])
    blocs = []
    for statut, titre, aide in SECTIONS:
        liste = [(s, st) for s, st in spectacles if st == statut]
        if not liste:
            continue
        cartes = sorted((carte(s, st) for s, st in liste),
                        key=lambda h: h.split('data-tri="')[1][:19])
        blocs.append(f"""
  <section data-statut="{statut}">
    <h2>{titre} <span class="compte">{len(liste)}</span></h2>
    <p class="aide">{aide}</p>
    <div class="grille">{''.join(cartes)}</div>
  </section>""")

    pannes = ""
    if etat.get("erreurs"):
        noms = ", ".join(NOMS_SOURCES.get(n, n) for n in etat["erreurs"])
        pannes = (f'<p class="panne">⚠️ Source(s) injoignable(s) lors de la dernière mise à jour : {noms}. '
                  f'On affiche leurs données de la veille.</p>')
    # Filtre disponibilité : « Places disponibles » actif par défaut, c'est la question principale
    comptes = {st: sum(1 for _, x in spectacles if x == st) for st, _, _ in SECTIONS}
    puces_dispo = "".join(
        f'<button class="puce" data-filtre="statut" data-valeur="{st}" '
        f'aria-pressed="{"true" if st == OUVERT else "false"}">{COURTS[st]} <span>{comptes[st]}</span></button>'
        for st, _, _ in SECTIONS if comptes[st])
    lieux = sorted({s.source for s, _ in spectacles})
    puces_lieux = "".join(f'<button class="puce" data-filtre="lieu" data-valeur="{l}" aria-pressed="false">'
                          f'{NOMS_SOURCES.get(l, l)}</button>' for l in lieux)
    ages = "".join(f'<option value="{a}">{a} ans</option>'
                   for a in range(cfg["age_enfant_min"], cfg["age_enfant_max"] + 1))
    filtres = f"""
  <div class="filtres" role="group" aria-label="Disponibilité">{puces_dispo}</div>
  <div class="filtres">
    <label class="age">Âge de l'enfant
      <select id="age"><option value="">tous</option>{ages}</select>
    </label>
    {puces_lieux}
  </div>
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
.filtres {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }}
.puce span {{ opacity: .7; margin-left: 2px; }}
.age {{ font-size: .9rem; color: var(--doux); display: flex; align-items: center; gap: 6px; margin-right: 6px; }}
.age select {{ font: inherit; color: var(--texte); background: var(--carte); border: 1px solid var(--ligne);
  border-radius: 8px; padding: 5px 8px; }}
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
.carte.complet img {{ filter: grayscale(.8); opacity: .7; }}
.corps {{ padding: 12px 14px 14px; display: flex; flex-direction: column; gap: 4px; flex: 1; }}
h3 {{ margin: 0; font-size: 1.08rem; }}
h3 a {{ color: inherit; text-decoration: none; }}
.meta {{ margin: 0; color: var(--doux); font-size: .9rem; }}
.periode {{ margin: 0; font-size: .9rem; }}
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
</style>
</head>
<body>
<header>
  <h1>Spectacles enfants à Lausanne</h1>
  <p class="sous-titre">Pour les {cfg['age_enfant_min']}–{cfg['age_enfant_max']} ans · mis à jour le {maj:%d.%m.%Y à %H:%M}</p>
  {filtres}
  {pannes}
</header>
<main>{''.join(blocs) or '<p>Aucun spectacle trouvé pour le moment.</p>'}</main>
<footer>Sources : lepetittheatre.ch, marionnettes-lausanne.ch (billetterie Mapado), vidy.ch, vd.leprogramme.ch (agenda enfants). Vérification une fois par jour.</footer>
<script>
const puces = [...document.querySelectorAll('.puce')];
const age = document.getElementById('age');
const CLE = 'spectacles-filtres';

function actifs(groupe) {{
  return puces.filter(p => p.dataset.filtre === groupe && p.getAttribute('aria-pressed') === 'true')
              .map(p => p.dataset.valeur);
}}
function filtrer() {{
  const statuts = actifs('statut'), lieux = actifs('lieu'), a = parseFloat(age.value);
  let n = 0;
  document.querySelectorAll('section').forEach(s => {{
    const okStatut = statuts.length === 0 || statuts.includes(s.dataset.statut);
    s.querySelectorAll('.carte').forEach(c => {{
      const okLieu = lieux.length === 0 || lieux.includes(c.dataset.lieu);
      const okAge = isNaN(a) || c.dataset.age === '' || parseFloat(c.dataset.age) <= a;
      const visible = okStatut && okLieu && okAge;
      c.classList.toggle('cache', !visible);
      if (visible) n++;
    }});
    s.classList.toggle('cache', !s.querySelector('.carte:not(.cache)'));
  }});
  document.getElementById('resultat').textContent =
    n === 0 ? 'Aucun spectacle avec ces filtres.' : `${{n}} spectacle${{n > 1 ? 's' : ''}}`;
  try {{
    localStorage.setItem(CLE, JSON.stringify({{statuts, lieux, age: age.value}}));
  }} catch (e) {{}}
}}
// on retrouve les filtres de la dernière visite (si le navigateur le permet)
try {{
  const f = JSON.parse(localStorage.getItem(CLE) || 'null');
  if (f) {{
    puces.forEach(p => {{
      const liste = p.dataset.filtre === 'statut' ? f.statuts : f.lieux;
      p.setAttribute('aria-pressed', liste.includes(p.dataset.valeur) ? 'true' : 'false');
    }});
    age.value = f.age || '';
  }}
}} catch (e) {{}}
puces.forEach(p => p.addEventListener('click', () => {{
  p.setAttribute('aria-pressed', p.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
  filtrer();
}}));
age.addEventListener('change', filtrer);
filtrer();
</script>
</body>
</html>
"""
