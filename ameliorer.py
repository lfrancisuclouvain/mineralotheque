#!/usr/bin/env python3
"""Amélioration d'une photo : recadrage sur la pièce et correction de base. L'original est gardé.

Le recadrage demande à Claude (Sonnet, effort bas, ≈ 1 ct par photo) le cadre englobant du
spécimen entier, matrice comprise, et aussi de l'échelle quand la photo est marquée « échelle
visible » ; la découpe et la correction se font sur place avec Pillow. Sans clé API, seule la
correction est faite. La correction n'invente rien :
  - balance des blancs : seulement si le fond (hors cadre, ou bord de l'image) est presque neutre,
    gain par canal limité à ±10 % ; un fond coloré n'est pas touché ;
  - niveaux : étirement à 0,5 % des deux côtés, teinte conservée (pas de virage de couleur).
Carte grise 18 % posée à côté de la pièce : Claude la repère dans le même appel et les couleurs sont
étalonnées sur elle (gain par canal en lumière linéaire, dominante et exposition mesurées), à la
place des deux corrections ci-dessus ; la carte reste hors du cadre.
Le résultat est une nouvelle photo, marquée « retouchée » (photo.retouche, photo.source_id),
envoyée à la reconnaissance seulement si le spécimen n'a plus d'original (la requête le signale),
et qui remplace une version améliorée précédente.
Fond noir (fini studio) : le sujet est détouré par macOS (Vision, sur le Mac, sans réseau, sans coût)
et posé sur un noir pur ; ses pixels ne sont pas modifiés, seul le fond est remplacé.
Un support (socle, pince) touchant la pièce peut être gardé comme partie du sujet.

  .venv/bin/python ameliorer.py MIN-0003            # toutes les photos originales du spécimen
  .venv/bin/python ameliorer.py --photo 12         # une photo
  .venv/bin/python ameliorer.py MIN-0003 --sans-ia  # correction seule
  .venv/bin/python ameliorer.py --retouchees       # fond noir pour les photos déjà retouchées
"""
import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from mineraux import PHOTOS, ajouter_photo, connexion, mettre_a_jour_schema, specimen_par_numero, supprimer_photo
from reconnaitre import COTE_MAX_PX, creer_message

MODELE_CADRE = "sonnet"
OUTILS = Path(__file__).resolve().parent / "outils"
DETOURER = OUTILS / "detourer"          # compilé depuis detourer.swift au premier usage
MARGE = 0.05            # marge autour du cadre, en fraction de sa taille
DEJA_CADREE = 0.85      # cadre couvrant plus de 85 % de l'image : pas de recadrage
GAIN_MAX = 0.10         # balance des blancs : ±10 % par canal au plus
NEUTRE_MAX = 1.25       # fond jugé neutre si canal max / canal min < 1,25

FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "specimen_visible": {"type": "boolean"},
            "x0": {"type": "integer"}, "y0": {"type": "integer"},
            "x1": {"type": "integer"}, "y1": {"type": "integer"},
            "remarque": {"type": "string"},
            "carte_grise": {
                "type": ["object", "null"],
                "properties": {"x0": {"type": "integer"}, "y0": {"type": "integer"},
                               "x1": {"type": "integer"}, "y1": {"type": "integer"}},
                "required": ["x0", "y0", "x1", "y1"],
                "additionalProperties": False,
            },
        },
        "required": ["specimen_visible", "x0", "y0", "x1", "y1", "remarque", "carte_grise"],
        "additionalProperties": False,
    },
}


def ouvrir(chemin, tmp):
    """Image RVB redressée selon l'EXIF ; HEIC et autres formats passent par sips."""
    if chemin.suffix.lower() not in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"):
        sortie = Path(tmp) / (chemin.stem + ".jpg")
        subprocess.run(["sips", "-s", "format", "jpeg", str(chemin), "--out", str(sortie)],
                       check=True, capture_output=True)
        chemin = sortie
    im = Image.open(chemin)
    exif = im.getexif()
    icc = im.info.get("icc_profile")
    return ImageOps.exif_transpose(im).convert("RGB"), exif, icc


def cadre(client, im, echelle):
    """(cadre du spécimen ou None, remarque, carte grise ou None), cadres en pixels de im (x0, y0, x1, y1).
    Cadre None : pièce absente ou déjà cadrée ; la carte grise est rendue même alors."""
    petit = im.copy()
    petit.thumbnail((COTE_MAX_PX, COTE_MAX_PX))
    tampon = io.BytesIO()
    petit.save(tampon, "JPEG", quality=88)
    w, h = petit.size
    consigne = (f"Cette image fait {w} × {h} pixels (origine en haut à gauche). Donne le cadre englobant "
                "du spécimen minéral entier, matrice comprise : x0, y0 (coin haut gauche), x1, y1 (coin bas droit), "
                "en pixels. Laisse hors du cadre les doigts, le support, l'étiquette et les objets sans rapport"
                + (" ; garde dans le cadre l'échelle (règle, cube) posée à côté de la pièce" if echelle else "")
                + ". Si aucun minéral n'est visible, specimen_visible = false. Remarque : une phrase au plus. "
                "Si une carte grise de photographe (carte neutre unie, grise, souvent 18 %) est posée dans l'image, "
                "donne dans carte_grise le cadre d'une zone entièrement à l'intérieur de la carte, sans ses bords "
                "ni reflet ni ombre, et laisse la carte hors du cadre du spécimen ; sinon carte_grise = null. "
                "Une surface grise quelconque (table, papier, matrice) n'est pas une carte grise.")
    reponse, _ = creer_message(
        client, MODELE_CADRE, max_tokens=2000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.standard_b64encode(tampon.getvalue()).decode()}},
            {"type": "text", "text": consigne}]}],
        output_config={"effort": "low", "format": FORMAT},
    )
    if reponse.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"cadre non obtenu ({reponse.stop_reason})")
    r = json.loads(next(b.text for b in reponse.content if b.type == "text"))
    k = im.width / w
    carte = None
    if (c := r.get("carte_grise")):
        cx0, cx1 = sorted((max(0, min(w, c["x0"])), max(0, min(w, c["x1"]))))
        cy0, cy1 = sorted((max(0, min(h, c["y0"])), max(0, min(h, c["y1"]))))
        if cx1 - cx0 >= 4 and cy1 - cy0 >= 4:
            carte = tuple(round(v * k) for v in (cx0, cy0, cx1, cy1))
    if not r["specimen_visible"]:
        return None, r["remarque"] or "aucun minéral repéré", carte
    x0, x1 = sorted((max(0, min(w, r["x0"])), max(0, min(w, r["x1"]))))
    y0, y1 = sorted((max(0, min(h, r["y0"])), max(0, min(h, r["y1"]))))
    if (x1 - x0) < 0.05 * w or (y1 - y0) < 0.05 * h:
        return None, "cadre trop petit, ignoré", carte
    mx, my = MARGE * (x1 - x0), MARGE * (y1 - y0)
    boite = (max(0, round((x0 - mx) * k)), max(0, round((y0 - my) * k)),
             min(im.width, round((x1 + mx) * k)), min(im.height, round((y1 + my) * k)))
    if (boite[2] - boite[0]) * (boite[3] - boite[1]) > DEJA_CADREE * im.width * im.height:
        return None, "pièce déjà cadrée", carte
    return boite, r["remarque"], carte


# --- Étalonnage sur carte grise -------------------------------------------------
# Une carte grise 18 % réfléchit autant chaque couleur : sur la photo, ses trois canaux (en lumière
# linéaire) doivent être égaux et valoir 0,18. Le gain par canal qui l'y ramène corrige à la fois la
# dominante de la lumière et l'exposition, mesurés et non devinés.
GRIS_18 = 0.18
UNIFORMITE_MAX = 0.12   # écart-type relatif admis dans la zone : au-delà, ce n'est pas la carte
GAIN_CARTE = (0.4, 2.5) # gains au-delà : carte mal repérée ou photo inexploitable

lineaire = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
encode = lambda v: 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
LIN = [lineaire(i / 255) for i in range(256)]


def gains_carte(im, carte):
    """Gains linéaires (r, v, b) tirés de la carte grise, ou (None, raison) si la zone n'en est pas une."""
    zone = im.crop(carte)
    zone.thumbnail((200, 200))
    px = list(zone.get_flattened_data() if hasattr(zone, "get_flattened_data") else zone.getdata())
    moy, ecart = [], []
    for c in range(3):
        vals = sorted(LIN[p[c]] for p in px)
        vals = vals[len(vals) // 10: len(vals) - len(vals) // 10]       # sans les 10 % extrêmes (poussière, bord)
        m = sum(vals) / len(vals)
        moy.append(m)
        ecart.append((sum((v - m) ** 2 for v in vals) / len(vals)) ** .5 / max(m, 1e-6))
    if max(ecart) > UNIFORMITE_MAX:
        return None, "zone repérée non uniforme"
    if min(moy) < 0.01 or max(px_max := [max(p[c] for p in px) for c in range(3)]) >= 254:
        return None, "carte trop sombre ou surexposée"
    gains = [GRIS_18 / m for m in moy]
    if not all(GAIN_CARTE[0] <= g <= GAIN_CARTE[1] for g in gains):
        return None, "correction hors limites"
    return gains, None


def appliquer_gains(im, gains):
    """Multiplie chaque canal en lumière linéaire (pas sur les valeurs encodées)."""
    tables = [[min(255, round(255 * encode(min(1.0, LIN[i] * g)))) for i in range(256)] for g in gains]
    return Image.merge("RGB", [canal.point(tab) for canal, tab in zip(im.split(), tables)])


def balance_des_blancs(im, boite):
    """Gains par canal tirés du fond s'il est presque neutre ; None sinon."""
    petit = im.copy()
    petit.thumbnail((400, 400))
    k = petit.width / im.width
    if boite:
        x0, y0, x1, y1 = (round(c * k) for c in boite)
        dedans = lambda x, y: x0 <= x < x1 and y0 <= y < y1
    else:                                   # pas de cadre : bande de 6 % sur les bords
        b = max(2, round(0.06 * min(petit.size)))
        dedans = lambda x, y: b <= x < petit.width - b and b <= y < petit.height - b
    px = petit.load()
    fond = [px[x, y] for y in range(petit.height) for x in range(petit.width)
            if not dedans(x, y) and 40 < sum(px[x, y]) / 3 < 250]
    if len(fond) < 200:
        return None
    moy = [sum(p[c] for p in fond) / len(fond) for c in range(3)]
    if max(moy) / max(min(moy), 1) > NEUTRE_MAX:          # fond coloré : on ne sait pas ce qui est juste
        return None
    gris = sum(moy) / 3
    gains = [min(1 + GAIN_MAX, max(1 - GAIN_MAX, gris / m)) for m in moy]
    return gains if max(abs(g - 1) for g in gains) > 0.01 else None


def detoureur():
    """Chemin de l'outil de détourage (Vision, macOS 14 ou plus), compilé au besoin ; None si impossible."""
    source = OUTILS / "detourer.swift"
    if not DETOURER.is_file() or DETOURER.stat().st_mtime < source.stat().st_mtime:
        r = subprocess.run(["swiftc", "-O", str(source), "-o", str(DETOURER)], capture_output=True, text=True)
        if r.returncode:
            return None
    return DETOURER


def fond_noir(im, tmp):
    """Sujet détouré par macOS (Vision) et posé sur un noir pur ; None si aucun sujet n'est trouvé.
    Les pixels du sujet ne sont pas modifiés ; seul le fond est remplacé, avec un bord adouci d'un pixel."""
    outil = detoureur()
    if outil is None:
        raise RuntimeError("détourage indisponible (swiftc ou Vision absents)")
    entree, masque = Path(tmp) / "sujet.png", Path(tmp) / "masque.png"
    im.save(entree)                         # déjà redressée : le masque a la même orientation
    r = subprocess.run([str(outil), str(entree), str(masque)], capture_output=True, text=True)
    if r.returncode == 2:
        return None
    if r.returncode:
        raise RuntimeError(f"détourage en échec : {r.stderr.strip()[:200]}")
    m = Image.open(masque).convert("L")
    if m.size != im.size:
        m = m.resize(im.size, Image.LANCZOS)
    m = m.filter(ImageFilter.GaussianBlur(1))
    return Image.composite(im, Image.new("RGB", im.size, (0, 0, 0)), m)


CHAMPS_VERSION = ("chemin", "sha256", "retouche", "source_id", "legende", "eclairage", "echelle", "precedent")


def corriger(im, boite, etalon=None):
    """Recadrage sur boite (ou rien), puis couleurs : étalonnage sur la carte grise quand etalon (gains
    mesurés) est donné, sinon balance des blancs prudente et niveaux. Renvoie (image, opérations)."""
    if etalon:
        im = appliquer_gains(im, etalon)
        return (im.crop(boite) if boite else im), ["étalonnage carte grise"]
    operations = []
    gains = balance_des_blancs(im, boite)
    if boite:
        im = im.crop(boite)
    if gains:
        im = Image.merge("RGB", [canal.point(lambda v, g=g: min(255, round(v * g)))
                                 for canal, g in zip(im.split(), gains)])
        operations.append("balance des blancs")
    corrigee = ImageOps.autocontrast(im, cutoff=(0.5, 0.5), preserve_tone=True)
    if corrigee.tobytes() != im.tobytes():
        operations.append("niveaux")
    return corrigee, operations


def enregistrer_version(con, ph, im, exif, icc, tmp, source, operations, legende, remplacee=None, journal=print):
    """Écrit la nouvelle version retouchée. La version remplacée (remplacee, ou à défaut la plus récente
    version du même original) est notée dans « precedent » pour ↶ Annuler, puis retirée de la collection ;
    elle reste dans l'archive de sauvegarde. Sans copie vérifiée dans l'archive, l'ancienne version est gardée."""
    from sauvegarde import archiver_photo
    exif[0x0112] = 1                        # pixels déjà redressés
    exif.pop(0x8825, None)                  # pas de position GPS dans la copie
    sortie = Path(tmp) / f"retouche_{ph['id']}.jpg"
    im.save(sortie, "JPEG", quality=92, exif=exif.tobytes(), **({"icc_profile": icc} if icc else {}))
    r = ajouter_photo(con, ph["numero"], sortie, legende=legende, eclairage=ph["eclairage"], echelle=bool(ph["echelle"]))
    if r is None:
        journal(f"photo {ph['id']} : version identique déjà présente")
        return None
    autres = [x for x in con.execute("SELECT * FROM photo WHERE source_id = ? AND id != ? ORDER BY id DESC",
                                     (source, r[0]))] if source is not None else []
    if remplacee is not None:
        autres = [remplacee] + [x for x in autres if x["id"] != remplacee["id"]]
    precedent = None
    principale = False
    for k, x in enumerate(autres):
        try:
            archivee = archiver_photo(x["chemin"])
        except OSError:
            archivee = False
        if not archivee:
            journal(f"photo {x['id']} : copie dans l'archive impossible, version gardée dans la collection")
            continue
        if precedent is None:
            precedent = json.dumps({c: x[c] for c in CHAMPS_VERSION}, ensure_ascii=False)
        principale = principale or bool(x["principale"])     # image de la galerie : passe à la nouvelle version
        supprimer_photo(con, x["id"])
    con.execute("UPDATE photo SET source_id = ?, retouche = ?, precedent = ?, principale = ? WHERE id = ?",
                (source, ", ".join(dict.fromkeys(operations)), precedent, int(principale), r[0]))
    con.commit()
    return r[0], r[1], list(dict.fromkeys(operations))


def lire_photo(con, photo_id):
    ph = con.execute("SELECT p.*, s.numero FROM photo p JOIN specimen s ON s.id = p.specimen_id "
                     "WHERE p.id = ?", (photo_id,)).fetchone()
    if ph is None:
        raise ValueError(f"Photo inconnue : {photo_id}")
    return ph


def legende_auto(ph, base):
    """Légende de la nouvelle version : celle écrite à la main est gardée, l'automatique est refaite."""
    if base["retouche"] or (ph["retouche"] and ph["legende"] and not ph["legende"].startswith("améliorée")):
        return ph["legende"]
    return f"améliorée de la photo {Path(base['chemin']).name}"


def ameliorer_photo(con, photo_id, client=None, journal=print, noir=True):
    """Version améliorée d'une photo. Original : recadrage, couleurs, niveaux, fond noir.
    Photo déjà retouchée sans fond noir : fond noir seul, la nouvelle version remplace l'ancienne
    (qui reste dans l'archive de sauvegarde, ↶ Annuler la remet). Renvoie (id, chemin, opérations) ou None."""
    ph = lire_photo(con, photo_id)
    deja = [o for o in (ph["retouche"] or "").split(", ") if o]
    if deja and (not noir or "fond noir" in deja):
        raise ValueError("Photo déjà retouchée (fond noir compris) : rien de plus à faire.")
    operations = list(deja)
    if noir and detoureur() is None:        # avant tout appel payant à Claude
        if deja:
            raise ValueError("Fond noir impossible : détourage indisponible (outils de ligne de commande Xcode "
                             "absents : xcode-select --install).")
        journal(f"photo {photo_id} : détourage indisponible (xcode-select --install), fond d'origine gardé")
        noir = False
    with tempfile.TemporaryDirectory() as tmp:
        im, exif, icc = ouvrir(PHOTOS / ph["chemin"], tmp)
        if not deja:
            boite = etalon = None
            if client is not None:
                boite, remarque, carte = cadre(client, im, bool(ph["echelle"]))
                if boite:
                    operations.append("recadrage")
                journal(f"photo {photo_id} : {remarque}" if remarque else f"photo {photo_id} : cadre {boite}")
                if carte:
                    etalon, raison = gains_carte(im, carte)
                    journal(f"photo {photo_id} : carte grise " + (f"ignorée ({raison})" if raison else
                            "mesurée, gains " + " / ".join(f"{g:.2f}" for g in etalon)))
                    if etalon:          # gardée pour le recadrage à la main
                        con.execute("UPDATE photo SET carte_grise = ? WHERE id = ?",
                                    (json.dumps({"zone": carte, "gains": etalon}), photo_id))
            im, ops = corriger(im, boite, etalon)
            operations += ops
        if noir:                            # après les niveaux : le noir du fond ne fausse pas l'étirement
            detouree = fond_noir(im, tmp)
            if detouree is None:
                journal(f"photo {photo_id} : aucun sujet détouré, fond laissé tel quel")
            else:
                im = detouree
                operations.append("fond noir")
        if operations == deja:
            journal(f"photo {photo_id} : rien à améliorer")
            return None
        source = ph["source_id"] if deja else photo_id
        return enregistrer_version(con, ph, im, exif, icc, tmp, source, operations, legende_auto(ph, ph),
                                   remplacee=ph if deja else None, journal=journal)


def recadrer_photo(con, photo_id, boite, noir=True, journal=print):
    """Recadrage à la main. boite = (x0, y0, x1, y1) en fractions de l'image affichée pour le cadrage :
    l'original quand il existe (photo_id peut être une version retouchée), sinon la photo elle-même."""
    x0, y0, x1, y1 = (float(v) for v in boite)
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or (x1 - x0) < 0.02 or (y1 - y0) < 0.02:
        raise ValueError("cadre invalide")
    ph = lire_photo(con, photo_id)
    base = ph
    if ph["retouche"] and ph["source_id"]:
        src = con.execute("SELECT p.*, s.numero FROM photo p JOIN specimen s ON s.id = p.specimen_id WHERE p.id = ?",
                          (ph["source_id"],)).fetchone()
        if src is not None and (PHOTOS / src["chemin"]).is_file():
            base = src
    with tempfile.TemporaryDirectory() as tmp:
        im, exif, icc = ouvrir(PHOTOS / base["chemin"], tmp)
        px = (round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height))
        if base["retouche"]:                # pas d'original : on recadre la version retouchée elle-même
            operations = [o for o in base["retouche"].split(", ") if o] + ["recadrage manuel"]
            im = im.crop(px)
            source = base["source_id"]
        else:
            etalon = json.loads(base["carte_grise"])["gains"] if base["carte_grise"] else None
            im, ops = corriger(im, px, etalon)
            operations = ["recadrage manuel"] + ops
            source = base["id"]
        if noir and "fond noir" not in operations:
            detouree = fond_noir(im, tmp)
            if detouree is not None:
                im = detouree
                operations.append("fond noir")
            else:
                journal(f"photo {photo_id} : aucun sujet détouré, fond laissé tel quel")
        return enregistrer_version(con, ph, im, exif, icc, tmp, source, operations, legende_auto(ph, base),
                                   remplacee=ph if ph["retouche"] else None, journal=journal)


def annuler_retouche(con, photo_id, journal=print):
    """↶ Annuler : remet la version précédente (tirée de l'archive de sauvegarde) à la place de celle-ci."""
    from sauvegarde import CIBLE, archiver_photo, empreinte
    ph = lire_photo(con, photo_id)
    if not ph["precedent"]:
        raise ValueError("Aucune version précédente à remettre.")
    v = json.loads(ph["precedent"])
    fichier = next((f for f in (PHOTOS / v["chemin"], CIBLE / "photos" / v["chemin"]) if f.is_file()), None)
    if fichier is None:
        raise ValueError(f"Version précédente introuvable dans l'archive ({CIBLE / 'photos' / v['chemin']}).")
    if v.get("sha256") and empreinte(fichier) != v["sha256"]:
        raise ValueError("La copie archivée de la version précédente a changé : remise refusée.")
    if not archiver_photo(ph["chemin"]):
        raise ValueError("Version actuelle non archivable (dossier de sauvegarde inaccessible ?) : annulation refusée pour ne rien perdre.")
    with tempfile.TemporaryDirectory() as tmp:
        copie = Path(tmp) / Path(v["chemin"]).name
        shutil.copy2(fichier, copie)
        # remise d'abord, suppression ensuite : un échec ne laisse jamais une ligne sans fichier
        r = ajouter_photo(con, ph["numero"], copie, legende=v["legende"], eclairage=v["eclairage"],
                          echelle=bool(v["echelle"]))
        if r is None:
            raise ValueError("Version précédente déjà présente dans la collection.")
        supprimer_photo(con, photo_id)
    con.execute("UPDATE photo SET source_id = ?, retouche = ?, precedent = ?, principale = ? WHERE id = ?",
                (v["source_id"] if v["source_id"] and con.execute("SELECT 1 FROM photo WHERE id = ?", (v["source_id"],)).fetchone() else None,
                 v["retouche"], v["precedent"], ph["principale"], r[0]))
    con.commit()
    journal(f"photo {photo_id} → version précédente remise (photo {r[0]})")
    return r[0], r[1], v["retouche"]


def client_ia():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("numero", nargs="?", help="spécimen (toutes ses photos originales)")
    ap.add_argument("--photo", type=int, help="identifiant d'une photo")
    ap.add_argument("--sans-ia", action="store_true", help="correction seule, sans recadrage")
    ap.add_argument("--sans-fond-noir", action="store_true", help="garder le fond d'origine")
    ap.add_argument("--retouchees", action="store_true",
                    help="poser sur fond noir les photos déjà retouchées (tous les spécimens si aucun numéro)")
    a = ap.parse_args()
    if not (a.numero or a.photo or a.retouchees):
        ap.error("donner un numéro de spécimen, --photo ou --retouchees")
    client = None if a.sans_ia else client_ia()
    if client is None and not a.sans_ia:
        print("ANTHROPIC_API_KEY absente : correction seule, sans recadrage.")
    mettre_a_jour_schema()
    with connexion() as con:
        if a.photo:
            ids = [a.photo]
        elif a.retouchees:          # sans appel à Claude : le détourage se fait sur le Mac
            client = None
            ids = [r["id"] for r in con.execute(
                "SELECT p.id FROM photo p JOIN specimen s ON s.id = p.specimen_id WHERE p.retouche IS NOT NULL "
                "AND p.retouche NOT LIKE '%fond noir%'" + (" AND s.numero = ?" if a.numero else "") + " ORDER BY p.id",
                (a.numero,) if a.numero else ())]
        else:
            ids = [r["id"] for r in con.execute(
                "SELECT id FROM photo WHERE specimen_id = ? AND retouche IS NULL ORDER BY id",
                (specimen_par_numero(con, a.numero)["id"],))]
        for pid in ids:
            try:
                r = ameliorer_photo(con, pid, client, noir=not a.sans_fond_noir)
            except Exception as e:          # API (429, réseau), sips… : la photo suivante est quand même traitée
                con.rollback()
                print(f"photo {pid} : {type(e).__name__}: {e}", file=sys.stderr)
                continue
            if r:
                print(f"photo {pid} → photo {r[0]} : photos/{r[1]} ({', '.join(r[2])})")


if __name__ == "__main__":
    main()
