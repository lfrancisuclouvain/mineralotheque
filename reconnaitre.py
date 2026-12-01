#!/usr/bin/env python3
"""Reconnaissance des spécimens par Claude (vision) et origines représentatives via Mindat.

Pour chaque spécimen sans espèce validée, toutes ses photos partent dans une seule
requête. Claude renvoie des espèces classées (avec les tests qui trancheraient),
les minéraux associés visibles et, s'il y a un indice fort, une localité.
Si la localité du spécimen est inconnue et qu'une clé Mindat est fournie, le script
ajoute les localités les plus représentatives de l'espèce : occurrences notées
« world class » (qualité 2) ou « bons cristaux » (qualité 1) par Mindat, en
priorité celles où les minéraux associés sont aussi présents.

Tout est enregistré comme proposition ; rien n'entre dans la fiche avant
`mineraux.py valider` / `valider-origine`.

Prérequis :
  .venv/bin/pip install anthropic
  export ANTHROPIC_API_KEY=...          # console.anthropic.com
  export MINDAT_API_KEY=...             # facultatif ; clé gratuite sur demande à Mindat

Exemples :
  .venv/bin/python reconnaitre.py --tous
  .venv/bin/python reconnaitre.py MIN-0003 MIN-0007 --modele opus   # pièces difficiles
  .venv/bin/python reconnaitre.py --tous --essai    # prépare sans appeler les API
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from mineraux import REGLAGES, PHOTOS, connexion, photos_pour_ia, enregistrer_reconnaissance, mettre_a_jour_schema, specimen_par_numero

# Sonnet par défaut (deux fois moins cher qu'Opus) ; Opus pour les pièces difficiles ; Haiku très bon marché
# mais faible pour identifier un minéral sur photo. Tarifs entrée/sortie par million de jetons (11/2026).
MODELES = {"sonnet": "claude-sonnet-5-5",      # 2 $ / 10 $
           "opus": "claude-opus-5-5",          # 4 $ / 20 $
           "haiku": "claude-haiku-5-5"}        # 0,10 $ / 0,50 $ ; pas de repli côté serveur
MODELE_DEFAUT = "sonnet"
# Identifiants remplaçables dans reglages.json (« modeles »), quand Anthropic retire ou renomme un modèle
MODELES.update({k: v for k, v in REGLAGES.get("modeles", {}).items() if k in MODELES and v})
# Si la clé n'a pas accès au modèle demandé (organisation qui le restreint, modèle retiré), le suivant est essayé
ORDRE_REPLI = {"opus": ["opus", "sonnet", "haiku"], "sonnet": ["sonnet", "opus", "haiku"], "haiku": ["haiku", "sonnet", "opus"]}
INACCESSIBLES = set()   # identifiants refusés pendant cette session : pas de nouvel essai


def creer_message(client, modele, repli_serveur=False, **requete):
    """client.beta.messages.create sur le premier modèle accessible de ORDRE_REPLI[modele].
    Renvoie (réponse, nom court du modèle réellement utilisé)."""
    import anthropic
    erreur = None
    for nom in ORDRE_REPLI[modele]:
        ident = MODELES[nom]
        if ident in INACCESSIBLES:
            continue
        # En cas de refus du contenu, l'API relance sur le modèle de repli conseillé (Haiku n'en a pas)
        options = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} \
            if repli_serveur and nom != "haiku" else {}
        try:
            return client.beta.messages.create(model=ident, **requete, **options), nom
        except (anthropic.NotFoundError, anthropic.PermissionDeniedError) as e:
            INACCESSIBLES.add(ident)
            erreur = e
    raise RuntimeError(f"aucun modèle Claude accessible avec cette clé ({erreur})")
COTE_MAX_PX = 1568      # au-delà, l'API réduit l'image elle-même : on économise l'envoi
MINDAT = "https://api.mindat.org/v1"

SYSTEME = """Tu es minéralogiste et conseilles un collectionneur. Tu identifies des \
spécimens de minéraux d'après des photos et les données de sa fiche.

Une photo ne suffit presque jamais à une identification certaine : beaucoup d'espèces \
se ressemblent (calcite, quartz, fluorite, baryte ; sulfures gris ; micas…). Donne donc \
plusieurs hypothèses classées, avec une confiance honnête (les confiances de toutes les \
hypothèses ne dépassent pas 1 au total), et pour chacune les indices visuels utilisés \
et les tests simples qui trancheraient (dureté, trait, clivage, éclat, densité, \
réaction à HCl, fluorescence UV…). Si la photo est inexploitable, dis-le dans les \
remarques et donne des confiances faibles.

Noms d'espèces : nom IMA en français usuel (« Fluorite », « Baryte », « Hématite »), \
la variété à part (« Améthyste » est une variété de Quartz).

Localité : n'en propose une que si l'aspect est caractéristique d'un gisement précis \
(habitus, couleur, association, matrice) ; sinon laisse localite_hypothese à null. \
Ne te fie pas à la localité inscrite sur la fiche pour identifier l'espèce, mais \
signale une incohérence entre l'aspect et cette localité."""

FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "propositions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "espece": {"type": "string"},
                        "variete": {"type": ["string", "null"]},
                        "confiance": {"type": "number"},
                        "justification": {"type": "string"},
                        "tests": {"type": "string"},
                    },
                    "required": ["espece", "variete", "confiance", "justification", "tests"],
                    "additionalProperties": False,
                },
            },
            "associees": {"type": "array", "items": {"type": "string"}},
            "localite_hypothese": {
                "type": ["object", "null"],
                "properties": {
                    "nom": {"type": "string"},
                    "pays": {"type": ["string", "null"]},
                    "justification": {"type": "string"},
                },
                "required": ["nom", "pays", "justification"],
                "additionalProperties": False,
            },
            "remarques": {"type": "string"},
        },
        "required": ["propositions", "associees", "localite_hypothese", "remarques"],
        "additionalProperties": False,
    },
}


# --- Photos ------------------------------------------------------------------

def image_pour_api(chemin, dossier_tmp):
    """Réduit à COTE_MAX_PX et convertit en JPEG (HEIC compris) avec sips, l'outil de macOS."""
    sortie = Path(dossier_tmp) / (chemin.stem + ".jpg")
    subprocess.run(
        ["sips", "-Z", str(COTE_MAX_PX), "-s", "format", "jpeg", str(chemin), "--out", str(sortie)],
        check=True, capture_output=True,
    )
    try:            # sips garde l'EXIF : la position GPS de la prise de vue ne part pas chez Anthropic
        from PIL import Image, ImageOps
        with Image.open(sortie) as im:
            icc = im.info.get("icc_profile")
            ImageOps.exif_transpose(im).convert("RGB").save(sortie, "JPEG", quality=90,   # sans EXIF, redressée
                                                            **({"icc_profile": icc} if icc else {}))
    except ImportError:
        subprocess.run(["sips", "-d", "gpsLatitude", "-d", "gpsLongitude", "-d", "gpsAltitude", str(sortie)],
                       capture_output=True)
    return base64.standard_b64encode(sortie.read_bytes()).decode()


def fiche(con, s):
    """Données du spécimen utiles à la reconnaissance."""
    l = con.execute("SELECT * FROM localite WHERE id = ?", (s["localite_id"],)).fetchone()
    lignes = [f"Spécimen {s['numero']}."]
    if l:
        lignes.append(f"Localité inscrite : {', '.join(x for x in (l['nom'], l['commune'], l['region'], l['pays']) if x)}.")
    if s["longueur_mm"]:
        dims = (f"{x:g}" if x is not None else "?" for x in (s["longueur_mm"], s["largeur_mm"], s["hauteur_mm"]))
        lignes.append(f"Dimensions : {' × '.join(dims)} mm.")
    if s["masse_g"]:
        lignes.append(f"Masse : {s['masse_g']:g} g.")
    for champ, nom in (("type", "Type"), ("fluorescence", "Fluorescence observée"), ("notes", "Notes")):
        if s[champ]:
            lignes.append(f"{nom} : {s[champ]}.")
    return " ".join(lignes)


# --- Claude ------------------------------------------------------------------

def reconnaitre(client, con, s, photos, effort, dossier_tmp, modele=MODELE_DEFAUT):
    contenu = []
    for i, ph in enumerate(photos, 1):
        details = [x for x in (ph["eclairage"], ph["legende"], "échelle visible" if ph["echelle"] else None,
                               f"photo retouchée ({ph['retouche']}) : couleurs peut-être déplacées, s'y fier moins"
                               if ph["retouche"] else None) if x]
        contenu.append({"type": "text", "text": f"Photo {i}" + (f" ({' ; '.join(details)})" if details else "")})
        contenu.append({"type": "image", "source": {
            "type": "base64", "media_type": "image/jpeg",
            "data": image_pour_api(PHOTOS / ph["chemin"], dossier_tmp)}})
    contenu.append({"type": "text", "text": fiche(con, s) + "\nIdentifie ce spécimen."})

    reponse, utilise = creer_message(
        client, modele, repli_serveur=True,
        max_tokens=16000,
        system=SYSTEME,
        messages=[{"role": "user", "content": contenu}],
        output_config={"effort": effort, "format": FORMAT},
    )
    if reponse.stop_reason == "refusal":
        raise RuntimeError(f"requête refusée ({getattr(reponse.stop_details, 'category', None)})")
    if reponse.stop_reason == "max_tokens":
        raise RuntimeError("réponse tronquée (max_tokens)")
    texte = next(b.text for b in reponse.content if b.type == "text")
    repli = any(getattr(it, "type", None) == "fallback_message" for it in (reponse.usage.iterations or []))
    note = " (repli)" if repli else f" (à la place de {modele}, inaccessible)" if utilise != modele else ""
    return json.loads(texte), reponse.model + note, reponse.usage


# --- Mindat ------------------------------------------------------------------

def mindat(cle, chemin, **params):
    params["format"] = "json"
    url = f"{MINDAT}{chemin}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Token {cle}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def resultats(rep):
    return rep["results"] if isinstance(rep, dict) and "results" in rep else rep


# Noms français usuels -> noms Mindat, quand ils diffèrent autrement que par les accents
NOMS_MINDAT = {
    "galène": "Galena", "blende": "Sphalerite", "cinabre": "Cinnabar", "soufre": "Sulphur",
    "or": "Gold", "argent": "Silver", "cuivre": "Copper", "corindon": "Corundum", "béryl": "Beryl",
    "topaze": "Topaz", "spinelle": "Spinel", "grossulaire": "Grossular", "almandin": "Almandine",
    "stibine": "Stibnite", "mispickel": "Arsenopyrite", "gypse": "Gypsum", "orthose": "Orthoclase",
    "chrysocolle": "Chrysocolla", "staurotide": "Staurolite", "disthène": "Kyanite",
    "andalousite": "Andalusite", "érythrine": "Erythrite", "pechblende": "Uraninite",
    "anhydrite": "Anhydrite", "célestine": "Celestine", "cérusite": "Cerussite",
    "mimétite": "Mimetite", "molybdénite": "Molybdenite", "graphite": "Graphite",
    "diamant": "Diamond", "jadéite": "Jadeite", "olivine": "Forsterite", "péridot": "Forsterite",
    "lazulite": "Lazulite", "lapis-lazuli": "Lazurite", "lazurite": "Lazurite",
    "sodalite": "Sodalite", "pyrolusite": "Pyrolusite", "limonite": "Goethite",
}


def nom_mindat(nom):
    n = NOMS_MINDAT.get(nom.strip().lower())
    if n:
        return n
    sans_accents = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return sans_accents.strip().capitalize()


def mindat_espece(cle, nom):
    """Identifiant Mindat d'une espèce IMA (recherche exacte, nom français accepté), ou None."""
    for essai in dict.fromkeys((nom, nom_mindat(nom))):
        for m in resultats(mindat(cle, "/geomaterials-search/", q=essai, e=1, ima=1)):
            if m.get("name", "").lower() == essai.lower():
                return m["id"]
    return None


def localites_occurrences(cle, min_id, qualite):
    rep = mindat(cle, "/occurrences/", min=min_id, quality=qualite, fields="loc", **{"page-size": 200})
    return [o["loc"] for o in resultats(rep)]


def origines_mindat(cle, espece, associees, pays=None, n=5):
    """Localités représentatives de l'espèce, classées :
    1. qualité 2 (world class) où les minéraux associés sont aussi signalés,
    2. qualité 1 (bons cristaux) avec les associés,
    3. qualité 2 seule, 4. qualité 1 seule."""
    mid = mindat_espece(cle, espece)
    if mid is None:
        return []
    q2 = localites_occurrences(cle, mid, 2)
    q1 = localites_occurrences(cle, mid, 1)
    ids_assoc = [i for i in (mindat_espece(cle, a) for a in associees) if i]
    avec = set(mindat(cle, "/loc-by-min/", inc=",".join(map(str, [mid] + ids_assoc)))) if ids_assoc else set()
    noms_assoc = ", ".join(associees)
    rangs = [
        ([l for l in q2 if l in avec], f"world class pour {espece} (Mindat), avec {noms_assoc}"),
        ([l for l in q1 if l in avec], f"bons cristaux de {espece} (Mindat), avec {noms_assoc}"),
        (q2, f"world class pour {espece} (Mindat)"),
        (q1, f"bons cristaux de {espece} (Mindat)"),
    ]
    vus, candidats = set(), []
    for ids, critere in rangs:
        for l in ids:
            if l not in vus:
                vus.add(l)
                candidats.append((l, critere))
    if not candidats:
        return []
    candidats = candidats[: 4 * n]          # marge pour le filtre par pays
    rep = mindat(cle, "/localities/", id_in=",".join(str(l) for l, _ in candidats),
                 fields="id,txt,country,latitude,longitude", **{"page-size": len(candidats)})
    infos = {l["id"]: l for l in resultats(rep)}
    origines = [
        {"nom": infos[l]["txt"], "pays": infos[l].get("country"), "latitude": infos[l].get("latitude"),
         "longitude": infos[l].get("longitude"), "mindat_loc_id": l, "critere": c}
        for l, c in candidats if l in infos
    ]
    if pays:
        origines.sort(key=lambda o: (o["pays"] or "").lower() != pays.lower())   # tri stable
    return origines[:n]


def verifier_hypothese(cle, hypothese, espece):
    """Rattache la localité suggérée par l'IA à Mindat et dit si l'espèce y est signalée."""
    trouvees = resultats(mindat(cle, "/localities/", txt=hypothese["nom"], fields="id,txt,country",
                                **{"page-size": 5}))
    if not trouvees:
        hypothese["justification"] += " [Mindat : localité introuvable]"
        return
    loc = trouvees[0]
    hypothese["mindat_loc_id"] = loc["id"]
    mid = mindat_espece(cle, espece)
    present = mid and resultats(mindat(cle, "/occurrences/", loc=loc["id"], min=mid, fields="id"))
    hypothese["justification"] += (f" [Mindat : « {loc['txt']} », {espece} "
                                   + ("signalée]" if present else "NON signalée]"))


# --- Programme ---------------------------------------------------------------

def traiter(client, con, s, photos, effort, cle_mindat, dossier_tmp, modele=MODELE_DEFAUT):
    """Reconnaît un spécimen, cherche ses origines sur Mindat et enregistre le tout comme propositions.
    Un échec de Mindat n'annule pas la réponse de Claude (déjà payée) : il est rendu comme avertissement.
    Renvoie (réponse, origines Mindat, usage, avertissement)."""
    r, modele, usage = reconnaitre(client, con, s, photos, effort, dossier_tmp, modele)
    origines, avertissement = [], None
    if cle_mindat and r["propositions"]:
        espece = r["propositions"][0]["espece"]
        try:
            if r["localite_hypothese"]:
                verifier_hypothese(cle_mindat, r["localite_hypothese"], espece)
            if s["localite_id"] is None:
                origines = origines_mindat(cle_mindat, espece, r["associees"])
        except Exception as e:
            avertissement = f"Mindat : {type(e).__name__}: {e}"
    with con:
        enregistrer_reconnaissance(con, s["id"], r, modele, origines)
        con.execute(
            """INSERT INTO reconnaissance(specimen_id, photos, modele, hypotheses, jetons_entree,
                   jetons_sortie, remarques) VALUES (?,?,?,?,?,?,?)""",
            (s["id"], signature(photos), modele, len(r["propositions"]), usage.input_tokens,
             usage.output_tokens, r.get("remarques") or None),
        )
    return r, origines, usage, avertissement


def signature(photos):
    """Jeu de photos d'un spécimen, ex. « 3,4,7 » : une nouvelle photo rend une analyse à refaire."""
    return ",".join(str(ph["id"]) for ph in sorted(photos, key=lambda ph: ph["id"]))


def deja_analyse(con, s):
    """Vrai si le spécimen a déjà été analysé avec exactement ses photos actuelles."""
    photos = photos_pour_ia(con, s["id"])
    # identifiants de photo réutilisables (photo supprimée puis remplacée) : l'analyse doit aussi être
    # postérieure à la plus récente des photos
    recente = max((ph["ajoutee_le"] for ph in photos), default="")
    return con.execute("SELECT 1 FROM reconnaissance WHERE specimen_id = ? AND photos = ? AND cree_le >= ?",
                       (s["id"], signature(photos), recente)).fetchone() is not None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("numeros", nargs="*", help="spécimens à traiter")
    ap.add_argument("--tous", action="store_true",
                    help="tous les spécimens photographiés sans espèce validée ni proposition en attente, "
                         "sauf ceux déjà analysés avec les mêmes photos")
    ap.add_argument("--modele", default=MODELE_DEFAUT, choices=list(MODELES),
                    help=f"défaut : {MODELE_DEFAUT} ; opus pour une pièce difficile (deux fois plus cher)")
    ap.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--sans-mindat", action="store_true")
    ap.add_argument("--essai", action="store_true", help="prépare les requêtes sans appeler les API")
    a = ap.parse_args()
    if not a.numeros and not a.tous:
        ap.error("indiquer des numéros ou --tous")

    cle_mindat = None if a.sans_mindat else os.environ.get("MINDAT_API_KEY")
    if not a.essai:
        import anthropic
        client = anthropic.Anthropic()

    mettre_a_jour_schema()
    con = connexion()
    if a.tous:
        specimens = con.execute(
            """SELECT s.* FROM specimen s
                WHERE EXISTS (SELECT 1 FROM photo ph WHERE ph.specimen_id = s.id)
                  AND NOT EXISTS (SELECT 1 FROM specimen_espece se WHERE se.specimen_id = s.id AND se.principale = 1)
                  AND NOT EXISTS (SELECT 1 FROM proposition_ia p WHERE p.specimen_id = s.id AND p.statut = 'en attente')
                  AND s.statut NOT IN ('vendu','échangé','donné','perdu','détruit')   -- plus en collection : pas d'appel payant
                ORDER BY s.numero"""
        ).fetchall()
        # Un spécimen déjà analysé avec les mêmes photos (resté sans hypothèse) ne se repaie pas
        ignores = [s["numero"] for s in specimens if deja_analyse(con, s)]
        specimens = [s for s in specimens if s["numero"] not in ignores]
        if ignores:
            print(f"Déjà analysés avec les mêmes photos, ignorés : {', '.join(ignores)} "
                  "(ajouter une photo, ou les nommer explicitement pour relancer).")
    else:
        specimens = [specimen_par_numero(con, n) for n in a.numeros]

    with tempfile.TemporaryDirectory() as tmp:
        for s in specimens:
            photos = photos_pour_ia(con, s["id"])
            if not photos:
                print(f"{s['numero']} : aucune photo, ignoré.")
                continue
            if a.essai:
                tailles = [len(image_pour_api(PHOTOS / ph["chemin"], tmp)) * 3 // 4 for ph in photos]
                print(f"{s['numero']} : {len(photos)} photo(s) prête(s) "
                      f"({', '.join(f'{t // 1024} Ko' for t in tailles)}) — {fiche(con, s)}")
                continue
            try:
                r, origines, usage, avertissement = traiter(client, con, s, photos, a.effort, cle_mindat, tmp, a.modele)
            except Exception as e:      # un échec n'arrête pas le lot
                print(f"{s['numero']} : échec — {type(e).__name__}: {e}", file=sys.stderr)
                continue
            if avertissement:
                print(f"{s['numero']} : {avertissement}", file=sys.stderr)
            tete = r["propositions"][0] if r["propositions"] else None
            print(f"{s['numero']} : {tete['espece'] if tete else '?'} "
                  f"({tete['confiance']:.0%} ; {len(r['propositions'])} hypothèse(s), "
                  f"{len(origines)} origine(s) Mindat) — {usage.input_tokens} + {usage.output_tokens} jetons"
                  if tete else f"{s['numero']} : aucune hypothèse — {r['remarques']}")
    print("Voir les propositions : python3 mineraux.py a-identifier")


if __name__ == "__main__":
    main()
