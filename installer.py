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
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent
REGLAGES = RACINE / "reglages.json"
VENV = RACINE / ".venv"
DROPBOX = Path.home() / "Library/CloudStorage/Dropbox"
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
        return con.execute("SELECT count(*) FROM specimen WHERE numero NOT LIKE ?", (prefixe + "%",)).fetchone()[0]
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
    defaut_sauv = actuels.get("sauvegarde") or str(
        (DROPBOX if DROPBOX.is_dir() else Path.home() / "Documents") / "Collection_mineraux_sauvegarde")
    reglages = dict(actuels)
    reglages["collection"] = a.nom or demander("Nom de la collection (fiches, étiquettes)",
                                               actuels.get("collection", "Collection Prénom Nom (Pays)"), interactif=inter)
    reglages["prefixe"] = demander("Préfixe des numéros de catalogue", a.prefixe or actuels.get("prefixe", "MIN-"),
                                   valider_prefixe, interactif=inter and not a.prefixe)
    autres = numeros_existants(reglages["prefixe"])
    if autres and not oui(f"{autres} spécimen(s) gardent leur ancien numéro (pas de renumérotation). Continuer ?",
                          interactif=inter):
        sys.exit("Rien n'a été changé.")
    reglages["sauvegarde"] = str(Path(demander(
        "Dossier de sauvegarde (Dropbox, iCloud, disque externe…)", a.sauvegarde or defaut_sauv,
        valider_dossier, interactif=inter and not a.sauvegarde)).expanduser())
    REGLAGES.write_text(json.dumps(reglages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Réglages écrits dans {REGLAGES.name}.")

    python = Path(sys.executable)
    if not a.sans_venv and oui("Créer l'environnement Python (.venv) et installer anthropic et Pillow ?", interactif=inter):
        if not (VENV / "bin/python").is_file():
            subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(VENV / "bin/python"), "-m", "pip", "install", "-q", "-r", str(RACINE / "requirements.txt")],
                       check=True)
        python = VENV / "bin/python"
    subprocess.run([str(python), str(RACINE / "mineraux.py"), "init"], check=True)

    for service, usage in (("anthropic", "reconnaissance des pièces, cadrage des photos ; payante à l'usage"),
                           ("mindat", "fiches Mindat complètes ; gratuite, sur demande")):
        etat = subprocess.run([str(python), str(RACINE / "cles.py")], capture_output=True, text=True).stdout
        deja = any(l.startswith(service) and "absente" not in l for l in etat.splitlines())
        if inter and oui(f"{'Remplacer la' if deja else 'Saisir une'} clé API {service.capitalize()} ({usage}) ?",
                         defaut=not deja, interactif=inter):
            subprocess.run([str(python), str(RACINE / "cles.py"), service])     # la saisie ne s'affiche pas

    lancer = ".venv/bin/python" if python.parent.parent == VENV else "python3"
    print(f"""
Installation terminée.
  Lancer la galerie (Wi-Fi de la maison) : {lancer} serveur.py
  Sur ce Mac seulement :                  {lancer} serveur.py --hote 127.0.0.1
Clés API : bouton ⚙ Réglages de la galerie (sur le Mac), ou {lancer} cles.py anthropic
Changer un réglage plus tard : python3 installer.py""")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nInstallation interrompue.")
