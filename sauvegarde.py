#!/usr/bin/env python3
"""Sauvegarde de la collection (bibliothèque standard seulement).

Dossier cible : variable d'environnement COLLECTION_SAUVEGARDE, sinon « sauvegarde » de reglages.json
(choisi par installer.py : Dropbox, iCloud, disque externe…), sinon ~/Documents/Mineralotheque_sauvegarde. Contenu :
  base/collection_AAAAMMJJ-HHMMSS.sqlite   copies cohérentes de la base (API de sauvegarde SQLite,
                                           sûre même pendant une écriture du serveur) ;
  photos/                                  miroir des photos (les vignettes, recalculables, sont omises) ;
  code/                                    les scripts et le schéma.
Une copie de la base n'est faite que si elle a changé depuis la précédente. On garde les
20 plus récentes et la dernière de chaque mois. Une photo supprimée de la collection reste dans
le miroir : la sauvegarde ne détruit jamais de photo. Le jeton (.jeton) n'est jamais copié.
Chaque photo est aussi copiée dès son ajout (archiver_photo), et un original n'est supprimé de la
collection qu'une fois sa copie vérifiée dans l'archive : tous les originaux y restent.

  python3 sauvegarde.py            # sauvegarde maintenant
  python3 sauvegarde.py --liste    # copies de la base présentes
serveur.py la lance au démarrage, puis toutes les heures si la base a changé.
"""
import argparse
import hashlib
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from mineraux import BASE, PHOTOS, RACINE, REGLAGES

CIBLE = Path(os.environ.get("COLLECTION_SAUVEGARDE") or REGLAGES.get("sauvegarde")
             or Path.home() / "Documents/Mineralotheque_sauvegarde").expanduser()
GARDER = 20
CODE = ["*.py", "*.js", "*.json", "*.md", "schema.sql", "outils/*.swift"]


def empreinte(f):
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for bloc in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def mettre_de_cote(dest):
    """Renomme dest en <nom>.remplacee-<date>[-k]<ext> sans jamais écraser un fichier déjà mis de côté
    (os.link échoue si le nom existe, contrairement à rename)."""
    k = 0
    while True:
        nom = f"{dest.stem}.remplacee-{time.strftime('%Y%m%d-%H%M%S')}{f'-{k}' if k else ''}{dest.suffix}"
        try:
            os.link(dest, dest.with_name(nom))
            break
        except FileExistsError:
            k += 1
    dest.unlink()


def copier_base(dossier, journal):
    """Copie cohérente de la base ; None si identique à la dernière copie."""
    dossier.mkdir(parents=True, exist_ok=True)
    tmp = dossier / f".en_cours-{os.getpid()}-{threading.get_ident()}.sqlite"   # propre à cet appel
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(BASE)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    copies = sorted(dossier.glob("collection_*.sqlite"))
    if copies and empreinte(copies[-1]) == empreinte(tmp):
        tmp.unlink()
        journal("base inchangée depuis " + copies[-1].name)
        return None
    final = dossier / f"collection_{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    while final.exists():                   # deux sauvegardes dans la même seconde : ne pas écraser
        time.sleep(1)
        final = dossier / f"collection_{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    tmp.rename(final)
    journal("base copiée : " + final.name)
    return final


def elaguer(dossier, journal):
    """Garde les GARDER copies les plus récentes et la dernière de chaque mois."""
    copies = sorted(dossier.glob("collection_*.sqlite"))
    garder = set(copies[-GARDER:])
    par_mois = {}
    for c in copies:
        par_mois[c.name[11:17]] = c          # AAAAMM ; tri croissant → la dernière du mois reste
    garder |= set(par_mois.values())
    for c in copies:
        if c not in garder:
            c.unlink()
            journal("ancienne copie retirée : " + c.name)


def miroir(source, cible, fichiers, garder_anciens=False):
    """Copie les fichiers nouveaux ou modifiés (taille ou date) ; ne supprime rien. garder_anciens : une
    version différente déjà présente sous le même nom est renommée, pas écrasée. Renvoie le nombre copié."""
    n = 0
    for f in fichiers:
        dest = cible / f.relative_to(source)
        st = f.stat()
        if dest.exists() and dest.stat().st_size == st.st_size and int(dest.stat().st_mtime) == int(st.st_mtime):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if garder_anciens and dest.is_file() and empreinte(dest) != empreinte(f):
            mettre_de_cote(dest)
        tmp = dest.with_name(f"{dest.name}.en_cours-{os.getpid()}-{threading.get_ident()}")
        shutil.copy2(f, tmp)
        tmp.replace(dest)                   # un arrêt en pleine copie ne laisse pas de fichier tronqué sous le vrai nom
        n += 1
    return n


def archiver_photo(chemin):
    """Copie tout de suite une photo (chemin relatif à photos/) dans l'archive, sans attendre
    la sauvegarde horaire. Renvoie True si l'archive contient la photo à l'identique."""
    src = PHOTOS / chemin
    if not CIBLE.parent.is_dir() or not src.is_file():
        return False
    dest = CIBLE / "photos" / chemin
    if not (dest.is_file() and dest.stat().st_size == src.stat().st_size and empreinte(dest) == empreinte(src)):
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():                  # autre photo sous ce nom : la garder à côté, ne jamais l'écraser
            mettre_de_cote(dest)
        tmp = dest.with_name(f"{dest.name}.en_cours-{os.getpid()}-{threading.get_ident()}")
        shutil.copy2(src, tmp)
        tmp.replace(dest)                   # jamais de fichier à moitié copié sous le vrai nom
    return empreinte(dest) == empreinte(src)


def sauvegarder(journal=print):
    """Sauvegarde complète. Renvoie False si le dossier de sauvegarde est inaccessible (rien n'est fait)."""
    if not CIBLE.parent.is_dir():
        journal(f"sauvegarde impossible : {CIBLE.parent} introuvable (disque débranché ? Dropbox ou iCloud absent ?)")
        return False
    t0 = time.time()
    copier_base(CIBLE / "base", journal)
    elaguer(CIBLE / "base", journal)
    photos = [f for f in PHOTOS.rglob("*") if f.is_file() and ".vignettes" not in f.parts and not f.name.startswith(".")]
    n = miroir(PHOTOS, CIBLE / "photos", photos, garder_anciens=True)
    code = [f for motif in CODE for f in RACINE.glob(motif)]
    m = miroir(RACINE, CIBLE / "code", code)
    journal(f"{n} photo(s) et {m} fichier(s) de code copiés, en {time.time() - t0:.1f} s → {CIBLE}")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--liste", action="store_true", help="lister les copies de la base")
    a = ap.parse_args()
    if a.liste:
        for c in sorted((CIBLE / "base").glob("collection_*.sqlite")):
            print(f"{c.name}  {c.stat().st_size // 1024} Ko")
        return
    if not sauvegarder():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
