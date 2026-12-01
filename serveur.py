#!/usr/bin/env python3
"""Sert la galerie sur le Mac et sur le réseau local, avec prise de photo depuis un téléphone.

  python3 serveur.py              # puis ouvrir l'adresse affichée (Mac, ou téléphone sur le même Wi-Fi)
  .venv/bin/python serveur.py     # idem, avec le bouton « Reconnaître (IA) » (clé Anthropic requise : ⚙ Réglages)

La page est régénérée depuis la base à chaque chargement. L'adresse contient un jeton :
sans lui, personne d'autre sur le Wi-Fi ne peut lire ni écrire. Le jeton est gardé dans
.jeton ; le supprimer en crée un nouveau (révoque les anciens liens). À n'utiliser que
sur un réseau de confiance (chez soi), pas sur un Wi-Fi public : la connexion est en HTTP.
Ctrl-C pour arrêter.
"""
import argparse
import json
import mimetypes
import os
import re
import secrets
import signal
import socket
import sqlite3
import subprocess
import tempfile
import threading
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from galerie import construire_page
from mineraux import (PHOTOS, RACINE, ajouter_photo, connexion, mettre_a_jour_schema, modifier_specimen, numero_suivant,
                      specimen_par_numero, supprimer_photo, supprimer_specimen, valider_origine_id,
                      valider_proposition, rejeter_proposition, rejeter_origine_id, modifier_legende, photos_pour_ia, choisir_principale,
                      ajouter_souhait, retirer_souhait)
from localites import geocoder
from proprietes import completer
from reconnaitre import MODELE_DEFAUT, MODELES, traiter
from sauvegarde import BASE, CIBLE, sauvegarder

try:                                    # présent seulement dans .venv
    import anthropic
except ImportError:
    anthropic = None

import cles

# Clés relues à chaque usage (trousseau compris) : une clé saisie dans ⚙ Réglages ou par « cles.py » dans un
# terminal vaut sans redémarrer le serveur, et une clé effacée cesse de servir
def cle_mindat():
    cles.appliquer()
    return os.environ.get("MINDAT_API_KEY")


def ia():
    cles.appliquer()
    return anthropic is not None and bool(os.environ.get("ANTHROPIC_API_KEY"))


ACCES_MODELES = {}      # nom court → True/False, d'après la liste des modèles de la clé (vérifiée en arrière-plan)
VERROU_MODELES = threading.Lock()


def verifier_modeles(journal=print):
    """Note quels modèles la clé Anthropic peut appeler ; le bouton d'un modèle inaccessible est masqué."""
    with VERROU_MODELES:        # deux vérifications (démarrage, nouvelle clé) : la dernière clé l'emporte
        ACCES_MODELES.clear()
        if not ia():
            return
        try:
            dispo = cles.modeles_accessibles()
        except Exception as e:      # réseau absent, clé refusée : on n'en déduit rien, les appels se replieront
            journal(f"modèles accessibles : vérification impossible ({e})")
            return
        ACCES_MODELES.update({nom: ident in dispo for nom, ident in MODELES.items()})
        manquants = [nom for nom, ok in ACCES_MODELES.items() if not ok]
        if manquants:
            journal("modèles inaccessibles avec cette clé : " + ", ".join(manquants) + " (repli automatique)")
EFFORT_IA = "high"
EN_COURS, VERROU = set(), threading.Lock()      # une seule reconnaissance à la fois par spécimen
VERROU_FICHES = threading.Lock()                # une seule recherche de fiches à la fois

FICHIER_JETON = RACINE / ".jeton"
TAILLE_MAX = 50 * 1024 * 1024
EXTENSIONS = {"image/jpeg": ".jpg", "image/heic": ".heic", "image/heif": ".heif",
              "image/png": ".png", "image/webp": ".webp"}


def jeton():
    # absent, vidé ou trop court (un jeton vide laisserait entrer le cookie « jeton= ») : nouveau jeton
    if not FICHIER_JETON.exists() or len(FICHIER_JETON.read_text().strip()) < 16:
        FICHIER_JETON.write_text(secrets.token_urlsafe(12))
        FICHIER_JETON.chmod(0o600)
    return FICHIER_JETON.read_text().strip()


JETON = jeton()


def egal(a, b):
    """Comparaison à temps constant ; en octets, car compare_digest refuse les chaînes non ASCII (TypeError)."""
    return secrets.compare_digest(a.encode(), b.encode())


class Gestionnaire(BaseHTTPRequestHandler):
    timeout = 30            # connexion muette (ou volontairement lente) : fermée au bout de 30 s, son thread libéré

    def log_request(self, code="-", size="-"):
        # le jeton de l'adresse (?t=…) ne doit pas finir dans un journal
        self.log_message('"%s" %s %s', re.sub(r"([?&]t=)[^&\s]+", r"\1…", self.requestline), str(code), str(size))

    def taille_corps(self, maximum):
        """Content-Length validé : 0 à maximum octets (une valeur négative ferait lire sans limite)."""
        try:
            taille = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise ValueError("Content-Length invalide") from None
        if not 0 <= taille <= maximum:
            raise ValueError("corps de requête trop gros")
        return taille

    def meme_origine(self):
        """Un POST venu d'une autre page (autre port du Mac, autre site) est refusé : Origin doit être cette adresse."""
        origine = self.headers.get("Origin")
        return origine is None or urllib.parse.urlsplit(origine).netloc == self.headers.get("Host")

    def repondre(self, code, corps, type_="text/plain; charset=utf-8", entetes=()):
        donnees = corps.encode() if isinstance(corps, str) else corps
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        for k, v in entetes:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(donnees)

    def autorise(self):
        biscuit = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return "jeton" in biscuit and egal(biscuit["jeton"].value, JETON)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        if q.get("t") and egal(q["t"][0], JETON):
            # Premier accès avec le jeton : on le pose en cookie et on le retire de l'adresse
            return self.repondre(303, "", entetes=[
                ("Set-Cookie", f"jeton={JETON}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict"),
                ("Location", url.path or "/")])
        if not self.autorise():
            return self.repondre(403, "Accès refusé : ouvrir l'adresse complète (avec ?t=…) affichée par serveur.py.")
        if url.path in ("/", "/galerie.html"):
            html, _ = construire_page(serveur=True, ia=ia(), modeles=ACCES_MODELES)
            return self.repondre(200, html, "text/html; charset=utf-8")
        if url.path.startswith("/photos/"):
            try:
                chemin = (RACINE / urllib.parse.unquote(url.path.lstrip("/"))).resolve()
            except ValueError:          # octet NUL dans l'adresse
                return self.repondre(404, "Introuvable.")
            if chemin.is_relative_to(PHOTOS.resolve()) and chemin.is_file():
                return self.repondre(200, chemin.read_bytes(),
                                     mimetypes.guess_type(chemin.name)[0] or "application/octet-stream")
        self.repondre(404, "Introuvable.")

    def do_POST(self):
        if not self.autorise() or not self.meme_origine():
            return self.repondre(403, "Accès refusé.")
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if url.path == "/api/photo":
                taille = int(self.headers.get("Content-Length", 0))
                if not 0 < taille <= TAILLE_MAX:
                    return self.repondre(413, "Photo absente ou trop lourde.")
                ext = EXTENSIONS.get(self.headers.get("Content-Type", "").split(";")[0].strip(), ".jpg")
                with tempfile.TemporaryDirectory() as tmp:
                    f = Path(tmp) / f"envoi{ext}"
                    f.write_bytes(self.rfile.read(taille))
                    with connexion() as con:
                        r = ajouter_photo(con, q["numero"], f, eclairage=q.get("eclairage"),
                                          echelle=q.get("echelle") == "1")
                self.log_message("photo %s -> %s", q["numero"], r and r[1])
                return self.repondre(200, json.dumps({"photo": r and r[1], "doublon": r is None}),
                                     "application/json")
            if url.path == "/api/modifier":
                taille = self.taille_corps(200_000)
                champs = json.loads(self.rfile.read(taille) or b"{}")
                if not isinstance(champs, dict):
                    raise ValueError("objet JSON attendu")
                with connexion() as con:
                    modifier_specimen(con, q["numero"], champs)
                self.fiches_en_arriere_plan()
                self.log_message("fiche %s modifiée", q["numero"])
                return self.repondre(200, "{}", "application/json")
            if url.path in ("/api/photo/legende", "/api/souhait"):
                taille = self.taille_corps(20_000)
                corps = json.loads(self.rfile.read(taille) or b"{}")
                if not isinstance(corps, dict):
                    raise ValueError("objet JSON attendu")
                with connexion() as con:
                    if url.path == "/api/photo/legende":
                        modifier_legende(con, int(q["id"]), corps.get("legende"))
                    else:
                        ajouter_souhait(con, corps["nom"], corps.get("variete"), corps.get("priorite"),
                                        corps.get("budget"), corps.get("devise"), corps.get("notes"))
                if url.path == "/api/souhait":       # fiche de l'espèce voulue : classe, groupe d'espace
                    self.fiches_en_arriere_plan()
                self.log_message("%s %s", url.path, q)
                return self.repondre(200, "{}", "application/json")
            actions = {
                "/api/souhait/retirer": lambda con: retirer_souhait(con, int(q["id"])),
                "/api/valider": lambda con: valider_proposition(con, int(q["id"])),
                "/api/valider-origine": lambda con: valider_origine_id(con, int(q["id"])),
                "/api/rejeter": lambda con: (rejeter_proposition(con, numero=q["numero"]) if "numero" in q
                                             else rejeter_proposition(con, int(q["id"]))),
                "/api/rejeter-origine": lambda con: (rejeter_origine_id(con, numero=q["numero"]) if "numero" in q
                                                     else rejeter_origine_id(con, int(q["id"]))),
                "/api/photo/supprimer": lambda con: supprimer_photo(con, int(q["id"])),
                "/api/photo/principale": lambda con: choisir_principale(con, int(q["id"])),
                "/api/specimen/supprimer": lambda con: supprimer_specimen(con, q["numero"]),
            }
            if url.path in actions:
                with connexion() as con:
                    actions[url.path](con)
                if url.path == "/api/valider-origine":      # nouvelle localité : la placer sur la carte
                    self.fiches_en_arriere_plan()
                self.log_message("%s %s", url.path, q)
                return self.repondre(200, "{}", "application/json")
            if url.path == "/api/photo/ameliorer":
                return self.amelioration(int(q["id"]))
            if url.path == "/api/photo/annuler":
                return self.amelioration(int(q["id"]), "annuler")
            if url.path == "/api/photo/recadrer":
                taille = self.taille_corps(2_000)
                corps = json.loads(self.rfile.read(taille) or b"{}")
                if not isinstance(corps, dict):
                    raise ValueError("objet JSON attendu")
                return self.amelioration(int(q["id"]), "recadrer", corps)
            if url.path == "/api/reglages":
                return self.repondre(200, json.dumps(self.etat_reglages()), "application/json")
            if url.path == "/api/cle":
                if not self.depuis_le_mac():
                    return self.repondre(403, "Les clés ne se saisissent que sur le Mac lui-même, à l'adresse "
                                              "http://127.0.0.1 : sur le Wi-Fi, la connexion n'est pas chiffrée.")
                service = q.get("service")
                if service not in cles.VARIABLES:
                    return self.repondre(400, f"Service inconnu : {service}")
                taille = self.taille_corps(2_000)
                corps = json.loads(self.rfile.read(taille) or b"{}")
                if not isinstance(corps, dict):
                    raise ValueError("objet JSON attendu")
                try:
                    message = cles.effacer(service) if corps.get("effacer") else cles.enregistrer(service, corps.get("cle"))
                except (ValueError, OSError) as e:
                    return self.repondre(400, str(e))
                if service == "anthropic":
                    verifier_modeles(lambda m: self.log_message("%s", m))
                else:
                    self.fiches_en_arriere_plan()
                self.log_message("clé %s : %s", service, "effacée" if corps.get("effacer") else "enregistrée")
                return self.repondre(200, json.dumps({"message": message, **self.etat_reglages()}), "application/json")
            if url.path == "/api/reconnaitre":
                modele = q.get("modele", MODELE_DEFAUT)
                if modele not in MODELES:
                    return self.repondre(400, f"Modèle inconnu : {modele}")
                return self.reconnaissance(q["numero"], modele)
            if url.path == "/api/specimen":
                with connexion() as con:
                    numero = numero_suivant(con)
                    con.execute("INSERT INTO specimen(numero) VALUES (?)", (numero,))
                self.log_message("spécimen %s créé", numero)
                return self.repondre(200, json.dumps({"numero": numero}), "application/json")
        except SystemExit as e:          # specimen_par_numero : spécimen inconnu
            return self.repondre(400, str(e))
        except KeyError as e:
            return self.repondre(400, f"Paramètre manquant : {e}")
        except ValueError as e:          # valeur invalide, identifiant inconnu, JSON illisible
            return self.repondre(400, str(e))
        except sqlite3.IntegrityError as e:     # contrainte du schéma (qualité hors 1-5, type inconnu…)
            return self.repondre(400, f"Valeur refusée par la base : {e}")
        except Exception as e:          # disque plein, base verrouillée par la ligne de commande… : répondre quand même
            self.log_message("%s : échec %s: %s", url.path, type(e).__name__, e)
            return self.repondre(500, f"Échec — {type(e).__name__}: {e}")
        self.repondre(404, "Introuvable.")


    def depuis_le_mac(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def etat_reglages(self):
        """État des clés (jamais leur valeur : la fin seulement) et des modèles, pour ⚙ Réglages."""
        return {"local": self.depuis_le_mac(), "sdk": anthropic is not None, "trousseau": cles.TROUSSEAU,
                "cles": {n: {"source": cles.source(n), "fin": cles.masque(n)} for n in cles.VARIABLES},
                "modeles": {nom: {"id": ident, "accessible": ACCES_MODELES.get(nom)} for nom, ident in MODELES.items()}}

    def fiches_en_arriere_plan(self):
        """Fiche gemmologique des espèces nouvellement saisies (Mindat, sinon Wikidata), sans faire
        attendre l'enregistrement : elle apparaît au prochain affichage de la page."""
        def tache():
            with VERROU_FICHES:
                with connexion() as con:
                    completer(con, cle_mindat(), journal=lambda m: self.log_message("fiche : %s", m))
                with connexion() as con:        # localités nouvelles : position pour la carte
                    geocoder(con, journal=lambda m: self.log_message("carte : %s", m))
        threading.Thread(target=tache, daemon=True).start()

    def amelioration(self, photo_id, mode="ameliorer", corps=None):
        """Version recadrée et corrigée d'une photo (l'original reste) ; sans clé API, correction seule.
        mode « recadrer » : cadre tracé à la main (corps : x0, y0, x1, y1, noir) ; « annuler » : version précédente."""
        try:
            from ameliorer import ameliorer_photo, annuler_retouche, recadrer_photo   # Pillow : présent dans .venv
        except ImportError as e:
            return self.repondre(400, f"Amélioration indisponible ({e}) : lancer « .venv/bin/python serveur.py ».")
        cle = ("photo", photo_id)
        with VERROU:
            if cle in EN_COURS:
                return self.repondre(409, "Amélioration déjà en cours pour cette photo.")
            EN_COURS.add(cle)
        reponse = None
        try:
            with connexion() as con:
                journal = lambda m: self.log_message("amélioration : %s", m)
                if mode == "annuler":
                    r = annuler_retouche(con, photo_id, journal=journal)
                elif mode == "recadrer":
                    r = recadrer_photo(con, photo_id, [corps["x0"], corps["y0"], corps["x1"], corps["y1"]],
                                       noir=bool(corps.get("noir", True)), journal=journal)
                else:
                    r = ameliorer_photo(con, photo_id, anthropic.Anthropic() if ia() else None, journal=journal)
            reponse = (200, json.dumps({"photo": r and r[1], "operations": r and r[2]}), "application/json")
        except (ValueError, OSError) as e:
            reponse = (400, str(e))
        except KeyError as e:
            reponse = (400, f"Paramètre manquant : {e}")
        except Exception as e:
            self.log_message("amélioration %s : échec %s", photo_id, e)
            reponse = (502, f"Échec de l'amélioration — {type(e).__name__}: {e}")
        finally:
            with VERROU:                # levé avant la réponse : un nouvel appui immédiat n'a pas de 409
                EN_COURS.discard(cle)
        return self.repondre(*reponse)

    def reconnaissance(self, numero, modele=MODELE_DEFAUT):
        if not ia():
            return self.repondre(400, "Reconnaissance indisponible : " + ("ajouter une clé Anthropic dans ⚙ Réglages (sur le Mac)."
                                      if anthropic else "lancer « .venv/bin/python serveur.py »."))
        with VERROU:
            if numero in EN_COURS:
                return self.repondre(409, "Reconnaissance déjà en cours pour ce spécimen.")
            EN_COURS.add(numero)
        echec = None            # la réponse d'échec part après la levée du verrou (sinon un nouvel appui immédiat reçoit 409)
        try:
            with connexion() as con, tempfile.TemporaryDirectory() as tmp:
                s = specimen_par_numero(con, numero)
                photos = photos_pour_ia(con, s["id"])
                if not photos:
                    echec = (400, "Aucune photo : en prendre une d'abord.")
                else:
                    try:
                        r, origines, usage, avertissement = traiter(anthropic.Anthropic(), con, s, photos,
                                                                    EFFORT_IA, cle_mindat(), tmp, modele)
                    except Exception as e:
                        self.log_message("reconnaissance %s : échec %s", numero, e)
                        echec = (502, f"Échec de la reconnaissance — {type(e).__name__}: {e}")
        finally:
            with VERROU:
                EN_COURS.discard(numero)
        if echec:
            return self.repondre(*echec)
        self.log_message("reconnaissance %s : %d hypothèse(s), %d origine(s), %d + %d jetons", numero,
                         len(r["propositions"]), len(origines), usage.input_tokens, usage.output_tokens)
        return self.repondre(200, json.dumps({"propositions": len(r["propositions"]), "origines": len(origines),
                                              "remarques": r.get("remarques"), "avertissement": avertissement},
                                             ensure_ascii=False), "application/json")


def adresse_locale():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))         # aucune donnée envoyée : sert à choisir l'interface
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--hote", default="0.0.0.0", help="127.0.0.1 pour n'ouvrir qu'au Mac lui-même")
    a = ap.parse_args()
    mettre_a_jour_schema()
    # macOS laisse deux serveurs partager un port (127.0.0.1 et 0.0.0.0) : l'adresse 127.0.0.1 irait alors à l'autre
    try:
        socket.create_connection(("127.0.0.1", a.port), timeout=0.5).close()
        occupe = True
    except OSError:
        occupe = False
    try:
        if occupe:
            raise OSError
        serveur = ThreadingHTTPServer((a.hote, a.port), Gestionnaire)
    except OSError:
        raise SystemExit(f"Port {a.port} déjà utilisé (une autre collection ou un autre programme y répond). "
                         f"Relancer avec --port {a.port + 1}, ou arrêter l'autre serveur (Ctrl-C dans sa fenêtre).")
    nom = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip()
    if a.hote in ("127.0.0.1", "localhost"):     # écoute réservée au Mac : les adresses Wi-Fi ne répondraient pas
        print("Galerie servie, sur ce Mac seulement. Ouvrir :")
        print(f"  http://127.0.0.1:{a.port}/?t={JETON}")
    else:
        print("Galerie servie. Sur ce Mac :")
        print(f"  http://127.0.0.1:{a.port}/?t={JETON}")
        print("Sur un téléphone ou une tablette (même Wi-Fi) :")
        print(f"  http://{adresse_locale()}:{a.port}/?t={JETON}")
        if nom:
            print(f"  http://{nom}.local:{a.port}/?t={JETON}")
    print("Reconnaissance IA : " + ("active" if ia() else
          "inactive (" + ("SDK anthropic absent : lancer avec .venv/bin/python" if anthropic is None
                          else "clé Anthropic absente : ⚙ Réglages ou python3 cles.py anthropic") + ")"))
    print("Fiches gemmologiques : " + ("Mindat" if cle_mindat() else "Wikidata, sans optique (clé Mindat absente)"))
    threading.Thread(target=verifier_modeles, daemon=True).start()
    print(f"Sauvegarde : {CIBLE} (au démarrage, chaque heure si la base change, et à l'arrêt)")
    print("Ctrl-C pour arrêter.", flush=True)
    arret = threading.Event()
    periodique = threading.Thread(target=sauvegardes_periodiques, args=(arret,), daemon=True)
    periodique.start()

    def interrompre(*_):            # fenêtre du Terminal fermée, kill : même arrêt propre que Ctrl-C
        raise KeyboardInterrupt
    signal.signal(signal.SIGHUP, interrompre)
    signal.signal(signal.SIGTERM, interrompre)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        arret.set()
        periodique.join()           # une sauvegarde horaire en cours se termine avant la sauvegarde finale
        print("Sauvegarde finale…", flush=True)
        try:
            sauvegarder(journal=lambda m: print(f"[sauvegarde] {m}", flush=True))
        except Exception as e:
            print(f"[sauvegarde] échec : {type(e).__name__}: {e}", flush=True)


def sauvegardes_periodiques(arret):
    """Sauvegarde au démarrage, puis toutes les heures si la base a changé."""
    derniere = None
    while True:
        modif = max((f.stat().st_mtime for f in (BASE, BASE.with_name(BASE.name + "-wal")) if f.exists()), default=0)
        if modif != derniere:
            try:
                if sauvegarder(journal=lambda m: print(f"[sauvegarde] {m}", flush=True)):
                    derniere = modif        # dossier absent : réessayer à l'heure suivante
            except Exception as e:          # nuage plein, disque débranché… : le serveur continue
                print(f"[sauvegarde] échec : {type(e).__name__}: {e}", flush=True)
        if arret.wait(3600):
            return


if __name__ == "__main__":
    main()
