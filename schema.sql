-- Collection de minéraux — schéma SQLite
-- Un spécimen = une pièce physique (numéro de catalogue) ; il peut porter
-- plusieurs espèces (table specimen_espece), provient d'une localité,
-- et peut avoir plusieurs photos.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS espece (
    id               INTEGER PRIMARY KEY,
    nom              TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- nom IMA (ex. « Quartz »)
    formule          TEXT,
    systeme          TEXT CHECK (systeme IN ('cubique','quadratique','hexagonal','trigonal',
                                             'orthorhombique','monoclinique','triclinique','amorphe')),
    classe_strunz    TEXT,                                 -- ex. « 4.DA.05 »
    durete_min       REAL CHECK (durete_min BETWEEN 1 AND 10),
    durete_max       REAL CHECK (durete_max BETWEEN 1 AND 10),
    densite          REAL,
    mindat_id        INTEGER,                              -- https://www.mindat.org/min-<id>.html
    proprietes       TEXT,                                 -- fiche Mindat complète (JSON), via proprietes.py
    proprietes_maj   TEXT,                                 -- date de récupération
    notes            TEXT
);

CREATE TABLE IF NOT EXISTS localite (
    id               INTEGER PRIMARY KEY,
    nom              TEXT NOT NULL,                        -- mine, carrière, affleurement
    commune          TEXT,
    region           TEXT,
    pays             TEXT,
    latitude         REAL CHECK (latitude BETWEEN -90 AND 90),
    longitude        REAL CHECK (longitude BETWEEN -180 AND 180),
    mindat_loc_id    INTEGER,                              -- https://www.mindat.org/loc-<id>.html
    notes            TEXT,
    coord_source     TEXT,                                 -- « OSM : Maharashtra, Inde » (position approchée) ; NULL = saisie ou Mindat
    UNIQUE (nom, commune, pays)
);

CREATE TABLE IF NOT EXISTS specimen (
    id               INTEGER PRIMARY KEY,
    numero           TEXT NOT NULL UNIQUE,                 -- numéro de catalogue, ex. « MIN-0001 »
    localite_id      INTEGER REFERENCES localite(id) ON DELETE SET NULL,
    type             TEXT CHECK (type IN ('cristal isolé','groupe','sur matrice','massif',
                                          'micromount','poli','taillé','fossile','roche','autre')),
    longueur_mm      REAL,
    largeur_mm       REAL,
    hauteur_mm       REAL,
    masse_g          REAL,
    masse_eau_g      REAL,                                 -- masse apparente immergée (pesée hydrostatique)
    qualite          INTEGER CHECK (qualite BETWEEN 1 AND 5),   -- appréciation personnelle
    fluorescence     TEXT,                                 -- ex. « OC : vert ; OL : — »
    radioactif       INTEGER NOT NULL DEFAULT 0 CHECK (radioactif IN (0,1)),
    -- origine
    acquisition      TEXT CHECK (acquisition IN ('trouvaille','achat','échange','don','héritage')),
    canal            TEXT CHECK (canal IN ('bourse','en ligne','boutique','particulier','sur site')),
    lieu_achat       TEXT,                                 -- bourse (« Sainte-Marie-aux-Mines 2026 »), site de vente, boutique
    vendeur          TEXT,                                 -- marchand, pseudo du vendeur, personne
    date_acquisition TEXT,                                 -- ISO 8601 (AAAA, AAAA-MM ou AAAA-MM-JJ)
    prix_paye        REAL,
    devise           TEXT NOT NULL DEFAULT 'EUR',
    frais            REAL,                                 -- port, commission, douane
    valeur_estimee   REAL,                                 -- estimation personnelle (assurance), devise de l'achat
    ref_annonce      TEXT,                                 -- n° de lot, d'annonce ou de facture
    url_annonce      TEXT,
    collecteur       TEXT,                                 -- qui l'a extrait, si connu
    date_collecte    TEXT,
    ex_collection    TEXT,                                 -- provenance antérieure
    -- rangement
    emplacement      TEXT,                                 -- vitrine, tiroir, boîte
    etiquette        INTEGER NOT NULL DEFAULT 0 CHECK (etiquette IN (0,1)),  -- étiquette d'origine conservée
    notes            TEXT,
    -- sortie de la collection (les bases antérieures reçoivent ces colonnes par mettre_a_jour_schema)
    statut           TEXT NOT NULL DEFAULT 'en collection'
                     CHECK (statut IN ('en collection','prêté','vendu','échangé','donné','perdu','détruit')),
    date_sortie      TEXT,                                 -- ISO 8601 ; pour un prêt, date du départ
    destinataire     TEXT,                                 -- acheteur, partenaire d'échange, emprunteur
    prix_sortie      REAL,                                 -- prix de vente, dans la devise de l'achat
    notes_sortie     TEXT,                                 -- ex. « échangé contre une fluorite de Berbes »
    cree_le          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    modifie_le       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS specimen_espece (
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    espece_id        INTEGER NOT NULL REFERENCES espece(id) ON DELETE RESTRICT,
    principale       INTEGER NOT NULL DEFAULT 0 CHECK (principale IN (0,1)),
    variete          TEXT,                                 -- ex. « Améthyste » pour un Quartz
    habitus          TEXT,                                 -- ex. « prismes bipyramidés »
    couleur          TEXT,
    taille_max_mm    REAL,                                 -- plus grand cristal de cette espèce
    PRIMARY KEY (specimen_id, espece_id)
);

CREATE TABLE IF NOT EXISTS photo (
    id               INTEGER PRIMARY KEY,
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    chemin           TEXT NOT NULL UNIQUE,                 -- relatif au dossier photos/
    sha256           TEXT UNIQUE,                          -- évite les doublons
    legende          TEXT,
    eclairage        TEXT,                                 -- lumière du jour, UV ondes courtes…
    echelle          INTEGER NOT NULL DEFAULT 0 CHECK (echelle IN (0,1)),  -- règle/cube visible
    ajoutee_le       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    source_id        INTEGER REFERENCES photo(id) ON DELETE SET NULL,  -- version retouchée : photo d'origine
    retouche         TEXT,                                 -- NULL = original ; sinon opérations
    precedent        TEXT,                                 -- version retouchée remplacée (JSON, fichier dans l'archive) : ↶ Annuler
    carte_grise      TEXT,                                 -- original : zone de la carte grise et gains mesurés (JSON)
    principale       INTEGER NOT NULL DEFAULT 0 CHECK (principale IN (0,1))  -- image de la galerie (une au plus par spécimen)
);

-- Liste de souhaits : espèces voulues. L'espèce est créée dans la table espece pour que
-- proprietes.py récupère sa fiche (classe de Strunz, groupe d'espace) : la galerie dit alors
-- quelle case de la couverture elle remplirait. « Acquise » se calcule, rien n'est effacé.
CREATE TABLE IF NOT EXISTS souhait (
    id               INTEGER PRIMARY KEY,
    espece_id        INTEGER NOT NULL UNIQUE REFERENCES espece(id) ON DELETE CASCADE,
    variete          TEXT,
    priorite         INTEGER NOT NULL DEFAULT 2 CHECK (priorite IN (1,2,3)),   -- 1 = forte
    budget           REAL CHECK (budget >= 0),
    devise           TEXT,
    notes            TEXT,
    ajoute_le        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Propositions de reconnaissance par IA : jamais confondues avec
-- l'identification validée (specimen_espece). Une proposition est validée,
-- rejetée ou en attente.
CREATE TABLE IF NOT EXISTS proposition_ia (
    id               INTEGER PRIMARY KEY,
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    photo_id         INTEGER REFERENCES photo(id) ON DELETE CASCADE,  -- NULL = toutes les photos
    rang             INTEGER NOT NULL DEFAULT 1,           -- 1 = meilleure hypothèse
    espece_nom       TEXT NOT NULL,
    variete          TEXT,
    confiance        REAL CHECK (confiance BETWEEN 0 AND 1),
    justification    TEXT,                                 -- indices visuels invoqués
    tests_suggeres   TEXT,                                 -- dureté, trait, clivage, UV…
    modele           TEXT NOT NULL,                        -- ex. « claude-opus-5-5 »
    cree_le          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    statut           TEXT NOT NULL DEFAULT 'en attente'
                     CHECK (statut IN ('en attente','validée','rejetée'))
);

CREATE INDEX IF NOT EXISTS idx_prop_specimen ON proposition_ia(specimen_id);

-- Origines proposées pour un spécimen sans localité connue. Hypothèses seulement :
-- la localité du spécimen (specimen.localite_id) n'est remplie qu'après validation.
--   source 'ia'     : localité suggérée par le modèle d'après l'aspect de la pièce
--   source 'mindat' : localité représentative de l'espèce selon Mindat
CREATE TABLE IF NOT EXISTS origine_proposee (
    id               INTEGER PRIMARY KEY,
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    rang             INTEGER NOT NULL,
    source           TEXT NOT NULL CHECK (source IN ('ia','mindat')),
    nom              TEXT NOT NULL,
    pays             TEXT,
    latitude         REAL,
    longitude        REAL,
    mindat_loc_id    INTEGER,
    critere          TEXT,                                 -- pourquoi cette localité
    cree_le          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    statut           TEXT NOT NULL DEFAULT 'en attente'
                     CHECK (statut IN ('en attente','validée','rejetée'))
);

CREATE INDEX IF NOT EXISTS idx_origine_specimen ON origine_proposee(specimen_id);

-- Journal des reconnaissances (chaque appel payant), même sans hypothèse : sans lui,
-- « reconnaitre.py --tous » relancerait indéfiniment un spécimen resté sans réponse.
CREATE TABLE IF NOT EXISTS reconnaissance (
    id               INTEGER PRIMARY KEY,
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    photos           TEXT NOT NULL,                        -- identifiants des photos envoyées, ex. « 3,4,7 »
    modele           TEXT NOT NULL,
    hypotheses       INTEGER NOT NULL,
    jetons_entree    INTEGER,
    jetons_sortie    INTEGER,
    remarques        TEXT,
    cree_le          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX IF NOT EXISTS idx_reconnaissance_specimen ON reconnaissance(specimen_id);

-- Annonces comparables (même espèce, localité proche) relevées sur un site de vente.
-- Le prix d'une enchère en cours n'est pas un prix de marché : seul statut = 'vendu' en est un.
CREATE TABLE IF NOT EXISTS comparable (
    id               INTEGER PRIMARY KEY,
    specimen_id      INTEGER NOT NULL REFERENCES specimen(id) ON DELETE CASCADE,
    site             TEXT NOT NULL,
    code             TEXT NOT NULL,                        -- référence de l'annonce sur le site
    url              TEXT,
    titre            TEXT,
    localite         TEXT,
    taille           TEXT,                                 -- classe du site, ex. « Miniature (4.5-7 cm) »
    prix             REAL,
    devise           TEXT,
    statut           TEXT CHECK (statut IN ('en vente','vendu')),
    encheres         INTEGER,
    fin              TEXT,                                 -- fin d'enchère telle qu'affichée
    vu_le            TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (specimen_id, site, code)
);

CREATE INDEX IF NOT EXISTS idx_specimen_localite ON specimen(localite_id);
CREATE INDEX IF NOT EXISTS idx_se_espece ON specimen_espece(espece_id);
CREATE INDEX IF NOT EXISTS idx_photo_specimen ON photo(specimen_id);

CREATE TRIGGER IF NOT EXISTS specimen_modifie AFTER UPDATE ON specimen
BEGIN
    UPDATE specimen SET modifie_le = datetime('now','localtime') WHERE id = NEW.id;
END;

-- Vue d'inventaire : une ligne par spécimen (recréée à chaque init pour suivre les corrections)
DROP VIEW IF EXISTS inventaire;
CREATE VIEW inventaire AS
SELECT s.numero,
       (SELECT group_concat(e.nom || COALESCE(' (' || se.variete || ')', ''), ', ')
          FROM specimen_espece se JOIN espece e ON e.id = se.espece_id
         WHERE se.specimen_id = s.id AND se.principale = 1)      AS espece_principale,
       (SELECT group_concat(e.nom, ', ')
          FROM specimen_espece se JOIN espece e ON e.id = se.espece_id
         WHERE se.specimen_id = s.id AND se.principale = 0)      AS associees,
       l.nom AS localite, l.region, l.pays,
       s.type,
       CASE WHEN coalesce(s.longueur_mm, s.largeur_mm, s.hauteur_mm) IS NOT NULL    -- printf('%g', NULL) donne 0
            THEN (CASE WHEN s.longueur_mm IS NULL THEN '?' ELSE printf('%g', s.longueur_mm) END) || ' × ' ||
                 (CASE WHEN s.largeur_mm  IS NULL THEN '?' ELSE printf('%g', s.largeur_mm)  END) || ' × ' ||
                 (CASE WHEN s.hauteur_mm  IS NULL THEN '?' ELSE printf('%g', s.hauteur_mm)  END) END AS dimensions_mm,
       s.masse_g, s.qualite, s.acquisition, s.canal, s.lieu_achat, s.vendeur, s.date_acquisition,
       s.prix_paye, s.devise, s.frais, s.ref_annonce, s.url_annonce,
       s.emplacement,
       (SELECT count(*) FROM photo p WHERE p.specimen_id = s.id) AS photos,
       s.statut, s.date_sortie, s.destinataire, s.prix_sortie, s.notes_sortie,
       s.masse_eau_g, s.valeur_estimee,
       CASE WHEN s.masse_g > s.masse_eau_g                 -- eau à 20 °C : 0,998 g/cm³
            THEN round(0.998 * s.masse_g / (s.masse_g - s.masse_eau_g), 3) END AS densite_mesuree
  FROM specimen s
  LEFT JOIN localite l ON l.id = s.localite_id;

-- Accord entre IA et identification validée (taux de réussite de la reconnaissance)
CREATE VIEW IF NOT EXISTS performance_ia AS
SELECT p.modele,
       count(*)                                                    AS propositions_rang1,
       sum(EXISTS (SELECT 1 FROM specimen_espece se JOIN espece e ON e.id = se.espece_id
                    WHERE se.specimen_id = p.specimen_id AND se.principale = 1
                      AND e.nom = p.espece_nom COLLATE NOCASE))    AS correctes
  FROM proposition_ia p
 WHERE p.rang = 1
   AND EXISTS (SELECT 1 FROM specimen_espece se
                WHERE se.specimen_id = p.specimen_id AND se.principale = 1)  -- seulement les spécimens validés
 GROUP BY p.modele;

-- Statistiques par espèce
CREATE VIEW IF NOT EXISTS par_espece AS
SELECT e.nom, e.formule, e.systeme,
       count(DISTINCT se.specimen_id)                       AS specimens,
       sum(se.principale)                                   AS comme_principale
  FROM espece e
  LEFT JOIN specimen_espece se ON se.espece_id = e.id
 GROUP BY e.id
 ORDER BY specimens DESC, e.nom;
