#!/usr/bin/env python3
"""Clés API (Anthropic, Mindat) : saisies par l'utilisateur, gardées hors du dossier de la collection.

Ordre de lecture : variable d'environnement (ANTHROPIC_API_KEY, MINDAT_API_KEY), puis trousseau macOS
(service « collection-mineraux »), puis, hors macOS, ~/.config/collection-mineraux/cles.json (droits 600).
Une clé n'est jamais écrite dans le dossier de la collection : elle ne peut donc partir ni dans git
ni dans la sauvegarde. La valeur passe au trousseau par l'entrée standard, jamais en argument de commande.

  python3 cles.py                    # état des clés
  .venv/bin/python cles.py anthropic # saisir la clé Anthropic (vérifiée auprès de l'API avant d'être gardée)
  python3 cles.py mindat             # saisir la clé Mindat
  python3 cles.py anthropic --effacer
Dans la galerie : bouton ⚙ Réglages, depuis le Mac seulement.
"""
import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SERVICE = os.environ.get("COLLECTION_TROUSSEAU", "collection-mineraux")   # autre nom : essais
VARIABLES = {"anthropic": "ANTHROPIC_API_KEY", "mindat": "MINDAT_API_KEY"}
FORMATS = {"anthropic": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,300}"), "mindat": re.compile(r"[A-Za-z0-9]{16,128}")}
FICHIER = Path.home() / ".config" / SERVICE / "cles.json"
TROUSSEAU = sys.platform == "darwin" and shutil.which("security") is not None
_DEPUIS_ENVIRONNEMENT = {n for n, v in VARIABLES.items() if os.environ.get(v)}   # au lancement du programme


def _stockee(nom):
    if TROUSSEAU:
        r = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", nom, "-w"],
                           capture_output=True, text=True)
        return r.stdout.strip() or None if r.returncode == 0 else None
    try:
        return json.loads(FICHIER.read_text(encoding="utf-8")).get(nom)
    except (OSError, ValueError):
        return None


def source(nom):
    """« environnement », « trousseau » (ou « fichier ») ou None."""
    if nom in _DEPUIS_ENVIRONNEMENT:
        return "environnement"
    if _stockee(nom):
        return "trousseau" if TROUSSEAU else "fichier"
    return None


def lire(nom):
    return os.environ.get(VARIABLES[nom]) if nom in _DEPUIS_ENVIRONNEMENT else _stockee(nom)


def appliquer():
    """Met les clés enregistrées dans l'environnement du programme (le SDK Anthropic l'y lit)."""
    for nom, var in VARIABLES.items():
        if nom in _DEPUIS_ENVIRONNEMENT:
            continue
        cle = _stockee(nom)
        if cle:
            os.environ[var] = cle
        else:
            os.environ.pop(var, None)


def verifier_format(nom, cle):
    if not FORMATS[nom].fullmatch(cle or ""):
        attendu = "commence par sk-ant-" if nom == "anthropic" else "lettres et chiffres"
        raise ValueError(f"Clé {nom} mal formée ({attendu}) : vérifier le copier-coller.")


def modeles_accessibles(cle=None):
    """Identifiants des modèles que la clé peut appeler (liste gratuite de l'API). ValueError si la clé est refusée."""
    import anthropic
    try:
        return {m.id for m in anthropic.Anthropic(api_key=cle or lire("anthropic")).models.list(limit=1000)}
    except anthropic.AuthenticationError:
        raise ValueError("Clé refusée par Anthropic (révoquée ou erronée).") from None
    except anthropic.PermissionDeniedError:
        raise ValueError("Clé valide, mais sans droit de lister les modèles.") from None
    except anthropic.APIError as e:         # hors ligne, 429, 5xx : la clé n'est ni acceptée ni refusée
        raise ConnectionError(f"Anthropic injoignable ({type(e).__name__})") from None


def enregistrer(nom, cle, verifier=True):
    """Garde la clé (après vérification du format et, pour Anthropic, auprès de l'API). Renvoie un message."""
    cle = (cle or "").strip()
    verifier_format(nom, cle)
    message = "Clé enregistrée"
    if nom == "anthropic" and verifier:
        try:
            n = len(modeles_accessibles(cle))
            message += f" et acceptée par Anthropic ({n} modèles accessibles)"
        except ImportError:
            message += " (non vérifiée : SDK anthropic absent, lancer avec .venv/bin/python)"
        except ConnectionError as e:
            message += f" (non vérifiée : {e} ; elle le sera au prochain lancement du serveur)"
    if TROUSSEAU:
        r = subprocess.run(["security", "add-generic-password", "-U", "-s", SERVICE, "-a", nom,
                            "-l", f"Collection de minéraux — clé {nom}", "-w"],
                           input=f"{cle}\n{cle}\n", capture_output=True, text=True)
        if r.returncode != 0:
            raise OSError(f"Trousseau macOS : enregistrement impossible ({r.stderr.strip()})")
        message += " dans le trousseau macOS."
    else:
        FICHIER.parent.mkdir(parents=True, exist_ok=True)
        contenu = json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.is_file() else {}
        contenu[nom] = cle
        FICHIER.touch(mode=0o600)
        FICHIER.chmod(0o600)
        FICHIER.write_text(json.dumps(contenu), encoding="utf-8")
        message += f" dans {FICHIER} (lisible par vous seul)."
    appliquer()
    if nom in _DEPUIS_ENVIRONNEMENT:
        message += f" La variable {VARIABLES[nom]} reste prioritaire tant qu'elle est définie."
    return message


def effacer(nom):
    if TROUSSEAU:
        r = subprocess.run(["security", "delete-generic-password", "-s", SERVICE, "-a", nom],
                           capture_output=True, text=True)
        if r.returncode not in (0, 44):     # 44 : aucune clé enregistrée
            raise OSError(f"Trousseau macOS : effacement impossible ({r.stderr.strip()})")
    elif FICHIER.is_file():
        contenu = json.loads(FICHIER.read_text(encoding="utf-8"))
        contenu.pop(nom, None)
        FICHIER.write_text(json.dumps(contenu), encoding="utf-8")
    appliquer()
    return "Clé effacée." + (f" La variable {VARIABLES[nom]} reste définie." if nom in _DEPUIS_ENVIRONNEMENT else "")


def masque(nom):
    """Fin de la clé seulement, pour la reconnaître sans l'afficher."""
    cle = lire(nom)
    return f"…{cle[-4:]}" if cle else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("service", nargs="?", choices=list(VARIABLES))
    ap.add_argument("--effacer", action="store_true")
    a = ap.parse_args()
    if not a.service:
        for nom in VARIABLES:
            print(f"{nom:10} {source(nom) or 'absente'}" + (f" ({masque(nom)})" if lire(nom) else ""))
        return
    try:
        if a.effacer:
            print(effacer(a.service))
        else:
            print(enregistrer(a.service, getpass.getpass(f"Clé {a.service} (la saisie ne s'affiche pas) : ")))
    except (ValueError, OSError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
