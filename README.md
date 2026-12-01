# Minéralothèque

**Français** · [English](README.en.md)

Catalogue personnel de minéraux : une base SQLite, des scripts Python et une galerie web servie sur un Wi-Fi de confiance, consultable et modifiable depuis le Mac, et aussi depuis un téléphone ou une tablette. La reconnaissance des pièces par Claude (vision) et l'amélioration des photos sont facultatives.

*Personal mineral collection manager for macOS (SQLite, Python, local web gallery). Interface in French; [README in English](README.en.md).*

## Ce que fait le système

- **Fiches de spécimens** : espèces (principale et associées, variétés), localité, dimensions, masse, achat, sortie (vente, échange, prêt), valeur estimée, liste de souhaits.
- **Galerie** : recherche, filtres, carte des localités (OpenStreetMap), vues par classe de symétrie, classement de Strunz, valeur, tableau périodique des éléments présents dans la collection, couverture des classes cristallines.
- **Photos** : ajout depuis le Mac ou directement depuis l'appareil photo d'un téléphone, visionneuse, légendes, choix de l'image principale.
- **Amélioration des photos** : recadrage sur la pièce (Claude), étalonnage des couleurs sur une carte grise 18 % placée dans l'image, sinon balance des blancs prudente, et fond noir « studio » par détourage (macOS Vision). L'original est toujours gardé ; chaque retouche peut être annulée ou recadrée à la main.
- **Reconnaissance** (facultative) : Claude propose des espèces classées, avec les tests qui trancheraient. Rien n'entre dans la fiche avant validation.
- **Fiches gemmologiques** : Wikidata sans clé ; Mindat (optique comprise) avec une clé API.
- **Étiquettes imprimables** avec un QR code vers la fiche Mindat de l'espèce.
- **Sauvegarde** : copies datées de la base et archive des photos. Un original n'est supprimé qu'une fois sa copie vérifiée dans l'archive.

## Prérequis

- **macOS seulement.** Les vignettes, la préparation des photos pour Claude (`sips`), le détourage (Vision, `swiftc` des outils de ligne de commande Xcode), le trousseau et le nom réseau du Mac (`scutil`) reposent sur macOS. Windows et Linux ne sont pas pris en charge.
- Python 3 récent (testé avec Python 3.13).
- Téléphone ou tablette facultatifs : la galerie s'ouvre dans leur navigateur, sur le même Wi-Fi. Testé sur iPhone (Safari) ; Android et iPad non testés.
- Facultatif : une clé API Anthropic (reconnaissance, cadrage), une clé API Mindat (fiches complètes).

## Installation

```bash
git clone https://github.com/lfrancisuclouvain/mineralotheque.git
cd mineralotheque
python3 installer.py
```

`installer.py` pose trois questions, avec une valeur proposée à chaque fois :

- le **nom de la collection**, imprimé sur les fiches, les étiquettes et les exports ;
- le **préfixe des numéros** de catalogue (`MIN-` donne `MIN-0001`) ;
- le **dossier de sauvegarde** : `~/Documents` par défaut. Le script affiche les emplacements trouvés sur le Mac (Dropbox, iCloud Drive, disques externes) ; un dossier sur le même disque ne protège pas d'une panne du Mac.

Il crée ensuite l'environnement Python (`.venv`, avec anthropic et Pillow) et la base. Les réponses vont dans `reglages.json`, qui n'est pas publié (modèle : `reglages.exemple.json`). Relancer `python3 installer.py` change un réglage sans toucher à la base ni aux photos. Un nouveau préfixe ne renumérote pas les spécimens existants. Sans questions : `python3 installer.py --oui --nom "…" --prefixe ABC- --sauvegarde ~/Sauvegarde`.

### Clés API

Deux clés facultatives :

- **Anthropic** : reconnaissance des pièces et cadrage des photos, payante à l'usage ([console.anthropic.com](https://console.anthropic.com/settings/keys)) ;
- **Mindat** : fiches complètes, optique comprise, gratuite sur demande. Sans elle, les fiches viennent de Wikidata.

Trois façons de les saisir :

- `installer.py` les propose à la fin de l'installation ;
- dans la galerie, le bouton **⚙ Réglages**, depuis le Mac seulement (`http://127.0.0.1:…`). Depuis un téléphone, la saisie est refusée : la connexion Wi-Fi n'est pas chiffrée ;
- en ligne de commande : `.venv/bin/python cles.py anthropic` (la saisie ne s'affiche pas).

La clé Anthropic est vérifiée auprès de l'API avant d'être gardée. Les clés vont dans le trousseau macOS, jamais dans le dossier de la collection. Elles ne partent donc ni dans git ni dans la sauvegarde. Le trousseau est commun à toutes les installations du même Mac. Une variable d'environnement (`ANTHROPIC_API_KEY`, `MINDAT_API_KEY`) reste prioritaire : `installer.py` le signale et ne demande alors rien.

### Modèles Claude

La reconnaissance utilise Sonnet par défaut ; Opus est proposé pour une pièce difficile ; le cadrage des photos utilise Sonnet. Si la clé n'a pas accès au modèle demandé (organisation qui le restreint, modèle retiré), l'appel passe au suivant : Sonnet, puis Opus, puis Haiku. Le modèle réellement utilisé est noté avec chaque proposition. Le bouton Opus disparaît quand la clé n'y a pas accès. Quand Anthropic renomme un modèle, l'identifiant se remplace dans `reglages.json` :

```json
"modeles": {"sonnet": "claude-sonnet-…", "opus": "claude-opus-…", "haiku": "claude-haiku-…"}
```

## Utilisation

Serveur accessible au Mac et aux téléphones du même Wi-Fi de confiance :

```bash
.venv/bin/python serveur.py
```

Le serveur affiche une adresse qui contient un jeton d'accès. Le jeton est gardé dans `.jeton` ; supprimer ce fichier en crée un nouveau et révoque les anciens liens. La connexion est en HTTP : à utiliser sur un réseau de confiance seulement. Ailleurs, réserver le serveur au Mac :

```bash
.venv/bin/python serveur.py --hote 127.0.0.1
```

### Sur smartphone ou tablette

La Minéralothèque s'utilise donc aussi depuis un smartphone ou une tablette, sans application à installer. Il suffit que le serveur tourne sur le Mac et que l'appareil soit sur le même Wi-Fi. On ouvre dans son navigateur l'adresse affichée par le serveur (`http://192.168.…` ou `http://nom-du-mac.local:…`), puis on l'ajoute à l'écran d'accueil pour la retrouver. Depuis l'appareil, on peut :

- consulter la collection, la carte et les fiches ;
- créer un spécimen et modifier sa fiche ;
- photographier une pièce avec l'appareil photo et l'ajouter directement ;
- lancer la reconnaissance et l'amélioration des photos, qui s'exécutent sur le Mac.

Seules les clés API doivent être saisies sur le Mac. Testé sur iPhone ; Android et iPad non testés.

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

`sauvegarde.py` écrit dans le dossier choisi à l'installation. La variable `COLLECTION_SAUVEGARDE` le remplace le temps d'une session. Le serveur sauvegarde au démarrage, toutes les heures si la base a changé, et à l'arrêt. Sans dossier d'archive accessible, la suppression d'une photo originale est refusée.

## Données et vie privée

La base (`collection.sqlite`), les photos, la galerie générée, `reglages.json` et `.jeton` sont exclus du dépôt par `.gitignore`. Les seuls envois vers l'extérieur sont : les photos à l'API Anthropic (reconnaissance, cadrage), les noms d'espèces à Wikidata et Mindat, les noms de lieux à Nominatim (OpenStreetMap), une requête par seconde au plus.

## Contributions

Les propositions sont bienvenues, par issues et pull requests, en particulier :

- **un portage vers Windows ou Linux**. Pistes : vignettes et préparation des photos par Pillow au lieu de `sips`, photos HEIC par `pillow-heif`, clés API par `keyring`, nom réseau par `socket.gethostname()`, fond noir désactivé hors macOS ;
- **une traduction de l'interface**.

Les données d'une collection (base, photos, `reglages.json`) n'ont pas leur place dans une contribution.

## Licence

MIT, voir [LICENSE](LICENSE).
