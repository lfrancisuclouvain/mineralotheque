#!/usr/bin/env python3
"""Coordonnées des localités pour la carte, par OpenStreetMap (Nominatim, sans clé).

Un nom de gisement est souvent trop précis ou trop composite pour Nominatim (« Traps du Deccan,
Maharashtra (région de Jalgaon / Nashik / Pune) ») : on essaie le nom entier, puis chacune de ses
parties, puis commune, région et pays ; la première réponse est gardée et la requête qui l'a
donnée est notée dans localite.coord_source (« OSM : Maharashtra, Inde »), pour que la carte dise
que la position est approchée. Seuls les noms de lieux sont envoyés, une requête par seconde au
plus (règle d'usage de Nominatim). Des coordonnées venues d'ailleurs (Mindat) ne sont jamais
remplacées ; une localité introuvable est marquée et n'est pas recherchée à chaque sauvegarde.

  python3 localites.py           # localités sans coordonnées
  python3 localites.py --tout    # recalcule aussi les positions OpenStreetMap (pas celles de Mindat)
"""
import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from mineraux import connexion, mettre_a_jour_schema

NOMINATIM = "https://nominatim.openstreetmap.org/search"
ENTETES = {"User-Agent": "CollectionMineraux/1.0 (catalogue personnel)", "Accept-Language": "fr,en"}
INTROUVABLE = "OSM : introuvable"
_dernier = 0.0


def chercher(q):
    """Première réponse de Nominatim pour q : (lat, lon) ou None."""
    global _dernier
    attente = 1.1 - (time.time() - _dernier)
    if attente > 0:
        time.sleep(attente)
    url = f"{NOMINATIM}?{urllib.parse.urlencode({'q': q, 'format': 'jsonv2', 'limit': 1})}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=ENTETES), timeout=30) as r:
            res = json.load(r)
    finally:
        _dernier = time.time()
    return (float(res[0]["lat"]), float(res[0]["lon"])) if res else None


def requetes(l):
    """Requêtes de la plus précise à la plus grossière, sans doublon."""
    pays = l["pays"]
    avec = lambda x: ", ".join(filter(None, (x, pays)))
    nom = l["nom"] or ""
    sans_parentheses = re.sub(r"\s*\([^)]*\)", "", nom).strip(" ,")
    parties = [p.strip() for p in re.split(r"[,;]", sans_parentheses) if p.strip()]
    entre = [p.strip() for g in re.findall(r"\(([^)]*)\)", nom) for p in re.split(r"[/,;]| ou ", g) if p.strip()]
    # « Mine N'Chwaning », « Région de Pune », « vallée de la Kokcha » : le nom propre seul a plus de chances
    nu = lambda p: re.sub(r"^(mine|carrière|région|vallée|massif|district|gisement)\s+(de\s+la\s+|de\s+l'|du\s+|des\s+|de\s+|d')?",
                          "", p, flags=re.I).strip()
    q = [avec(", ".join(filter(None, (sans_parentheses, l["commune"], l["region"]))))]
    for p in parties + entre:
        q += [avec(p), avec(nu(p))]
    q += [avec(l["commune"]) if l["commune"] else None, avec(l["region"]) if l["region"] else None, pays]
    return [x for x in dict.fromkeys(q) if x and len(x) > 2]


def geocoder(con, tout=False, journal=print):
    """Renseigne latitude/longitude des localités qui n'en ont pas. Renvoie le nombre trouvé."""
    cond = "latitude IS NULL AND coalesce(coord_source, '') != ?" if not tout else \
           "(latitude IS NULL OR coord_source LIKE 'OSM :%')"
    args = (INTROUVABLE,) if not tout else ()
    trouves = 0
    for l in con.execute(f"SELECT * FROM localite WHERE {cond} ORDER BY nom", args).fetchall():
        pos = source = None
        try:
            for q in requetes(l):
                pos = chercher(q)
                if pos:
                    source = f"OSM : {q}"
                    break
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            journal(f"{l['nom']} : échec ({e}), à réessayer")
            continue
        con.execute("UPDATE localite SET latitude = ?, longitude = ?, coord_source = ? WHERE id = ?",
                    (*(pos or (None, None)), source or INTROUVABLE, l["id"]))
        con.commit()
        if pos:
            trouves += 1
            journal(f"{l['nom']} : {pos[0]:.3f}, {pos[1]:.3f} ({source})")
        else:
            journal(f"{l['nom']} : introuvable")
    return trouves


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tout", action="store_true", help="recalcule aussi les positions OpenStreetMap déjà trouvées")
    a = ap.parse_args()
    mettre_a_jour_schema()
    with connexion() as con:
        n = geocoder(con, a.tout)
    print(f"{n} localité(s) placée(s) sur la carte.")


if __name__ == "__main__":
    main()
