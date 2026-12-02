#!/usr/bin/env python3
"""Génère galerie.html, vue en lecture seule de la collection (à ouvrir dans le navigateur).

  python3 galerie.py            # puis ouvrir galerie.html
  python3 galerie.py --ouvrir   # génère et ouvre

À relancer après chaque saisie. Les vignettes (photos/.vignettes/) sont faites une fois
par photo avec sips (macOS) ; la carte demande une connexion (fond OpenStreetMap).
"""
import argparse
import json
import re
import statistics
import subprocess
from pathlib import Path

from mineraux import COLLECTION, PHOTOS, RACINE, connexion, photos_pour_ia, doublons_possibles, especes_jumelles, mettre_a_jour_schema

SORTIE = RACINE / "galerie.html"
VIGNETTES = PHOTOS / ".vignettes"
COTE_VIGNETTE = 480


def vignette(ph):
    """Chemin relatif (depuis galerie.html) d'une vignette JPEG, créée au besoin."""
    cible = VIGNETTES / f"{ph['sha256'] or ph['id']}.jpg"
    if not cible.exists():
        VIGNETTES.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["sips", "-Z", str(COTE_VIGNETTE), "-s", "format", "jpeg",
                            str(PHOTOS / ph["chemin"]), "--out", str(cible)], capture_output=True)
        if r.returncode:
            return f"photos/{ph['chemin']}"      # repli : l'original
    return cible.relative_to(RACINE).as_posix()


CLASSES_STRUNZ = {
    "1": "1 · Éléments natifs", "2": "2 · Sulfures et sulfosels", "3": "3 · Halogénures",
    "4": "4 · Oxydes et hydroxydes", "5": "5 · Carbonates et nitrates", "6": "6 · Borates",
    "7": "7 · Sulfates, chromates, molybdates, tungstates", "8": "8 · Phosphates, arséniates, vanadates",
    "9": "9 · Silicates", "10": "10 · Composés organiques",
}
SILICATES = {
    "A": "Nésosilicates", "B": "Sorosilicates", "C": "Cyclosilicates", "D": "Inosilicates",
    "E": "Phyllosilicates", "F": "Tectosilicates", "G": "Tectosilicates zéolitiques", "H": "Silicates non classés",
    "J": "Germanates",
}

# Divisions de Strunz (10e éd.) hors silicates, traduites de webmineral.com/strunz.shtml (relevé du 26/11/2026).
# 2.M manque à la source ; 4.J et 8.D y sont tronqués (8.D complété par symétrie avec 8.A-8.C).
DIVISIONS = {
    "1.A": "Métaux et alliages intermétalliques", "1.B": "Carbures, siliciures, nitrures et phosphures métalliques",
    "1.C": "Métalloïdes et non-métaux", "1.D": "Carbures et nitrures non métalliques",
    "2.A": "Sulfures, séléniures… simples", "2.B": "Sulfures métalliques, M:S > 1:1 (surtout 2:1)",
    "2.C": "Sulfures métalliques, M:S = 1:1 (et voisins)", "2.D": "Sulfures métalliques, M:S = 3:4 et 2:3",
    "2.E": "Sulfures métalliques, M:S = 1:2",
    "2.F": "Sulfures d'arsenic et d'alcalins ; sulfures avec halogénure, oxyde, hydroxyde, H₂O",
    "2.G": "Sulfarsénites, sulfantimonites, sulfobismuthites", "2.H": "Sulfosels de type SnS",
    "2.J": "Sulfosels de type PbS", "2.K": "Sulfarséniates, sulfantimoniates", "2.L": "Sulfosels non classés",
    "3.A": "Halogénures simples, sans H₂O", "3.B": "Halogénures simples, avec H₂O", "3.C": "Halogénures complexes",
    "3.D": "Oxyhalogénures, hydroxyhalogénures et halogénures doubles apparentés",
    "4.A": "Métal:oxygène = 2:1 et 1:1", "4.B": "Métal:oxygène = 3:4 et voisins",
    "4.C": "Métal:oxygène = 2:3, 3:5 et voisins", "4.D": "Métal:oxygène = 1:2 et voisins", "4.E": "Métal:oxygène < 1:2",
    "4.F": "Hydroxydes (sans V ni U)", "4.G": "Hydroxydes d'uranyle", "4.H": "Vanadates V⁵⁺, V⁶⁺",
    "4.J": "Arsénites, antimonites, bismuthites, sulfites…", "4.K": "Iodates",
    "5.A": "Carbonates sans anion additionnel, sans H₂O", "5.B": "Carbonates avec anions additionnels, sans H₂O",
    "5.C": "Carbonates sans anion additionnel, avec H₂O", "5.D": "Carbonates avec anions additionnels, avec H₂O",
    "5.E": "Carbonates d'uranyle", "5.N": "Nitrates",
    "6.A": "Monoborates", "6.B": "Diborates", "6.C": "Triborates", "6.D": "Tétraborates", "6.E": "Pentaborates",
    "6.F": "Hexaborates", "6.G": "Heptaborates et autres mégaborates", "6.H": "Borates non classés",
    "7.A": "Sulfates (séléniates…) sans anion additionnel, sans H₂O",
    "7.B": "Sulfates (séléniates…) avec anions additionnels, sans H₂O",
    "7.C": "Sulfates (séléniates…) sans anion additionnel, avec H₂O",
    "7.D": "Sulfates (séléniates…) avec anions additionnels, avec H₂O",
    "7.E": "Sulfates d'uranyle", "7.F": "Chromates", "7.G": "Molybdates, tungstates et niobates",
    "7.H": "Molybdates et tungstates d'uranium et d'uranyle", "7.J": "Thiosulfates",
    "8.A": "Phosphates… sans anion additionnel, sans H₂O", "8.B": "Phosphates… avec anions additionnels, sans H₂O",
    "8.C": "Phosphates… sans anion additionnel, avec H₂O", "8.D": "Phosphates… avec anions additionnels, avec H₂O",
    "8.E": "Phosphates et arséniates d'uranyle", "8.F": "Polyphosphates, polyarséniates, polyvanadates [4]",
    "10.A": "Sels d'acides organiques", "10.B": "Hydrocarbures", "10.C": "Minéraux organiques divers",
    **{f"9.{k}": v for k, v in SILICATES.items()},
}

# Classes de taille des marchands, sur la plus grande dimension (mm). Bornes relevées sur
# e-rocks : thumbnail 1-3 cm, miniature 4,5-7 cm, cabinet 10-18 cm ; les autres sont l'usage courant.
CLASSES_TAILLE = [(10, "Micromount"), (30, "Thumbnail"), (45, "Petite miniature"), (70, "Miniature"),
                  (100, "Petit cabinet"), (180, "Cabinet"), (float("inf"), "Grand cabinet")]


def classe_taille(s):
    if s.get("type") in ("taillé", "poli"):     # ces classes ne valent que pour les spécimens bruts
        return None
    if s.get("type") == "micromount":
        return "Micromount"
    d = max(filter(None, (s.get("longueur_mm"), s.get("largeur_mm"), s.get("hauteur_mm"))), default=None)
    return next((nom for borne, nom in CLASSES_TAILLE if d < borne), CLASSES_TAILLE[-1][1]) if d else None


def categories(s):
    """Rubriques de navigation d'un spécimen, d'après son espèce principale validée."""
    p = next((e for e in s["especes"] if e["principale"]), None)
    classe = sous_classe = None
    if p and p["classe_strunz"]:
        m = re.match(r"(\d+)\.?([A-Z])?", p["classe_strunz"])
        if m:
            classe = CLASSES_STRUNZ.get(m[1])
            if m[1] == "9" and m[2]:
                sous_classe = f"Silicates · {SILICATES.get(m[2], m[2])}"
    return {
        "classe": classe or ("Espèce non validée" if not p else "Classe inconnue (lancer proprietes.py)"),
        "silicates": sous_classe,
        "systeme": (p["systeme"].capitalize() if p and p["systeme"] else "Système inconnu"),
        "pays": s["pays"] or "Pays inconnu",
        "type": (s["type"] or "Type non précisé").capitalize(),
        "taille": s["taille"] or ("Pierre taillée ou polie" if s["type"] in ("taillé", "poli") else "Dimensions non mesurées"),
        "achat": (f"{s['canal'].capitalize()} · {s['lieu_achat']}" if s["canal"] and s["lieu_achat"]
                  else (s["canal"] or s["lieu_achat"] or (s["acquisition"] or "")).capitalize() or "Non renseigné"),
        "emplacement": s["emplacement"] or "Emplacement non précisé",
    }


def donnees(con):
    q = lambda sql, *p: [dict(r) for r in con.execute(sql, p)]
    specimens = []
    doubles, jumelles = doublons_possibles(con), especes_jumelles(con)
    for s in q("""SELECT s.*, l.nom AS loc_nom, l.commune, l.region, l.pays, l.latitude, l.longitude,
                         l.mindat_loc_id, l.coord_source
                    FROM specimen s LEFT JOIN localite l ON l.id = s.localite_id ORDER BY s.numero"""):
        sid = s["id"]
        s["especes"] = q("""SELECT e.id, e.nom, se.variete, e.formule, e.mindat_id, e.systeme, e.classe_strunz,
                                   e.durete_min, e.durete_max, e.densite, e.proprietes, e.proprietes_maj,
                                   se.principale, se.habitus, se.couleur, se.taille_max_mm
                              FROM specimen_espece se JOIN espece e ON e.id = se.espece_id
                             WHERE se.specimen_id = ? ORDER BY se.principale DESC, e.nom""", sid)
        for e in s["especes"]:
            e["proprietes"] = json.loads(e["proprietes"]) if e["proprietes"] else None
            e["espece_id"] = e["id"]          # liste de souhaits : « déjà en collection »
            e["jumelles"] = jumelles.get(e.pop("id"), [])
        s["doublons"] = [{"numero": n, "raison": r} for n, r in doubles.get(sid, [])]
        s["taille"] = classe_taille(s)
        s["categories"] = categories(s)
        s["photos"] = [{"id": ph["id"], "vignette": vignette(ph), "original": f"photos/{ph['chemin']}",
                        "legende": ph["legende"], "eclairage": ph["eclairage"], "retouche": ph["retouche"],
                        "source_id": ph["source_id"], "annulable": bool(ph["precedent"]),
                        "principale": bool(ph["principale"])}
                       for ph in q("SELECT * FROM photo WHERE specimen_id = ? ORDER BY principale DESC, id", sid)]
        s["propositions"] = q("""SELECT id, rang, espece_nom, variete, confiance, justification,
                                        tests_suggeres, modele FROM proposition_ia
                                  WHERE specimen_id = ? AND statut = 'en attente' ORDER BY id""", sid)
        # Dernière analyse IA : utile quand elle n'a rien donné (sinon ses propositions s'affichent)
        der = q("""SELECT hypotheses, remarques, cree_le, photos FROM reconnaissance
                    WHERE specimen_id = ? ORDER BY id DESC LIMIT 1""", sid)
        s["derniere_analyse"] = der[0] if der else None
        if der:
            der[0]["a_jour"] = der[0].pop("photos") == ",".join(str(ph["id"]) for ph in sorted(
                photos_pour_ia(con, sid), key=lambda ph: ph["id"]))
        s["origines"] = q("""SELECT id, source, nom, pays, critere FROM origine_proposee
                              WHERE specimen_id = ? AND statut = 'en attente' ORDER BY rang""", sid)
        s["comparables"] = q("""SELECT code, url, localite, taille, prix, devise, statut, vu_le
                                  FROM comparable WHERE specimen_id = ? ORDER BY statut DESC, prix""", sid)
        vendus = [c["prix"] for c in s["comparables"] if c["statut"] == "vendu" and c["prix"] is not None]
        devises = {c["devise"] or "" for c in s["comparables"] if c["statut"] == "vendu" and c["prix"] is not None}
        s["prix_vendus"] = ({"n": len(vendus), "mediane": statistics.median(vendus), "devise": devises.pop()}
                            if vendus and len(devises) == 1 else None)
        specimens.append(s)
    return specimens


def souhaits(con):
    """Liste de souhaits, avec ce que la fiche de l'espèce dit de sa classe."""
    w = [dict(r) for r in con.execute("""SELECT w.id, w.espece_id, w.variete, w.priorite, w.budget, w.devise, w.notes,
                                                e.nom, e.formule, e.systeme, e.classe_strunz, e.proprietes
                                           FROM souhait w JOIN espece e ON e.id = w.espece_id
                                          ORDER BY w.priorite, e.nom""")]
    for x in w:
        x["proprietes"] = json.loads(x["proprietes"]) if x["proprietes"] else None
    return w


PAGE = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Collection de minéraux</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css" integrity="sha512-h9FcoyWjHcOcmEVkxOfTLnmZFWIH0iZhZT1H2TbOq55xssQGEJHEaIm+PgoUaZbRvQTNTluNOEfb1ZRy6D3BOw==" crossorigin="anonymous" referrerpolicy="no-referrer">
<style>
:root {
  --fond: #f6f4ef; --carte: #ffffff; --texte: #23211d; --doux: #6d675c; --trait: #e2ddd2;
  --accent: #7a4fb5; --accent-doux: #efe7f9; --alerte: #a65d00; --alerte-doux: #fbefdc;
  --ok: #2f7a4a; --ombre: 0 1px 3px rgb(0 0 0 / .08);
}
@media (prefers-color-scheme: dark) {
  :root {
    --fond: #17161a; --carte: #222127; --texte: #ecebef; --doux: #a29fab; --trait: #34323b;
    --accent: #b99ae6; --accent-doux: #2f2840; --alerte: #f0b35c; --alerte-doux: #3a2d17;
    --ok: #7fcf9b; --ombre: none;
  }
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
body { margin: 0; background: var(--fond); color: var(--texte);
       font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
header { padding: 24px 16px 8px; max-width: 1280px; margin: auto; }
h1 { margin: 0 0 4px; font-size: 24px; letter-spacing: -.01em; }
.stats { color: var(--doux); font-size: 14px; }
.barre { position: sticky; top: 0; z-index: 500; background: var(--fond); border-bottom: 1px solid var(--trait); }
.filtres { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 16px; max-width: 1280px; margin: auto; align-items: center; }
.filtres input[type=search], .filtres select {
  font: inherit; padding: 6px 10px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--carte); color: var(--texte); min-width: 0; }
.filtres input[type=search] { flex: 1 1 220px; }
.filtres label { font-size: 14px; color: var(--doux); display: flex; gap: 6px; align-items: center; }
.onglets { display: flex; gap: 4px; margin-left: auto; }
.onglets button { font: inherit; padding: 6px 12px; border: 1px solid var(--trait); background: var(--carte);
  color: var(--texte); border-radius: 8px; cursor: pointer; }
.onglets button[aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--carte); }
main { max-width: 1280px; margin: auto; padding: 16px; display: grid; grid-template-columns: 250px 1fr; gap: 20px; align-items: start; }
nav.rubriques { position: sticky; top: 64px; max-height: calc(100vh - 80px); overflow-y: auto; font-size: 14px; }
nav.rubriques select { font: inherit; width: 100%; padding: 6px 8px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--carte); color: var(--texte); margin-bottom: 8px; }
nav.rubriques ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
nav.rubriques button { font: inherit; width: 100%; text-align: left; display: flex; justify-content: space-between; gap: 8px;
  padding: 6px 10px; border: none; border-radius: 8px; background: none; color: var(--texte); cursor: pointer; }
nav.rubriques button:hover { background: var(--trait); }
nav.rubriques button[aria-pressed=true] { background: var(--accent-doux); color: var(--accent); font-weight: 600; }
nav.rubriques button.sous { padding-left: 24px; font-size: 13px; }
nav.rubriques .n { color: var(--doux); font-variant-numeric: tabular-nums; }
.cle { font-size: 12px; color: var(--doux); font-variant-numeric: tabular-nums; }
.gemmo { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 4px 24px; }
.gemmo h4 { grid-column: 1 / -1; margin: 10px 0 2px; font-size: 13px; text-transform: uppercase; letter-spacing: .04em; color: var(--doux); }
.gemmo div { display: grid; grid-template-columns: 130px 1fr; gap: 8px; font-size: 14px; padding: 3px 0; border-bottom: 1px solid var(--trait); }
.gemmo div span:first-child { color: var(--doux); }
@media (max-width: 800px) {
  .barre { position: static; }
  .grille { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  main { grid-template-columns: 1fr; }
  nav.rubriques { position: static; max-height: none; }
  nav.rubriques ul { display: flex; overflow-x: auto; gap: 6px; padding-bottom: 4px; }
  nav.rubriques li { flex: 0 0 auto; }
  nav.rubriques button, nav.rubriques button.sous { padding: 4px 10px; border: 1px solid var(--trait); white-space: nowrap; }
}
.compte { color: var(--doux); font-size: 14px; margin-bottom: 10px; }
.grille { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; }
.fiche { background: var(--carte); border: 1px solid var(--trait); border-radius: 12px; overflow: hidden;
  box-shadow: var(--ombre); cursor: pointer; text-align: left; padding: 0; font: inherit; color: inherit;
  display: flex; flex-direction: column; }
.fiche:hover, .fiche:focus-visible { border-color: var(--accent); outline: none; }
.fiche .img { aspect-ratio: 4/3; background: var(--trait); display: grid; place-items: center; color: var(--doux);
  font-size: 13px; }
.fiche .img img { width: 100%; height: 100%; object-fit: cover; display: block; }
.fiche .corps { padding: 10px 12px 12px; display: grid; gap: 2px; }
.num { font-size: 12px; color: var(--doux); font-variant-numeric: tabular-nums; }
.esp { font-weight: 600; font-size: 16px; }
.loc { font-size: 13px; color: var(--doux); }
.badges { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
.badge { font-size: 12px; padding: 1px 8px; border-radius: 999px; background: var(--accent-doux); color: var(--accent); }
.badge.attente { background: var(--alerte-doux); color: var(--alerte); }
.boutons-ligne { display: flex; flex-wrap: wrap; gap: 4px; }
.badge.sortie, .badge.retouche { background: var(--trait); color: var(--doux); }
.badge.collection { display: inline-block; margin-top: 4px; }
/* Étiquettes 45 × 25 mm : 4 × 11 par page A4, traits de coupe en pointillé ; seules elles s'impriment */
#etiquettes, #inventaire { display: none; }
#valeur .cartes-valeur { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-bottom: 14px; }
#valeur .cartes-valeur > div { background: var(--carte); border: 1px solid var(--trait); border-radius: 10px; padding: 10px 12px; }
#valeur .cartes-valeur strong { display: block; font-size: 20px; margin: 2px 0; }
#valeur h3 { margin: 18px 0 6px; font-size: 15px; }
@media print {
  @page { size: A4; margin: 10mm; }
  body.impression { background: #fff; }
  body.impression > *:not(#etiquettes) { display: none !important; }
  body.impression-inv { background: #fff; }
  body.impression-inv > *:not(#inventaire) { display: none !important; }
  body.impression-inv #inventaire { display: block; color: #000; font: 9pt/1.3 Helvetica, Arial, sans-serif; }
  #inventaire table { width: 100%; border-collapse: collapse; }
  #inventaire th, #inventaire td { border-bottom: .2mm solid #999; padding: 1mm 1.5mm; text-align: left; vertical-align: top; }
  #inventaire td.n { text-align: right; white-space: nowrap; }
  #inventaire img { width: 18mm; height: 18mm; object-fit: cover; }
  #inventaire tr { break-inside: avoid; }
  body.impression #etiquettes { display: grid; grid-template-columns: repeat(4, 45mm); grid-auto-rows: 25mm; }
  .etiquette { box-sizing: border-box; border: .2mm dashed #999; margin: 0 -.1mm -.1mm 0; padding: 1.4mm 2mm; overflow: hidden;
    display: grid; grid-template-columns: 1fr; grid-template-rows: 1fr auto; column-gap: 1.2mm;
    color: #000; font: 7pt/1.15 Helvetica, Arial, sans-serif; break-inside: avoid; }
  .etiquette.avec-qr { grid-template-columns: 1fr 12mm; }
  .etiquette .e-texte { display: flex; flex-direction: column; gap: .3mm; min-width: 0; overflow: hidden; }
  .etiquette .e-qr { width: 12mm; height: 12mm; align-self: start; }
  .etiquette .e-num { font-size: 6.5pt; font-weight: 700; letter-spacing: .02em; }
  .etiquette .e-esp { font-size: 9pt; font-weight: 700; line-height: 1.1; }
  .etiquette .e-esp span { font-weight: 400; font-size: 7pt; }
  .etiquette .e-form { font-size: 6.5pt; }
  .etiquette .e-loc { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .etiquette .e-coll { grid-column: 1 / -1; font-size: 5pt; color: #444; }
}
.alerte { background: var(--alerte-doux); color: var(--alerte); border-radius: 8px; padding: 8px 12px; margin: 10px 0; font-size: 14px; }
.alerte button { margin: 4px 6px 0 0; white-space: normal; text-align: left; max-width: 100%; }
.alerte .autre { display: flex; gap: 10px; align-items: center; width: 100%; margin: 6px 0 0; padding: 6px;
  background: var(--carte); color: var(--texte); border: 1px solid var(--alerte); border-radius: 8px; font: inherit; cursor: pointer; }
.alerte .autre img, .alerte .autre .sans { width: 56px; height: 56px; object-fit: cover; border-radius: 6px; flex: none; }
.alerte .autre .sans { display: grid; place-items: center; font-size: 11px; opacity: .7; border: 1px dashed currentColor; }
.alerte .autre small { display: block; opacity: .85; }
.alerte .autre > span:last-child { min-width: 0; overflow-wrap: anywhere; }
#arbre .commandes, #valeur .commandes { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 8px; }
#arbre details { margin-left: 16px; border-left: 1px solid var(--trait); padding-left: 6px; }
#arbre > details { margin-left: 0; border-left: 0; padding-left: 0; }
#arbre summary { cursor: pointer; padding: 4px 6px; border-radius: 6px; }
#arbre summary:hover { background: var(--trait); }
#arbre > details > summary { font-weight: 600; font-size: 16px; }
#arbre summary .n { margin-left: 8px; color: var(--doux); font-size: 13px; font-variant-numeric: tabular-nums; }
#arbre summary small { margin-left: 8px; color: var(--doux); }
#arbre ul { list-style: none; margin: 2px 0 6px 22px; padding: 0; display: grid; gap: 2px; }
#arbre li { font-size: 14px; }
#arbre .classe-vide { color: var(--doux); opacity: .6; padding: 4px 6px 4px 22px; font-size: 15px; }
.avec-bouton { display: flex; gap: 6px; align-items: center; }
.avec-bouton input { flex: 1; min-width: 0; }
#souhaits h3 { margin: 18px 0 6px; font-size: 15px; }
#elements .tableau-periodique { display: grid; grid-template-columns: repeat(18, minmax(0, 1fr)); gap: 3px; max-width: 980px; }
#elements .el { font: inherit; border: 1px solid var(--trait); border-radius: 6px; background: var(--carte); color: var(--doux);
  aspect-ratio: 1; min-width: 0; padding: 2px; display: grid; grid-template-rows: auto 1fr auto; text-align: center; cursor: default; }
#elements .el small { font-size: 9px; line-height: 1; justify-self: start; }
#elements .el strong { font-size: clamp(10px, 1.6vw, 17px); align-self: center; font-weight: 600; }
#elements .el .n { font-size: 10px; line-height: 1; font-variant-numeric: tabular-nums; }
#elements .el.present { cursor: pointer; color: var(--texte); border-color: var(--accent); }
#elements .el.chromo { cursor: pointer; color: var(--texte); border: 1px dashed var(--accent); }
#elements .el[aria-pressed="true"] { outline: 2px solid var(--accent); outline-offset: 1px; }
#elements .vide-tp { visibility: hidden; }
#elements .ecart { grid-column: 1 / -1; height: 8px; }
#elements .legende-tp { display: flex; flex-wrap: wrap; gap: 14px; align-items: center; margin: 10px 0; font-size: 13px; color: var(--doux); }
#elements .legende-tp span.ech { display: inline-block; width: 14px; height: 14px; border-radius: 3px; vertical-align: -2px; margin-right: 4px; }
#elements .detail { margin-top: 14px; }
#elements .detail ul { list-style: none; padding: 0; margin: 6px 0; display: grid; gap: 4px; }
@media (max-width: 600px) { #elements .el small, #elements .el .n { display: none; } }
#souhaits .cartes-valeur { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-bottom: 14px; }
#souhaits .cartes-valeur > div { background: var(--carte); border: 1px solid var(--trait); border-radius: 10px; padding: 10px 12px; }
#souhaits .cartes-valeur strong { display: block; font-size: 20px; margin: 2px 0; }
#souhaits .manque { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; padding: 5px 0; border-bottom: 1px solid var(--trait); }
#souhaits .manque > strong { min-width: 220px; font-weight: 600; }
#souhaits .acquis { color: var(--ok); }
#souhaits .apport { color: var(--accent); }
.legende-edition { display: flex; gap: 4px; flex-wrap: wrap; }
.legende-edition input { font: inherit; font-size: 14px; padding: 4px 8px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--fond); color: var(--texte); min-width: 0; width: 220px; }
#symetrie .systeme { margin: 0 0 18px; }
#symetrie h3 { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 16px; margin: 0 0 8px; }
#symetrie .classes { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }
#symetrie .classe { font: inherit; display: grid; justify-items: center; align-content: start; gap: 2px; padding: 8px 6px;
  border: 1px solid var(--trait); border-radius: 10px; background: var(--carte); color: var(--doux); cursor: pointer; text-align: center; }
#symetrie .classe:disabled { cursor: default; opacity: .55; }
#symetrie .classe.possede { border-color: var(--accent); background: var(--accent-doux); color: var(--texte); }
#symetrie .classe strong { font-size: 16px; }
#symetrie .classe small { font-size: 12px; line-height: 1.25; }
button.lien { font: inherit; font-size: 13px; background: none; border: 0; padding: 0; color: var(--accent); cursor: pointer; text-decoration: underline; }
svg.stereo .primitif { fill: none; stroke: currentColor; stroke-opacity: .5; }
svg.stereo .miroir { fill: none; stroke: var(--accent); stroke-width: 1.6; }
svg.stereo .pole { fill: currentColor; }
svg.stereo .pole-bas { fill: none; stroke: currentColor; stroke-width: 1.2; }
svg.stereo .axe { fill: var(--alerte); }
svg.maille line { stroke: currentColor; stroke-opacity: .5; stroke-width: 1.2; }
svg.maille line.axe { stroke: var(--accent); stroke-opacity: 1; stroke-width: 2.2; }
svg.maille text { font-size: 13px; font-style: italic; fill: var(--accent); }
.cristallo { display: flex; flex-wrap: wrap; gap: 16px 24px; margin: 14px 0 6px; }
.cristallo figure { margin: 0; flex: 1 1 200px; max-width: 340px; display: grid; justify-items: center; gap: 6px; }
.cristallo figcaption { font-size: 13px; color: var(--doux); text-align: center; }
.cristallo figcaption strong { color: var(--texte); }
#carte { height: 70vh; min-height: 360px; border-radius: 12px; border: 1px solid var(--trait); }
.vide { padding: 48px 16px; text-align: center; color: var(--doux); }
dialog { border: none; border-radius: 14px; padding: 0; width: min(920px, calc(100vw - 32px));
  max-height: calc(100vh - 32px); background: var(--carte); color: var(--texte); }
dialog::backdrop { background: rgb(0 0 0 / .5); }
#visionneuse { width: 100vw; height: 100dvh; max-width: none; max-height: none; border-radius: 0; background: #111; color: #eee; }
#visionneuse::backdrop { background: #111; }
#visionneuse .cadre { position: absolute; inset: 52px 0 64px; display: flex; align-items: center; justify-content: center; touch-action: pan-y; }
#visionneuse .cadre img { max-width: 100%; max-height: 100%; object-fit: contain; }
#visionneuse .haut, #visionneuse .bas { position: absolute; left: 0; right: 0; display: flex; gap: 10px; align-items: center; padding: 8px 12px; }
#visionneuse .haut { top: 0; justify-content: space-between; }
#visionneuse .bas { bottom: 0; justify-content: center; font-size: 14px; color: #bbb; text-align: center; min-height: 48px; }
#visionneuse button, #visionneuse a { font: inherit; color: #eee; background: rgb(255 255 255 / .12); border: 0; border-radius: 999px;
  min-width: 44px; height: 44px; padding: 0 14px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; text-decoration: none; }
#visionneuse .fleche { position: absolute; top: 50%; transform: translateY(-50%); font-size: 26px; z-index: 1; }
#visionneuse .fleche.g { left: 10px; } #visionneuse .fleche.d { right: 10px; }
#visionneuse .fleche:disabled { opacity: .25; cursor: default; }
#visionneuse .cadrage { touch-action: none; cursor: crosshair; user-select: none; overflow: hidden; }
#visionneuse .rect-cadre { position: absolute; border: 2px solid #fff; box-shadow: 0 0 0 9999px rgb(0 0 0 / .55); pointer-events: none; }
#visionneuse .bas label { background: none; color: #eee; }
.det { padding: 20px; display: grid; gap: 16px; }
.det-tete { display: flex; justify-content: space-between; gap: 12px; align-items: start; }
.det-tete h2 { margin: 0; font-size: 22px; }
.fermer { font: inherit; font-size: 20px; border: none; background: none; color: var(--doux); cursor: pointer; padding: 0 4px; }
.photos { display: flex; gap: 8px; overflow-x: auto; }
.photos a { flex: 0 0 auto; }
.photos img { height: 220px; border-radius: 8px; display: block; }
.photos figcaption { font-size: 12px; color: var(--doux); max-width: 280px; }
.champs { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; margin: 0; font-size: 14px; }
.champs dt { color: var(--doux); }
.champs dd { margin: 0; }
h3 { margin: 0 0 6px; font-size: 15px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
td, th { text-align: left; padding: 5px 8px; border-bottom: 1px solid var(--trait); vertical-align: top; }
th { color: var(--doux); font-weight: 500; }
td.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.scroll { overflow-x: auto; }
.note { font-size: 12px; color: var(--doux); }
a { color: var(--accent); }
.action { font: inherit; font-weight: 600; padding: 10px 16px; border: none; border-radius: 10px;
  background: var(--accent); color: var(--carte); cursor: pointer; }
.action:disabled { opacity: .5; }
.action.secondaire { background: var(--accent-doux); color: var(--accent); }
.petit { font: inherit; font-size: 13px; padding: 4px 10px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--carte); color: var(--texte); cursor: pointer; white-space: nowrap; }
.danger, .petit.danger { background: #c0392b; border-color: #c0392b; color: #fff; }
.boutons-tete { display: flex; gap: 8px; align-items: center; }
.photos figcaption { display: flex; flex-direction: column; gap: 4px; align-items: flex-start; margin-top: 4px; }
form.edition { display: grid; gap: 14px; }
form.edition fieldset { border: 1px solid var(--trait); border-radius: 10px; padding: 8px 12px 4px; margin: 0; }
form.edition legend { font-weight: 600; padding: 0 6px; }
.champ.large { grid-column: 1 / -1; }
.champ.coche { display: flex; align-items: center; gap: 8px; font-size: 14px; color: var(--texte); }
.champ.coche input { width: 22px; height: 22px; }
.champ textarea { font: inherit; font-size: 16px; padding: 8px 10px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--fond); color: var(--texte); width: 100%; resize: vertical; }
.dims { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
.barre-form { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  padding: 10px 0; background: var(--carte); border-top: 1px solid var(--trait); }
.zone-danger { padding-top: 6px; }
details > summary { cursor: pointer; font-weight: 600; font-size: 15px; padding: 4px 0; }
.champs-form { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; margin: 10px 0 12px; }
.champ { display: grid; gap: 4px; font-size: 13px; color: var(--doux); }
.champ input, .champ select { font: inherit; font-size: 16px; padding: 8px 10px; border: 1px solid var(--trait);
  border-radius: 8px; background: var(--fond); color: var(--texte); width: 100%; min-width: 0; }
.saisie-cle { font: inherit; font-size: 16px; padding: 8px 10px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--fond); color: var(--texte); flex: 1; min-width: 200px; }
.ajout-photo { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.ajout-photo select { font: inherit; padding: 8px 10px; border: 1px solid var(--trait); border-radius: 8px;
  background: var(--carte); color: var(--texte); }
@media (max-width: 600px) { .onglets { margin-left: 0; } .photos img { height: 160px; } }
</style>
</head>
<body>
<header>
  <h1>Collection de minéraux</h1>
  <div class="stats" id="stats"></div>
</header>
<div class="barre"><div class="filtres">
  <input type="search" id="q" placeholder="Rechercher : espèce, localité, numéro, notes…" aria-label="Rechercher">
  <select id="f-espece" aria-label="Espèce"><option value="">Toutes les espèces</option></select>
  <select id="f-pays" aria-label="Pays"><option value="">Tous les pays</option></select>
  <select id="f-empl" aria-label="Emplacement"><option value="">Tous les emplacements</option></select>
  <label><input type="checkbox" id="f-attente"> À identifier</label>
  <label><input type="checkbox" id="f-sorties"> Sorties (vendus, échangés…)</label>
  <div class="onglets" role="group" aria-label="Vue">
    <button id="v-grille" aria-pressed="true">Galerie</button>
    <button id="v-carte" aria-pressed="false">Carte</button>
    <button id="v-sym" aria-pressed="false">Symétrie</button>
    <button id="v-arbre" aria-pressed="false">Classement</button>
    <button id="v-valeur" aria-pressed="false">Valeur</button>
    <button id="v-souhaits" aria-pressed="false">Souhaits</button>
    <button id="v-elements" aria-pressed="false">Éléments</button>
  </div>
</div></div>
<main>
  <nav class="rubriques" aria-label="Catégories">
    <select id="axe" aria-label="Classer par">
      <option value="classe">Par classe chimique (Strunz)</option>
      <option value="systeme">Par système cristallin</option>
      <option value="symetrie">Par classe de symétrie (32 classes)</option>
      <option value="pays">Par pays</option>
      <option value="type">Par type de pièce</option>
      <option value="taille">Par taille (thumbnail, miniature…)</option>
      <option value="achat">Par provenance (bourse, site…)</option>
      <option value="emplacement">Par emplacement</option>
    </select>
    <ul id="liste-rubriques"></ul>
  </nav>
  <section>
    <div class="compte" id="compte"></div>
    <div class="grille" id="grille"></div>
    <div id="carte" hidden></div>
    <div id="symetrie" hidden></div>
    <div id="arbre" hidden></div>
    <div id="valeur" hidden></div>
    <div id="souhaits" hidden></div>
    <div id="elements" hidden></div>
  </section>
</main>
<dialog id="dlg"></dialog>
<dialog id="visionneuse" aria-label="Photo en grand"></dialog>
<div id="etiquettes"></div>
<div id="inventaire"></div>

<script id="donnees-souhaits" type="application/json">__SOUHAITS__</script>
<script id="donnees" type="application/json">__DONNEES__</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js" integrity="sha512-puJW3E/qXDqYp9IfhAI54BJEaWIfloJ7JWs7OeD5i6ruC9JZL1gERT1wjtwXFlh7CjE7ZJ+/vcRZRkIYIb6p4g==" crossorigin="anonymous" referrerpolicy="no-referrer"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js" integrity="sha512-ZDSPMa/JM1D+7kdg2x3BsruQ6T/JpJo3jWDWkCZsP+5yVyp1KfESqLI+7RqB5k24F7p2cV7i2YHh/890y6P6Sw==" crossorigin="anonymous" referrerpolicy="no-referrer"></script>
<script>
const D = JSON.parse(document.getElementById("donnees").textContent);
const IA = __IA__;             // vrai quand serveur.py peut appeler Claude
const MODELES = __MODELES__;   // nom court → accessible avec la clé (true/false), vide si non vérifié
const SERVEUR = __SERVEUR__;   // vrai quand la page est servie par serveur.py (prise de photo possible)
const COLLECTION = __COLLECTION__;   // mention portée par chaque fiche (mineraux.COLLECTION)
const $ = s => document.querySelector(s);
const el = (tag, attrs = {}, ...enfants) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e[k] = v;
  for (const c of enfants.flat()) if (c != null) e.append(c);
  return e;
};
const principale = s => s.especes.find(e => e.principale) || null;
// Lien saisi ou importé : http(s) seulement (un « javascript:… » s'exécuterait dans la page)
const lienSur = u => /^https?:\/\//i.test(u || "") ? u : null;
const nomEspece = s => { const p = principale(s); return p ? p.nom + (p.variete ? ` (${p.variete})` : "") : null; };
const aIdentifier = s => !principale(s);
const lieu = s => [s.loc_nom, s.pays].filter(Boolean).join(", ");
const dims = s => s.longueur_mm ? [s.longueur_mm, s.largeur_mm, s.hauteur_mm].map(x => x == null ? "?" : Number(x).toLocaleString("fr-FR")).join(" × ") + " mm" : null;
const pct = x => x == null ? "?" : Math.round(x * 100) + " %";

// --- Symétrie cristalline : 7 systèmes, 32 classes (groupes ponctuels) ------
// Classes dans l'ordre des groupes d'espace : le groupe n° g appartient à la première classe dont la borne ≥ g
const SYSTEMES_FR = ["triclinique", "monoclinique", "orthorhombique", "quadratique", "trigonal", "hexagonal", "cubique"];
const SYSTEMES_EN = { Isometric: "cubique", Tetragonal: "quadratique", Hexagonal: "hexagonal", Trigonal: "trigonal",
  Orthorhombic: "orthorhombique", Monoclinic: "monoclinique", Triclinic: "triclinique" };
const CLASSES = [
  [1, "1", "triclinique", "pédiale", "pedial"], [2, "-1", "triclinique", "pinacoïdale", "pinacoidal"],
  [5, "2", "monoclinique", "sphénoïdale", "sphenoidal"], [9, "m", "monoclinique", "domatique", "domatic"],
  [15, "2/m", "monoclinique", "prismatique", "prismatic"],
  [24, "222", "orthorhombique", "rhombo-disphénoïdale", "rhombicdisphenoidal"],
  [46, "mm2", "orthorhombique", "rhombo-pyramidale", "rhombicpyramidal"],
  [74, "mmm", "orthorhombique", "rhombo-dipyramidale", "rhombicdipyramidal"],
  [80, "4", "quadratique", "tétragonale pyramidale", "tetragonalpyramidal"],
  [82, "-4", "quadratique", "tétragonale disphénoïdale", "tetragonaldisphenoidal"],
  [88, "4/m", "quadratique", "tétragonale dipyramidale", "tetragonaldipyramidal"],
  [98, "422", "quadratique", "tétragonale trapézoédrique", "tetragonaltrapezohedral"],
  [110, "4mm", "quadratique", "ditétragonale pyramidale", "ditetragonalpyramidal"],
  [122, "-42m", "quadratique", "tétragonale scalénoédrique", "tetragonalscalenohedral"],
  [142, "4/mmm", "quadratique", "ditétragonale dipyramidale", "ditetragonaldipyramidal"],
  [146, "3", "trigonal", "trigonale pyramidale", "trigonalpyramidal"], [148, "-3", "trigonal", "rhomboédrique", "rhombohedral"],
  [155, "32", "trigonal", "trigonale trapézoédrique", "trigonaltrapezohedral"],
  [161, "3m", "trigonal", "ditrigonale pyramidale", "ditrigonalpyramidal"],
  [167, "-3m", "trigonal", "ditrigonale scalénoédrique", "ditrigonalscalenohedral"],
  [173, "6", "hexagonal", "hexagonale pyramidale", "hexagonalpyramidal"],
  [174, "-6", "hexagonal", "trigonale dipyramidale", "trigonaldipyramidal"],
  [176, "6/m", "hexagonal", "hexagonale dipyramidale", "hexagonaldipyramidal"],
  [182, "622", "hexagonal", "hexagonale trapézoédrique", "hexagonaltrapezohedral"],
  [186, "6mm", "hexagonal", "dihexagonale pyramidale", "dihexagonalpyramidal"],
  [190, "-6m2", "hexagonal", "ditrigonale dipyramidale", "ditrigonaldipyramidal"],
  [194, "6/mmm", "hexagonal", "dihexagonale dipyramidale", "dihexagonaldipyramidal"],
  [199, "23", "cubique", "tétartoïdale", "tetartoidal"], [206, "m-3", "cubique", "diploïdale", "diploidal"],
  [214, "432", "cubique", "gyroïdale", "gyroidal"], [220, "-43m", "cubique", "hextétraédrique", "hextetrahedral"],
  [230, "m-3m", "cubique", "hexoctaédrique", "hexoctahedral"],
].map(([borne, hm, sys, nom, en]) => ({ borne, hm, sys, nom, en }));
const hmAff = hm => hm.replace(/-(\d)/g, "$1̅");      // 3̄ plutôt que -3
const libelleClasse = k => `${hmAff(k.hm)} · ${k.nom}`;
// Écritures complètes ou non standard → symbole court
const ALIAS = { "321": "32", "312": "32", "3m1": "3m", "31m": "3m", "-3m1": "-3m", "-31m": "-3m", "-32/m": "-3m",
  "-62m": "-6m2", "-4m2": "-42m", "2mm": "mm2", "m2m": "mm2", "2/m2/m2/m": "mmm", "4/m2/m2/m": "4/mmm",
  "6/m2/m2/m": "6/mmm", "4/m-32/m": "m-3m", "2/m-3": "m-3" };

function versClasse(texte) {
  // Classe d'après un texte Mindat : « 3m - Ditrigonal Pyramidal », « (3m) », nom anglais ou groupe d'espace « R 3 m »
  if (texte == null || typeof texte !== "string") return null;     // un code numérique ne se lit pas
  const t = texte.replace(/(\d)[̄̅]/g, "-$1").replace(/¯\s*(\d)/g, "-$1");
  const nomEn = t.toLowerCase().replace(/[^a-z]/g, "");
  const parNom = CLASSES.find(k => nomEn === k.en || nomEn.endsWith(k.en) && nomEn.length - k.en.length <= 6);
  for (const c of [(t.match(/\(([^)]*)\)/) || [])[1], t.split(" - ")[0], t]) {
    if (!c) continue;
    const jetons = c.trim().split(/\s+/);
    if (/^[PABCIFR]$/.test(jetons[0])) jetons.shift();
    else if (jetons.length === 1) jetons[0] = jetons[0].replace(/^[PABCIFR](?=.)/, "");
    let s = jetons.map(x => x.replace(/[₀-₉]|_\d/g, "").replace(/^(-?\d)\d(?=\/|$)/, "$1")).join("").replace(/[abcnde]/g, "m");
    s = ALIAS[s] || s;
    const k = CLASSES.find(x => x.hm === s);
    if (k) return k;
  }
  return parNom || null;
}
function classeEspece(e) {
  const p = e?.proprietes;
  if (!p) return null;
  if (p.sgnum) return CLASSES.find(k => p.sgnum <= k.borne) || null;   // Wikidata : numéro du groupe d'espace
  return versClasse(p.cclass) || versClasse(p.spacegroup);
}
const systemeEspece = e => e && (classeEspece(e)?.sys || SYSTEMES_EN[e.proprietes?.csystem] || e.systeme) || null;
for (const s of D) {
  s.classe_sym = classeEspece(principale(s));
  s.categories.symetrie = s.classe_sym ? libelleClasse(s.classe_sym) : principale(s) ? "Classe inconnue" : "Espèce non validée";
}

// Algèbre 3 × 3 (axes cartésiens ; axe d'ordre 3 ou 6 selon z, comme en axes hexagonaux)
const mul = (A, B) => A.map(r => [0, 1, 2].map(j => r[0] * B[0][j] + r[1] * B[1][j] + r[2] * B[2][j]));
const app = (A, v) => A.map(r => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);
const det = A => A[0][0] * (A[1][1] * A[2][2] - A[1][2] * A[2][1]) - A[0][1] * (A[1][0] * A[2][2] - A[1][2] * A[2][0])
  + A[0][2] * (A[1][0] * A[2][1] - A[1][1] * A[2][0]);
const trace = A => A[0][0] + A[1][1] + A[2][2];
const normer = v => { const n = Math.hypot(...v); return v.map(x => x / n); };
const croix = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const diag = (a, b, c) => [[a, 0, 0], [0, b, 0], [0, 0, c]];
const rotZ = n => { const c = Math.cos(2 * Math.PI / n), s = Math.sin(2 * Math.PI / n); return [[c, -s, 0], [s, c, 0], [0, 0, 1]]; };
const INV = diag(-1, -1, -1), MZ = diag(1, 1, -1), MX = diag(-1, 1, 1), R2X = diag(1, -1, -1), R2Z = rotZ(2);
const R3D = [[0, 0, 1], [1, 0, 0], [0, 1, 0]];          // axe 3 selon [111]
const GENERATEURS = {
  "1": [], "-1": [INV], "2": [R2Z], "m": [MZ], "2/m": [R2Z, MZ], "222": [R2Z, R2X], "mm2": [R2Z, MX], "mmm": [R2Z, R2X, INV],
  "4": [rotZ(4)], "-4": [mul(INV, rotZ(4))], "4/m": [rotZ(4), MZ], "422": [rotZ(4), R2X], "4mm": [rotZ(4), MX],
  "-42m": [mul(INV, rotZ(4)), R2X], "4/mmm": [rotZ(4), R2X, INV],
  "3": [rotZ(3)], "-3": [rotZ(3), INV], "32": [rotZ(3), R2X], "3m": [rotZ(3), MX], "-3m": [rotZ(3), R2X, INV],
  "6": [rotZ(6)], "-6": [rotZ(3), MZ], "6/m": [rotZ(6), MZ], "622": [rotZ(6), R2X], "6mm": [rotZ(6), MX],
  "-6m2": [rotZ(3), MZ, MX], "6/mmm": [rotZ(6), R2X, INV],
  "23": [R2Z, R2X, R3D], "m-3": [R2Z, R2X, R3D, INV], "432": [rotZ(4), R3D], "-43m": [mul(INV, rotZ(4)), R3D], "m-3m": [rotZ(4), R3D, INV],
};
function operations(hm) {
  // Clôture du groupe engendré
  const cle = A => A.flat().map(x => Math.round(x * 1e6) / 1e6 || 0).join(",");
  const ops = [diag(1, 1, 1)], vus = new Set([cle(ops[0])]);
  for (let i = 0; i < ops.length; i++) for (const g of GENERATEURS[hm]) {
    const h = mul(g, ops[i]), k = cle(h);
    if (!vus.has(k)) { vus.add(k); ops.push(h); }
  }
  return ops;
}

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}, ...enfants) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...enfants);
  return e;
};

function stereogramme(hm, taille = 160, axes = true) {
  // Projection stéréographique : pôles d'une forme générale (● dessus, ○ dessous), miroirs, axes de rotation
  const ops = operations(hm), c = taille / 2, R = taille / 2 - 7;
  const proj = w => { const z = Math.abs(w[2]); return [c + R * w[0] / (1 + z), c - R * w[1] / (1 + z)]; };
  const fig = svg("svg", { viewBox: `0 0 ${taille} ${taille}`, width: taille, height: taille, class: "stereo",
    role: "img", "aria-label": `Stéréogramme de la classe ${hmAff(hm)}` });
  let miroirHorizontal = false;
  for (const g of ops) {
    if (Math.abs(det(g) + 1) > 1e-6 || Math.abs(trace(g) - 1) > 1e-6) continue;     // pas une réflexion
    const I_g = [0, 1, 2].map(j => [0, 1, 2].map(i => (i === j ? 1 : 0) - g[i][j]));
    const n = normer(I_g.reduce((a, b) => Math.hypot(...b) > Math.hypot(...a) ? b : a));
    if (Math.abs(n[2]) > 0.999) { miroirHorizontal = true; continue; }
    const u = normer([-n[1], n[0], 0]);
    let w = croix(n, u);
    if (w[2] < 0) w = w.map(x => -x);
    const pts = Array.from({ length: 65 }, (_, i) => {
      const t = Math.PI * i / 64;
      return proj([0, 1, 2].map(j => Math.cos(t) * u[j] + Math.sin(t) * w[j])).map(x => x.toFixed(1)).join(",");
    });
    fig.append(svg("polyline", { points: pts.join(" "), class: "miroir" }));
  }
  fig.append(svg("circle", { cx: c, cy: c, r: R, class: miroirHorizontal ? "miroir" : "primitif" }));
  if (axes) {
    const parAxe = new Map();
    for (const g of ops) {
      if (det(g) < 0) continue;
      const tr = trace(g), angle = Math.acos(Math.max(-1, Math.min(1, (tr - 1) / 2)));
      if (angle < 1e-3) continue;
      let a = tr > -0.999 ? [g[2][1] - g[1][2], g[0][2] - g[2][0], g[1][0] - g[0][1]]
        : [0, 1, 2].map(j => [0, 1, 2].map(i => g[i][j] + (i === j ? 1 : 0))).reduce((x, y) => Math.hypot(...y) > Math.hypot(...x) ? y : x);
      a = normer(a);
      if (a[2] < -1e-9 || Math.abs(a[2]) < 1e-9 && (a[0] < -1e-9 || Math.abs(a[0]) < 1e-9 && a[1] < 0)) a = a.map(x => -x);
      const k = a.map(x => x.toFixed(4)).join(",");
      parAxe.set(k, { a, n: Math.max(parAxe.get(k)?.n || 0, Math.round(2 * Math.PI / angle)) });
    }
    for (const { a, n } of parAxe.values()) for (const b of Math.abs(a[2]) < 1e-6 ? [a, a.map(x => -x)] : [a]) {
      const [x, y] = proj(b), rot = Math.atan2(y - c, x - c) * 180 / Math.PI;
      fig.append(n === 2
        ? svg("ellipse", { cx: x, cy: y, rx: 2.8, ry: 5.4, class: "axe", transform: `rotate(${rot.toFixed(1)} ${x} ${y})` })
        : svg("polygon", { class: "axe", points: Array.from({ length: n }, (_, i) => {
            const t = 2 * Math.PI * i / n + rot * Math.PI / 180;
            return `${(x + 6 * Math.cos(t)).toFixed(1)},${(y + 6 * Math.sin(t)).toFixed(1)}`; }).join(" ") }));
    }
  }
  const v = normer([0.62, 0.2, 0.76]);          // direction quelconque, sur aucun élément de symétrie
  for (const g of ops) {
    const w = app(g, v), [x, y] = proj(w);
    fig.append(w[2] >= 0 ? svg("circle", { cx: x, cy: y, r: 2.6, class: "pole" })
                         : svg("circle", { cx: x, cy: y, r: 4.2, class: "pole-bas" }));
  }
  return fig;
}

// Maille type de chaque système : a, b, c (relatifs), α, β, γ (degrés), contraintes
const MAILLES = {
  triclinique: [0.8, 1, 1.25, 78, 106, 95, "a ≠ b ≠ c ; α ≠ β ≠ γ ≠ 90°"],
  monoclinique: [0.8, 1, 1.25, 90, 110, 90, "a ≠ b ≠ c ; α = γ = 90°, β ≠ 90°"],
  orthorhombique: [0.75, 1, 1.3, 90, 90, 90, "a ≠ b ≠ c ; α = β = γ = 90°"],
  quadratique: [0.9, 0.9, 1.4, 90, 90, 90, "a = b ≠ c ; α = β = γ = 90°"],
  trigonal: [1, 1, 1.3, 90, 90, 120, "axes hexagonaux : a = b ≠ c ; α = β = 90°, γ = 120° (maille rhomboédrique possible : a = b = c, α = β = γ ≠ 90°)"],
  hexagonal: [1, 1, 1.3, 90, 90, 120, "a = b ≠ c ; α = β = 90°, γ = 120°"],
  cubique: [1, 1, 1, 90, 90, 90, "a = b = c ; α = β = γ = 90°"],
};
function maille(sys, taille = 160) {
  const [a, b, c, al, be, ga] = MAILLES[sys], r = x => x * Math.PI / 180;
  const A = [a, 0, 0], B = [b * Math.cos(r(ga)), b * Math.sin(r(ga)), 0];
  const cx = c * Math.cos(r(be)), cy = c * (Math.cos(r(al)) - Math.cos(r(be)) * Math.cos(r(ga))) / Math.sin(r(ga));
  const C = [cx, cy, Math.sqrt(Math.max(0, c * c - cx * cx - cy * cy))];
  // Perspective cavalière : a vers l'observateur (bas gauche), b vers la droite, c vers le haut
  const ecran = p => [-0.5 * p[0] + 0.95 * p[1], 0.35 * p[0] - 0.08 * p[1] - p[2]];
  const coin = (i, j, k) => [0, 1, 2].map(d => i * A[d] + j * B[d] + k * C[d]);
  const coins = [];
  for (const i of [0, 1]) for (const j of [0, 1]) for (const k of [0, 1]) coins.push([i, j, k]);
  const pts = coins.map(q => ecran(coin(...q)));
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), marge = taille > 80 ? 16 : 3;
  const e = (taille - 2 * marge) / Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  const ox = (taille - e * (Math.max(...xs) + Math.min(...xs))) / 2, oy = (taille - e * (Math.max(...ys) + Math.min(...ys))) / 2;
  const P = q => { const [x, y] = ecran(coin(...q)); return [ox + e * x, oy + e * y]; };
  const fig = svg("svg", { viewBox: `0 0 ${taille} ${taille}`, width: taille, height: taille, class: "maille",
    role: "img", "aria-label": `Maille du système ${sys}` });
  for (const q of coins) for (let d = 0; d < 3; d++) if (!q[d]) {
    const q2 = q.slice(); q2[d] = 1;
    const [x1, y1] = P(q), [x2, y2] = P(q2);
    const axe = q.every(x => !x);
    fig.append(svg("line", { x1, y1, x2, y2, class: axe ? "axe" : "" }));
    if (axe && taille > 80) {
      const [lx, ly] = [x2 + (x2 - x1) * 0.12, y2 + (y2 - y1) * 0.12];
      fig.append(svg("text", { x: lx, y: ly, "text-anchor": "middle", "dominant-baseline": "middle" }, "abc"[d]));
    }
  }
  return fig;
}

function figureCristallo(e) {
  const sys = systemeEspece(e), k = classeEspece(e);
  if (!MAILLES[sys]) return null;
  const cadre = (titre, dessin, legende) => el("figure", {}, dessin,
    el("figcaption", {}, el("strong", { textContent: titre }), el("br"), legende));
  return el("div", { className: "cristallo" },
    cadre(`Maille du système ${sys}`, maille(sys), MAILLES[sys][6]),
    k ? cadre(`Classe ${hmAff(k.hm)} (${k.nom})`, stereogramme(k.hm),
          `${operations(k.hm).length} opérations de symétrie. Points : faces d'une forme générale (● dessus, ○ dessous) ; ` +
          "traits violets : miroirs ; polygones : axes de rotation (ordre = nombre de côtés).")
      : el("p", { className: "note", textContent: "Classe de symétrie inconnue : rafraîchir la fiche " +
          `(python3 proprietes.py --espece "${e.nom}") ou attendre la fiche Mindat.` }));
}

function dessinerSymetrie(base) {
  // Carte des 32 classes : celles que la collection possède sont colorées et mènent à leurs spécimens
  const n = new Map(), sansClasse = new Map();
  for (const s of base) {
    if (s.classe_sym) n.set(s.classe_sym.hm, (n.get(s.classe_sym.hm) || 0) + 1);
    else { const sys = systemeEspece(principale(s)); if (sys) sansClasse.set(sys, (sansClasse.get(sys) || 0) + 1); }
  }
  const Maj = t => t[0].toUpperCase() + t.slice(1);
  const blocs = SYSTEMES_FR.map(sys => el("section", { className: "systeme" },
    el("h3", {}, maille(sys, 40), el("span", { textContent: Maj(sys) }),
      sansClasse.get(sys) ? el("button", { type: "button", className: "lien",
        textContent: `+ ${sansClasse.get(sys)} sans classe connue`,
        onclick: () => voirRubrique({ axe: "systeme", valeur: Maj(sys) }) }) : null),
    el("div", { className: "classes" }, CLASSES.filter(k => k.sys === sys).map(k => {
      const m = n.get(k.hm) || 0;
      return el("button", { type: "button", className: "classe" + (m ? " possede" : ""), disabled: !m,
          onclick: () => voirRubrique({ axe: "symetrie", valeur: libelleClasse(k) }) },
        stereogramme(k.hm, 64, false), el("strong", { textContent: hmAff(k.hm) }), el("small", { textContent: k.nom }),
        el("small", { className: "n", textContent: m ? `${m} spécimen${m > 1 ? "s" : ""}` : "—" }));
    }))));
  const connus = base.filter(s => s.classe_sym).length;
  $("#symetrie").replaceChildren(el("p", { className: "note", textContent:
    `${n.size} classe${n.size > 1 ? "s" : ""} sur 32 représentée${n.size > 1 ? "s" : ""} · classe connue pour ${connus} spécimen${connus > 1 ? "s" : ""} sur ${base.length}. ` +
    "Toucher une classe colorée pour voir ses spécimens." }), ...blocs);
}
// --- Arbre de classement (Strunz, 10e éd.) : classe › division › famille › espèce › spécimens ---------
const STRUNZ = __STRUNZ__;
function dessinerArbre(base) {
  const racine = { enfants: new Map() };
  const noeud = (parent, cle, libelle, tri) => {
    if (!parent.enfants.has(cle)) parent.enfants.set(cle, { libelle, tri, enfants: new Map(), specimens: [], n: 0 });
    return parent.enfants.get(cle);
  };
  for (const s of base) {
    const p = principale(s);
    const m = p?.classe_strunz?.match(/^(\d+)\.([A-Z])([A-Z])?/);     // « 9.CJ.05 » : classe 9, division C, famille J
    const chemin = !p ? [["~attente", "À identifier", 99]]
      : !m ? [["~sans", "Sans code Strunz (fiche à compléter)", 98], [p.nom, p.nom, 0]]
      : [[m[1], STRUNZ.classes[m[1]] || `Classe ${m[1]}`, +m[1]],
         [`${m[1]}.${m[2]}`, `${m[1]}.${m[2]}` + (STRUNZ.divisions[`${m[1]}.${m[2]}`] ? ` · ${STRUNZ.divisions[`${m[1]}.${m[2]}`]}` : ""), 0],
         ...(m[3] ? [[`${m[1]}.${m[2]}${m[3]}`, `${m[1]}.${m[2]}${m[3]}`, 0]] : []),
         [p.nom, p.nom, 0]];
    let n = racine;
    for (const [cle, lib, tri] of chemin) { n = noeud(n, cle, lib, tri); n.n++; }
    n.specimens.push(s);
    if (p) n.espece = p;
  }
  const ouvert = base.length <= 60;               // grande collection : seules les classes sont dépliées
  const branches = (n, niveau) => [...n.enfants.entries()]
    .sort(([a, x], [b, y]) => x.tri - y.tri || a.localeCompare(b, "fr", { numeric: true }))
    .map(([, x]) => el("details", { open: ouvert || niveau === 0 },
      el("summary", {}, el("span", { textContent: x.libelle }),
        x.espece ? el("small", { textContent: [x.espece.classe_strunz, x.espece.formule].filter(Boolean).join(" · ") }) : null,
        el("span", { className: "n", textContent: x.n })),
      ...branches(x, niveau + 1),
      x.specimens.length ? el("ul", {}, x.specimens.map(s => el("li", {},
        el("button", { type: "button", className: "lien", textContent: s.numero, onclick: () => ouvrir(s) }),
        el("span", { className: "note", textContent: " " + [principale(s)?.variete, lieu(s), s.taille].filter(Boolean).join(" · ") })))) : null));
  // Classes sans aucun spécimen : la couverture de la collection se lit d'un coup d'œil
  const vides = Object.entries(STRUNZ.classes).filter(([k]) => !racine.enfants.has(k))
    .map(([, lib]) => el("div", { className: "classe-vide", textContent: `${lib} — aucun spécimen` }));
  const deplier = v => () => document.querySelectorAll("#arbre details").forEach(d => d.open = v);
  $("#arbre").replaceChildren(
    el("div", { className: "commandes" },
      el("span", { className: "note", textContent: `${racine.enfants.size - [...racine.enfants.keys()].filter(k => k.startsWith("~")).length} classe(s) sur 10 représentée(s)` }),
      el("button", { type: "button", className: "lien", textContent: "Tout déplier", onclick: deplier(true) }),
      el("button", { type: "button", className: "lien", textContent: "Tout replier", onclick: deplier(false) })),
    ...branches(racine, 0), ...vides);
}

// --- Liste de souhaits et couverture ------------------------------------------------------------
const SOUHAITS = JSON.parse(document.getElementById("donnees-souhaits").textContent);
// Exemples courants par classe, pour combler un manque ; une classe sans exemple courant reste vide
const EXEMPLES_SYM = {
  "1": ["Kaolinite"], "-1": ["Albite", "Microcline", "Kyanite", "Rhodonite"], "m": ["Clinohédrite"],
  "2/m": ["Gypse", "Orthose", "Augite", "Malachite", "Azurite"], "222": ["Epsomite"], "mm2": ["Hémimorphite", "Natrolite"],
  "mmm": ["Baryte", "Topaze", "Forstérite", "Aragonite"], "-4": ["Cahnite"], "4/m": ["Scheelite", "Wulfénite"],
  "422": ["Cristobalite"], "4mm": ["Diaboléite"], "-42m": ["Chalcopyrite", "Stannite"],
  "4/mmm": ["Rutile", "Zircon", "Cassitérite", "Vésuvianite"], "-3": ["Dolomite", "Ilménite", "Dioptase", "Phénakite"],
  "32": ["Quartz", "Cinabre"], "3m": ["Elbaïte", "Pyrargyrite", "Proustite"],
  "-3m": ["Calcite", "Corindon", "Hématite", "Rhodochrosite"], "6": ["Néphéline"],
  "6/m": ["Fluorapatite", "Vanadinite", "Pyromorphite", "Mimétite"], "6mm": ["Wurtzite", "Zincite", "Greenockite"],
  "-6m2": ["Bénitoïte"], "6/mmm": ["Béryl", "Molybdénite", "Graphite"], "23": ["Ullmannite"], "m-3": ["Pyrite"],
  "-43m": ["Sphalérite", "Tétraédrite", "Sodalite"], "m-3m": ["Fluorite", "Galène", "Halite", "Almandin", "Spinelle"],
};
const EXEMPLES_STRUNZ = { "1": ["Soufre", "Cuivre"], "2": ["Galène", "Pyrite"], "3": ["Fluorite", "Halite"],
  "4": ["Quartz", "Hématite"], "5": ["Calcite", "Malachite"], "6": ["Ulexite", "Colémanite"], "7": ["Baryte", "Gypse"],
  "8": ["Fluorapatite", "Vanadinite"], "9": ["Béryl", "Almandin"], "10": ["Whewellite", "Mellite"] };
const strunzDe = e => e?.classe_strunz?.match(/^(\d+)/)?.[1] || null;
const pliage = t => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const versSouhaits = () => { location.hash = "souhaits"; location.reload(); };

function dessinerSouhaits() {
  const base = D.filter(s => !sorti(s));
  const pris = { strunz: new Set(base.map(s => strunzDe(principale(s))).filter(Boolean)),
                 sym: new Set(base.map(s => s.classe_sym?.hm).filter(Boolean)),
                 sys: new Set(base.map(s => systemeEspece(principale(s))).filter(Boolean)) };
  const voulu = new Set(SOUHAITS.map(w => pliage(w.nom)));
  const enCollection = new Set(base.flatMap(s => s.especes.map(e => pliage(e.nom))));
  // Un exemple : déjà là, déjà voulu, ou bouton pour l'ajouter aux souhaits
  const exemple = nom => enCollection.has(pliage(nom)) ? el("span", { className: "acquis", textContent: `${nom} ✓` })
    : voulu.has(pliage(nom)) ? el("span", { className: "note", textContent: `${nom} (voulu)` })
    : SERVEUR ? boutonAction(`＋ ${nom}`, async () => { await api("api/souhait", { nom }); versSouhaits(); })
    : el("span", { textContent: nom });
  const carte = (titre, n, sur, detail) => el("div", {}, el("span", { className: "note", textContent: titre }),
    el("strong", { textContent: `${n} / ${sur}` }), el("span", { className: "note", textContent: detail }));

  const lignes = SOUHAITS.map(w => {
    const k = classeEspece(w), st = strunzDe(w);
    const ici = base.filter(s => s.especes.some(e => e.espece_id === w.espece_id));
    const apport = ici.length ? el("span", { className: "acquis", textContent: "en collection : " + ici.map(s => s.numero).join(", ") })
      : !w.proprietes && !w.classe_strunz ? el("span", { className: "note", textContent: "fiche en attente (proprietes.py)" })
      : el("span", { className: "apport", textContent: [st && !pris.strunz.has(st) ? "nouvelle classe chimique" : null,
          k && !pris.sym.has(k.hm) ? "nouvelle classe de symétrie" : null,
          k && !pris.sys.has(k.sys) ? "nouveau système" : null].filter(Boolean).join(" · ") || "—" });
    return ["★".repeat(4 - w.priorite), w.nom + (w.variete ? ` (${w.variete})` : ""),
      st ? `${STRUNZ.classes[st] || st} (${w.classe_strunz})` : null, k ? libelleClasse(k) : null, apport,
      w.budget != null ? argent(w.budget, w.devise) : null, w.notes,
      SERVEUR ? boutonAction("Retirer", async () => { await api(`api/souhait/retirer?id=${w.id}`); versSouhaits(); },
        { confirmer: "Confirmer ?" }) : null];
  });

  let formulaire = null;
  if (SERVEUR) {
    const entree = (attrs = {}) => el("input", { type: "text", ...attrs });
    const f = { nom: entree({ placeholder: "ex. Vanadinite", autocapitalize: "words", required: true }),
      variete: entree({ placeholder: "facultatif" }),
      priorite: el("select", {}, [[1, "forte"], [2, "moyenne"], [3, "faible"]].map(([v, t]) =>
        el("option", { value: v, textContent: t, selected: v === 2 }))),
      budget: entree({ inputMode: "decimal", placeholder: "prix maximum" }), devise: entree({ value: "EUR" }),
      notes: entree({ placeholder: "localité voulue, taille, qualité…" }) };
    const champ = (libelle, e) => el("label", { className: "champ" }, el("span", { textContent: libelle }), e);
    const etat = el("span", { className: "note" });
    formulaire = el("form", { className: "edition", onsubmit: async ev => {
        ev.preventDefault();
        if (!f.nom.value.trim()) return;
        const budget = f.budget.value.trim().replace(",", ".");
        if (budget !== "" && !(+budget >= 0)) { etat.textContent = "Budget : un nombre (ex. 50)."; return; }
        try {
          await api("api/souhait", { nom: f.nom.value.trim(), variete: f.variete.value, priorite: +f.priorite.value,
            budget: budget === "" ? null : +budget, devise: f.devise.value, notes: f.notes.value });
          versSouhaits();
        } catch (err) { etat.textContent = `Échec : ${err.message}`; }
      } },
      el("fieldset", {}, el("legend", { textContent: "Ajouter une espèce voulue" }),
        el("div", { className: "champs-form" }, champ("Espèce", f.nom), champ("Variété", f.variete),
          champ("Priorité", f.priorite), champ("Budget", f.budget), champ("Devise", f.devise), champ("Notes", f.notes)),
        el("div", { className: "commandes" }, el("button", { type: "submit", className: "action", textContent: "Ajouter" }), etat)));
  }

  const manquesStrunz = Object.entries(STRUNZ.classes).filter(([k]) => !pris.strunz.has(k));
  const manquesSym = CLASSES.filter(k => !pris.sym.has(k.hm));
  $("#souhaits").replaceChildren(
    el("div", { className: "cartes-valeur" },
      carte("Classes chimiques (Strunz)", pris.strunz.size, 10, `${manquesStrunz.length} manquante(s)`),
      carte("Classes de symétrie", pris.sym.size, 32, `${manquesSym.length} manquante(s)`),
      carte("Systèmes cristallins", pris.sys.size, 7, SYSTEMES_FR.filter(s => !pris.sys.has(s)).join(", ") || "tous représentés"),
      el("div", {}, el("span", { className: "note", textContent: "Espèces voulues" }), el("strong", { textContent: SOUHAITS.length }),
        el("span", { className: "note", textContent:
          `${SOUHAITS.filter(w => base.some(s => s.especes.some(e => e.espece_id === w.espece_id))).length} déjà en collection` }))),
    el("h3", { textContent: "Liste de souhaits" }),
    SOUHAITS.length ? tableau(["Priorité", "Espèce", "Classe chimique", "Classe de symétrie", "Apport", "Budget", "Notes", ""], lignes)
      : el("p", { className: "note", textContent: "Aucune espèce voulue pour l'instant." + (SERVEUR ? " Ajouter ci-dessous, ou d'un exemple." : "") }),
    formulaire,
    el("h3", { textContent: "Classes chimiques manquantes" }),
    ...(manquesStrunz.length ? manquesStrunz.map(([k, lib]) => el("div", { className: "manque" },
      el("strong", { textContent: lib }), (EXEMPLES_STRUNZ[k] || []).map(exemple)))
      : [el("p", { className: "note", textContent: "Les 10 classes sont représentées." })]),
    el("h3", { textContent: "Classes de symétrie manquantes" }),
    ...SYSTEMES_FR.filter(sys => manquesSym.some(k => k.sys === sys)).flatMap(sys => [
      el("p", { className: "note", style: "margin:10px 0 2px", textContent: sys[0].toUpperCase() + sys.slice(1) }),
      ...manquesSym.filter(k => k.sys === sys).map(k => el("div", { className: "manque" },
        el("strong", { textContent: `${hmAff(k.hm)} · ${k.nom}` }),
        EXEMPLES_SYM[k.hm] ? EXEMPLES_SYM[k.hm].map(exemple) : el("span", { className: "note", textContent: "aucun exemple courant" })))]),
    el("p", { className: "note", style: "margin-top:12px", textContent: "Couverture calculée sur les spécimens en collection (sorties exclues), " +
      "d'après l'espèce principale validée. La classe d'une espèce voulue vient de sa fiche, récupérée en arrière-plan après l'ajout : " +
      "recharger la page un peu plus tard." }));
}

// --- Tableau périodique : spécimens contenant chaque élément ---------------------------------------
const SYMBOLES = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr " +
  "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re " +
  "Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh " +
  "Fl Mc Lv Ts Og").split(" ");
const NOMS_EL = ("Hydrogène Hélium Lithium Béryllium Bore Carbone Azote Oxygène Fluor Néon Sodium Magnésium Aluminium " +
  "Silicium Phosphore Soufre Chlore Argon Potassium Calcium Scandium Titane Vanadium Chrome Manganèse Fer Cobalt Nickel " +
  "Cuivre Zinc Gallium Germanium Arsenic Sélénium Brome Krypton Rubidium Strontium Yttrium Zirconium Niobium Molybdène " +
  "Technétium Ruthénium Rhodium Palladium Argent Cadmium Indium Étain Antimoine Tellure Iode Xénon Césium Baryum " +
  "Lanthane Cérium Praséodyme Néodyme Prométhium Samarium Europium Gadolinium Terbium Dysprosium Holmium Erbium " +
  "Thulium Ytterbium Lutécium Hafnium Tantale Tungstène Rhénium Osmium Iridium Platine Or Mercure Thallium Plomb " +
  "Bismuth Polonium Astate Radon Francium Radium Actinium Thorium Protactinium Uranium Neptunium Plutonium Américium " +
  "Curium Berkélium Californium Einsteinium Fermium Mendélévium Nobélium Lawrencium Rutherfordium Dubnium Seaborgium " +
  "Bohrium Hassium Meitnérium Darmstadtium Roentgenium Copernicium Nihonium Flérovium Moscovium Livermorium Tennesse " +
  "Oganesson").split(" ");
// Place (ligne, colonne) d'un élément ; lanthanides et actinides sur les lignes 9 et 10, sous le tableau
function placeElement(z) {
  if (z === 1) return [1, 1];
  if (z === 2) return [1, 18];
  if (z <= 4) return [2, z - 2];
  if (z <= 10) return [2, z + 8];
  if (z <= 12) return [3, z - 10];
  if (z <= 18) return [3, z];
  if (z <= 36) return [4, z - 18];
  if (z <= 54) return [5, z - 36];
  if (z <= 56) return [6, z - 54];
  if (z <= 71) return [9, z - 54];
  if (z <= 86) return [6, z - 68];
  if (z <= 88) return [7, z - 86];
  if (z <= 103) return [10, z - 86];
  return [7, z - 100];
}
// Éléments d'une formule : symboles reconnus seulement (« REE », « Ln », lacune □ ignorés)
const ENSEMBLE_SYMBOLES = new Set(SYMBOLES);
const elementsFormule = f => [...new Set((nettoie(f || "").normalize("NFKC").match(/[A-Z][a-z]?/g) || []).filter(x => ENSEMBLE_SYMBOLES.has(x)))];
const formuleEspece = e => e.proprietes?.ima_formula || e.formule || e.proprietes?.mindat_formula || "";
// Élément de couleur d'une variété, absent de la formule de l'espèce (impureté) : montré à part
const CHROMOPHORES = { "rubis": ["Cr"], "émeraude": ["Cr", "V"], "aigue-marine": ["Fe"], "héliodore": ["Fe"], "morganite": ["Mn"],
  "améthyste": ["Fe"], "citrine": ["Fe"], "saphir": ["Fe", "Ti"], "kunzite": ["Mn"], "hiddénite": ["Cr"], "tsavorite": ["V", "Cr"],
  "rubellite": ["Mn"], "indicolite": ["Fe"], "verdélite": ["Fe"], "alexandrite": ["Cr"], "tanzanite": ["V"] };
const chromophoresVariete = v => [...new Set(Object.entries(CHROMOPHORES)
  .filter(([k]) => pliage(v || "").includes(pliage(k))).flatMap(([, els]) => els))];

let elementChoisi = null;
function dessinerElements(base) {
  base = base.filter(s => !sorti(s));
  const parEl = new Map();       // symbole → [{s, espece, role}] ; role : principale, associée, variété
  const noter = (sym, s, e, role) => {
    if (!parEl.has(sym)) parEl.set(sym, []);
    const l = parEl.get(sym);
    if (!l.some(x => x.s === s && x.espece === e.nom && x.role === role)) l.push({ s, espece: e.nom, role });
  };
  let sansFormule = 0;
  for (const s of base) {
    if (s.especes.length && !s.especes.some(e => formuleEspece(e))) sansFormule++;
    for (const e of s.especes) {
      const els = elementsFormule(formuleEspece(e));
      for (const x of els) noter(x, s, e, e.principale ? "principale" : "associée");
      for (const x of chromophoresVariete(e.variete)) if (!els.includes(x)) noter(x, s, e, "variété");
    }
  }
  const nSpec = sym => new Set((parEl.get(sym) || []).filter(x => x.role !== "variété").map(x => x.s)).size;
  const max = Math.max(1, ...SYMBOLES.map(nSpec));
  // Teinte de l'accent, plus soutenue quand plus de spécimens contiennent l'élément
  const fond = n => `color-mix(in srgb, var(--accent) ${Math.round(12 + 58 * n / max)}%, var(--carte))`;
  const cases = [];
  SYMBOLES.forEach((sym, i) => {
    const z = i + 1, [l, c] = placeElement(z), n = nSpec(sym), via = parEl.get(sym);
    const b = el("button", { type: "button", className: "el" + (n ? " present" : via ? " chromo" : ""),
        title: `${NOMS_EL[i]} (${sym}, Z = ${z})` + (n ? ` : ${n} spécimen${n > 1 ? "s" : ""}` : via ? " : élément de couleur d'une variété" : ""),
        ariaPressed: String(elementChoisi === sym), disabled: !via,
        onclick: () => { elementChoisi = elementChoisi === sym ? null : sym; dessinerElements(base); } },
      el("small", { textContent: z }), el("strong", { textContent: sym }), el("span", { className: "n", textContent: n || (via ? "·" : "") }));
    b.style.gridRow = l + (l >= 9 ? 1 : 0); b.style.gridColumn = c;
    if (n) { b.style.background = fond(n); if (n / max > 0.55) b.style.color = "var(--carte)"; }
    cases.push(b);
  });
  cases.push(el("div", { className: "ecart", style: "grid-row: 9" }));

  let detail = null;
  if (elementChoisi && parEl.has(elementChoisi)) {
    const i = SYMBOLES.indexOf(elementChoisi), l = parEl.get(elementChoisi);
    const groupe = role => l.filter(x => x.role === role);
    const liste = (titre, xs) => xs.length ? [el("h3", { textContent: titre }), el("ul", {}, xs.map(x => el("li", {},
      el("button", { type: "button", className: "lien", textContent: x.s.numero, onclick: () => ouvrir(x.s) }),
      el("span", { textContent: ` ${x.espece}` + (x.role === "variété" ? ` (${x.s.especes.find(e => e.nom === x.espece)?.variete})` : "") }),
      el("span", { className: "note", textContent: " " + formuleEspece(x.s.especes.find(e => e.nom === x.espece) || {}) }))))] : [];
    detail = el("section", { className: "detail" },
      el("h3", { textContent: `${NOMS_EL[i]} (${elementChoisi}, Z = ${i + 1})` }),
      ...liste("Dans la formule de l'espèce principale", groupe("principale")),
      ...liste("Dans une espèce associée", groupe("associée")),
      ...liste("Élément de couleur de la variété (impureté, hors formule)", groupe("variété")));
  }
  const present = SYMBOLES.filter(nSpec).length;
  $("#elements").replaceChildren(
    el("p", { className: "note", textContent: `${present} élément${present > 1 ? "s" : ""} sur 118 présents dans la collection, ` +
      "d'après les formules des espèces (principales et associées). Toucher un élément pour voir les spécimens qui le contiennent." +
      (sansFormule ? ` ${sansFormule} spécimen(s) sans formule connue (fiche à compléter).` : "") }),
    el("div", { className: "tableau-periodique" }, cases),
    el("div", { className: "legende-tp" },
      el("span", {}, el("span", { className: "ech", style: `background:${fond(1)}` }), "peu de spécimens"),
      el("span", {}, el("span", { className: "ech", style: `background:${fond(max)}` }), `${max} spécimen${max > 1 ? "s" : ""}`),
      el("span", {}, el("span", { className: "ech", style: "border:1px dashed var(--accent)" }), "élément de couleur d'une variété seulement")),
    detail);
}

function voirRubrique(r) { $("#axe").value = r.axe; rubrique = r; basculer("grille"); }

// Statistiques et options des filtres
const uniq = a => [...new Set(a.filter(Boolean))].sort((x, y) => x.localeCompare(y, "fr"));
const especes = uniq(D.flatMap(s => s.especes.map(e => e.nom)));
const pays = uniq(D.map(s => s.pays));
const empl = uniq(D.map(s => s.emplacement));
// Sorties de la collection : masquées par défaut ; un spécimen prêté reste dans la collection
const STATUTS = ["en collection", "prêté", "vendu", "échangé", "donné", "perdu", "détruit"];
const sorti = s => !["en collection", "prêté", null, undefined].includes(s.statut);
const nSortis = D.filter(sorti).length;
$("#stats").textContent = `${D.length - nSortis} spécimens · ${especes.length} espèces · ` +
  `${uniq(D.map(s => s.loc_nom)).length} localités · ${D.reduce((n, s) => n + s.photos.length, 0)} photos · ` +
  `${D.filter(aIdentifier).length} à identifier` +
  (D.some(s => s.doublons.length) ? ` · ${D.filter(s => s.doublons.length).length} doublons possibles` : "") +
  (nSortis ? ` · ${nSortis} sorti${nSortis > 1 ? "s" : ""} de la collection` : "");
for (const [sel, vals] of [["#f-espece", especes], ["#f-pays", pays], ["#f-empl", empl]])
  for (const v of vals) $(sel).append(el("option", { value: v, textContent: v }));

// Rubrique choisie dans la navigation : {axe, valeur, sous} ; null = tout
let rubrique = null;

function filtresSansRubrique() {
  const q = $("#q").value.trim().toLowerCase();
  const fe = $("#f-espece").value, fp = $("#f-pays").value, fm = $("#f-empl").value, fa = $("#f-attente").checked;
  const fs = $("#f-sorties").checked;
  return D.filter(s =>
    (fs || !sorti(s)) &&
    (!fe || s.especes.some(e => e.nom === fe)) && (!fp || s.pays === fp) && (!fm || s.emplacement === fm) &&
    (!fa || aIdentifier(s)) &&
    (!q || [s.numero, s.loc_nom, s.commune, s.region, s.pays, s.notes, s.emplacement, s.lieu_achat, s.vendeur, s.ref_annonce,
            ...s.especes.flatMap(e => [e.nom, e.variete])].filter(Boolean).join(" ").toLowerCase().includes(q)));
}
const dansRubrique = (s, r) => !r || (r.sous ? s.categories.silicates === r.sous : s.categories[r.axe] === r.valeur);
const filtres = () => filtresSansRubrique().filter(s => dansRubrique(s, rubrique));

const TAILLES = ["Micromount", "Thumbnail", "Petite miniature", "Miniature", "Petit cabinet", "Cabinet", "Grand cabinet"];
function dessinerRubriques(base) {
  const axe = $("#axe").value;
  const compte = new Map();
  for (const s of base) compte.set(s.categories[axe], (compte.get(s.categories[axe]) || 0) + 1);
  const rangTaille = v => { const i = TAILLES.indexOf(v); return i < 0 ? 99 : i; };
  const rangClasse = v => { const i = CLASSES.findIndex(k => libelleClasse(k) === v); return i < 0 ? 99 : i; };
  const tri = axe === "classe"
    ? (a, b) => (parseInt(a) || 99) - (parseInt(b) || 99) || a.localeCompare(b, "fr")
    : axe === "taille" ? (a, b) => rangTaille(a) - rangTaille(b)
    : axe === "symetrie" ? (a, b) => rangClasse(a) - rangClasse(b)
    : (a, b) => a.localeCompare(b, "fr");
  const bouton = (libelle, n, r, sous = false) => el("li", {}, el("button", {
      type: "button", className: sous ? "sous" : "",
      ariaPressed: String(JSON.stringify(r) === JSON.stringify(rubrique)),
      onclick: () => { rubrique = r; rendre(); } },
    el("span", { textContent: libelle }), el("span", { className: "n", textContent: n })));
  const items = [bouton("Toute la collection", base.length, null)];
  for (const v of [...compte.keys()].sort(tri)) {
    items.push(bouton(v, compte.get(v), { axe, valeur: v }));
    if (axe === "classe" && v.startsWith("9 ")) {
      const sous = new Map();
      for (const s of base) if (s.categories.silicates) sous.set(s.categories.silicates, (sous.get(s.categories.silicates) || 0) + 1);
      for (const k of [...sous.keys()].sort()) items.push(bouton(k.replace("Silicates · ", ""), sous.get(k), { axe, valeur: v, sous: k }, true));
    }
  }
  $("#liste-rubriques").replaceChildren(...items);
}

// --- Propriétés gemmologiques (fiche Mindat) --------------------------------
const FR = {
  Vitreous: "vitreux", "Sub-Vitreous": "subvitreux", Adamantine: "adamantin", "Sub-Adamantine": "subadamantin",
  Resinous: "résineux", Pearly: "nacré", Silky: "soyeux", Greasy: "gras", Waxy: "cireux", Metallic: "métallique",
  "Sub-Metallic": "submétallique", Dull: "mat", Earthy: "terreux",
  Transparent: "transparent", Translucent: "translucide", Opaque: "opaque",
  Brittle: "fragile", Sectile: "sectile", Malleable: "malléable", Flexible: "flexible", Elastic: "élastique", Ductile: "ductile",
  Conchoidal: "conchoïdale", "Sub-Conchoidal": "subconchoïdale", Irregular: "irrégulière", "Irregular/Uneven": "irrégulière",
  Uneven: "irrégulière", Hackly: "en crochets", Splintery: "esquilleuse", Fibrous: "fibreuse", Micaceous: "micacée", Step: "en escalier",
  Isotropic: "isotrope", Uniaxial: "uniaxe", Biaxial: "biaxe", Anisotropic: "anisotrope",
  Perfect: "parfait", Good: "bon", Distinct: "distinct", Poor: "médiocre", Imperfect: "imparfait", Indistinct: "indistinct", None: "aucun",
  APPROVED: "approuvé", GRANDFATHERED: "reconnu (antérieur à l'IMA)", DISCREDITED: "discrédité", PENDING_PUBLICATION: "en attente de publication",
  Weak: "faible", Moderate: "modéré", Strong: "fort", Visible: "visible", Isometric: "cubique", Tetragonal: "quadratique",
  Hexagonal: "hexagonal", Trigonal: "trigonal", Orthorhombic: "orthorhombique", Monoclinic: "monoclinique",
  Triclinic: "triclinique", Amorphous: "amorphe",
};
const nettoie = v => String(v).replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
const tr = v => {
  if (v == null || v === "" || v === 0 || v === "0") return null;
  if (Array.isArray(v)) { const t = v.map(tr).filter(Boolean); return t.length ? t.join(", ") : null; }
  return FR[v] || nettoie(v);
};
const nb = (v, d = 3) => { const x = parseFloat(v); return isFinite(x) && x !== 0 ? x.toLocaleString("fr-FR", { maximumFractionDigits: d }) : null; };
const intervalle = (a, b, d) => { const x = nb(a, d), y = nb(b, d); return x && y && x !== y ? `${x} – ${y}` : x || y; };
const RADIO = ["U", "Th"];

function indices(p) {
  const t = p.opticaltype;
  const f = (n, v) => nb(v) ? `${n} = ${nb(v)}` : null;
  const l = t === "Uniaxial" ? [f("nω", p.opticalomega), f("nε", p.opticalepsilon)]
          : t === "Biaxial" ? [f("nα", p.opticalalpha), f("nβ", p.opticalbeta), f("nγ", p.opticalgamma)]
          : [f("n", p.opticaln)];
  return l.filter(Boolean).join(" · ") || intervalle(p.rimin, p.rimax);
}

function cles(e) {
  const p = e.proprietes || {};
  const h = intervalle(e.durete_min ?? p.hmin, e.durete_max ?? p.hmax, 1);
  const d = nb(e.densite ?? p.dmeas ?? p.dcalc, 2);
  const n = p.rimin || p.opticaln || p.opticalomega || p.opticalalpha ? intervalle(p.rimin || p.opticaln || p.opticalomega || p.opticalalpha, p.rimax) : null;
  return [h && `H ${h}`, d && `d ${d}`, n && `n ${n}`].filter(Boolean).join(" · ");
}

function ficheGemmo(e) {
  const p = e.proprietes;
  if (!p) return el("p", { className: "note",
    textContent: `${e.nom} : pas encore de fiche (elle se remplit à l'enregistrement, ou par python3 proprietes.py).` });
  if (p.introuvable) return el("p", { className: "note",
    textContent: `${e.nom} : introuvable sur Wikidata. Vérifier le nom de l'espèce ; une clé Mindat donnerait une fiche complète.` });
  const wd = p.source === "wikidata";
  const radio = (p.elements || []).filter(x => RADIO.includes(x));
  const blocs = [
    ["Identité", [
      ["Formule", e.formule || nettoie(p.ima_formula || p.mindat_formula || "")],
      ["Classe Strunz", e.classe_strunz], ["Statut IMA", tr(p.ima_status)],
      ["Système cristallin", tr(p.csystem) || e.systeme], ["Classe de symétrie", classeEspece(e) ? `${hmAff(classeEspece(e).hm)} (${classeEspece(e).nom})` : tr(p.cclass)], ["Groupe d'espace", tr(p.spacegroup)],
      ["Habitus", tr(p.morphology)], ["Macles", tr(p.twinning)],
      ["Radioactivité", radio.length ? `contient ${radio.join(", ")} : radioactif` : null],
    ]],
    ["Propriétés physiques", [
      ["Dureté (Mohs)", e.durete_min != null || e.durete_max != null   // valeurs saisies : jamais mêlées à la fiche
        ? intervalle(e.durete_min, e.durete_max, 1) : intervalle(p.hmin, p.hmax, 1)], ["Ténacité", tr(p.tenacity)],
      ["Densité mesurée", intervalle(p.dmeas, p.dmeas2, 2)], ["Densité calculée", nb(p.dcalc, 2)],
      ["Clivage", [tr(p.cleavagetype), tr(p.cleavage)].filter(Boolean).join(" — ") || null], ["Plan de séparation", tr(p.parting)],
      ["Cassure", tr(p.fracturetype)], ["Éclat", tr(p.lustretype) || tr(p.lustre)], ["Transparence", tr(p.diapheny)],
      ["Couleur", tr(p.colour)], ["Trait", tr(p.streak)], ["Magnétisme", tr(p.magnetism)],
    ]],
    ["Propriétés optiques", [
      ["Caractère optique", [tr(p.opticaltype), p.opticalsign && !["Isotropic", "Anisotropic", "Uniaxial"].includes(p.opticalsign) ? `(${p.opticalsign})` : null].filter(Boolean).join(" ") || null],
      ["Indices de réfraction", indices(p)], ["Biréfringence", nb(p.opticalbirefringence, 4) && `δ = ${nb(p.opticalbirefringence, 4)}`],
      ["2V", [nb(p.optical2vmeasured, 1) && `mesuré ${nb(p.optical2vmeasured, 1)}°`, nb(p.optical2vcalc, 1) && `calculé ${nb(p.optical2vcalc, 1)}°`].filter(Boolean).join(", ") || null],
      ["Dispersion", tr(p.opticaldispersion)],
      ["Pléochroïsme", [tr(p.opticalpleochroism), tr(p.opticalpleochorismdesc)].filter(Boolean).join(" — ") || null],
      ["Remarques optiques", tr(p.opticalcomments)],
    ]],
    ["Luminescence", [["Fluorescence (Mindat)", tr(p.luminescence)], ["UV", tr(p.uv)]]],
  ];
  const grille = el("div", { className: "gemmo" });
  for (const [titre, lignes] of blocs) {
    const pleines = lignes.filter(([, v]) => v);
    if (!pleines.length) continue;
    grille.append(el("h4", { textContent: titre }),
      ...pleines.map(([k, v]) => el("div", {}, el("span", { textContent: k }), el("span", { textContent: v }))));
  }
  return el("div", {}, grille, figureCristallo(e),
    el("p", { className: "note", textContent: (wd
      ? `Source : Wikidata (${p.wikidata}, relevé le ${e.proprietes_maj?.slice(0, 10) || "?"}) : fiche partielle, sans optique ; ` +
        "elle sera remplacée par la fiche Mindat dès qu'une clé sera fournie. "
      : `Source : Mindat (fiche ${p.id}, relevée le ${e.proprietes_maj?.slice(0, 10) || "?"}). `) +
      "Valeurs de l'espèce, pas mesures de ce spécimen" + (wd ? "." : " ; les textes libres de Mindat restent en anglais.") }));
}

function carteFiche(s) {
  const ph = s.photos.find(p => p.principale) || s.photos.find(p => p.retouche) || s.photos[0];  // choix, sinon version améliorée
  const badges = [];
  if (aIdentifier(s)) {
    const p = s.propositions[0];
    badges.push(el("span", { className: "badge attente",
      textContent: p ? `IA : ${p.espece_nom} ${pct(p.confiance)}` : "à identifier" }));
  }
  if (s.origines.length) badges.push(el("span", { className: "badge attente", textContent: "origine à valider" }));
  if (s.prix_vendus) badges.push(el("span", { className: "badge",
    textContent: `≈ ${s.prix_vendus.devise}${s.prix_vendus.mediane} (${s.prix_vendus.n} vente${s.prix_vendus.n > 1 ? "s" : ""})` }));
  if (s.radioactif) badges.push(el("span", { className: "badge attente", textContent: "radioactif" }));
  if (s.doublons.length) badges.push(el("span", { className: "badge attente", textContent: "doublon ?" }));
  if (s.statut === "prêté") badges.push(el("span", { className: "badge attente", textContent: "prêté" + (s.destinataire ? ` à ${s.destinataire}` : "") }));
  if (sorti(s)) badges.push(el("span", { className: "badge sortie", textContent: s.statut + (s.date_sortie ? ` ${s.date_sortie.slice(0, 7)}` : "") }));
  const b = el("button", { className: "fiche", type: "button", onclick: () => ouvrir(s) },
    el("div", { className: "img" }, ph ? el("img", { src: ph.vignette, alt: nomEspece(s) || s.numero, loading: "lazy" })
                                        : "sans photo"),
    el("div", { className: "corps" },
      el("span", { className: "num", textContent: s.numero }),
      el("span", { className: "esp", textContent: nomEspece(s) || "Espèce non validée" }),
      el("span", { className: "loc", textContent: lieu(s) || "Localité inconnue" }),
      principale(s) && cles(principale(s)) ? el("span", { className: "cle", textContent: cles(principale(s)) }) : null,
      badges.length ? el("div", { className: "badges" }, badges) : null));
  return b;
}

function tableau(entetes, lignes) {
  return el("div", { className: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, entetes.map(h => el("th", { textContent: h })))),
    el("tbody", {}, lignes.map(l => el("tr", {}, l.map(c =>
      c instanceof Node ? el("td", {}, c) : el("td", { textContent: c ?? "—", className: typeof c === "number" ? "n" : "" })))))));
}

// --- Appels au serveur -------------------------------------------------------
async function api(chemin, corps) {
  const r = await fetch(chemin, { method: "POST",
    headers: corps ? { "Content-Type": "application/json" } : {}, body: corps ? JSON.stringify(corps) : undefined });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}
let saisieEnCours = false;      // fiche en modification avec des changements non enregistrés
const recharger = (numero, edition = false) => {
  if (saisieEnCours && !confirm("Les modifications de la fiche ne sont pas enregistrées. Recharger quand même ?")) return;
  saisieEnCours = false;
  location.hash = numero ? numero + (edition ? ":modifier" : "") : "";
  location.reload();
};
// Bouton d'action ; avec confirmer, un premier appui l'arme pendant 4 s, le second exécute
// Visionneuse : photo en grand avec précédente / suivante (boutons, flèches du clavier, glissement du doigt)
function voirPhoto(s, i) {
  const v = $("#visionneuse"), n = s.photos.length;
  let debutX = null;
  const afficher = () => {
    const p = s.photos[i];
    // vignette d'abord (instantanée), l'original (plusieurs Mo) la remplace une fois chargé ; voisines préchargées
    const img = el("img", { src: p.vignette, alt: p.legende || s.numero });
    const grand = new Image();
    grand.onload = () => { if (s.photos[i] === p) img.src = grand.src; };   // illisible (HEIC hors Safari) : la vignette reste
    grand.src = p.original;
    if (n > 1) for (const d of [1, -1]) new Image().src = s.photos[(i + d + n) % n].original;
    const aller = d => { i = (i + d + n) % n; afficher(); };
    const cadre = el("div", { className: "cadre" }, img);
    cadre.addEventListener("touchstart", e => { debutX = e.touches[0].clientX; }, { passive: true });
    cadre.addEventListener("touchend", e => {
      const dx = e.changedTouches[0].clientX - (debutX ?? e.changedTouches[0].clientX);
      if (Math.abs(dx) > 50 && n > 1) aller(dx < 0 ? 1 : -1);
      debutX = null;
    });
    v.replaceChildren(
      el("div", { className: "haut" },
        el("span", { textContent: `${s.numero} · ${i + 1} / ${n}` + (p.retouche ? " · retouchée" : "") }),
        el("span", { style: "display:flex;gap:8px" },
          SERVEUR ? el("button", { type: "button", textContent: "✂ Recadrer", title: "Tracer le cadre à la main",
            onclick: () => recadrer(p) }) : null,
          el("a", { href: p.original, target: "_blank", rel: "noopener", textContent: "Original ↗", title: "Ouvrir le fichier seul (zoom du navigateur)" }),
          el("button", { type: "button", textContent: "✕", ariaLabel: "Fermer", onclick: () => v.close() }))),
      n > 1 ? el("button", { type: "button", className: "fleche g", textContent: "‹", ariaLabel: "Photo précédente", onclick: () => aller(-1) }) : null,
      cadre,
      n > 1 ? el("button", { type: "button", className: "fleche d", textContent: "›", ariaLabel: "Photo suivante", onclick: () => aller(1) }) : null,
      el("div", { className: "bas", textContent: [p.eclairage, p.legende].filter(Boolean).join(" · ") }));
    v.onkeydown = e => {
      if (e.key === "Escape") { e.preventDefault(); v.close(); }        // ferme la visionneuse seule, pas la fiche
      else if (e.key === "ArrowRight") { e.preventDefault(); aller(1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); aller(-1); }
    };
  };
  // Recadrage à la main : sur l'original quand il existe encore, sinon sur la photo elle-même
  const recadrer = p => {
    const base = (p.retouche && s.photos.find(x => x.id === p.source_id)) || p;
    const img = el("img", { src: base.vignette, alt: "", draggable: false });
    const grand = new Image();
    grand.onload = () => { img.src = grand.src; };
    grand.src = base.original;
    const rect = el("div", { className: "rect-cadre", hidden: true });
    const cadre = el("div", { className: "cadre cadrage" }, img, rect);
    let depart = null, choix = null;
    const noir = el("input", { type: "checkbox", checked: true });
    const appliquer = el("button", { type: "button", textContent: "Appliquer", disabled: true });
    const etat = el("span", { textContent: base === p ? "Tracer le cadre sur la photo" : "Tracer le cadre sur l'original" });
    const pos = e => {        // position du pointeur en fractions de l'image, bornée à l'image
      const r = img.getBoundingClientRect();
      return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))];
    };
    const dessiner = () => {
      const r = img.getBoundingClientRect(), c = cadre.getBoundingClientRect();
      const [x0, y0, x1, y1] = choix;
      Object.assign(rect.style, { left: `${r.left - c.left + x0 * r.width}px`, top: `${r.top - c.top + y0 * r.height}px`,
        width: `${(x1 - x0) * r.width}px`, height: `${(y1 - y0) * r.height}px` });
      rect.hidden = false;
    };
    cadre.addEventListener("pointerdown", e => { e.preventDefault(); cadre.setPointerCapture(e.pointerId); depart = pos(e); });
    cadre.addEventListener("pointermove", e => {
      if (!depart) return;
      const [a, b] = pos(e);
      choix = [Math.min(depart[0], a), Math.min(depart[1], b), Math.max(depart[0], a), Math.max(depart[1], b)];
      dessiner();
    });
    cadre.addEventListener("pointerup", () => {
      depart = null;
      appliquer.disabled = !choix || choix[2] - choix[0] < 0.02 || choix[3] - choix[1] < 0.02;
    });
    appliquer.onclick = async () => {
      appliquer.disabled = true; etat.textContent = "Recadrage et détourage…";
      try {
        const [x0, y0, x1, y1] = choix;
        await api(`api/photo/recadrer?id=${p.id}`, { x0, y0, x1, y1, noir: noir.checked });
        recharger(s.numero);
      } catch (err) { appliquer.disabled = false; etat.textContent = `Échec : ${err.message}`; }
    };
    v.onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); afficher(); } };
    v.replaceChildren(
      el("div", { className: "haut" }, etat,
        el("button", { type: "button", textContent: "✕", ariaLabel: "Quitter le recadrage", onclick: afficher })),
      cadre,
      el("div", { className: "bas" },
        el("label", { style: "display:inline-flex;gap:6px;align-items:center" }, noir, "Fond noir"),
        appliquer, el("button", { type: "button", textContent: "Annuler", onclick: afficher })));
  };
  afficher();
  if (!v.open) v.showModal();
}

// Légende d'une photo (originale ou retouchée), modifiable sur place
function boutonLegende(p, apres) {
  const b = el("button", { type: "button", className: "petit", textContent: "✎ Légende" });
  b.onclick = () => {
    const champ = el("input", { type: "text", value: p.legende || "", maxLength: 500, placeholder: "légende (vide : effacer)",
      ariaLabel: "Légende de la photo" });
    const ok = el("button", { type: "button", className: "petit", textContent: "Enregistrer" });
    const annuler = el("button", { type: "button", className: "petit", textContent: "Annuler" });
    const zone = el("span", { className: "legende-edition" }, champ, ok, annuler);
    ok.onclick = async () => {
      ok.disabled = true;
      try { await api(`api/photo/legende?id=${p.id}`, { legende: champ.value }); apres(); }
      catch (err) { ok.disabled = false; ok.textContent = `Échec : ${err.message}`; }
    };
    annuler.onclick = () => zone.replaceWith(b);
    champ.onkeydown = e => { if (e.key === "Enter") ok.click(); else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); annuler.click(); } };
    b.replaceWith(zone);
    champ.focus();
    champ.select();          // retaper remplace, flèche pour compléter
  };
  return b;
}

function boutonAction(libelle, action, { confirmer = null, classe = "petit" } = {}) {
  const b = el("button", { type: "button", className: classe, textContent: libelle });
  let arme = false, minuterie;
  b.onclick = async () => {
    if (confirmer && !arme) {
      arme = true; b.textContent = confirmer; b.classList.add("danger");
      minuterie = setTimeout(() => { arme = false; b.textContent = libelle; b.classList.remove("danger"); }, 4000);
      return;
    }
    clearTimeout(minuterie); b.disabled = true;
    try { const msg = await action(); if (typeof msg === "string") b.textContent = msg; } catch (err) { b.disabled = false; b.textContent = `Échec : ${err.message}`; }
  };
  return b;
}

// 1 ct = 0,2 g exactement. Pierre taillée ou polie : carats d'abord ; petite pièce : carats en complément.
const CARAT_G = 0.2;
function masse(s) {
  if (!s.masse_g) return null;
  const g = `${Number(s.masse_g).toLocaleString("fr-FR")} g`;
  const ct = `${(s.masse_g / CARAT_G).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} ct`;
  if (["taillé", "poli"].includes(s.type)) return `${ct} (${g})`;
  return s.masse_g < 20 ? `${g} (${ct})` : g;
}

function ouvrir(s, edition = false) {
  const champs = [
    ["Statut", s.statut && s.statut !== "en collection" ? [s.statut, s.date_sortie && `le ${s.date_sortie}`,
      s.destinataire && (s.statut === "échangé" ? `avec ${s.destinataire}` : `à ${s.destinataire}`),
      s.prix_sortie != null && `pour ${argent(s.prix_sortie, s.devise)}`, s.notes_sortie && `— ${s.notes_sortie}`].filter(Boolean).join(" ") : null],
    ["Espèces", s.especes.map(e => e.nom + (e.variete ? ` (${e.variete})` : "") + (e.principale ? "" : " — associée")).join(", ") || null],
    ["Localité", [s.loc_nom, s.commune, s.region, s.pays].filter(Boolean).join(", ") || null],
    ["Type", s.type], ["Dimensions", [dims(s), s.taille?.toLowerCase()].filter(Boolean).join(" · ") || null], ["Masse", masse(s)],
    ["Densité mesurée", verdictDensite(s)],
    ["Qualité", s.qualite ? "★".repeat(s.qualite) + "☆".repeat(5 - s.qualite) : null],
    ["Fluorescence", s.fluorescence], ["Radioactif", s.radioactif ? "oui" : null],
    ["Acquisition", [s.acquisition, s.canal].filter(Boolean).join(" · ") || null],
    [s.canal === "en ligne" ? "Site" : s.canal === "bourse" ? "Bourse" : "Lieu d'achat", s.lieu_achat],
    ["Vendeur", s.vendeur], ["Date d'achat", s.date_acquisition],
    ["Prix payé", s.prix_paye != null ? argent(s.prix_paye, s.devise) + (s.frais ? ` (+ ${argent(s.frais, s.devise)} de frais)` : "") : null],
    ["Référence", s.ref_annonce],
    ["Valeur estimée", (e => e && e.source !== "coût" ? `${argent(e.v, e.dev)} (${e.source === "marché" ? "médiane des ventes comparables" : "estimation personnelle"})` : null)(estimation(s))],
    ["Collecte", [s.collecteur, s.date_collecte].filter(Boolean).join(" · ") || null],
    ["Ex-collection", s.ex_collection], ["Emplacement", s.emplacement],
    ["Étiquette d'origine", s.etiquette ? "conservée" : null], ["Notes", s.notes],
  ].filter(([, v]) => v);
  const liens = [];
  if (lienSur(s.url_annonce)) liens.push(el("a", { href: lienSur(s.url_annonce), target: "_blank", rel: "noopener", textContent: "Annonce d'achat" }));
  if (s.mindat_loc_id) liens.push(el("a", { href: `https://www.mindat.org/loc-${s.mindat_loc_id}.html`, target: "_blank", textContent: "Localité sur Mindat" }));
  for (const e of s.especes) if (e.mindat_id)
    liens.push(el("a", { href: `https://www.mindat.org/min-${e.mindat_id}.html`, target: "_blank", textContent: `${e.nom} sur Mindat` }));

  const dlg = $("#dlg");
  const tete = el("div", { className: "det-tete" },
    el("div", {}, el("div", { className: "num", textContent: s.numero }),
                  el("h2", { textContent: nomEspece(s) || "Espèce non validée" }),
                  el("span", { className: "badge collection", textContent: COLLECTION })),
    el("div", { className: "boutons-tete" },
      el("button", { type: "button", className: "action secondaire", textContent: "🏷", title: "Imprimer l'étiquette",
        ariaLabel: "Imprimer l'étiquette", onclick: () => { dlg.close(); imprimerEtiquettes([s]); } }),
      SERVEUR && !edition ? el("button", { type: "button", className: "action secondaire", textContent: "✎ Modifier",
        onclick: () => ouvrir(s, true) }) : null,
      el("button", { className: "fermer", type: "button", textContent: "✕", ariaLabel: "Fermer", onclick: () => dlg.close() })));
  const photos = s.photos.length ? el("div", { className: "photos" }, s.photos.map(p =>
    el("figure", { style: "margin:0" },
      el("a", { href: p.original, onclick: ev => { ev.preventDefault(); voirPhoto(s, s.photos.indexOf(p)); } },
        el("img", { src: p.vignette, alt: p.legende || s.numero })),
      el("figcaption", {}, el("span", { textContent: [p.eclairage, p.legende].filter(Boolean).join(" · ") }),
        SERVEUR ? boutonLegende(p, () => recharger(s.numero, edition)) : null,
        SERVEUR ? Object.assign(boutonAction(p.principale ? "★ Principale" : "☆ Principale", async () => {
          await api(`api/photo/principale?id=${p.id}`); recharger(s.numero, edition);
        }), { title: p.principale ? "Image de la galerie ; cliquer pour retirer ce choix"
                                  : "En faire l'image du spécimen dans la galerie" })
          : p.principale ? el("span", { className: "badge retouche", textContent: "★ principale" }) : null,
        p.retouche ? el("span", { className: "badge retouche", textContent: "retouchée",
          title: "Version améliorée : envoyée à la reconnaissance IA seulement si le spécimen n'a plus d'original" }) : null,
        SERVEUR && !p.retouche ? Object.assign(boutonAction("✨ Améliorer", async () => {
          const r = await api(`api/photo/ameliorer?id=${p.id}`);
          if (!r.photo) return "Rien à améliorer";
          recharger(s.numero, edition);
        }), { title: (IA ? "Recadre sur la pièce (Claude Sonnet, ≈ 1 ct), corrige niveaux et balance des blancs"
                         : "Corrige niveaux et balance des blancs (recadrage : clé API requise)") +
                    ", pose la pièce sur fond noir ; carte grise dans l'image : couleurs étalonnées sur elle ; l'original reste" }) : null,
        SERVEUR && p.retouche && !p.retouche.includes("fond noir") ? Object.assign(boutonAction("◼ Fond noir", async () => {
          const r = await api(`api/photo/ameliorer?id=${p.id}`);
          if (!r.photo) return "Aucun sujet détouré";
          recharger(s.numero, edition);
        }), { title: "Détoure la pièce (macOS, sans coût) et la pose sur un noir pur ; remplace cette version retouchée" }) : null,
        SERVEUR && p.annulable ? Object.assign(boutonAction("↶ Annuler", async () => {
          await api(`api/photo/annuler?id=${p.id}`); recharger(s.numero, edition);
        }, { confirmer: "Revenir en arrière ?" }), { title: "Remet la version précédente (tirée de l'archive de sauvegarde) ; celle-ci y reste" }) : null,
        SERVEUR ? boutonAction("Supprimer", async () => { await api(`api/photo/supprimer?id=${p.id}`); recharger(s.numero, edition); },
          { confirmer: "Confirmer ?" }) : null)))) : null;

  const vue = edition ? [formulaireFiche(s)] : [
    alerteDoublons(s),
    el("dl", { className: "champs" }, champs.flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })])),
    liens.length ? el("div", { className: "badges" }, liens) : null,
    s.propositions.length ? el("section", {},
      el("h3", { textContent: "Propositions de l'IA (à valider)" }),
      tableau(["N°", "Espèce", "Confiance", "Indices", "Tests", ...(SERVEUR ? [""] : [])], s.propositions.map(p =>
        [p.id, p.espece_nom + (p.variete ? ` (${p.variete})` : ""), pct(p.confiance), p.justification, p.tests_suggeres,
         ...(SERVEUR ? [el("span", { className: "boutons-ligne" },
           boutonAction("Valider", async () => { await api(`api/valider?id=${p.id}`); recharger(s.numero); }),
           boutonAction("Rejeter", async () => { await api(`api/rejeter?id=${p.id}`); recharger(s.numero); }))] : [])])),
      SERVEUR && s.propositions.length > 1 ? boutonAction("Aucune ne convient : tout rejeter", async () => {
        await api(`api/rejeter?numero=${encodeURIComponent(s.numero)}`); recharger(s.numero); }) : null,
      el("p", { className: "note", textContent: SERVEUR
        ? "Si aucune ne convient : tout rejeter, puis saisir l'espèce dans « ✎ Modifier » (ce qui tranche aussi les propositions), ou ajouter une photo et relancer."
        : "Pour valider, ouvrir la galerie par serveur.py." })) : null,
    s.origines.length ? el("section", {},
      el("h3", { textContent: "Origines proposées (à valider)" }),
      tableau(["N°", "Localité", "Source", "Critère", ...(SERVEUR ? [""] : [])], s.origines.map(o =>
        [o.id, [o.nom, o.pays].filter(Boolean).join(", "), o.source, o.critere,
         ...(SERVEUR ? [el("span", { className: "boutons-ligne" },
           boutonAction("Valider", async () => { await api(`api/valider-origine?id=${o.id}`); recharger(s.numero); }),
           boutonAction("Rejeter", async () => { await api(`api/rejeter-origine?id=${o.id}`); recharger(s.numero); }))] : [])])),
      SERVEUR ? null : el("p", { className: "note", textContent: "Pour valider, ouvrir la galerie par serveur.py." })) : null,
    s.especes.length ? el("section", {},
      el("h3", { textContent: "Fiche gemmologique" }),
      ...s.especes.map(e => el("div", {},
        s.especes.length > 1 ? el("h3", { textContent: e.nom + (e.principale ? "" : " (associée)"), style: "font-size:14px;margin-top:10px" }) : null,
        ficheGemmo(e)))) : null,
    s.comparables.length ? el("section", {},
      el("h3", { textContent: "Annonces comparables" }),
      tableau(["Statut", "Prix", "Taille", "Localité", "Annonce"], s.comparables.map(c =>
        [c.statut, c.prix != null ? `${c.devise || ""}${c.prix}` : null, c.taille, c.localite,
         lienSur(c.url) ? el("a", { href: lienSur(c.url), target: "_blank", rel: "noopener", textContent: c.code }) : c.code])),
      el("p", { className: "note", textContent: "Seules les ventes conclues indiquent un prix de marché ; une enchère en cours n'en est pas un." })) : null,
  ];
  dlg.replaceChildren(el("div", { className: "det" }, tete, photos, SERVEUR ? blocPhoto(s) : null,
    SERVEUR && !edition ? blocIA(s) : null, ...vue));
  if (!dlg.open) dlg.showModal();
  dlg.scrollTop = 0;
}

// --- Formulaire de modification (mode serveur) ------------------------------
const TYPES = ["cristal isolé", "groupe", "sur matrice", "massif", "micromount", "poli", "taillé", "fossile", "roche", "autre"];

function formulaireFiche(s) {
  const p = principale(s);
  const entree = (valeur, attrs = {}) => el("input", { value: valeur ?? "", ...attrs });
  const choix = (vals, actuel, vide = true) => el("select", {},
    (vide ? ["", ...vals] : vals).map(v => el("option", { value: v, textContent: v || "—", selected: String(v) === String(actuel ?? "") })));
  const coche = v => el("input", { type: "checkbox", checked: !!v });
  const liste = (input, id, vals) => { input.setAttribute("list", id); return el("datalist", { id }, vals.map(v => el("option", { value: v }))); };
  const champ = (libelle, e, large = false) => el("label", { className: "champ" + (large ? " large" : "") }, el("span", { textContent: libelle }), e);
  const caseACocher = (libelle, e) => el("label", { className: "champ coche" }, e, el("span", { textContent: libelle }));
  const groupe = (titre, ...enfants) => el("fieldset", {}, el("legend", { textContent: titre }), el("div", { className: "champs-form" }, enfants));

  const f = {
    espece: entree(p?.nom, { placeholder: "ex. Fluorite", autocapitalize: "words" }),
    variete: entree(p?.variete, { placeholder: "ex. Améthyste" }),
    associees: entree(s.especes.filter(e => !e.principale).map(e => e.nom).join(", "), { placeholder: "séparées par des virgules" }),
    loc_nom: entree(s.loc_nom, { placeholder: "mine, carrière, affleurement" }),
    commune: entree(s.commune), region: entree(s.region), pays: entree(s.pays),
    type: choix(TYPES, s.type),
    longueur_mm: entree(s.longueur_mm, { inputMode: "decimal", placeholder: "L" }),
    largeur_mm: entree(s.largeur_mm, { inputMode: "decimal", placeholder: "l" }),
    hauteur_mm: entree(s.hauteur_mm, { inputMode: "decimal", placeholder: "h" }),
    masse_g: entree(s.masse_g, { inputMode: "decimal" }),
    carats: entree(s.masse_g ? +(s.masse_g / CARAT_G).toFixed(3) : "", { inputMode: "decimal" }),
    masse_eau_g: entree(s.masse_eau_g, { inputMode: "decimal", placeholder: "pièce suspendue, immergée" }),
    qualite: choix(["1", "2", "3", "4", "5"], s.qualite),
    fluorescence: entree(s.fluorescence, { placeholder: "ex. OL : bleu ; OC : —" }),
    radioactif: coche(s.radioactif), etiquette: coche(s.etiquette),
    emplacement: entree(s.emplacement, { placeholder: "vitrine, tiroir, boîte" }),
    collecteur: entree(s.collecteur), date_collecte: entree(s.date_collecte, { placeholder: "AAAA-MM-JJ" }),
    ex_collection: entree(s.ex_collection),
    notes: el("textarea", { value: s.notes || "", rows: 3 }),
    acquisition: choix(["achat", "trouvaille", "échange", "don", "héritage"], s.acquisition),
    canal: choix(["bourse", "en ligne", "boutique", "particulier", "sur site"], s.canal),
    lieu_achat: entree(s.lieu_achat, { placeholder: "Sainte-Marie-aux-Mines 2026, site de vente…" }),
    vendeur: entree(s.vendeur),
    date_acquisition: entree(s.date_acquisition, { placeholder: "AAAA-MM-JJ" }),
    prix_paye: entree(s.prix_paye, { inputMode: "decimal" }),
    valeur_estimee: entree(s.valeur_estimee, { inputMode: "decimal", placeholder: "valeur de remplacement" }),
    devise: choix(["EUR", "USD", "GBP", "CHF", "CAD", "AUD"], s.devise || "EUR", false),
    frais: entree(s.frais, { inputMode: "decimal" }),
    ref_annonce: entree(s.ref_annonce, { placeholder: "n° de lot, d'annonce, de facture" }),
    // type « text » : en « url », une adresse sans https:// bloquerait l'enregistrement de toute la fiche
    url_annonce: entree(s.url_annonce, { inputMode: "url", autocapitalize: "none", placeholder: "https://…" }),
    statut: choix(STATUTS, s.statut || "en collection", false),
    date_sortie: entree(s.date_sortie, { placeholder: "AAAA-MM-JJ" }),
    destinataire: entree(s.destinataire, { placeholder: "acheteur, partenaire, emprunteur" }),
    prix_sortie: entree(s.prix_sortie, { inputMode: "decimal" }),
    notes_sortie: entree(s.notes_sortie, { placeholder: "ex. échangé contre une fluorite de Berbes" }),
  };
  // Choisir une localité déjà connue remplit commune, région et pays
  // Grammes et carats : saisir l'un remplit l'autre (seuls les grammes sont enregistrés)
  const nb = x => parseFloat(x.replace(",", "."));
  f.masse_g.addEventListener("input", () => { const g = nb(f.masse_g.value); f.carats.value = g >= 0 ? +(g / CARAT_G).toFixed(3) : ""; });
  f.carats.addEventListener("input", () => { const c = nb(f.carats.value); f.masse_g.value = c >= 0 ? +(c * CARAT_G).toFixed(4) : ""; });
  // Densité recalculée pendant la saisie des deux masses
  const apercuDensite = el("span", { className: "note" });
  const majDensite = () => {
    const m = densiteMesuree(nb(f.masse_g.value), f.masse_eau_g.value.trim() === "" ? null : nb(f.masse_eau_g.value));
    apercuDensite.textContent = m ? `densité ≈ ${m.rho.toLocaleString("fr-FR", { maximumFractionDigits: 2 })} ± ${m.err.toLocaleString("fr-FR", { maximumFractionDigits: 2 })}`
      : f.masse_eau_g.value.trim() ? "masse dans l'eau : doit être inférieure à la masse dans l'air" : "";
  };
  for (const x of [f.masse_g, f.carats, f.masse_eau_g]) x.addEventListener("input", majDensite);
  majDensite();
  const connues = new Map(D.filter(x => x.loc_nom).map(x => [x.loc_nom, x]));
  f.loc_nom.addEventListener("change", () => {
    const x = connues.get(f.loc_nom.value.trim());
    if (x) for (const k of ["commune", "region", "pays"]) if (!f[k].value) f[k].value = x[k] || "";
  });
  const datalists = [
    liste(f.espece, "dl-especes", especes), liste(f.loc_nom, "dl-localites", [...connues.keys()]),
    liste(f.pays, "dl-pays", pays), liste(f.emplacement, "dl-empl", empl),
    liste(f.lieu_achat, "dl-lieux", uniq(D.map(x => x.lieu_achat))), liste(f.vendeur, "dl-vendeurs", uniq(D.map(x => x.vendeur))),
  ];
  // Les propositions de l'IA en un appui
  const raccourcis = s.propositions.length ? el("div", { className: "badges" }, el("span", { className: "note", textContent: "Propositions : " }),
    s.propositions.map(pr => el("button", { type: "button", className: "badge attente", textContent: `${pr.espece_nom} ${pct(pr.confiance)}`,
      onclick: () => { f.espece.value = pr.espece_nom; f.variete.value = pr.variete || ""; } }))) : null;

  const etat = el("span", { className: "note" });
  const enregistrer = el("button", { type: "submit", className: "action", textContent: "Enregistrer" });
  saisieEnCours = false;
  const form = el("form", { className: "edition", oninput: () => { saisieEnCours = true; }, onsubmit: async ev => {
    ev.preventDefault();
    enregistrer.disabled = true; etat.textContent = "Enregistrement…";
    const v = k => f[k].type === "checkbox" ? f[k].checked : f[k].value.trim();
    const corps = Object.fromEntries(Object.keys(f).filter(k => !["loc_nom", "commune", "region", "pays", "associees", "carats"].includes(k)).map(k => [k, v(k)]));
    corps.localite = { nom: v("loc_nom"), commune: v("commune"), region: v("region"), pays: v("pays") };
    corps.associees = v("associees").split(",").map(x => x.trim()).filter(Boolean);
    if (!corps.date_sortie && corps.statut !== "en collection" && corps.statut !== (s.statut || "en collection")) corps.date_sortie = new Date(new Date() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    try { await api(`api/modifier?numero=${encodeURIComponent(s.numero)}`, corps); saisieEnCours = false; recharger(s.numero); }
    catch (err) { etat.textContent = `Échec : ${err.message}`; enregistrer.disabled = false; }
  } },
    groupe("Identification", champ("Espèce principale", f.espece), champ("Variété", f.variete),
      champ("Espèces associées", f.associees, true), raccourcis),
    groupe("Localité", champ("Gisement", f.loc_nom), champ("Commune", f.commune), champ("Région", f.region), champ("Pays", f.pays)),
    groupe("Pièce", champ("Type", f.type),
      el("label", { className: "champ" }, el("span", { textContent: "Dimensions (mm)" }),
        el("div", { className: "dims" }, f.longueur_mm, f.largeur_mm, f.hauteur_mm)),
      champ("Masse (g)", f.masse_g), champ("Masse (ct)", f.carats),
      el("label", { className: "champ" }, el("span", { textContent: "Masse dans l'eau (g)" }), f.masse_eau_g, apercuDensite),
      champ("Qualité (1–5)", f.qualite), champ("Fluorescence", f.fluorescence),
      caseACocher("Radioactif", f.radioactif), caseACocher("Étiquette d'origine conservée", f.etiquette)),
    groupe("Rangement et historique", champ("Emplacement", f.emplacement), champ("Collecteur", f.collecteur),
      champ("Date de collecte", f.date_collecte), champ("Ex-collection", f.ex_collection), champ("Notes", f.notes, true)),
    groupe("Achat / provenance", champ("Mode", f.acquisition), champ("Canal", f.canal), champ("Bourse / site / boutique", f.lieu_achat),
      champ("Vendeur", f.vendeur), champ("Date d'achat", el("span", { className: "avec-bouton" }, f.date_acquisition,
        // date du jour sur demande seulement : un achat ancien de date inconnue reste sans date
        el("button", { type: "button", className: "petit secondaire", textContent: "aujourd'hui", onclick: () => {
          f.date_acquisition.value = new Date(new Date() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
          saisieEnCours = true; } }))), champ("Prix payé", f.prix_paye), champ("Devise", f.devise),
      champ("Frais (port…)", f.frais), champ("Valeur estimée (assurance)", f.valeur_estimee), champ("Référence", f.ref_annonce), champ("Adresse de l'annonce", f.url_annonce, true)),
    groupe("Sortie de collection", champ("Statut", f.statut), champ("Date", f.date_sortie), champ("À qui", f.destinataire),
      champ("Prix de vente (devise de l'achat)", f.prix_sortie), champ("Remarque", f.notes_sortie, true)),
    ...datalists,
    el("div", { className: "barre-form" }, enregistrer,
      el("button", { type: "button", className: "action secondaire", textContent: "Annuler", onclick: () => { saisieEnCours = false; ouvrir(s); } }), etat),
    el("div", { className: "zone-danger" },
      boutonAction("Supprimer ce spécimen", async () => { await api(`api/specimen/supprimer?numero=${encodeURIComponent(s.numero)}`); recharger(""); },
        { confirmer: "Appuyer à nouveau pour supprimer définitivement (photos comprises)", classe: "petit" })));
  return form;
}

// --- Doublons possibles -------------------------------------------------------
function alerteDoublons(s) {
  const jum = s.especes.filter(e => e.jumelles.length);
  if (!s.doublons.length && !jum.length) return null;
  return el("div", { className: "alerte", role: "note" },
    s.doublons.length ? el("div", {}, el("strong", { textContent: "Doublon possible : " }),
      "cette pièce ressemble à une autre fiche. Vérifier, puis supprimer l'une des deux si c'est la même.",
      el("div", {}, s.doublons.map(d => boutonAutre(D.find(x => x.numero === d.numero), d.raison)))) : null,
    ...jum.map(e => {
      // Fiches qui emploient l'autre nom : celles à corriger
      const ailleurs = D.filter(x => x !== s && x.especes.some(y => e.jumelles.includes(y.nom)));
      return el("div", {},
        el("strong", { textContent: "Espèce en double : " }),
        `« ${e.nom} » et « ${e.jumelles.join(" », « ")} » désignent la même espèce (même n° Mindat). ` +
        "Choisir un seul nom et corriger les fiches concernées" + (ailleurs.length ? " :" : "."),
        ...ailleurs.map(x => boutonAutre(x, `emploie « ${x.especes.find(y => e.jumelles.includes(y.nom)).nom} »`)));
    }));
}

// Une autre fiche, assez décrite pour juger sans l'ouvrir : vignette, espèce, localité, taille, achat
function boutonAutre(x, raison) {
  if (!x) return null;
  const ph = x.photos[0];
  const achat = [x.date_acquisition, x.canal, x.lieu_achat || x.vendeur, x.prix_paye != null ? `${x.prix_paye} ${x.devise || ""}`.trim() : null]
    .filter(Boolean).join(" · ");
  return el("button", { type: "button", className: "autre", onclick: () => ouvrir(x), ariaLabel: `Ouvrir ${x.numero}` },
    ph ? el("img", { src: ph.vignette, alt: "" }) : el("span", { className: "sans", textContent: "sans photo" }),
    el("span", {},
      el("strong", { textContent: `${x.numero} · ${nomEspece(x) || "espèce non validée"}` }),
      el("small", { textContent: [lieu(x), [dims(x), x.taille?.toLowerCase()].filter(Boolean).join(" · "), masse(x)].filter(Boolean).join(" — ") || "ni localité ni mesures" }),
      achat ? el("small", { textContent: achat }) : null,
      el("small", { textContent: `Pourquoi : ${raison}`, style: "font-style:italic" })));
}

// --- Densité par pesée hydrostatique ----------------------------------------
// ρ = ρ_eau · m_air / (m_air − m_eau) ; incertitude d'après la résolution de la balance
const RHO_EAU = 0.998, RESOLUTION_G = 0.01;          // eau à 20 °C ; balance au centième de gramme
function densiteMesuree(ma, me) {
  if (!(ma > 0) || me == null || me === "" || !(me >= 0) || !(me < ma)) return null;
  const d = ma - me;
  return { rho: RHO_EAU * ma / d, err: RHO_EAU * (ma + me) * RESOLUTION_G / (d * d) };
}
function densiteEspece(e) {
  // Intervalle [min, max] de l'espèce : mesuré, sinon calculé, sinon la colonne saisie
  const p = e?.proprietes || {}, x = [p.dmeas, p.dmeas2].map(parseFloat).filter(v => v > 0);
  if (x.length) return [Math.min(...x), Math.max(...x)];
  const c = parseFloat(p.dcalc) || e?.densite;
  return c > 0 ? [c, c] : null;
}
function verdictDensite(s) {
  const m = densiteMesuree(s.masse_g, s.masse_eau_g);
  if (!m) return null;
  const f = v => v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  let t = `${f(m.rho)} ± ${m.err.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 3 })}`;
  const e = principale(s), r = densiteEspece(e);
  if (r) {
    // Marge : l'incertitude de pesée plus 2 % (impuretés, petites inclusions, variations de composition)
    const ecart = m.rho < r[0] ? m.rho - r[0] : m.rho > r[1] ? m.rho - r[1] : 0;
    t += ` — ${e.nom} : ${r[0] === r[1] ? f(r[0]) : `${f(r[0])} – ${f(r[1])}`} ; ` +
      (Math.abs(ecart) <= m.err + 0.02 * m.rho ? "compatible"
        : ecart < 0 ? "plus léger (matrice, fissures, bulles d'air, ou autre espèce ?)"
        : "plus lourd (inclusions denses, ou autre espèce ?)");
  }
  if (m.err > 0.05 * m.rho) t += " ; mesure peu précise : pièce trop légère pour une balance au centième";
  return t;
}

// --- Étiquettes imprimables (45 × 25 mm, micromounts et thumbnails) --------
// QR code en SVG (bibliothèque qrcode-generator) ; null si elle n'a pas pu être chargée (hors ligne)
function qrSvg(texte) {
  if (typeof qrcode !== "function") return null;
  const qr = qrcode(0, "M");
  qr.addData(texte);
  qr.make();
  const n = qr.getModuleCount(), m = 2;                 // marge de 2 modules (zone calme réduite, l'étiquette est blanche)
  let d = "";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += `M${c + m} ${r + m}h1v1h-1z`;
  const f = svg("svg", { viewBox: `0 0 ${n + 2 * m} ${n + 2 * m}`, class: "e-qr", "shape-rendering": "crispEdges" });
  f.append(svg("path", { d, fill: "#000" }));
  return f;
}
const lienMindat = p => p?.mindat_id ? `https://www.mindat.org/min-${p.mindat_id}.html` : null;
function etiquette(s) {
  const p = principale(s);
  const formule = p ? p.formule || nettoie(p.proprietes?.ima_formula || p.proprietes?.mindat_formula || "") : "";
  const loc = [...new Set([s.loc_nom, s.commune, s.region, s.pays].filter(Boolean))].join(", ");
  const qr = lienMindat(p) ? qrSvg(lienMindat(p)) : null;     // fiche Mindat de l'espèce : rien sur la pièce ni la collection
  return el("div", { className: "etiquette" + (qr ? " avec-qr" : "") },
    el("div", { className: "e-texte" },
      el("div", { className: "e-num", textContent: s.numero }),
      el("div", { className: "e-esp" }, p ? p.nom : "Espèce non déterminée", p?.variete ? el("span", { textContent: ` (${p.variete})` }) : null),
      formule && formule.length <= 32 ? el("div", { className: "e-form", textContent: formule }) : null,   // trop longue : illisible à cette taille
      el("div", { className: "e-loc", textContent: loc || "Localité inconnue" })),
    qr,
    el("div", { className: "e-coll", textContent: COLLECTION }));
}
function imprimerEtiquettes(liste) {
  if (!liste.length) return;
  $("#etiquettes").replaceChildren(...liste.map(etiquette));
  document.body.classList.add("impression");
  window.print();
}
window.addEventListener("afterprint", () => document.body.classList.remove("impression", "impression-inv"));

// --- Valeur de la collection --------------------------------------------------
// Montants additionnés par devise : aucune conversion (pas de taux de change dans la base)
const cout = s => s.prix_paye == null ? null : s.prix_paye + (s.frais || 0);
function estimation(s) {
  // Estimation personnelle, sinon médiane des ventes comparables (même devise), sinon coût d'achat
  if (s.valeur_estimee != null) return { v: s.valeur_estimee, dev: s.devise, source: "estimation" };
  if (s.prix_vendus && s.prix_vendus.devise === s.devise) return { v: s.prix_vendus.mediane, dev: s.devise, source: "marché" };
  if (cout(s) != null) return { v: cout(s), dev: s.devise, source: "coût" };
  return null;
}
function sommes(liste, f) {
  const m = new Map();
  for (const s of liste) { const x = f(s); if (x && x.v != null) m.set(x.dev || "EUR", (m.get(x.dev || "EUR") || 0) + x.v); }
  return [...m].map(([dev, v]) => argent(v, dev)).join(" + ") || "—";
}
const coutDe = s => cout(s) == null ? null : { v: cout(s), dev: s.devise };
function parGroupe(liste, cle) {
  const g = new Map();
  for (const s of liste) { const k = cle(s) || "Non renseigné"; g.set(k, [...(g.get(k) || []), s]); }
  return [...g];
}
function dessinerValeur(base) {
  const sansPrix = base.filter(s => cout(s) == null).length;
  const est = base.map(estimation);
  const n = src => est.filter(e => e?.source === src).length;
  const vendus = D.filter(s => s.statut === "vendu" && s.prix_sortie != null);
  const resultat = vendus.filter(s => cout(s) != null);
  const carte = (titre, valeur, detail) => el("div", {}, el("span", { className: "note", textContent: titre }),
    el("strong", { textContent: valeur }), el("span", { className: "note", textContent: detail }));
  const ligne = ([k, l]) => [k, l.length, sommes(l, coutDe), sommes(l, estimation)];
  const entetes = ["", "Spécimens", "Coût (prix + frais)", "Valeur estimée"];
  const annee = s => s.date_acquisition?.slice(0, 4);
  const provenance = s => [s.canal, s.lieu_achat].filter(Boolean).join(" · ");
  const cheres = base.map(s => [s, estimation(s)]).filter(([, e]) => e).sort((a, b) => b[1].v - a[1].v).slice(0, 10);
  $("#valeur").replaceChildren(
    el("div", { className: "cartes-valeur" },
      carte("Coût d'achat", sommes(base, coutDe), sansPrix ? `prix inconnu pour ${sansPrix} spécimen${sansPrix > 1 ? "s" : ""} sur ${base.length}` : `${base.length} spécimens`),
      carte("Valeur estimée", sommes(base, estimation),
        `${n("estimation")} estimés par toi · ${n("marché")} par le marché · ${n("coût")} au coût · ${est.filter(e => !e).length} sans valeur`),
      carte("Ventes", vendus.length ? sommes(vendus, s => ({ v: s.prix_sortie, dev: s.devise })) : "—",
        resultat.length ? `résultat sur ${resultat.length} vente(s) : ${sommes(resultat, s => ({ v: s.prix_sortie - cout(s), dev: s.devise }))}` : "aucune vente avec prix d'achat connu")),
    el("div", { className: "commandes" }, el("button", { type: "button", className: "action secondaire",
      textContent: "🖨 Inventaire pour l'assureur", onclick: () => imprimerInventaire(base) })),
    el("h3", { textContent: "Par année d'acquisition" }),
    tableau(entetes, parGroupe(base, annee).sort(([a], [b]) => b.localeCompare(a)).map(ligne)),
    el("h3", { textContent: "Par provenance (bourse, site, boutique)" }),
    tableau(entetes, parGroupe(base, provenance).sort(([, a], [, b]) => b.length - a.length).map(ligne)),
    el("h3", { textContent: "Par vendeur" }),
    tableau(entetes, parGroupe(base, s => s.vendeur).sort(([, a], [, b]) => b.length - a.length).slice(0, 15).map(ligne)),
    el("h3", { textContent: "Les plus estimées" }),
    tableau(["N°", "Espèce", "Valeur", "Source"], cheres.map(([s, e]) => [
      el("button", { type: "button", className: "lien", textContent: s.numero, onclick: () => ouvrir(s) }),
      nomEspece(s) || "?", argent(e.v, e.dev), e.source])),
    el("p", { className: "note", textContent: "Montants additionnés par devise, sans conversion. « Marché » : médiane des ventes " +
      "comparables relevées (même devise). Une estimation se saisit dans la fiche, section Achat." }));
}
function imprimerInventaire(liste) {
  const auj = new Date().toLocaleDateString("fr-FR");
  $("#inventaire").replaceChildren(
    el("h2", { textContent: `${COLLECTION} — inventaire au ${auj}` }),
    el("p", { textContent: `${liste.length} spécimens · coût d'achat ${sommes(liste, coutDe)} · valeur estimée ${sommes(liste, estimation)}` }),
    el("table", {}, el("thead", {}, el("tr", {}, ["Photo", "N°", "Espèce", "Localité", "Dimensions", "Masse", "Acquis le", "Coût", "Valeur estimée"]
      .map(h => el("th", { textContent: h })))),
      el("tbody", {}, liste.map(s => { const e = estimation(s); return el("tr", {},
        el("td", {}, s.photos[0] ? el("img", { src: s.photos[0].vignette, alt: "" }) : null),
        ...[s.numero, nomEspece(s) || "?", lieu(s) || "—", dims(s) || "—", masse(s) || "—", s.date_acquisition || "—"].map(v => el("td", { textContent: v })),
        el("td", { className: "n", textContent: cout(s) != null ? argent(cout(s), s.devise) : "—" }),
        el("td", { className: "n", textContent: e ? `${argent(e.v, e.dev)} (${e.source})` : "—" })); }))));
  document.body.classList.add("impression-inv");
  window.print();
}

// --- Réglages : clés API (mode serveur, saisie sur le Mac seulement) ------------------------------
async function ouvrirReglages() {
  const dlg = $("#dlg");
  let etat;
  try { etat = await api("api/reglages"); }
  catch (err) { alert(`Réglages indisponibles : ${err.message}`); return; }
  const SOURCES = { environnement: "définie par une variable d'environnement", trousseau: "enregistrée dans le trousseau macOS",
                    fichier: "enregistrée dans ~/.config/collection-mineraux (lisible par vous seul)" };
  const message = el("p", { className: "note", role: "status" });
  const LIENS = { anthropic: ["https://console.anthropic.com/settings/keys", "console.anthropic.com"],
                  mindat: ["https://www.mindat.org/a/api", "mindat.org"] };
  const ROLES = { anthropic: "Reconnaissance des pièces et cadrage des photos (payant, à l'usage).",
                  mindat: "Fiches complètes, optique comprise (gratuite, sur demande). Sans elle : Wikidata." };
  const blocCle = nom => {
    const c = etat.cles[nom];
    const saisie = el("input", { type: "password", autocomplete: "off", spellcheck: false,
      placeholder: nom === "anthropic" ? "sk-ant-…" : "clé Mindat", className: "saisie-cle",
      ariaLabel: nom === "anthropic" ? "Clé API Anthropic" : "Clé API Mindat" });
    const envoyer = corps => async () => {
      message.textContent = corps.effacer ? "Effacement…" : nom === "anthropic" ? "Vérification auprès d'Anthropic…" : "Enregistrement…";
      try { const r = await api(`api/cle?service=${nom}`, corps); saisie.value = "";
            sessionStorage.setItem("reglages-message", r.message); location.hash = ""; location.reload(); }
      catch (err) { message.textContent = err.message; }
    };
    return el("section", {},
      el("h3", { textContent: nom === "anthropic" ? "Clé API Anthropic (Claude)" : "Clé API Mindat" }),
      el("p", { className: "note", textContent: ROLES[nom] + " " },
        "Obtenir une clé : ", el("a", { href: LIENS[nom][0], target: "_blank", rel: "noopener", textContent: LIENS[nom][1] }), "."),
      el("p", { textContent: c.source ? `Clé ${SOURCES[c.source]} (${c.fin}).` : "Aucune clé." }),
      etat.local ? el("div", { style: "display:flex;flex-wrap:wrap;gap:8px;align-items:center" }, saisie,
        el("button", { type: "button", className: "action", textContent: c.source ? "Remplacer" : "Enregistrer",
          onclick: () => envoyer({ cle: saisie.value })() }),
        c.source && c.source !== "environnement" ? boutonAction("Effacer", envoyer({ effacer: true }), { confirmer: "Confirmer ?" }) : null)
      : null);
  };
  const modeles = Object.entries(etat.modeles).map(([nom, m]) =>
    [nom, m.id, m.accessible === true ? "oui" : m.accessible === false ? "non : repli sur un autre modèle" : "non vérifié"]);
  dlg.replaceChildren(el("div", { className: "det" },
    el("div", { className: "det-tete" }, el("h2", { textContent: "Réglages" }),
      el("button", { className: "fermer", type: "button", textContent: "✕", ariaLabel: "Fermer", onclick: () => dlg.close() })),
    etat.local ? null : el("p", { textContent: "Les clés ne se saisissent que sur le Mac, à l'adresse http://127.0.0.1:… affichée par serveur.py : " +
      "sur le Wi-Fi la connexion n'est pas chiffrée, une clé y circulerait en clair." }),
    etat.sdk ? null : el("p", { textContent: "SDK anthropic absent : relancer le serveur avec « .venv/bin/python serveur.py » (voir installer.py)." }),
    blocCle("anthropic"), blocCle("mindat"), message,
    el("section", {}, el("h3", { textContent: "Modèles Claude" }),
      tableau(["Usage", "Identifiant", "Accessible avec la clé"], modeles.map(([nom, id, acces]) =>
        [{ sonnet: "Sonnet : reconnaissance, cadrage", opus: "Opus : pièce difficile", haiku: "Haiku : dernier repli" }[nom] || nom, id, acces])),
      el("p", { className: "note", textContent: "Si un modèle n'est pas accessible (organisation qui le restreint, modèle retiré), " +
        "l'appel passe au suivant : Sonnet, puis Opus, puis Haiku. Un identifiant se remplace dans reglages.json (« modeles »)." })),
    el("p", { className: "note", textContent: "La clé n'est jamais écrite dans le dossier de la collection : elle ne part ni dans git ni dans la sauvegarde." })));
  const m = sessionStorage.getItem("reglages-message");
  if (m) { message.textContent = m; sessionStorage.removeItem("reglages-message"); }
  if (!dlg.open) dlg.showModal();
}

// --- Reconnaissance par l'IA (mode serveur) ---------------------------------
function blocIA(s) {
  if (!s.photos.length) return null;
  if (!IA) return el("p", { className: "note" },
    "Reconnaissance IA indisponible : il faut une clé API Anthropic. ",
    el("button", { type: "button", className: "petit", textContent: "⚙ Réglages", onclick: ouvrirReglages }));
  const etat = el("span", { className: "note" });
  const deja = s.propositions.length || s.especes.some(e => e.principale);
  const b = el("button", { type: "button", className: "action secondaire",
    textContent: deja ? "🔍 Relancer la reconnaissance IA" : "🔍 Reconnaître (IA)" });
  // Sonnet par défaut ; Opus (deux fois plus cher) pour une pièce difficile
  const bOpus = el("button", { type: "button", className: "action secondaire", textContent: "avec Opus (pièce difficile)" });
  const lancer = modele => async () => {
    b.disabled = bOpus.disabled = true;
    etat.textContent = `Analyse de ${s.photos.length} photo${s.photos.length > 1 ? "s" : ""}… jusqu'à une minute.`;
    try {
      const r = await api(`api/reconnaitre?numero=${encodeURIComponent(s.numero)}&modele=${modele}`);
      if (r.propositions && !r.avertissement) return recharger(s.numero);
      // Rien à proposer (photo inexploitable…) ou Mindat en échec : dire pourquoi avant d'afficher
      etat.textContent = [r.propositions ? null : `Aucune hypothèse. ${r.remarques || ""}`, r.avertissement].filter(Boolean).join(" ");
      bOpus.remove(); b.textContent = "Afficher la fiche"; b.disabled = false; b.onclick = () => recharger(s.numero);
    } catch (err) { b.disabled = bOpus.disabled = false; etat.textContent = `Échec : ${err.message}`; }
  };
  b.onclick = lancer("sonnet"); bOpus.onclick = lancer("opus");
  if (MODELES.opus === false) bOpus.hidden = true;        // la clé n'a pas accès à Opus
  if (MODELES.sonnet === false) b.title = "Sonnet inaccessible avec cette clé : un autre modèle sera utilisé";
  const der = s.derniere_analyse;
  const vide = der && !der.hypotheses && !s.propositions.length && !s.especes.some(e => e.principale)
    ? el("p", { className: "note", style: "flex-basis:100%;margin:0",
        textContent: `Dernière analyse (${der.cree_le.slice(0, 10)}) : aucune hypothèse` + (der.remarques ? ` — ${der.remarques}` : "") + ". " +
          (der.a_jour ? "Une photo de plus (détail, autre éclairage) aidera ; relancer avec les mêmes photos donnera sans doute le même résultat."
                      : "Des photos ont changé depuis : une nouvelle analyse a du sens.") }) : null;
  return el("div", { style: "display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0" }, b, bOpus, etat, vide);
}

// --- Prise de photo (mode serveur) -----------------------------------------
function blocPhoto(s) {
  const eclairage = el("select", { ariaLabel: "Éclairage" },
    ["lumière du jour", "lumière artificielle", "UV ondes longues", "UV ondes courtes", "loupe / macro"]
      .map(v => el("option", { value: v, textContent: v })));
  const echelle = el("input", { type: "checkbox" });
  const etat = el("span", { className: "note" });
  // Sans attribut capture, iOS propose « Prendre une photo » ou « Photothèque »
  const fichier = el("input", { type: "file", accept: "image/*", multiple: true, hidden: true });
  const bouton = el("button", { type: "button", className: "action", textContent: "📷 Ajouter une photo",
    onclick: () => fichier.click() });
  fichier.onchange = async () => {
    const liste = [...fichier.files], doublons = [];
    bouton.disabled = true;
    try {
      for (const [i, f] of liste.entries()) {
        etat.textContent = `Envoi ${i + 1}/${liste.length}…`;
        const q = new URLSearchParams({ numero: s.numero, eclairage: eclairage.value, echelle: echelle.checked ? 1 : 0 });
        const r = await fetch(`api/photo?${q}`, { method: "POST", body: f,
          headers: { "Content-Type": f.type || "application/octet-stream" } });
        if (!r.ok) throw new Error(await r.text());
        if ((await r.json()).doublon) doublons.push(f.name);
      }
      if (doublons.length === liste.length) {     // rien d'ajouté : le dire au lieu de recharger
        etat.textContent = `Déjà dans la collection : ${doublons.join(", ")}`;
        bouton.disabled = false;
        return;
      }
      recharger(s.numero);
    } catch (err) {
      etat.textContent = `Échec : ${err.message}`;
      bouton.disabled = false;
    }
  };
  return el("div", { className: "ajout-photo" }, bouton, eclairage,
    el("label", { className: "note" }, echelle, " échelle visible"), etat, fichier);
}

const argent = (x, dev) => {
  try { return Number(x).toLocaleString("fr-FR", { style: "currency", currency: dev || "EUR" }); }
  catch { return `${x} ${dev || ""}`.trim(); }
};

async function nouveauSpecimen() {
  // La nouvelle fiche s'ouvre directement en modification
  try { recharger((await api("api/specimen")).numero, true); }
  catch (err) { alert(`Création impossible : ${err.message}`); }
}

let carte = null, couche = null;
function dessinerCarte(liste) {
  if (!window.L) { $("#carte").replaceChildren(el("p", { className: "vide", textContent: "Carte indisponible hors connexion." })); return; }
  if (!carte) {
    carte = L.map("carte").setView([30, 0], 2);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      { maxZoom: 18, attribution: "© OpenStreetMap" }).addTo(carte);
  }
  couche?.remove();
  couche = L.layerGroup().addTo(carte);
  const parLieu = new Map();
  for (const s of liste) if (s.latitude != null && s.longitude != null) {
    const k = `${s.latitude},${s.longitude}`;
    parLieu.set(k, [...(parLieu.get(k) || []), s]);
  }
  const points = [];
  for (const groupe of parLieu.values()) {
    const s0 = groupe[0], pt = [s0.latitude, s0.longitude];
    points.push(pt);
    const approche = s0.coord_source?.startsWith("OSM : ") ? `position approchée (${s0.coord_source.slice(6)})` : null;
    const contenu = el("div", {}, el("strong", { textContent: lieu(s0) }), approche ? el("div", { className: "note", textContent: approche }) : null,
      el("div", {}, groupe.map(s => el("div", {}, el("a", { href: "#", textContent: `${s.numero} — ${nomEspece(s) || "?"}`,
        onclick: ev => { ev.preventDefault(); ouvrir(s); } })))));
    L.circleMarker(pt, { radius: 5 + Math.min(groupe.length, 10), color: "#7a4fb5", weight: 2, fillOpacity: .5 })
      .bindPopup(contenu).addTo(couche);
  }
  if (points.length) carte.fitBounds(points, { padding: [40, 40], maxZoom: 8 });
  setTimeout(() => carte.invalidateSize(), 0);
  const sans = liste.length - [...parLieu.values()].flat().length;
  $("#compte").textContent += sans ? ` · ${sans} sans coordonnées` : "";
}

let vue = "grille";
function rendre() {
  dessinerRubriques(filtresSansRubrique());
  const liste = filtres();
  $("#compte").textContent = `${liste.length} spécimen${liste.length > 1 ? "s" : ""}`;
  $("#grille").hidden = vue !== "grille";
  $("#carte").hidden = vue !== "carte";
  $("#symetrie").hidden = vue !== "symetrie";
  $("#arbre").hidden = vue !== "arbre";
  $("#valeur").hidden = vue !== "valeur";
  $("#souhaits").hidden = vue !== "souhaits";
  $("#elements").hidden = vue !== "elements";
  if (vue === "grille")
    $("#grille").replaceChildren(...(liste.length ? liste.map(carteFiche)
      : [el("p", { className: "vide", textContent: D.length ? "Aucun spécimen ne correspond aux filtres."
          : SERVEUR ? "La collection est vide. Appuyer sur « ＋ Nouveau spécimen » pour commencer."
          : "La collection est vide." })]));
  else if (vue === "carte") dessinerCarte(liste);
  else if (vue === "arbre") dessinerArbre(filtresSansRubrique());
  else if (vue === "valeur") dessinerValeur(filtres());
  else if (vue === "souhaits") dessinerSouhaits();
  else if (vue === "elements") dessinerElements(filtresSansRubrique());
  else dessinerSymetrie(filtresSansRubrique());
}
for (const id of ["#q", "#f-espece", "#f-pays", "#f-empl", "#f-attente", "#f-sorties"]) $(id).addEventListener("input", rendre);
$("#axe").addEventListener("change", () => { rubrique = null; rendre(); });
const VUES = [["#v-grille", "grille"], ["#v-carte", "carte"], ["#v-sym", "symetrie"], ["#v-arbre", "arbre"], ["#v-valeur", "valeur"], ["#v-souhaits", "souhaits"], ["#v-elements", "elements"]];
function basculer(v) {
  vue = v;
  for (const [id, w] of VUES) $(id).setAttribute("aria-pressed", v === w);
  rendre();
}
for (const [id, v] of VUES) $(id).addEventListener("click", () => basculer(v));
// La page ouverte comme fichier ne peut pas écrire dans la base : le dire en tête
if (!SERVEUR) $("#stats").after(el("p", { className: "note", style: "margin-top:10px",
  textContent: "Lecture seule. Pour ajouter ou modifier, lancer « python3 serveur.py » dans le dossier de la collection " +
    "et ouvrir l'adresse qu'il affiche (sur le Mac, ou un téléphone sur le même Wi-Fi)." }));
$("#stats").after(el("div", { style: "display:flex;flex-wrap:wrap;gap:8px;margin-top:10px" },
  SERVEUR ? el("button", { type: "button", className: "action", textContent: "＋ Nouveau spécimen", onclick: nouveauSpecimen }) : null,
  SERVEUR ? el("button", { type: "button", className: "action secondaire", textContent: "⚙ Réglages", onclick: ouvrirReglages }) : null,
  el("button", { type: "button", className: "action secondaire", textContent: "🏷 Étiquettes des spécimens affichés",
    onclick: () => imprimerEtiquettes(filtres()) })));
rendre();
// « #souhaits » : revenir à la liste de souhaits après un ajout ou un retrait
if (location.hash === "#souhaits") { basculer("souhaits"); history.replaceState(null, "", location.pathname); }
// Rouvre la fiche indiquée dans l'adresse (après un envoi de photo)
const [numCible, modeCible] = decodeURIComponent(location.hash.slice(1)).split(":");
const cible = D.find(s => s.numero === numCible);
if (cible) ouvrir(cible, SERVEUR && modeCible === "modifier");
else if (SERVEUR && sessionStorage.getItem("reglages-message")) ouvrirReglages();
$("#dlg").addEventListener("close", () => history.replaceState(null, "", location.pathname));
</script>
</body>
</html>
"""


def construire_page(serveur=False, ia=False, modeles=None):
    """HTML complet ; serveur=True ajoute la prise de photo et la création de spécimen (serveur.py),
    ia=True le bouton de reconnaissance ; modeles : accès de la clé à chaque modèle (nom court → bool)."""
    with connexion() as con:
        specimens, voulus = donnees(con), souhaits(con)
    # « <!-- » + « <script » dans une donnée fausserait l'analyse HTML du bloc JSON ; \u0021 reste du JSON valide
    en_js = lambda x: json.dumps(x, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\u0021--")
    blocs = {"DONNEES": en_js(specimens), "SOUHAITS": en_js(voulus)}
    page = (PAGE.replace("__SERVEUR__", "true" if serveur else "false")
            .replace("__STRUNZ__", json.dumps({"classes": CLASSES_STRUNZ, "divisions": DIVISIONS}, ensure_ascii=False))
            .replace("__COLLECTION__", json.dumps(COLLECTION, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__MODELES__", json.dumps(modeles or {}))
            .replace("__IA__", "true" if ia else "false"))
    # les données en dernier et en une seule passe : un « __IA__ » ou un « __SOUHAITS__ » écrit dans une note reste du texte
    return re.sub(r"__(DONNEES|SOUHAITS)__", lambda m: blocs[m[1]], page), len(specimens)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ouvrir", action="store_true", help="ouvrir la page après génération")
    a = ap.parse_args()
    mettre_a_jour_schema()
    html, n = construire_page()
    SORTIE.write_text(html, encoding="utf-8")
    print(f"{n} spécimen(s) → {SORTIE}")
    if a.ouvrir:
        subprocess.run(["open", str(SORTIE)])


if __name__ == "__main__":
    main()
