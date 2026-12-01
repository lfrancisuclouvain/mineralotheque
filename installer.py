#!/usr/bin/env python3
"""Installation et réglages de la collection (bibliothèque standard seulement).

  python3 installer.py                 # questions, puis environnement Python, base et réglages
  python3 installer.py --sans-venv     # sans créer .venv (gestion et galerie seulement, sans IA ni retouche)

Pose trois questions, en proposant les valeurs actuelles s'il y en a :
  - le nom de la collection (porté par les fiches, les étiquettes et les exports) ;
  - le préfixe des numéros de catalogue (MIN- → MIN-0001) ;
  - le dossier de sauvegarde (copies de la base, archive des photos originales).
Les réponses vont dans reglages.json (non publié). Relancer le script pour changer un réglage :
la base et les photos sont conservées. Propose enfin de saisir les clés API (Anthropic, Mindat) :
elles vont dans le trousseau macOS, jamais dans le dossier de la collection (voir cles.py).
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent
REGLAGES = RACINE / "reglages.json"
VENV = RACINE / ".venv"
NOM_SAUVEGARDE = "Mineralotheque_sauvegarde"
SAUVEGARDE_DEFAUT = Path.home() / "Documents" / NOM_SAUVEGARDE   # local : rien ne part dans un nuage sans choix explicite


def emplacements_possibles():
    """Dossiers de sauvegarde présents sur ce Mac, proposés comme exemples (jamais choisis d'office)."""
    maison = Path.home()
    candidats = [("Dropbox", maison / "Library/CloudStorage/Dropbox"),
                 ("iCloud Drive", maison / "Library/Mobile Documents/com~apple~CloudDocs")]
    # disques externes : volumes montés où l'on peut écrire (le disque système et ses volumes cachés sont exclus)
    systeme = {"Macintosh HD", "Recovery", "Preboot", "VM", "Update", "Data"}
    candidats += [(f"disque {v.name}", v) for v in sorted(Path("/Volumes").glob("*"))
                  if v.is_dir() and not v.is_symlink() and v.name not in systeme and os.access(v, os.W_OK)]
    # autres nuages synchronisés par macOS (OneDrive, Google Drive…), sauf leurs dossiers temporaires
    candidats += [(d.name.split("-")[0], d) for d in sorted((maison / "Library/CloudStorage").glob("*"))
                  if d.is_dir() and not d.name.startswith("Dropbox") and "Temp" not in d.name]
    return [(nom, d / NOM_SAUVEGARDE) for nom, d in candidats if d.is_dir()]
PREFIXE_VALIDE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,9}")   # pas de % ni de _ (motifs LIKE de SQLite)


def demander(question, defaut, valider=None, interactif=True):
    """Pose la question (Entrée garde la valeur proposée) jusqu'à une réponse valide."""
    while True:
        rep = input(f"{question} [{defaut}] : ").strip() if interactif else ""
        rep = rep or defaut
        erreur = valider(rep) if valider else None
        if not erreur:
            return rep
        if not interactif:
            sys.exit(f"Réglage refusé ({rep}) : {erreur}")
        print("  " + erreur)


def oui(question, defaut=True, interactif=True):
    if not interactif:
        return defaut
    rep = input(f"{question} [{'O/n' if defaut else 'o/N'}] : ").strip().lower()
    return defaut if not rep else rep.startswith("o") or rep.startswith("y")


def valider_prefixe(p):
    if not PREFIXE_VALIDE.fullmatch(p):
        return "lettres, chiffres et tirets seulement, 10 caractères au plus (ex. MIN-, ABC-)"


def valider_dossier(d):
    chemin = Path(d).expanduser()
    if not chemin.is_absolute():
        return "donner un chemin complet (ex. ~/Documents/Collection_sauvegarde)"
    if chemin.resolve().is_relative_to(RACINE):
        return "la sauvegarde doit être hors du dossier de la collection"
    try:
        chemin.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return f"dossier impossible à créer ({e.strerror})"


def numeros_existants(prefixe):
    """Spécimens déjà numérotés avec un autre préfixe que celui choisi (changer ne renumérote pas)."""
    base = RACINE / "collection.sqlite"
    if not base.is_file():
        return 0
    import sqlite3
    con = sqlite3.connect(base)
    try:
        return con.execute("SELECT count(*) FROM specimen WHERE substr(numero, 1, ?) != ?", (len(prefixe), prefixe)).fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nom", help="nom de la collection (sans question)")
    ap.add_argument("--prefixe", help="préfixe des numéros (sans question)")
    ap.add_argument("--sauvegarde", help="dossier de sauvegarde (sans question)")
    ap.add_argument("--sans-venv", action="store_true", help="ne pas créer .venv ni installer anthropic et Pillow")
    ap.add_argument("--oui", action="store_true", help="aucune question : valeurs données ou proposées")
    a = ap.parse_args()
    if sys.version_info < (3, 10):
        sys.exit(f"Python 3.10 ou plus récent requis (ici {sys.version.split()[0]}).")
    inter = not a.oui and sys.stdin.isatty()

    actuels = json.loads(REGLAGES.read_text(encoding="utf-8")) if REGLAGES.is_file() else {}
    print("Réglages de la collection" + (" (valeurs actuelles entre crochets ; Entrée pour les garder)" if actuels else ""))
    defaut_sauv = actuels.get("sauvegarde") or str(SAUVEGARDE_DEFAUT)
    reglages = dict(actuels)
    reglages["collection"] = a.nom or demander("Nom de la collection (fiches, étiquettes)",
                                               actuels.get("collection", "Collection Prénom Nom (Pays)"), interactif=inter)
    reglages["prefixe"] = demander("Préfixe des numéros de catalogue", a.prefixe or actuels.get("prefixe", "MIN-"),
                                   valider_prefixe, interactif=inter and not a.prefixe)
    autres = numeros_existants(reglages["prefixe"])
    if autres and not oui(f"{autres} spécimen(s) gardent leur ancien numéro (pas de renumérotation). Continuer ?",
                          interactif=inter):
        sys.exit("Rien n'a été changé.")
    if inter and not a.sauvegarde:
        print("Sauvegarde : copies de la base et des photos originales. Un dossier sur ce disque ne protège pas "
              "d'une panne du Mac ; un nuage ou un disque externe, si.")
        for nom, chemin in emplacements_possibles():
            print(f"  {nom:14} {chemin}")
    reglages["sauvegarde"] = str(Path(demander(
        "Dossier de sauvegarde (copier un chemin ci-dessus, ou Entrée)", a.sauvegarde or defaut_sauv,
        valider_dossier, interactif=inter and not a.sauvegarde)).expanduser())
    REGLAGES.write_text(json.dumps(reglages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Réglages écrits dans {REGLAGES.name}.")

    python = Path(sys.executable)
    if not a.sans_venv and oui("Créer l'environnement Python (.venv) et installer anthropic et Pillow ?", interactif=inter):
        if not (VENV / "bin/python").is_file():     # absent, ou lien cassé (Python d'origine désinstallé)
            subprocess.run([sys.executable, "-m", "venv", "--clear", str(VENV)], check=True)
        subprocess.run([str(VENV / "bin/python"), "-m", "pip", "install", "-q", "-r", str(RACINE / "requirements.txt")],
                       check=True)
        python = VENV / "bin/python"
    subprocess.run([str(python), str(RACINE / "mineraux.py"), "init"], check=True)

    for service, usage in (("anthropic", "reconnaissance des pièces, cadrage des photos ; payante à l'usage"),
                           ("mindat", "fiches Mindat complètes ; gratuite, sur demande")):
        etat = subprocess.run([str(python), str(RACINE / "cles.py")], capture_output=True, text=True).stdout
        ligne = next((l.split(None, 1)[1] for l in etat.splitlines() if l.split(None, 1)[:1] == [service]), "absente")
        source, _, fin = ligne.partition(" ")       # « environnement (…wAAA) », « trousseau (…1234) », « absente »
        nom = service.capitalize()
        if source == "environnement":
            # la variable l'emporte sur le trousseau : une clé saisie ici ne servirait pas
            print(f"Clé {nom} : fournie par la variable {'ANTHROPIC_API_KEY' if service == 'anthropic' else 'MINDAT_API_KEY'} "
                  f"de votre shell {fin}. Rien à saisir.")
            continue
        question = (f"Une clé {nom} est déjà dans le trousseau {fin}, commune à toutes les installations de ce Mac. "
                    f"La remplacer ?" if source in ("trousseau", "fichier")
                    else f"Saisir une clé API {nom} ({usage}) ?")
        if inter and oui(question, defaut=source == "absente", interactif=inter):
            subprocess.run([str(python), str(RACINE / "cles.py"), service])     # la saisie ne s'affiche pas

    lancer = ".venv/bin/python" if python.parent.parent == VENV else "python3"
    print(f"""
Installation terminée.
  Lancer la galerie (Wi-Fi de confiance) : {lancer} serveur.py
  Sur ce Mac seulement :                  {lancer} serveur.py --hote 127.0.0.1
Clés API : bouton ⚙ Réglages de la galerie (sur le Mac), ou {lancer} cles.py anthropic
Changer un réglage plus tard : python3 installer.py""")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nInstallation interrompue.")
