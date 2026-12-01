# Minéralothèque

[Français](README.md) · **English**

A personal mineral catalogue for macOS. It combines a SQLite database, Python scripts and a web gallery served over a trusted Wi-Fi network. The gallery can be browsed and edited from the Mac, and also from a phone or tablet. Specimen recognition by Claude (vision) and photo enhancement are optional.

> **The interface is in French.** Screens, messages, command names and code comments are in French; only this README is translated. Translation contributions are welcome (see [Contributions](#contributions)).

## What it does

- **Specimen records**: species (main and associated, varieties), locality, dimensions, mass, purchase, disposal (sale, exchange, loan), estimated value, wish list.
- **Gallery**: search, filters, map of localities (OpenStreetMap), views by symmetry class, Strunz classification, value, periodic table of the elements present in the collection, coverage of the crystal classes.
- **Photos**: added from the Mac or straight from a phone camera, viewer, captions, choice of the main picture.
- **Photo enhancement**: crop to the specimen (Claude), colour calibration on an 18 % grey card placed in the picture, otherwise a cautious white balance, and a black "studio" background by subject cut-out (macOS Vision). The original is always kept; every edit can be undone or re-cropped by hand.
- **Recognition** (optional): Claude proposes ranked species, with the tests that would settle the question. Nothing enters the record before you validate it.
- **Gemmological data**: Wikidata without a key; Mindat (optical data included) with an API key.
- **Printable labels** with a QR code linking to the species' Mindat page.
- **Backup**: dated copies of the database and an archive of the photos. An original is deleted only after its copy has been verified in the archive.

## Requirements

- **macOS only.** Thumbnails, photo preparation for Claude (`sips`), subject cut-out (Vision, `swiftc` from the Xcode command-line tools), the Keychain and the Mac's network name (`scutil`) rely on macOS. Windows and Linux are not supported.
- A recent Python 3 (tested with Python 3.13).
- Phone or tablet optional: the gallery opens in their browser, on the same Wi-Fi. Tested on iPhone (Safari); Android and iPad untested.
- Optional: an Anthropic API key (recognition, cropping) and a Mindat API key (full data sheets).

## Installation

```bash
git clone https://github.com/lfrancisuclouvain/mineralotheque.git
cd mineralotheque
python3 installer.py
```

`installer.py` asks three questions, each with a proposed value:

- the **collection name**, printed on records, labels and exports;
- the **catalogue number prefix** (`MIN-` gives `MIN-0001`);
- the **backup folder**: `~/Documents` by default. The script lists the locations it finds on the Mac (Dropbox, iCloud Drive, external disks). A folder on the same disk does not survive a failure of the Mac.

It then creates the Python environment (`.venv`, with anthropic and Pillow) and the database. The answers go into `reglages.json`, which is not published (template: `reglages.exemple.json`). Running `python3 installer.py` again changes a setting without touching the database or the photos. A new prefix does not renumber existing specimens. Without questions: `python3 installer.py --oui --nom "…" --prefixe ABC- --sauvegarde ~/Backup`.

### API keys

Two optional keys:

- **Anthropic**: specimen recognition and photo cropping, paid per use ([console.anthropic.com](https://console.anthropic.com/settings/keys));
- **Mindat**: full data sheets, optical data included, free on request. Without it, data comes from Wikidata.

Three ways to enter them:

- `installer.py` offers it at the end of the installation;
- in the gallery, the **⚙ Réglages** (settings) button, from the Mac only (`http://127.0.0.1:…`). From a phone, entry is refused: the Wi-Fi connection is not encrypted;
- on the command line: `.venv/bin/python cles.py anthropic` (input is hidden).

The Anthropic key is checked against the API before it is stored. Keys go into the macOS Keychain, never into the collection folder. They therefore end up neither in git nor in the backup. The Keychain is shared by all installations on the same Mac. An environment variable (`ANTHROPIC_API_KEY`, `MINDAT_API_KEY`) takes precedence: `installer.py` says so and then asks nothing.

### Claude models

Recognition uses Sonnet by default; Opus is offered for a difficult specimen; photo cropping uses Sonnet. If the key has no access to the requested model (an organisation that restricts it, a retired model), the call moves to the next one: Sonnet, then Opus, then Haiku. The model actually used is recorded with each proposal. The Opus button disappears when the key cannot reach it. When Anthropic renames a model, the identifier is replaced in `reglages.json`:

```json
"modeles": {"sonnet": "claude-sonnet-…", "opus": "claude-opus-…", "haiku": "claude-haiku-…"}
```

## Usage

Server reachable from the Mac and from phones on the same trusted Wi-Fi:

```bash
.venv/bin/python serveur.py
```

The server prints an address that contains an access token. The token is kept in `.jeton`; deleting this file creates a new one and revokes the old links. The connection uses plain HTTP: use it on a trusted network only. Elsewhere, restrict the server to the Mac:

```bash
.venv/bin/python serveur.py --hote 127.0.0.1
```

### On a smartphone or tablet

The Minéralothèque can therefore also be used from a smartphone or tablet, with no app to install. The server must be running on the Mac and the device must be on the same Wi-Fi. Open the address printed by the server (`http://192.168.…` or `http://mac-name.local:…`) in the device's browser, then add it to the home screen. From the device you can:

- browse the collection, the map and the records;
- create a specimen and edit its record;
- photograph a specimen with the camera and add it directly;
- start recognition and photo enhancement, which run on the Mac.

Only the API keys must be entered on the Mac. Tested on iPhone; Android and iPad untested.

Command line (full help: `--help` on each script):

```bash
.venv/bin/python mineraux.py specimen --espece Fluorite --localite "Mine de Fontsante" --pays France
.venv/bin/python mineraux.py photo MIN-0001 ~/Downloads/IMG_1234.jpg --eclairage "lumière du jour"
.venv/bin/python reconnaitre.py --tous          # Claude's proposals
.venv/bin/python mineraux.py valider 7          # validate a proposal
.venv/bin/python proprietes.py                  # Wikidata / Mindat data sheets
.venv/bin/python ameliorer.py MIN-0001          # enhance a specimen's photos
.venv/bin/python galerie.py --ouvrir            # static gallery, no server
```

## Backup

`sauvegarde.py` writes to the folder chosen at installation. The `COLLECTION_SAUVEGARDE` variable overrides it for one session. The server backs up at start-up, every hour if the database has changed, and at shutdown. Without an accessible archive folder, deleting an original photo is refused.

## Data and privacy

The database (`collection.sqlite`), the photos, the generated gallery, `reglages.json` and `.jeton` are excluded from the repository by `.gitignore`. The only data sent outside are: photos to the Anthropic API (recognition, cropping), species names to Wikidata and Mindat, and place names to Nominatim (OpenStreetMap), at most one request per second.

## Contributions

Proposals are welcome, through issues and pull requests, in particular:

- **a port to Windows or Linux**. Leads: thumbnails and photo preparation with Pillow instead of `sips`, HEIC photos with `pillow-heif`, API keys with `keyring`, network name with `socket.gethostname()`, black background disabled outside macOS;
- **a translation of the interface**.

A collection's data (database, photos, `reglages.json`) does not belong in a contribution.

## Licence

MIT, see [LICENSE](LICENSE).
