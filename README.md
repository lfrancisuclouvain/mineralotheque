# Collection de minéraux

Catalogue personnel de minéraux : une base SQLite, des scripts Python et une galerie web servie sur le Wi-Fi de la maison, consultable et modifiable depuis l'iPhone. La reconnaissance des pièces par Claude (vision) et l'amélioration des photos sont facultatives.

*Personal mineral collection manager (SQLite, Python, local web gallery). Interface and documentation in French.*

## Ce que fait le système

- **Fiches de spécimens** : espèces (principale et associées, variétés), localité, dimensions, masse, achat, sortie (vente, échange, prêt), valeur estimée, liste de souhaits.
- **Galerie** : recherche, filtres, carte des localités (OpenStreetMap), vues par classe de symétrie, classement de Strunz, valeur, tableau périodique des éléments présents dans la collection, couverture des classes cristallines.
- **Photos** : ajout depuis l'iPhone, visionneuse, légendes, choix de l'image principale.
- **Amélioration des photos** : recadrage sur la pièce (Claude), étalonnage des couleurs sur une carte grise 18 % placée dans l'image, sinon balance des blancs prudente, et fond noir « studio » par détourage (macOS Vision). L'original est toujours gardé ; chaque retouche peut être annulée ou recadrée à la main.
- **Reconnaissance** (facultative) : Claude propose des espèces classées, avec les tests qui trancheraient. Rien n'entre dans la fiche avant validation.
- **Fiches gemmologiques** : Wikidata sans clé ; Mindat (optique comprise) avec une clé API.
- **Étiquettes imprimables** avec un QR code vers la fiche Mindat de l'espèce.
- **Sauvegarde** : copies datées de la base et archive des photos. Un original n'est supprimé qu'une fois sa copie vérifiée dans l'archive.

## Prérequis

- Python 3 récent (testé avec Python 3.13).
- macOS pour les vignettes (`sips`), le détourage (`swiftc`, Vision) et le nom réseau du Mac (`scutil`). La base et les scripts en ligne de commande fonctionnent ailleurs, mais sans ces fonctions.
- Facultatif : une clé API Anthropic (reconnaissance, cadrage), une clé API Mindat (fiches complètes).

## Installation

```bash
git clone https://github.com/lfrancisuclouvain/collection-mineraux.git
cd collection-mineraux
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp reglages.exemple.json reglages.json      # préfixe des numéros et nom de la collection
.venv/bin/python mineraux.py init
```

`reglages.json` contient deux champs : `prefixe` (numéros de catalogue, par défaut `MIN-`) et `collection` (mention imprimée sur les fiches, les étiquettes et les exports).

Les clés API se donnent par variables d'environnement, jamais dans un fichier du dépôt :

```bash
export ANTHROPIC_API_KEY=...
export MINDAT_API_KEY=...        # facultatif
```

## Utilisation

Serveur pour l'iPhone, sur le Wi-Fi de la maison :

```bash
.venv/bin/python serveur.py
```

Le serveur affiche une adresse qui contient un jeton d'accès. Le jeton est gardé dans `.jeton` ; supprimer ce fichier en crée un nouveau et révoque les anciens liens. La connexion est en HTTP : à utiliser sur un réseau de confiance seulement. Ailleurs, réserver le serveur au Mac :

```bash
.venv/bin/python serveur.py --hote 127.0.0.1
```

Ligne de commande (aide complète : `--help` sur chaque script) :

```bash
.venv/bin/python mineraux.py specimen --espece Fluorite --localite "Mine de Fontsante" --pays France
.venv/bin/python mineraux.py photo MIN-0001 ~/Downloads/IMG_1234.jpg --eclairage "lumière du jour"
.venv/bin/python reconnaitre.py --tous          # propositions de Claude
.venv/bin/python mineraux.py valider 7          # valider une proposition
.venv/bin/python proprietes.py                  # fiches Wikidata / Mindat
.venv/bin/python ameliorer.py MIN-0001          # améliorer les photos d'un spécimen
.venv/bin/python galerie.py --ouvrir            # galerie statique, sans serveur
```

## Sauvegarde

Par défaut, `sauvegarde.py` écrit dans `~/Library/CloudStorage/Dropbox/Collection_mineraux_sauvegarde`. Un autre dossier se choisit avec la variable `COLLECTION_SAUVEGARDE`. Le serveur sauvegarde au démarrage, toutes les heures si la base a changé, et à l'arrêt. Sans dossier d'archive accessible, la suppression d'une photo originale est refusée.

## Données et vie privée

La base (`collection.sqlite`), les photos, la galerie générée, `reglages.json` et `.jeton` sont exclus du dépôt par `.gitignore`. Les seuls envois vers l'extérieur sont : les photos à l'API Anthropic (reconnaissance, cadrage), les noms d'espèces à Wikidata et Mindat, les noms de lieux à Nominatim (OpenStreetMap), une requête par seconde au plus.

## Licence

MIT, voir [LICENSE](LICENSE).
