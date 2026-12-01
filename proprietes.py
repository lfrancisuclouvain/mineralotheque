#!/usr/bin/env python3
"""Récupère les propriétés minéralogiques et gemmologiques des espèces de la base.

Deux sources, résultat mis en cache dans espece.proprietes (JSON, clés au format Mindat) :
  - Mindat (avec MINDAT_API_KEY) : fiche complète, optique comprise ;
  - Wikidata (sans clé) : formule, système cristallin, classe de Strunz, n° Mindat, et selon
    l'espèce dureté, densité, couleurs, trait. Pas d'optique. Sert en attendant une clé Mindat :
    dès qu'elle est fournie, les fiches Wikidata sont remplacées.
Les colonnes formule, systeme, classe_strunz, durete_*, densite et mindat_id sont remplies si
elles sont vides ; une valeur saisie à la main n'est jamais écrasée (une valeur venue de
Wikidata l'est par Mindat).

  python3 proprietes.py            # espèces sans fiche (Mindat si la clé est définie, sinon Wikidata)
  python3 proprietes.py --tout     # rafraîchit toutes les fiches de la source disponible
  python3 proprietes.py --espece Elbaïte --espece Quartz   # rafraîchit seulement ces espèces
"""
import argparse
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from mineraux import connexion
from reconnaitre import mindat, mindat_espece, nom_mindat

CHAMPS = [
    "id", "name", "mindat_formula", "ima_formula", "ima_status", "varietyof", "elements",
    "strunz10ed1", "strunz10ed2", "strunz10ed3", "strunz10ed4", "csystem", "cclass", "spacegroup",
    "hmin", "hmax", "commenthard", "tenacity", "dmeas", "dmeas2", "dcalc", "commentdense",
    "cleavage", "cleavagetype", "parting", "fracturetype", "commentbreak",
    "lustre", "lustretype", "diapheny", "colour", "streak",
    "opticaltype", "opticalsign", "opticalalpha", "opticalbeta", "opticalgamma", "opticalomega",
    "opticalepsilon", "opticaln", "rimin", "rimax", "opticalbirefringence", "optical2vmeasured",
    "optical2vcalc", "opticaldispersion", "opticalpleochroism", "opticalpleochorismdesc", "opticalcomments",
    "luminescence", "uv", "magnetism", "morphology", "twinning", "description_short",
]

SYSTEMES = {"Isometric": "cubique", "Tetragonal": "quadratique", "Hexagonal": "hexagonal",
            "Trigonal": "trigonal", "Orthorhombic": "orthorhombique", "Monoclinic": "monoclinique",
            "Triclinic": "triclinique", "Amorphous": "amorphe"}


def nombre(x):
    try:
        return float(x) if x not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return None


def durete(x):
    """Dureté de Mohs, ou None hors de 1-10 (la colonne a un CHECK ; une donnée externe douteuse ne doit pas bloquer le lot)."""
    v = nombre(x)
    return v if v is not None and 1 <= v <= 10 else None


INDICES = str.maketrans("0123456789+-.,", "₀₁₂₃₄₅₆₇₈₉₊₋.,")
EXPOSANTS = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")


def formule_texte(html):
    """« Ca<sub>5</sub>(PO<sub>4</sub>)<sub>3</sub>F » -> « Ca₅(PO₄)₃F »."""
    if not html:
        return None
    t = re.sub(r"<sub>(.*?)</sub>", lambda m: m[1].translate(INDICES), html)
    t = re.sub(r"<sup>(.*?)</sup>", lambda m: m[1].translate(EXPOSANTS), t)
    return re.sub(r"<[^>]+>", "", t).strip() or None


def classe_strunz(p):
    if p.get("strunz"):                     # Wikidata : chaîne complète
        return p["strunz"]
    parties = [str(p.get(k) or "").strip() for k in ("strunz10ed1", "strunz10ed2", "strunz10ed3", "strunz10ed4")]
    if not parties[0] or parties[0] == "0":
        return None
    return f"{parties[0]}.{parties[1]}{parties[2]}.{parties[3]}".rstrip(".")


def colonnes(p, mid):
    """Valeurs des colonnes de la table espece tirées d'une fiche (format Mindat)."""
    return {
        "mindat_id": mid,
        "formule": formule_texte(p.get("ima_formula") or p.get("mindat_formula")),
        "systeme": SYSTEMES.get(p.get("csystem")),
        "classe_strunz": classe_strunz(p),
        "durete_min": durete(p.get("hmin")),
        "durete_max": durete(p.get("hmax")) or durete(p.get("hmin")),
        "densite": round(d, 3) if (d := nombre(p.get("dmeas")) or nombre(p.get("dcalc"))) else None,
    }


def enregistrer(con, e, p, mid):
    """Écrit la fiche et complète les colonnes vides. Une valeur identique à celle de l'ancienne
    fiche Wikidata est considérée comme venue de Wikidata, donc remplaçable."""
    ancienne = json.loads(e["proprietes"]) if e["proprietes"] else {}
    venues_de_wikidata = colonnes(ancienne, ancienne.get("mindat_id")) if ancienne.get("source") == "wikidata" else {}
    remplacable = lambda k: e[k] is None or (k in venues_de_wikidata and e[k] == venues_de_wikidata[k])
    maj = {}
    for k, v in colonnes(p, mid).items():
        if v is not None and remplacable(k):
            maj[k] = v
    if not (remplacable("durete_min") and remplacable("durete_max")):    # l'intervalle se garde entier
        maj.pop("durete_min", None), maj.pop("durete_max", None)
    maj["proprietes"] = json.dumps(p, ensure_ascii=False)
    with con:
        con.execute(f"UPDATE espece SET {', '.join(f'{k} = ?' for k in maj)}, "
                    "proprietes_maj = datetime('now','localtime') WHERE id = ?", (*maj.values(), e["id"]))


# --- Wikidata ----------------------------------------------------------------

WIKIDATA = "https://www.wikidata.org/w/api.php"
ESPECE_MINERALE = "Q12089225"           # « mineral species »
KG_M3 = "Q844211"                       # unité de densité parfois utilisée (kg/m³)
SYSTEMES_WD = {"cubic": "Isometric", "isometric": "Isometric", "tetragonal": "Tetragonal",
               "hexagonal": "Hexagonal", "trigonal": "Trigonal", "orthorhombic": "Orthorhombic",
               "monoclinic": "Monoclinic", "triclinic": "Triclinic", "amorphous": "Amorphous"}


def wikidata(**params):
    """Requête à l'API Wikidata, espacée et respectueuse des limites (429 + Retry-After)."""
    params["format"] = "json"
    url = f"{WIKIDATA}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "CollectionMineraux/1.0 (catalogue personnel)"})
    for essai in range(4):
        time.sleep(1)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as err:
            if err.code != 429 or essai == 3:
                raise
            time.sleep(int(err.headers.get("Retry-After") or 15))


def valeurs(claims, p):
    """Valeurs d'une propriété, rang « preferred » d'abord, rang « deprecated » exclu."""
    decl = [c for c in claims.get(p, []) if c.get("rank") != "deprecated" and "datavalue" in c["mainsnak"]]
    decl.sort(key=lambda c: c.get("rank") != "preferred")
    return [c["mainsnak"]["datavalue"]["value"] for c in decl]


def wikidata_espece(nom):
    """Élément Wikidata de l'espèce (nom français ou anglais), ou None."""
    for langue, essai in dict.fromkeys((("fr", nom), ("en", nom_mindat(nom)), ("en", nom))):
        ids = [r["id"] for r in wikidata(action="wbsearchentities", search=essai, language=langue,
                                         type="item", limit=7)["search"]]
        if not ids:
            continue
        ents = wikidata(action="wbgetentities", ids="|".join(ids), props="claims")["entities"]
        for i in ids:                       # ordre de pertinence de la recherche
            if any(v.get("id") == ESPECE_MINERALE for v in valeurs(ents[i].get("claims", {}), "P31")):
                return i, ents[i]["claims"]
    return None


def quantite(v):
    """(valeur, borne basse, borne haute) d'une quantité Wikidata, densité ramenée en g/cm³."""
    x = [nombre(v.get(k)) for k in ("amount", "lowerBound", "upperBound")]
    if v.get("unit", "").endswith(KG_M3) or (x[0] or 0) > 30:
        x = [round(a / 1000, 3) if a else a for a in x]
    return x


def fiche_wikidata(nom):
    """Fiche au format Mindat (clés communes) d'après Wikidata, ou {"introuvable": True}."""
    trouve = wikidata_espece(nom)
    if trouve is None:
        return {"source": "wikidata", "introuvable": True}, None
    qid, c = trouve
    p = {"source": "wikidata", "wikidata": qid}
    mid = next((int(v) for v in valeurs(c, "P6263") if str(v).isdigit()), None)
    p["mindat_id"] = mid
    if valeurs(c, "P274"):
        p["mindat_formula"] = valeurs(c, "P274")[0]
    if valeurs(c, "P713"):
        p["strunz"] = valeurs(c, "P713")[0]
    if valeurs(c, "P1088"):
        h, bas, haut = quantite(valeurs(c, "P1088")[0])
        p["hmin"], p["hmax"] = bas or h, haut or h
    if valeurs(c, "P2054"):
        d, bas, haut = quantite(valeurs(c, "P2054")[0])
        p["dmeas"], p["dmeas2"] = (bas, haut) if bas and haut and bas != haut else (d, None)
    # Libellés des éléments cités (système cristallin, groupe d'espace, couleurs, trait), en une requête
    systeme = [v["id"] for v in valeurs(c, "P556")][:1]
    groupe = [v["id"] for v in valeurs(c, "P690")][:1]
    couleurs = [v["id"] for v in valeurs(c, "P462")]
    trait = [v["id"] for v in valeurs(c, "P534")][:1]
    ids = list(dict.fromkeys(systeme + groupe + couleurs + trait))
    if ids:
        ents = wikidata(action="wbgetentities", ids="|".join(ids), props="labels|claims", languages="fr|en")["entities"]
        lib = lambda i, l: ents.get(i, {}).get("labels", {}).get(l, {}).get("value")
        for i in systeme:
            en = (lib(i, "en") or "").lower()
            p["csystem"] = next((v for k, v in SYSTEMES_WD.items() if k in en), None)
        for i in groupe:
            # Numéro du groupe d'espace (P9733, 1-230) : la galerie en déduit la classe de symétrie
            num = [int(v) for v in valeurs(ents.get(i, {}).get("claims", {}), "P9733") if str(v).isdigit()]
            p["sgnum"] = num[0] if num and 1 <= num[0] <= 230 else None
            p["spacegroup"] = (lib(i, "en") or "").removeprefix("space group ") or None
        if couleurs:
            p["colour"] = ", ".join(filter(None, (lib(i, "fr") or lib(i, "en") for i in couleurs)))
        if trait:
            p["streak"] = lib(trait[0], "fr") or lib(trait[0], "en")
    return p, mid


# --- Programme ---------------------------------------------------------------

def completer(con, cle=None, tout=False, journal=print, noms=None):
    """Récupère la fiche des espèces qui n'en ont pas : Mindat si une clé est donnée (les fiches
    Wikidata sont alors remplacées), Wikidata sinon (une fiche Mindat n'est jamais remplacée).
    noms : rafraîchir seulement ces espèces (casse et accents ignorés : « elbaite » trouve « Elbaïte »)."""
    source = "Mindat" if cle else "Wikidata"
    if noms:
        cle_nom = lambda n: unicodedata.normalize("NFKD", n.strip()).encode("ascii", "ignore").decode().casefold()
        voulus = {cle_nom(n): n for n in noms}
        especes = [e for e in con.execute("SELECT * FROM espece ORDER BY nom") if cle_nom(e["nom"]) in voulus]
        for k in voulus.keys() - {cle_nom(e["nom"]) for e in especes}:
            journal(f"{voulus[k]} : espèce absente de la base (vérifier l'orthographe)")
        if not cle:
            mindat_deja = [e for e in especes if e["proprietes"] and json.loads(e["proprietes"]).get("source") != "wikidata"]
            for e in mindat_deja:
                journal(f"{e['nom']} : fiche Mindat conservée (Wikidata ne la remplace pas)")
            especes = [e for e in especes if e not in mindat_deja]
    else:
        if cle:     # une espèce déjà cherchée en vain sur Mindat n'est pas recherchée à chaque sauvegarde
            filtre = "" if tout else (" WHERE proprietes IS NULL OR (json_extract(proprietes, '$.source') = 'wikidata'"
                                      " AND json_extract(proprietes, '$.mindat_introuvable') IS NULL)")
        else:
            filtre = " WHERE proprietes IS NULL" + (" OR json_extract(proprietes, '$.source') = 'wikidata'" if tout else "")
        especes = con.execute("SELECT * FROM espece" + filtre + " ORDER BY nom").fetchall()
    for e in especes:
        try:
            if cle:
                mid = e["mindat_id"] or mindat_espece(cle, e["nom"])
                if mid is None:
                    # Fiche Wikidata à la place (ou celle déjà là), marquée pour ne pas relancer la recherche ;
                    # --tout ou --espece la relancent (après correction du nom, par exemple)
                    p = json.loads(e["proprietes"]) if e["proprietes"] else fiche_wikidata(e["nom"])[0]
                    p["mindat_introuvable"] = time.strftime("%Y-%m-%d")
                    enregistrer(con, e, p, p.get("mindat_id"))
                    journal(f"{e['nom']} : introuvable sur Mindat (nom IMA en anglais ? ex. « Barite ») ; "
                            "fiche Wikidata gardée, recherche Mindat relancée seulement avec --tout ou --espece")
                    continue
                p = mindat(cle, f"/geomaterials/{mid}/", fields=",".join(CHAMPS))
            else:
                p, mid = fiche_wikidata(e["nom"])
            enregistrer(con, e, p, mid)      # dans le try : une fiche refusée par la base n'arrête pas le lot
        except Exception as err:
            journal(f"{e['nom']} : échec {source} — {type(err).__name__}: {err}")
            continue
        journal(f"{e['nom']} : " + ("introuvable sur Wikidata (fiche vide notée, pour ne pas relancer la recherche)"
                                    if p.get("introuvable") else f"fiche {source} enregistrée"
                                    + (f" ({p['wikidata']})" if p.get("wikidata") else f" ({mid})") + "."))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tout", action="store_true", help="rafraîchir aussi les fiches existantes")
    ap.add_argument("--espece", action="append", metavar="NOM", help="rafraîchir seulement cette espèce (répétable)")
    a = ap.parse_args()
    cle = os.environ.get("MINDAT_API_KEY")
    if not cle:
        print("MINDAT_API_KEY non définie : fiches tirées de Wikidata (sans optique).")
    completer(connexion(), cle, a.tout, noms=a.espece)


if __name__ == "__main__":
    main()
