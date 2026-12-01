#!/usr/bin/env python3
"""Gestion de la collection de minéraux (SQLite, bibliothèque standard seulement).

Exemples :
  python3 mineraux.py init
  python3 mineraux.py specimen --espece Fluorite --espece Baryte --localite "Mine de Fontsante" --pays France
  python3 mineraux.py acquisition MIN-0001 --canal bourse --lieu "Sainte-Marie-aux-Mines 2026" --vendeur "X" --date 2026-06-27 --prix 45
  python3 mineraux.py acquisition MIN-0002 --canal "en ligne" --lieu "site de vente" --prix 58 --devise USD --frais 12 --ref A12345
  python3 mineraux.py photo MIN-0001 ~/Downloads/IMG_1234.jpg --eclairage "lumière du jour" --echelle
  python3 mineraux.py proposer MIN-0001 reconnaissance.json --modele claude-opus-5-5
  python3 mineraux.py valider 7
  python3 mineraux.py valider-origine 4
  python3 mineraux.py a-identifier
  python3 mineraux.py comparables-ajouter MIN-0001 annonces.json --site "nom du site"
  python3 mineraux.py comparables MIN-0001
  python3 mineraux.py sortie MIN-0004 vendu --date 2026-11-20 --a "Bourse de Namur" --prix 60
  python3 mineraux.py sortie MIN-0004 "en collection"      # retour (prêt rendu, erreur)
  python3 mineraux.py chercher fluorite
  python3 mineraux.py exporter inventaire.csv
"""
import argparse
import contextlib
import csv
import fcntl
import hashlib
import json
import math
import re
import shutil
import sqlite3
import statistics
import sys
import threading
import urllib.parse
from datetime import date
from pathlib import Path

import cles

cles.appliquer()        # clés API saisies par l'utilisateur (trousseau) → environnement, si aucune variable n'est définie

RACINE = Path(__file__).resolve().parent
BASE = RACINE / "collection.sqlite"
PHOTOS = RACINE / "photos"
# Réglages propres à chaque collection : reglages.json (non publié ; modèle : reglages.exemple.json)
# (écrit par installer.py) ; clés : prefixe, collection, sauvegarde
REGLAGES = json.loads((RACINE / "reglages.json").read_text(encoding="utf-8")) if (RACINE / "reglages.json").is_file() else {}
PREFIXE = REGLAGES.get("prefixe", "MIN-")                                  # numéros de catalogue : MIN-0001…
COLLECTION = REGLAGES.get("collection", "Ma collection de minéraux")   # mention portée par chaque fiche et chaque ligne exportée
VERROU_PHOTOS = threading.Lock()      # numérotation + copie d'une photo : un envoi à la fois par processus…


@contextlib.contextmanager
def verrou_photos():
    """… et entre processus (serveur et ligne de commande) : verrou fichier photos/.verrou."""
    with VERROU_PHOTOS:
        PHOTOS.mkdir(parents=True, exist_ok=True)
        with open(PHOTOS / ".verrou", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def positif(x):
    """Nombre fini et non négatif (virgule décimale admise) ; refuse inf, nan et les valeurs négatives."""
    v = float(str(x).replace(",", "."))
    if not math.isfinite(v) or v < 0:
        raise ValueError(f"nombre positif attendu : {x}")
    return v


def connexion():
    con = sqlite3.connect(BASE)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


# Colonnes ajoutées après la création de bases existantes : CREATE TABLE IF NOT EXISTS ne les crée pas
COLONNES_AJOUTEES = [
    ("specimen", "statut", "TEXT NOT NULL DEFAULT 'en collection' CHECK (statut IN "
                           "('en collection','prêté','vendu','échangé','donné','perdu','détruit'))"),
    ("specimen", "date_sortie", "TEXT"), ("specimen", "destinataire", "TEXT"),
    ("specimen", "prix_sortie", "REAL"), ("specimen", "notes_sortie", "TEXT"),
    ("specimen", "masse_eau_g", "REAL"), ("specimen", "valeur_estimee", "REAL"),
    ("localite", "coord_source", "TEXT"),
    ("photo", "source_id", "INTEGER REFERENCES photo(id) ON DELETE SET NULL"), ("photo", "retouche", "TEXT"),
    ("photo", "precedent", "TEXT"), ("photo", "carte_grise", "TEXT"),
    ("photo", "principale", "INTEGER NOT NULL DEFAULT 0 CHECK (principale IN (0,1))"),
]
STATUTS = ["en collection", "prêté", "vendu", "échangé", "donné", "perdu", "détruit"]
SORTIS = ["vendu", "échangé", "donné", "perdu", "détruit"]          # ne font plus partie de la collection


def mettre_a_jour_schema():
    """Applique schema.sql (idempotent) : crée les tables ajoutées depuis la création de la base
    et, avant cela (la vue inventaire les cite), les colonnes ajoutées."""
    PHOTOS.mkdir(exist_ok=True)
    with connexion() as con:
        for table, col, decl in COLONNES_AJOUTEES:
            cols = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
            if cols and col not in cols:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        con.executescript((RACINE / "schema.sql").read_text(encoding="utf-8"))


def init(_):
    mettre_a_jour_schema()
    print(f"Base prête : {BASE}")


def numero_suivant(con):
    row = con.execute(
        # préfixe exact (casse comprise) suivi de chiffres seulement : « MIN » ne lit pas « MIN-0003 » comme -3
        "SELECT max(CAST(substr(numero, ?1) AS INTEGER)) FROM specimen WHERE substr(numero, 1, ?2) = ?3 "
        "AND substr(numero, ?1) != '' AND substr(numero, ?1) NOT GLOB '*[^0-9]*'",
        (len(PREFIXE) + 1, len(PREFIXE), PREFIXE),
    ).fetchone()
    return f"{PREFIXE}{(row[0] or 0) + 1:04d}"


def espece_id(con, nom):
    nom = (nom or "").strip()
    if not nom:
        raise ValueError("nom d'espèce vide")
    # COLLATE NOCASE ne plie que l'ASCII (« Épidote » ≠ « épidote ») : comparer en casefold
    for r in con.execute("SELECT id, nom FROM espece"):
        if r["nom"].casefold() == nom.casefold():
            return r["id"]
    return con.execute("INSERT INTO espece(nom) VALUES (?)", (nom,)).lastrowid


def localite_id(con, nom, commune, pays):
    nom, commune, pays = ((x or "").strip() or None for x in (nom, commune, pays))
    if not nom:
        return None
    # UNIQUE ne protège ni des doublons quand commune ou pays est NULL, ni de la casse : chercher d'abord
    cle = lambda x: x and x.casefold()
    for r in con.execute("SELECT id, nom, commune, pays FROM localite"):
        if (cle(r["nom"]), cle(r["commune"]), cle(r["pays"])) == (cle(nom), cle(commune), cle(pays)):
            return r["id"]
    return con.execute(
        "INSERT INTO localite(nom, commune, pays) VALUES (?,?,?)", (nom, commune, pays)
    ).lastrowid


# Champs d'acquisition modifiables : option de ligne de commande -> colonne
ACQUISITION = {"acquisition": "acquisition", "canal": "canal", "lieu": "lieu_achat", "vendeur": "vendeur",
               "date": "date_acquisition", "prix": "prix_paye", "devise": "devise", "frais": "frais",
               "ref": "ref_annonce", "url": "url_annonce"}
CANAUX = ("bourse", "en ligne", "boutique", "particulier", "sur site")
MODES = ("trouvaille", "achat", "échange", "don", "héritage")


def modifier_acquisition(con, numero, champs):
    """Met à jour les champs d'acquisition donnés (clés = colonnes) ; '' efface un champ.
    Un canal de vente sans mode implique un achat."""
    s = specimen_par_numero(con, numero)
    champs = {k: (None if v == "" else v) for k, v in champs.items() if k in ACQUISITION.values()}
    if champs.get("canal") not in (None, *CANAUX):
        raise ValueError(f"canal inconnu : {champs['canal']} (attendu : {', '.join(CANAUX)})")
    if champs.get("acquisition") not in (None, *MODES):
        raise ValueError(f"mode inconnu : {champs['acquisition']} (attendu : {', '.join(MODES)})")
    for k in ("prix_paye", "frais"):
        if champs.get(k) is not None:
            champs[k] = positif(champs[k])
    if champs.get("devise"):
        champs["devise"] = champs["devise"].upper()
    elif "devise" in champs:
        champs["devise"] = "EUR"
    if "canal" in champs or "acquisition" in champs:     # le mode effacé ne compte plus
        mode = champs["acquisition"] if "acquisition" in champs else s["acquisition"]
        if (champs["canal"] if "canal" in champs else s["canal"]) and not mode:
            champs["acquisition"] = "achat"
    if champs:
        con.execute(f"UPDATE specimen SET {', '.join(f'{k} = ?' for k in champs)} WHERE id = ?",
                    (*champs.values(), s["id"]))
    return champs


def options_acquisition(a):
    return {col: getattr(a, opt) for opt, col in ACQUISITION.items() if getattr(a, opt) is not None}


def specimen(a):
    with connexion() as con:
        numero = a.numero or numero_suivant(con)
        cur = con.execute(
            """INSERT INTO specimen(numero, localite_id, type, longueur_mm, largeur_mm, hauteur_mm,
                   masse_g, qualite, emplacement, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (numero, localite_id(con, a.localite, a.commune, a.pays), a.type,
             *(a.dimensions or (None, None, None)),
             a.masse if a.carats is None else round(a.carats * 0.2, 4), a.qualite, a.emplacement, a.notes),
        )
        for i, nom in enumerate(n for n in (a.espece or []) if n.strip()):
            con.execute(
                "INSERT INTO specimen_espece(specimen_id, espece_id, principale) VALUES (?,?,?)",
                (cur.lastrowid, espece_id(con, nom), int(i == 0)),
            )
        try:
            modifier_acquisition(con, numero, options_acquisition(a))
        except ValueError as e:
            con.rollback()
            sys.exit(str(e))
    print(f"Spécimen {numero} créé.")


def acquisition(a):
    with connexion() as con:
        try:
            champs = modifier_acquisition(con, a.numero, options_acquisition(a))
        except ValueError as e:
            sys.exit(str(e))
        s = specimen_par_numero(con, a.numero)
    print(f"{a.numero} ({len(champs)} champ(s) modifié(s)) : " + " · ".join(f"{k} = {s[k]}" for k in ACQUISITION.values() if s[k] is not None))


def ajouter_photo(con, numero, f, legende=None, eclairage=None, echelle=False):
    """Copie f dans photos/<numero>/ et l'enregistre. Renvoie (id, chemin) ou None si doublon."""
    sid = specimen_par_numero(con, numero)["id"]
    empreinte = hashlib.sha256(f.read_bytes()).hexdigest()
    if con.execute("SELECT 1 FROM photo WHERE sha256 = ?", (empreinte,)).fetchone():
        return None
    dossier = PHOTOS / numero
    dossier.mkdir(parents=True, exist_ok=True)
    with verrou_photos():       # deux envois simultanés calculeraient le même numéro et s'écraseraient
        # numéros déjà pris ici, dans l'archive de sauvegarde ou notés dans le compteur du dossier : un nom n'est
        # jamais réutilisé, même archive débranchée (l'archive garde sous ce nom une photo supprimée, qu'↶ Annuler
        # peut remettre)
        from sauvegarde import CIBLE
        compteur = dossier / ".dernier"
        pris = [p for d in (dossier, CIBLE / "photos" / numero) if d.is_dir() for p in d.iterdir()]
        n = max([int(m[1]) for p in pris if (m := re.search(r"_(\d+)(?:\.|$)", p.name))]
                + [int(compteur.read_text()) if compteur.is_file() and compteur.read_text().strip().isdigit() else 0]) + 1
        while True:
            cible = dossier / f"{numero}_{n:02d}{f.suffix.lower()}"
            try:
                with open(cible, "xb") as sortie, open(f, "rb") as entree:    # jamais d'écrasement
                    shutil.copyfileobj(entree, sortie)
                break
            except FileExistsError:
                n += 1
        shutil.copystat(f, cible)
        compteur.write_text(str(n))
    try:
        cur = con.execute(
            "INSERT INTO photo(specimen_id, chemin, sha256, legende, eclairage, echelle) VALUES (?,?,?,?,?,?)",
            (sid, cible.relative_to(PHOTOS).as_posix(), empreinte, legende, eclairage, int(echelle)),
        )
    except sqlite3.Error:       # pas de fichier sans ligne en base
        cible.unlink(missing_ok=True)
        raise
    from sauvegarde import archiver_photo       # import tardif : sauvegarde importe ce module
    try:
        archiver_photo(cible.relative_to(PHOTOS).as_posix())   # échec (sauvegarde inaccessible) : la sauvegarde horaire rattrape
    except OSError:
        pass
    return cur.lastrowid, cible.relative_to(PHOTOS).as_posix()


def photo(a):
    fichiers = list(map(Path, a.fichiers))
    if absents := [f for f in fichiers if not f.is_file()]:      # avant toute copie : un lot est tout ou rien
        sys.exit("Fichier introuvable : " + ", ".join(map(str, absents)))
    with connexion() as con:
        for f in fichiers:
            r = ajouter_photo(con, a.numero, f, a.legende, a.eclairage, a.echelle)
            print(f"Photo {r[0]} : photos/{r[1]}" if r else f"Déjà présente, ignorée : {f.name}")


def specimen_par_numero(con, numero):
    row = con.execute("SELECT * FROM specimen WHERE numero = ?", (numero,)).fetchone()
    if row is None:
        sys.exit(f"Spécimen inconnu : {numero}")
    return row


def enregistrer_reconnaissance(con, specimen_id, r, modele, origines_mindat=()):
    """Enregistre une reconnaissance (format de sortie de reconnaitre.py) :
    {"propositions": [{"espece", "variete", "confiance", "justification", "tests"}, ...],
     "localite_hypothese": {"nom", "pays", "justification"} | null, ...}
    origines_mindat : [{"nom", "pays", "latitude", "longitude", "mindat_loc_id", "critere"}, ...]
    Des propositions nouvelles remplacent celles encore en attente (qui passent en « rejetée ») ;
    une reconnaissance sans hypothèse ne touche à rien."""
    def remplacer(table):
        con.execute(f"UPDATE {table} SET statut = 'rejetée' WHERE specimen_id = ? AND statut = 'en attente'",
                    (specimen_id,))
    if r["propositions"]:
        remplacer("proposition_ia")
    for rang, p in enumerate(r["propositions"], 1):
        conf = p.get("confiance")
        con.execute(
            """INSERT INTO proposition_ia(specimen_id, rang, espece_nom, variete, confiance,
                   justification, tests_suggeres, modele) VALUES (?,?,?,?,?,?,?,?)""",
            (specimen_id, rang, p["espece"], p.get("variete"),
             None if conf is None else min(max(float(conf), 0.0), 1.0),
             p.get("justification"), p.get("tests"), modele),
        )
    origines = []
    h = r.get("localite_hypothese")
    if h and h.get("nom"):
        origines.append(("ia", {"nom": h["nom"], "pays": h.get("pays"), "critere": h.get("justification"),
                                "mindat_loc_id": h.get("mindat_loc_id")}))
    origines += [("mindat", o) for o in origines_mindat]
    if origines or r["propositions"]:      # origines tirées d'une ancienne espèce : caduques
        remplacer("origine_proposee")
    for rang, (source, o) in enumerate(origines, 1):
        con.execute(
            """INSERT INTO origine_proposee(specimen_id, rang, source, nom, pays, latitude, longitude,
                   mindat_loc_id, critere) VALUES (?,?,?,?,?,?,?,?,?)""",
            (specimen_id, rang, source, o["nom"], o.get("pays"), o.get("latitude"),
             o.get("longitude"), o.get("mindat_loc_id"), o.get("critere")),
        )


def proposer(a):
    """Enregistre une reconnaissance faite hors API (par ex. en session Claude Code), lue dans un JSON."""
    r = json.loads(Path(a.fichier).read_text(encoding="utf-8"))
    with connexion() as con:
        enregistrer_reconnaissance(con, specimen_par_numero(con, a.numero)["id"], r, a.modele)
    print(f"{len(r['propositions'])} proposition(s) enregistrée(s) pour {a.numero}.")


def definir_principale(con, specimen_id, nom, variete=None):
    """L'espèce nom devient l'espèce principale du spécimen (les autres passent associées)."""
    eid = espece_id(con, nom)
    con.execute("UPDATE specimen_espece SET principale = 0 WHERE specimen_id = ?", (specimen_id,))
    con.execute(
        """INSERT INTO specimen_espece(specimen_id, espece_id, principale, variete) VALUES (?,?,1,?)
           ON CONFLICT(specimen_id, espece_id) DO UPDATE SET principale = 1,
               variete = coalesce(excluded.variete, variete)""",
        (specimen_id, eid, variete),
    )


def valider_proposition(con, proposition_id):
    """Valide une proposition : l'espèce devient principale du spécimen, les autres
    propositions en attente du même spécimen sont rejetées."""
    p = con.execute("SELECT * FROM proposition_ia WHERE id = ?", (proposition_id,)).fetchone()
    if p is None:
        raise ValueError(f"Proposition inconnue : {proposition_id}")
    definir_principale(con, p["specimen_id"], p["espece_nom"], p["variete"])
    con.execute("UPDATE proposition_ia SET statut = 'validée' WHERE id = ?", (p["id"],))
    con.execute(
        "UPDATE proposition_ia SET statut = 'rejetée' WHERE specimen_id = ? AND id != ? AND statut = 'en attente'",
        (p["specimen_id"], p["id"]),
    )
    return p


def rejeter_proposition(con, proposition_id=None, numero=None):
    """Rejette une proposition en attente, ou toutes celles d'un spécimen (numero). Renvoie le nombre rejeté.
    Le journal des reconnaissances reste : --tous ne repaie pas une analyse des mêmes photos."""
    if numero is not None:
        sid = specimen_par_numero(con, numero)["id"]
        return con.execute("UPDATE proposition_ia SET statut = 'rejetée' WHERE specimen_id = ? AND statut = 'en attente'",
                           (sid,)).rowcount
    n = con.execute("UPDATE proposition_ia SET statut = 'rejetée' WHERE id = ? AND statut = 'en attente'",
                    (proposition_id,)).rowcount
    if not n:
        raise ValueError(f"Proposition inconnue ou déjà traitée : {proposition_id}")
    return n


def rejeter_origine_id(con, origine_id=None, numero=None):
    """Rejette une origine proposée en attente, ou toutes celles d'un spécimen (numero)."""
    if numero is not None:
        sid = specimen_par_numero(con, numero)["id"]
        return con.execute("UPDATE origine_proposee SET statut = 'rejetée' WHERE specimen_id = ? AND statut = 'en attente'",
                           (sid,)).rowcount
    n = con.execute("UPDATE origine_proposee SET statut = 'rejetée' WHERE id = ? AND statut = 'en attente'",
                    (origine_id,)).rowcount
    if not n:
        raise ValueError(f"Origine inconnue ou déjà traitée : {origine_id}")
    return n


def legende(a):
    with connexion() as con:
        try:
            modifier_legende(con, a.photo_id, a.texte)
        except ValueError as e:
            sys.exit(str(e))
    print(f"Photo {a.photo_id} : légende " + ("effacée." if not a.texte.strip() else "enregistrée."))


def souhait(a):
    with connexion() as con:
        try:
            if a.retirer:
                retirer_souhait(con, a.retirer)
                print(f"Souhait {a.retirer} retiré.")
            elif a.espece:
                sid = ajouter_souhait(con, a.espece, a.variete, a.priorite, a.budget, a.devise, a.notes)
                print(f"Souhait {sid} : {a.espece} (fiche à récupérer : python3 proprietes.py)")
        except ValueError as e:
            sys.exit(str(e))
        possedees = {r["espece_id"] for r in con.execute(
            "SELECT se.espece_id FROM specimen_espece se JOIN specimen s ON s.id = se.specimen_id "
            f"WHERE s.statut NOT IN ({','.join('?' * len(SORTIS))})", SORTIS)}
        for r in con.execute("""SELECT w.*, e.nom, e.classe_strunz FROM souhait w JOIN espece e ON e.id = w.espece_id
                                 ORDER BY w.priorite, e.nom"""):
            print(f"{r['id']:>3}  {'★' * (4 - r['priorite']):<3} {r['nom']}" + (f" ({r['variete']})" if r["variete"] else "")
                  + (f"  {r['classe_strunz']}" if r["classe_strunz"] else "")
                  + (f"  ≤ {r['budget']:g} {r['devise'] or ''}" if r["budget"] is not None else "")
                  + ("  — déjà en collection" if r["espece_id"] in possedees else ""))


def rejeter(a):
    with connexion() as con:
        try:
            n = (rejeter_origine_id if a.origine else rejeter_proposition)(con, a.id, a.numero)
        except ValueError as e:
            sys.exit(str(e))
    print(f"{n} {'origine(s)' if a.origine else 'proposition(s)'} rejetée(s).")


def valider(a):
    with connexion() as con:
        try:
            p = valider_proposition(con, a.proposition_id)
        except ValueError as e:
            sys.exit(str(e))
    print(f"{p['espece_nom']} validée comme espèce principale.")


def valider_origine(a):
    with connexion() as con:
        try:
            o = valider_origine_id(con, a.origine_id)
        except ValueError as e:
            sys.exit(str(e))
    print(f"Localité « {o['nom']} » attribuée au spécimen.")


# Champs de la fiche modifiables depuis l'interface (hors espèces, localité, achat)
CHAMPS_FICHE = {
    "type": str, "longueur_mm": positif, "largeur_mm": positif, "hauteur_mm": positif, "masse_g": positif, "masse_eau_g": positif,
    "qualite": int, "fluorescence": str, "radioactif": bool, "collecteur": str, "date_collecte": str,
    "ex_collection": str, "emplacement": str, "etiquette": bool, "notes": str,
    "statut": str, "date_sortie": str, "destinataire": str, "prix_sortie": positif, "notes_sortie": str,
    "valeur_estimee": positif,
}


def modifier_specimen(con, numero, d):
    """Applique une modification venue de l'interface. Clés reconnues :
    les CHAMPS_FICHE, les colonnes d'achat, "localite" {nom, commune, region, pays},
    "espece" + "variete" (principale), "associees" [noms]. Une clé absente n'est pas touchée ;
    une valeur vide efface. Lève ValueError (ou sqlite3.IntegrityError) si une valeur est invalide."""
    s = specimen_par_numero(con, numero)
    maj = {}
    for k, conv in CHAMPS_FICHE.items():
        if k not in d:
            continue
        v = d[k]
        if conv is bool:
            maj[k] = int(bool(v))
        elif v in (None, ""):
            maj[k] = None
        else:
            try:
                maj[k] = conv(str(v).replace(",", ".")) if conv is not str else str(v).strip()
            except ValueError:
                raise ValueError(f"valeur invalide pour {k} : {v}")
    if "statut" in maj:
        maj["statut"] = maj["statut"] or "en collection"
        if maj["statut"] not in STATUTS:
            raise ValueError(f"statut inconnu : {maj['statut']} ({', '.join(STATUTS)})")
    if "masse_g" in maj or "masse_eau_g" in maj:
        ma = maj.get("masse_g", s["masse_g"]); me = maj.get("masse_eau_g", s["masse_eau_g"])
        if ma is not None and me is not None and me >= ma:
            raise ValueError(f"la masse dans l'eau ({me} g) doit être inférieure à la masse dans l'air ({ma} g)")
    if maj:
        con.execute(f"UPDATE specimen SET {', '.join(f'{k} = ?' for k in maj)} WHERE id = ?",
                    (*maj.values(), s["id"]))

    if "localite" in d:
        l = {k: (v or "").strip() or None for k, v in (d["localite"] or {}).items()}
        lid = localite_id(con, l.get("nom"), l.get("commune"), l.get("pays"))
        if lid and "region" in l:          # une région vidée doit l'être vraiment
            con.execute("UPDATE localite SET region = ? WHERE id = ?", (l["region"], lid))
        con.execute("UPDATE specimen SET localite_id = ? WHERE id = ?", (lid, s["id"]))

    if "espece" in d:
        nom = (d.get("espece") or "").strip()
        if nom:
            definir_principale(con, s["id"], nom, (d.get("variete") or "").strip() or None)
            # Espèce choisie à la main : les propositions en attente sont tranchées (celle qui concorde est validée)
            for pr in con.execute("SELECT id, espece_nom FROM proposition_ia WHERE specimen_id = ? AND statut = 'en attente'",
                                  (s["id"],)).fetchall():
                ok = pr["espece_nom"].casefold() == nom.casefold()
                con.execute("UPDATE proposition_ia SET statut = ? WHERE id = ?", ("validée" if ok else "rejetée", pr["id"]))
            if "variete" in d:      # une variété effacée doit l'être vraiment
                con.execute("UPDATE specimen_espece SET variete = ? WHERE specimen_id = ? AND principale = 1",
                            ((d["variete"] or "").strip() or None, s["id"]))
        else:
            con.execute("DELETE FROM specimen_espece WHERE specimen_id = ? AND principale = 1", (s["id"],))
    if "associees" in d:
        noms = list(dict.fromkeys(n.strip() for n in d["associees"] if n and n.strip()))
        ids = [espece_id(con, n) for n in noms]
        con.execute(
            f"""DELETE FROM specimen_espece WHERE specimen_id = ? AND principale = 0
                AND espece_id NOT IN ({','.join('?' * len(ids)) or '-1'})""", (s["id"], *ids))   # NOT IN (NULL) n'effaçait rien
        for eid in ids:
            con.execute("INSERT OR IGNORE INTO specimen_espece(specimen_id, espece_id, principale) VALUES (?,?,0)",
                        (s["id"], eid))

    modifier_acquisition(con, numero, d)
    con.execute("UPDATE specimen SET modifie_le = datetime('now','localtime') WHERE id = ?", (s["id"],))


def photos_pour_ia(con, specimen_id):
    """Photos envoyées à la reconnaissance : les originales ; à défaut (originaux supprimés),
    les versions retouchées, que la requête signale comme telles (couleurs corrigées)."""
    photos = con.execute("SELECT * FROM photo WHERE specimen_id = ? ORDER BY retouche IS NOT NULL, id",
                         (specimen_id,)).fetchall()
    originales = [ph for ph in photos if ph["retouche"] is None]
    return originales or photos


def modifier_legende(con, photo_id, legende):
    """Légende d'une photo, originale ou retouchée ('' efface)."""
    legende = (legende or "").strip() or None
    if legende and len(legende) > 500:
        raise ValueError("légende trop longue (500 caractères au plus)")
    if con.execute("UPDATE photo SET legende = ? WHERE id = ?", (legende, photo_id)).rowcount == 0:
        raise ValueError(f"Photo inconnue : {photo_id}")


def choisir_principale(con, photo_id):
    """Fait de cette photo l'image du spécimen dans la galerie ; si elle l'est déjà, retire le choix
    (la galerie reprend alors la version retouchée, sinon la première photo). Renvoie le nouvel état."""
    ph = con.execute("SELECT specimen_id, principale FROM photo WHERE id = ?", (photo_id,)).fetchone()
    if ph is None:
        raise ValueError(f"Photo inconnue : {photo_id}")
    etat = not ph["principale"]
    con.execute("UPDATE photo SET principale = (id = ? AND ?) WHERE specimen_id = ?", (photo_id, etat, ph["specimen_id"]))
    return etat


def ajouter_souhait(con, nom, variete=None, priorite=None, budget=None, devise=None, notes=None):
    """Ajoute une espèce à la liste de souhaits (ou met à jour l'entrée existante). Renvoie son id."""
    donnee = priorite not in (None, "")         # absente : une entrée existante garde la sienne
    priorite = int(priorite) if donnee else 2
    if priorite not in (1, 2, 3):
        raise ValueError("priorité : 1 (forte), 2 ou 3")
    budget = float(budget) if budget not in (None, "") else None
    if budget is not None and not (0 <= budget < float("inf")):
        raise ValueError("budget : nombre positif attendu")
    eid = espece_id(con, nom)
    vals = ((variete or "").strip() or None, priorite, budget, (devise or "").strip().upper() or None,
            (notes or "").strip() or None)
    con.execute("""INSERT INTO souhait(espece_id, variete, priorite, budget, devise, notes) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(espece_id) DO UPDATE SET variete = coalesce(excluded.variete, variete),
                       priorite = CASE WHEN ? THEN excluded.priorite ELSE priorite END, budget = coalesce(excluded.budget, budget),
                       devise = coalesce(excluded.devise, devise), notes = coalesce(excluded.notes, notes)""", (eid, *vals, int(donnee)))
    return con.execute("SELECT id FROM souhait WHERE espece_id = ?", (eid,)).fetchone()["id"]


def retirer_souhait(con, souhait_id):
    if con.execute("DELETE FROM souhait WHERE id = ?", (souhait_id,)).rowcount == 0:
        raise ValueError(f"Souhait inconnu : {souhait_id}")


def supprimer_photo(con, photo_id):
    ph = con.execute("SELECT * FROM photo WHERE id = ?", (photo_id,)).fetchone()
    if ph is None:
        raise ValueError(f"Photo inconnue : {photo_id}")
    # Un original ne quitte la collection qu'une fois sa copie vérifiée dans l'archive de sauvegarde
    from sauvegarde import CIBLE, archiver_photo
    try:
        archivee = archiver_photo(ph["chemin"]) or not (PHOTOS / ph["chemin"]).is_file()
    except OSError:
        archivee = False
    if not archivee:            # original ou retouche : une image ne quitte jamais la collection sans copie
        raise ValueError(f"Suppression refusée : la photo {ph['chemin']} n'a pas pu être copiée dans l'archive "
                         f"({CIBLE}). Vérifier que le dossier de sauvegarde est accessible (disque branché, Dropbox ou iCloud actif).")
    con.execute("DELETE FROM photo WHERE id = ?", (photo_id,))
    (PHOTOS / ph["chemin"]).unlink(missing_ok=True)
    if ph["sha256"]:
        (PHOTOS / ".vignettes" / f"{ph['sha256']}.jpg").unlink(missing_ok=True)


def supprimer_specimen(con, numero):
    """Supprime le spécimen, ses photos (fichiers compris), propositions et comparables."""
    s = specimen_par_numero(con, numero)
    photos = con.execute("SELECT * FROM photo WHERE specimen_id = ?", (s["id"],)).fetchall()
    from sauvegarde import CIBLE, archiver_photo     # tous les originaux archivés avant d'effacer quoi que ce soit
    for ph in photos:
        if ph["retouche"] is None and (PHOTOS / ph["chemin"]).is_file() and not archiver_photo(ph["chemin"]):
            raise ValueError(f"Suppression refusée : l'original {ph['chemin']} n'a pas pu être copié dans "
                             f"l'archive ({CIBLE}). Vérifier que le dossier de sauvegarde est accessible (disque branché, Dropbox ou iCloud actif).")
    for ph in photos:
        supprimer_photo(con, ph["id"])
    con.execute("DELETE FROM specimen WHERE id = ?", (s["id"],))
    dossier = PHOTOS / numero
    if dossier.is_dir() and not any(dossier.iterdir()):
        dossier.rmdir()


def valider_origine_id(con, origine_id):
    """Valide une origine proposée : elle devient la localité du spécimen."""
    o = con.execute("SELECT * FROM origine_proposee WHERE id = ?", (origine_id,)).fetchone()
    if o is None:
        raise ValueError(f"Origine inconnue : {origine_id}")
    lid = localite_id(con, o["nom"], None, o["pays"])
    con.execute(
        """UPDATE localite SET latitude = coalesce(latitude, ?), longitude = coalesce(longitude, ?),
               mindat_loc_id = coalesce(mindat_loc_id, ?) WHERE id = ?""",
        (o["latitude"], o["longitude"], o["mindat_loc_id"], lid),
    )
    if o["latitude"] is not None and o["longitude"] is not None:
        # position OSM approchée (ou « introuvable ») : les coordonnées Mindat la remplacent, et le
        # géocodage (localites.py --tout) ne les touchera plus
        con.execute("""UPDATE localite SET latitude = ?, longitude = ?, coord_source = NULL
                       WHERE id = ? AND coord_source IS NOT NULL""", (o["latitude"], o["longitude"], lid))
    con.execute("UPDATE specimen SET localite_id = ? WHERE id = ?", (lid, o["specimen_id"]))
    con.execute("UPDATE origine_proposee SET statut = 'validée' WHERE id = ?", (o["id"],))
    con.execute(
        "UPDATE origine_proposee SET statut = 'rejetée' WHERE specimen_id = ? AND id != ? AND statut = 'en attente'",
        (o["specimen_id"], o["id"]),
    )
    return o


def sortie(a):
    """Statut d'un spécimen : vendu, échangé, donné, prêté, perdu, détruit, ou « en collection » (retour)."""
    d = {"statut": a.statut}
    for k, v in (("date_sortie", a.date), ("destinataire", a.a), ("prix_sortie", a.prix), ("notes_sortie", a.notes)):
        if v is not None:
            d[k] = v
    if a.date is None and a.statut != "en collection":
        d["date_sortie"] = date.today().isoformat()
    if a.statut == "en collection":         # retour : effacer la sortie
        d.update(date_sortie=None, destinataire=None, prix_sortie=None, notes_sortie=None)
    with connexion() as con:
        modifier_specimen(con, a.numero, d)
    print(f"{a.numero} : {a.statut}")


def a_identifier(_):
    with connexion() as con:
        rows = con.execute(
            """SELECT s.id, s.numero, count(ph.id) AS photos
                 FROM specimen s JOIN photo ph ON ph.specimen_id = s.id
                WHERE NOT EXISTS (SELECT 1 FROM specimen_espece se
                                   WHERE se.specimen_id = s.id AND se.principale = 1)
                  AND s.statut NOT IN ('vendu','échangé','donné','perdu','détruit')
                GROUP BY s.id ORDER BY s.numero"""
        ).fetchall()
        for r in rows:
            print(f"{r['numero']}  ({r['photos']} photo(s))")
            props = con.execute(
                "SELECT * FROM proposition_ia WHERE specimen_id = ? AND statut = 'en attente' ORDER BY id",
                (r["id"],),
            ).fetchall()
            for p in props:
                conf = "?" if p["confiance"] is None else f"{p['confiance']:.0%}"
                var = f" ({p['variete']})" if p["variete"] else ""
                print(f"   espèce  [{p['id']}] {p['espece_nom']}{var}  {conf}  — tests : {p['tests_suggeres'] or '—'}")
            for o in con.execute(
                "SELECT * FROM origine_proposee WHERE specimen_id = ? AND statut = 'en attente' ORDER BY rang",
                (r["id"],),
            ):
                print(f"   origine [{o['id']}] {o['nom']}, {o['pays'] or '?'}  ({o['source']} : {o['critere'] or ''})")
            if not props:
                print("   — aucune proposition")
    if not rows:
        print("Aucun spécimen photographié sans identification.")


def espece_et_localite(con, s):
    esp = con.execute(
        """SELECT e.nom FROM specimen_espece se JOIN espece e ON e.id = se.espece_id
            WHERE se.specimen_id = ? ORDER BY se.principale DESC LIMIT 1""", (s["id"],)
    ).fetchone()
    loc = con.execute("SELECT * FROM localite WHERE id = ?", (s["localite_id"],)).fetchone()
    return (esp["nom"] if esp else None), loc


def comparables_ajouter(a):
    """Enregistre des annonces relevées sur un site de vente (liste JSON : code, url, titre, localite,
    taille, prix, devise, statut 'en vente'|'vendu', encheres, fin) ; mise à jour si déjà vues."""
    annonces = json.loads(Path(a.fichier).read_text(encoding="utf-8"))
    with connexion() as con:
        sid = specimen_par_numero(con, a.numero)["id"]
        n = 0
        for x in annonces:
            if not x.get("code"):
                continue
            n += 1
            con.execute(
                """INSERT INTO comparable(specimen_id, site, code, url, titre, localite, taille, prix, devise,
                       statut, encheres, fin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(specimen_id, site, code) DO UPDATE SET prix = excluded.prix,
                       statut = excluded.statut, encheres = excluded.encheres, fin = excluded.fin,
                       vu_le = datetime('now','localtime')""",
                (sid, a.site, x["code"], x.get("url"), x.get("titre"), x.get("localite"), x.get("taille"),
                 x.get("prix"), x.get("devise"), x.get("statut"), x.get("encheres"), x.get("fin")),
            )
    print(f"{n} annonce(s) enregistrée(s) pour {a.numero}.")


def classe_taille(texte):
    """« Miniature (4.5-7 cm) » -> (45.0, 70.0) en mm ; None si illisible."""
    m = re.search(r"\(([\d.]+)\s*-\s*([\d.]+)\s*cm\)", texte or "")
    return (float(m[1]) * 10, float(m[2]) * 10) if m else None


def comparables(a):
    """Annonces relevées pour un spécimen, avec la fourchette des prix réalisés."""
    with connexion() as con:
        s = specimen_par_numero(con, a.numero)
        _, loc = espece_et_localite(con, s)
        rows = con.execute(
            "SELECT * FROM comparable WHERE specimen_id = ? ORDER BY statut DESC, prix", (s["id"],)
        ).fetchall()
    taille = max(filter(None, (s["longueur_mm"], s["largeur_mm"], s["hauteur_mm"])), default=None)

    def proximite(c):
        lieu = "même localité" if loc and loc["nom"].lower() in (c["localite"] or "").lower() else \
               "même pays" if loc and loc["pays"] and loc["pays"].lower() in (c["localite"] or "").lower() else "autre lieu"
        bornes = classe_taille(c["taille"])
        gabarit = "?" if not (taille and bornes) else "même taille" if bornes[0] <= taille <= bornes[1] else \
                  "plus petit" if taille > bornes[1] else "plus grand"
        return lieu, gabarit

    for c in rows:
        lieu, gabarit = proximite(c)
        print(f"{c['statut'] or '?':8} {c['devise'] or ''}{c['prix'] or '?':<7} {c['code']}  {c['taille'] or '?'}  "
              f"[{lieu}, {gabarit}]  {c['localite']}  {c['url']}")
    vendus = [c for c in rows if c["statut"] == "vendu" and c["prix"] is not None
              and proximite(c) == ("même localité", "même taille")]
    for dev in sorted({c["devise"] or "" for c in vendus}):
        p = sorted(c["prix"] for c in vendus if (c["devise"] or "") == dev)
        print(f"Prix réalisés, même localité et même taille : {len(p)} vente(s), "
              f"{dev}{p[0]:g} – {dev}{p[-1]:g}, médiane {dev}{statistics.median(p):g}")
    if not vendus:
        print("Aucune vente comparable (même localité et même taille) : pas de référence de prix.")


# --- Doublons ----------------------------------------------------------------
TOLERANCE = 0.15        # écart relatif admis sur la plus grande dimension ou la masse


def proches(x, y):
    return x is not None and y is not None and abs(x - y) <= TOLERANCE * max(x, y)


def doublons_possibles(con):
    """Spécimens qui pourraient être la même pièce saisie deux fois.
    Renvoie {id: [(numéro de l'autre, raison), ...]} ; une raison, jamais une certitude :
      - même adresse d'annonce, ou même référence d'achat chez le même vendeur ou au même lieu ;
      - même espèce principale et même localité, avec une taille ou une masse à ±15 %,
        ou, faute de mesures, la même date d'achat.
    Les photos identiques sont déjà refusées à l'ajout (empreinte sha256)."""
    rows = [dict(r) for r in con.execute(
        """SELECT s.id, s.numero, s.localite_id, s.longueur_mm, s.largeur_mm, s.hauteur_mm, s.masse_g,
                  s.url_annonce, s.ref_annonce, s.vendeur, s.lieu_achat, s.date_acquisition,
                  (SELECT se.espece_id FROM specimen_espece se
                    WHERE se.specimen_id = s.id AND se.principale = 1) AS espece_id
             FROM specimen s""")]
    groupes = {}
    for r in rows:
        r["taille"] = max(filter(None, (r["longueur_mm"], r["largeur_mm"], r["hauteur_mm"])), default=None)
        norm = lambda x: (x or "").strip().lower()
        if norm(r["url_annonce"]):
            groupes.setdefault(("annonce", norm(r["url_annonce"])), []).append(r)
        if norm(r["ref_annonce"]) and (norm(r["vendeur"]) or norm(r["lieu_achat"])):
            groupes.setdefault(("ref", norm(r["ref_annonce"]), norm(r["vendeur"]) or norm(r["lieu_achat"])), []).append(r)
        if r["espece_id"] and r["localite_id"]:
            groupes.setdefault(("piece", r["espece_id"], r["localite_id"]), []).append(r)
    resultat = {}
    for cle, membres in groupes.items():
        for i, x in enumerate(membres):
            for y in membres[i + 1:]:
                if cle[0] == "annonce":
                    raison = "même annonce"
                elif cle[0] == "ref":
                    raison = "même référence d'achat"
                elif proches(x["taille"], y["taille"]) or proches(x["masse_g"], y["masse_g"]):
                    raison = "même espèce, même localité, taille ou masse proche"
                elif (x["taille"] is None and x["masse_g"] is None) or (y["taille"] is None and y["masse_g"] is None):
                    if not (x["date_acquisition"] and x["date_acquisition"] == y["date_acquisition"]):
                        continue
                    raison = "même espèce, même localité, même date d'achat"
                else:
                    continue
                for a_, b_ in ((x, y), (y, x)):
                    liste = resultat.setdefault(a_["id"], [])
                    if all(n != b_["numero"] for n, _ in liste):
                        liste.append((b_["numero"], raison))
    return resultat


def especes_jumelles(con):
    """Espèces enregistrées sous deux noms (ex. « Baryte » et « Barite ») : même n° Mindat.
    Renvoie {id d'espèce: [noms des autres]}."""
    res = {}
    for r in con.execute("""SELECT a.id, b.nom FROM espece a JOIN espece b
                             ON a.mindat_id = b.mindat_id AND a.id != b.id ORDER BY b.nom"""):
        res.setdefault(r["id"], []).append(r["nom"])
    return res


def doublons(_):
    with connexion() as con:
        d = doublons_possibles(con)
        numeros = dict(con.execute("SELECT id, numero FROM specimen").fetchall())
        vus = set()
        for sid, liste in sorted(d.items(), key=lambda x: numeros[x[0]]):
            for autre, raison in liste:
                paire = tuple(sorted((numeros[sid], autre)))
                if paire not in vus:
                    vus.add(paire)
                    print(f"{paire[0]} ~ {paire[1]} : {raison}")
        jumelles = especes_jumelles(con)
        noms = dict(con.execute("SELECT id, nom FROM espece").fetchall())
        paires = {tuple(sorted((noms[i], n))) for i, l in jumelles.items() for n in l}
        for a_, b_ in sorted(paires):
            print(f"Espèce en double : « {a_} » et « {b_} » (même n° Mindat)")
        if not vus and not paires:
            print("Aucun doublon possible.")


def chercher(a):
    terme = f"%{a.terme}%"
    with connexion() as con:
        rows = con.execute(
            """SELECT * FROM inventaire WHERE numero LIKE ?1 OR espece_principale LIKE ?1
                  OR associees LIKE ?1 OR localite LIKE ?1 OR pays LIKE ?1 OR emplacement LIKE ?1
                  OR lieu_achat LIKE ?1 OR vendeur LIKE ?1 OR ref_annonce LIKE ?1""",
            (terme,),
        ).fetchall()
    for r in rows:
        print(" · ".join(f"{k}={r[k]}" for k in r.keys() if r[k] not in (None, "")))
    print(f"{len(rows)} résultat(s).")


def exporter(a):
    with connexion() as con:
        cur = con.execute("SELECT * FROM inventaire ORDER BY numero")
        with open(a.fichier, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["collection", *(d[0] for d in cur.description)])
            w.writerows([COLLECTION, *r] for r in cur)
    print(f"Inventaire exporté : {a.fichier}")


def arguments_acquisition(p):
    g = p.add_argument_group("acquisition")
    g.add_argument("--acquisition", help=" | ".join(MODES))
    g.add_argument("--canal", help=" | ".join(CANAUX))
    g.add_argument("--lieu", help="bourse, site ou boutique, ex. « Sainte-Marie-aux-Mines 2026 », « site de vente »")
    g.add_argument("--vendeur")
    g.add_argument("--date", help="AAAA-MM-JJ (ou AAAA-MM, AAAA)")
    g.add_argument("--prix", help="prix payé (sans les frais)")
    g.add_argument("--devise", help="EUR par défaut")
    g.add_argument("--frais", help="port, commission, douane")
    g.add_argument("--ref", help="n° de lot, d'annonce ou de facture")
    g.add_argument("--url", help="adresse de l'annonce")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(required=True)

    sp.add_parser("init").set_defaults(f=init)

    s = sp.add_parser("specimen", help="ajouter un spécimen")
    s.add_argument("--numero", help=f"défaut : prochain {PREFIXE}NNNN")
    s.add_argument("--espece", action="append", help="répétable ; la première est la principale")
    s.add_argument("--localite"); s.add_argument("--commune"); s.add_argument("--pays")
    s.add_argument("--type"); s.add_argument("--dimensions", nargs=3, type=positif, metavar=("L", "l", "h"))
    s.add_argument("--masse", type=positif, help="en grammes")
    s.add_argument("--carats", type=positif, help="alternative à --masse (1 ct = 0,2 g)")
    s.add_argument("--qualite", type=int)
    s.add_argument("--emplacement"); s.add_argument("--notes")
    arguments_acquisition(s)
    s.set_defaults(f=specimen)

    p = sp.add_parser("acquisition", help="renseigner ou corriger l'achat d'un spécimen ('' efface)")
    p.add_argument("numero"); arguments_acquisition(p); p.set_defaults(f=acquisition)

    p = sp.add_parser("photo", help="rattacher des photos à un spécimen")
    p.add_argument("numero"); p.add_argument("fichiers", nargs="+")
    p.add_argument("--legende"); p.add_argument("--eclairage"); p.add_argument("--echelle", action="store_true")
    p.set_defaults(f=photo)

    p = sp.add_parser("proposer", help="enregistrer une reconnaissance IA faite hors API (JSON)")
    p.add_argument("numero"); p.add_argument("fichier"); p.add_argument("--modele", required=True)
    p.set_defaults(f=proposer)

    p = sp.add_parser("valider", help="valider une espèce proposée")
    p.add_argument("proposition_id", type=int); p.set_defaults(f=valider)

    p = sp.add_parser("rejeter", help="rejeter une proposition IA (ou une origine avec --origine)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--id", type=int, help="n° de la proposition (ou de l'origine)")
    g.add_argument("--numero", help="toutes celles en attente pour ce spécimen")
    p.add_argument("--origine", action="store_true", help="origines proposées plutôt qu'espèces")
    p.set_defaults(f=rejeter)

    p = sp.add_parser("valider-origine", help="valider une localité proposée")
    p.add_argument("origine_id", type=int); p.set_defaults(f=valider_origine)

    sp.add_parser("a-identifier", help="photos de spécimens sans espèce validée").set_defaults(f=a_identifier)

    p = sp.add_parser("comparables-ajouter", help="enregistrer des annonces relevées (JSON)")
    p.add_argument("numero"); p.add_argument("fichier")
    p.add_argument("--site", required=True, help="site de vente d'où viennent les annonces")
    p.set_defaults(f=comparables_ajouter)
    p = sp.add_parser("comparables", help="annonces relevées et prix réalisés")
    p.add_argument("numero"); p.set_defaults(f=comparables)

    p = sp.add_parser("sortie", help="vente, échange, don, prêt, perte ; « en collection » pour un retour")
    p.add_argument("numero"); p.add_argument("statut", choices=STATUTS)
    p.add_argument("--date", help="AAAA-MM-JJ"); p.add_argument("--a", help="acheteur, partenaire, emprunteur")
    p.add_argument("--prix", help="prix de vente (devise de l'achat)"); p.add_argument("--notes")
    p.set_defaults(f=sortie)

    p = sp.add_parser("legende", help="légende d'une photo, même retouchée ('' efface)")
    p.add_argument("photo_id", type=int); p.add_argument("texte"); p.set_defaults(f=legende)

    p = sp.add_parser("souhait", help="liste de souhaits : sans argument, l'affiche")
    p.add_argument("espece", nargs="?"); p.add_argument("--variete")
    p.add_argument("--priorite", type=int, choices=[1, 2, 3], default=2, help="1 = forte")
    p.add_argument("--budget"); p.add_argument("--devise", default="EUR"); p.add_argument("--notes")
    p.add_argument("--retirer", type=int, metavar="ID")
    p.set_defaults(f=souhait)

    p = sp.add_parser("chercher"); p.add_argument("terme"); p.set_defaults(f=chercher)
    sp.add_parser("doublons", help="spécimens ou espèces peut-être saisis deux fois").set_defaults(f=doublons)
    p = sp.add_parser("exporter"); p.add_argument("fichier"); p.set_defaults(f=exporter)

    try:                    # commandes locales facultatives (module non publié)
        import local_commandes
        local_commandes.ajouter(sp)
    except ImportError:
        pass
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
