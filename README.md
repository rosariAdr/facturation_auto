# facturation_auto

Factures mensuelles d'un formateur indépendant, à partir de son agenda de cours, des tarifs de chaque école et d'un gabarit de facture XLSX. Un module Python force les invariants du gabarit, et un protocole garde les validations humaines (PCF).

> **État au 13/12/2026** : v0.2.0. Les lots 0 (socle) et 1 (facturation du mois de bout en bout) sont livrés, avec le début du lot 2 (page de suivi, brouillons de mail, règles proposées, rejeu). Recette : [references/RECETTE.md](references/RECETTE.md). Lots et critères : [references/ROADMAP.md](references/ROADMAP.md). Ordre de travail : [references/PLAN_ATTAQUE.md](references/PLAN_ATTAQUE.md). Décisions : [references/ADR.md](references/ADR.md).

## Ce que l'outil fait aujourd'hui

| Capacité | Statut | Comment |
|---|---|---|
| Créer, situer et vérifier un profil | Disponible | `facturation profil init`, `chemin`, `verifier` |
| Enregistrer l'adresse iCal secrète de l'agenda | Disponible | `facturation profil agenda` ; l'adresse est lue par `agenda lire`, `preparer` et `audit`, jamais affichée |
| Aperçu d'une facture décrite par une spec JSON | Disponible | `python scripts/nouvelle_facture.py <spec> --dry-run` ; montants en décimal, spec mal formée refusée dès l'aperçu |
| Écrire la facture dans le classeur de l'école, avec contrôle après écriture | Disponible | `python scripts/nouvelle_facture.py <spec>` (refuse d'écraser une facture existante) |
| Contrôler le MASTER (`Cours`, `Sessions`) en lecture seule | Disponible | `python scripts/check_coherence.py` |
| Lire l'agenda des cours (récurrences, exceptions, changement d'heure) | Disponible (F-10) | `facturation agenda lire --mois AAAA-MM` (ou `--fichier agenda.ics`) ; l'adresse iCal n'est jamais affichée |
| Préparer les brouillons du mois pour les écoles du lot (une facture par école ou par contrat), avec blocages, avertissements et file à classer | Disponible (F-16a) | `facturation preparer [--mois AAAA-MM] [--ecoles ABC,ECO] [--fichier agenda.ics] [--date-emission JJ/MM/AAAA\|defaut]` (date d'émission par défaut : le 1er du mois suivant ; une date choisie se garde aux préparations suivantes du mois, F-75) ; écrit sous `_sorties/<AAAA-MM>/`, jamais dans le MASTER ; code 3 tant qu'il reste une action « À FAIRE » |
| Relire l'aperçu du mois, ou d'une facture | Disponible (F-16a) | `facturation apercu [--facture F1] [--ouvrir]` : relit la préparation sans relire l'agenda ni rien écrire ; aperçus en texte seulement |
| Lire le MASTER avec contrôle des onglets et des colonnes, écrire avec sauvegarde et verrou | Disponible (F-11) | Utilisé par `preparer`, `audit`, `registre`, `classer` et `emettre` ; écrivent dans le MASTER : `registre` (`Factures`), une règle gardée par `classer` (`Correspondances`) et `emettre` (`Sessions` et `Factures`) |
| Proposer le numéro de facture suivant | Disponible (F-15) | Indicatif dans l'aperçu (« numéro probable ») ; le numéro est attribué à l'émission (`facturation emettre`), jamais réutilisé |
| Facture d'une page jusqu'à 18 séances, sauts de page maîtrisés au-delà, mentions lisibles | Disponible (F-18) | Automatique dans `nouvelle_facture.py` |
| Classer les créneaux de l'agenda (code d'événement, intitulé exact, préfixe ; sinon file à classer) | Disponible (F-12) | Appliqué par `preparer` et `audit` ; un créneau non reconnu va dans `a_classer.txt` et n'est jamais facturé |
| Calculer les heures facturables (agenda, coefficient, forfait, tranches) et lire le taux d'une ligne de Tarifs | Disponible (F-13, F-13b) | Appliqué par `preparer` et `audit` ; le taux se lit aussi en texte (« 60 €/h »), jamais inventé |
| Lire les règles de facturation par école (rythme, cycle, délai de paiement, contrat, bon de commande) | Disponible (F-14) | Appliquées par `preparer` (période, échéance, contrat, blocages) et `audit` ; une ligne par contrat |
| Auditer l'agenda contre le facturé (`Sessions`) | Disponible (F-19) | `facturation audit` avec `--mois AAAA-MM`, ou `--du JJ/MM/AAAA --au JJ/MM/AAAA` (du 1er du mois M−3 à hier par défaut), `--ecoles` ; rapport `.txt` et `.csv` sous `_sorties/audits/`, rien écrit dans le MASTER |
| Tenir le registre `Factures` : échéances, retards, dates d'envoi et de paiement, numéros manquants | Disponible (F-25) | `facturation registre` (factures échues en tête, anomalies, `--trous`) ; `registre initialiser`, `envoyee`, `payee`, `note`, `manquant` montrent l'avant et l'après, puis écrivent sur « oui » (ou `--oui`), avec sauvegarde ; la ligne d'une facture émise est créée par `facturation emettre` |
| Classer un créneau, corriger une préparation (exclure, inclure, bon de commande), garder une règle | Disponible (F-16b) | `facturation classer [--mois AAAA-MM]` (créneau par créneau, puis « Garder comme règle ? ») ; `facturation corriger (--exclure S<n> --raison … \| --inclure S<n>\|F<n> \| --bon-commande F<n>=REF \| --annuler DEC_ID)` ; relancer ensuite `facturation preparer` |
| Valider chaque facture, puis l'émettre (numéro, onglet, journal `Sessions`, registre, PDF), avec reprise après un arrêt | Disponible (F-17, ADR021) | `facturation valider [--mois AAAA-MM] [--fichier agenda.ics]` (oui / non / corriger, facture par facture) ; `facturation emettre [--mois AAAA-MM] [--dry-run]` (plan, « oui », puis émission ; relancer après un arrêt reprend sans rien doubler) ; `facturation etat` ; `emettre --abandonner N° --raison …`. Rien n'est envoyé : la liste est dans `a_envoyer.txt` |
| Tenir le suivi `Cours` | Disponible (F-17b) | Mis à jour par `facturation emettre` (heures facturées, heures à facturer, N° de facture lié) ; une ligne introuvable, en double ou à formule est laissée à faire à la main, avec un avertissement, sans bloquer la facture |
| Signaler une séance modifiée après émission | Disponible (F-23) | `facturation recontroler [--mois AAAA-MM] [--fichier agenda.ics]`, puis `facturation signalements` et `signalements traiter ID --suite …` ; rien n'est modifié : la correction se fait par un avoir, jamais en modifiant la facture émise (avis de l'expert-comptable, ADR036), et l'avoir reste à faire à la main |
| Préparer le 20, rappeler le 25 et du 28 à la fin du mois | Disponible (F-20, ADR027, ADR035) | `facturation tache installer` (une fois, avec confirmation) : la tâche planifiée prépare et notifie seule, sans jamais valider ni émettre ; `facturation tache etat`, `tache executer --simuler --date JJ/MM/AAAA` |
| Mentions légales de l'ADR030 (échéance, contrat, NDA, pénalités, 40 €…) | Disponible (F-24) | Écrites par `nouvelle_facture.py` ; refus si le NDA ou « EI » manque ; dans la préparation, leur absence bloque le brouillon |
| Sorties JSON pour un pilote LLM, fichier de décisions (le LLM choisit une ligne existante du MASTER, jamais un montant), rejeu du journal | Disponible (F-61) | `--json` sur `preparer`, `apercu`, `classer` (file à classer et lignes candidates), `registre`, `signalements` ; `facturation decisions appliquer FICHIER.json [--dry-run \| --oui] [--json]` (confiance ≥ 0,90 appliquée, sinon code 4 « à demander à Adrian ») ; `facturation decisions journal --mois AAAA-MM`. Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) |
| Appli .exe | Abandonnée (ADR040) | Le terminal et le LLM suffisent |
| Formulaire d'onboarding à envoyer aux écoles | Idée | — |
| Page de suivi : factures émises, payées, échues, heures non facturées, anomalies, CA par école, volumes contractuels, heures des bons de commande | Disponible (F-35, F-65) | `facturation suivi [--mois AAAA-MM] [--ouvrir]` ; page HTML sous `_sorties/suivi/`, rien écrit dans le MASTER |
| Brouillons de mail des factures émises, relances de paiement à 30 et 45 jours | Disponible (F-32, F-66) | `facturation brouillons [--mois AAAA-MM] [--relances] [--json]` : prépare objet, corps, destinataires (`Écoles`), PDF et canal d'envoi ; Claude crée les brouillons dans Gmail ; rien n'est envoyé ni écrit dans le MASTER. Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) § 7 |
| Rejouer un mois déjà facturé sur une copie et le comparer aux factures émises (non-régression) | Disponible (F-64) | `facturation rejouer figer --mois AAAA-MM` fige les attendus, puis `facturation rejouer --mois AAAA-MM [--decisions F] [--a-la-main N°] [--json]` (factures faites à la main : `_recette/a_la_main.txt`) ; attendus et rapports sous `<racine>/<ENTITE>/_recette/`, hors dépôt ; jamais de validation ni d'émission ; codes 0 identique, 5 écarts, 6 attendus absents. Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) § 8 |
| Taux du MASTER, seule source des taux, exportés pour les autres récapitulatifs | Disponible (F-67) | `facturation taux [--json] [--exporter]` : lit l'onglet `Tarifs` sans rien écrire dans le MASTER ; `--exporter` écrit `<racine>/<ENTITE>/_sorties/taux/taux.json` (horodaté, empreinte du MASTER, sans SIRET, IBAN ni BIC), aussi rafraîchi chaque jour par la tâche planifiée. Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) § 9 |
| Registre des factures recopié dans la base Notion « Registre des factures » | Disponible (F-68) | `facturation registre --notion` : par facture, clé (le N°), empreinte et propriétés de la base ; Claude recopie avec son connecteur (skill pilote), sans doublon ni suppression. Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) § 10 |
| Fiches école et règles du MASTER proposées par le LLM à partir des pièces (contrat, bon de commande, mail de taux, facture passée) | Disponible (F-60, F-63) | `facturation regles proposer --fichier F.json [--dry-run \| --oui] [--seuil 0.90] [--mois AAAA-MM] [--agenda AGENDA.ics] [--json]` : contrôle le fichier (onglets et colonnes du schéma, clé stable, aucune valeur bancaire, chaque valeur citée dans l'extrait de sa pièce), l'essaie sur une copie hors dépôt en préparant le mois avant et après, puis n'écrit au MASTER (sauvegarde datée, journal) que les lignes de confiance ≥ 0,90, sans taux, montant ni conflit de pièces, qui ne changent aucun montant des brouillons en cours ; les autres : code 7 « à demander à Adrian ». Format : [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) § 11 |

## Où vit quoi (ADR025)

| Quoi | Où |
|---|---|
| Méthode de travail (branches, commits, tickets, tests, PR, release, déploiement) | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Règles des agents et règles non négociables | [AGENTS.md](AGENTS.md) |
| Décisions et leurs raisons | [references/ADR.md](references/ADR.md) |
| Lots, critères de sortie, critères d'acceptation des fonctionnalités | [references/ROADMAP.md](references/ROADMAP.md) |
| Comment facturer, pas à pas | [references/PROC00_pcf.md](references/PROC00_pcf.md) |
| Données réelles : écoles, taux, règles, coordonnées | Le MASTER de l'entité, dans la racine de données, hors dépôt (ADR026) |
| Secrets : profil et adresse iCal | `%APPDATA%\facturation\`, hors dépôt |
| Avancement : statuts, banque de tests, journal de bord | Notion (second cerveau du projet) |

Le dépôt ne contient **aucune donnée réelle** : ni nom d'école, ni adresse, ni SIRET, ni IBAN, ni montant. Le gabarit est vide de toute coordonnée ; le module les lit dans `MASTER.Coordonnées` au moment de l'exécution.

## Le dépôt

```
facturation_auto/
├── pyproject.toml                paquet `facturation-auto`, commande `facturation`
├── facturation/
│   ├── pcf_format.py             module de format (gabarit, encadrés, séances, contrôles)
│   ├── facture.py                une facture décrite par une spec : aperçu, refus, écriture, contrôle
│   ├── config.py                 profil utilisateur (TOML hors dépôt)
│   ├── verification.py           contrôles de l'installation
│   ├── agenda.py, master.py, sessions.py, classement.py, heures.py, regles.py, numerotation.py
│   │                             lecture de l'agenda et du MASTER, calculs du lot 1
│   ├── preparation.py, decisions.py, audit.py, registre.py
│   │                             préparation du mois, audit, registre des factures
│   ├── fichiers.py, chemins.py, journal.py   écritures sûres, chemins des sorties, journaux
│   ├── cli.py                    commande `facturation`
│   ├── commandes/                une sous-commande par module (profil, agenda, preparer, audit, registre)
│   └── assets/
│       └── PCF_facture_standard.xlsx   gabarit commun, sans données
├── scripts/
│   ├── nouvelle_facture.py       spec JSON → facture
│   ├── check_coherence.py        contrôles du MASTER (lecture seule)
│   └── build_template.py         reconstruction du gabarit (maintenance)
├── tests/                        pytest : unit, integration, regression, e2e (données fictives)
├── examples/
│   ├── profil_exemple.toml
│   ├── spec_exemple.json
│   └── factures_par_bon_de_commande.py   plusieurs factures depuis des bons de commande (fictif)
├── references/                   décisions, feuille de route, protocole, format, MASTER, onboarding, glossaire, recette
├── CONTRIBUTING.md               méthode de travail
├── AGENTS.md                     règles des agents (Claude Code et Codex)
└── SKILL.md                      point d'entrée skill Claude Code
```

## Installation

Python 3.11 ou plus.

```bash
git clone git@github.com:rosariAdr/facturation_auto.git
cd facturation_auto
python -m pip install -e ".[dev]"
```

LibreOffice sera nécessaire pour l'export PDF (lot 1).

## Profil utilisateur

Chaque personne qui facture a son profil : entité, agenda, racine de données, jour et heure de préparation, moteur PDF. Il est rangé hors du dépôt, par défaut dans `%APPDATA%\facturation\profil.toml` sous Windows (`~/.config/facturation/profil.toml` ailleurs, ou le chemin de `FACTURATION_PROFIL`).

```bash
facturation profil init --nom "Prénom Nom" --entite ROSARI --racine "G:/Mon Drive/Factures"
facturation profil agenda      # colle l'adresse iCal secrète, sans l'afficher
facturation profil verifier
```

L'adresse iCal secrète se trouve dans Google Agenda (navigateur) : survoler l'agenda de cours dans la colonne de gauche, cliquer sur les trois points, « Paramètres et partage », puis copier « Adresse secrète au format iCal ». `profil agenda` la range dans `agenda.secret`, à côté du profil, jamais dans le dépôt.

`verifier` contrôle sans rien écrire : dossier de données et MASTER, onglets, coordonnées de l'émetteur, destinataires incomplets, gabarit, adresse iCal secrète (jamais affichée), LibreOffice. Il signale aussi un onglet de suivi que l'outil ignore faute de colonne, et ce qu'un enregistrement du MASTER par l'outil perdrait (contrôle fait sur une copie). Code de retour 1 en cas d'erreur bloquante. Exemple commenté : [examples/profil_exemple.toml](examples/profil_exemple.toml).

Valeurs par défaut du profil : préparation le 20 du mois à 16 h (ADR027), factures datées du 1er du mois suivant, agenda lu par adresse iCal, PDF par LibreOffice. Un profil écrit avant F-20 porte `jour = 25` en clair : il reste valide, et `facturation profil verifier` demande de passer à 20.

## Racine de données

Elle contient `<ENTITE>/<ENTITE>_MASTER.xlsx` : voir [references/MASTER_SCHEMA.md](references/MASTER_SCHEMA.md). Les scripts la résolvent dans cet ordre : `--data-root` > `--profil` > variable `PCF_DATA_ROOT` > profil par défaut s'il existe > dossier courant.
| Interface de validation du mois : factures, blocages expliqués, créneaux et questions tranchés d'un clic dans un Artifact privé | Disponible (F-80, ADR043) | `facturation interface --mois AAAA-MM --json` (lecture seule) ou `--html` (page sous `_sorties/<AAAA-MM>/`) ; `facturation interface clics --fichier clics.json` transforme les clics relus en fichier de décisions et en validations à l'empreinte vue. Procédure : [references/INTERFACE_VALIDATION.md](references/INTERFACE_VALIDATION.md) |

## Usage aujourd'hui

Aperçu, puis écriture, d'une facture décrite par une spec JSON ([format](examples/spec_exemple.json)) :

```bash
python scripts/nouvelle_facture.py ma_spec.json --dry-run
python scripts/nouvelle_facture.py ma_spec.json
```

Contrôler le MASTER avant d'émettre :

```bash
python scripts/check_coherence.py --entite ROSARI --sessions
```

Préparer le mois, relire les aperçus, auditer et suivre les factures (lot 1, en cours) :

```bash
facturation preparer --mois 2026-12          # brouillons et aperçus sous <racine>/<ENTITE>/_sorties/2026-12/
facturation apercu --mois 2026-12 --facture F1
facturation audit                            # du 1er du mois M−3 à hier
facturation registre --echues
facturation registre payee R_ABC008 --le 15/01/2027   # montre l'avant et l'après, puis demande « oui »
```

Aucune de ces commandes n'envoie quoi que ce soit. `preparer`, `apercu` et `audit` n'écrivent rien dans le MASTER ; les actions de `registre` n'y écrivent que l'onglet `Factures`, après validation. Le protocole complet, et ce qui reste manuel : [references/PROC00_pcf.md](references/PROC00_pcf.md).

### Page de suivi (F-35)

```bash
facturation suivi                    # tout le registre, audit du 1er du mois M−3 à hier
facturation suivi --mois 2026-12 --ouvrir
facturation brouillons --mois 2026-12  # brouillons de mail à créer dans Gmail ; rien n'est envoyé
facturation brouillons --relances      # relances des factures échues depuis 30 ou 45 jours
```

### Taux et registre pour les autres outils (F-67, F-68)

```bash
facturation taux --exporter          # <racine>/<ENTITE>/_sorties/taux/taux.json, lu par les récapitulatifs (Drive)
facturation registre --notion        # lignes de la base Notion « Registre des factures », recopiées par Claude
```

### Rejouer un mois passé (F-64)

```bash
facturation rejouer figer --mois 2026-11   # attendus des factures émises, lus sans rien écrire dans le MASTER
facturation rejouer --mois 2026-11         # rejeu sur une copie hors dépôt, comparaison, rapport
```

`figer` écrit `<racine>/<ENTITE>/_recette/attendus/<AAAA-MM>.json` (N°, école, séances, heures, taux, échéance, total) ; un fichier déjà figé ne se remplace qu'avec `--remplacer`. Le rejeu copie le dossier de l'entité dans un dossier temporaire, y retire les traces des factures du mois, prépare le mois sur la copie avec l'agenda du profil (ou `--fichier`), applique au besoin un fichier de décisions (`--decisions`), puis compare chaque brouillon aux attendus. Rapport sous `_recette/rapports/` ; codes 0 (identique), 5 (écarts, chacun avec sa nature et sa cause probable), 6 (attendus absents). La vraie racine ne reçoit que ce rapport.

La commande lit le MASTER (`Factures`, `Sessions`, `Cours`, `Devis`) et l'agenda sans rien y écrire, puis écrit une page HTML autonome sous `<racine>/<ENTITE>/_sorties/suivi/` (`suivi.html`, ou `suivi_AAAA-MM.html`) et affiche son chemin ; `--ouvrir` l'ouvre dans le navigateur, sans serveur. La page montre les factures émises, payées et échues, les heures faites et pas encore facturées, les anomalies et les créneaux non reconnus, le chiffre d'affaires par école, puis les heures facturées contre le volume contractuel de `Cours` (sans alerte), et enfin le bloc « Bons de commande » (F-65) : par ligne de l'onglet `Devis`, le n° du bon (`PO reçu`), les heures commandées (colonne facultative `Heures commandées (h)`, sinon « heures non renseignées »), les heures facturées (lignes de `Sessions` des N° de `N° Facture générée`) et les heures restantes, sans alerte ni seuil (voir `references/MASTER_SCHEMA.md`). Chaque chiffre porte son origine (calculé par le moteur, proposé par le LLM, validé par Adrian), sa source et la date de génération ; l'accent est réservé à ce qui attend une action (facture échue, anomalie). Page figée, imprimable, sans JavaScript : la relancer pour la mettre à jour. Code 3 si une action attend, 0 sinon. Couleurs et polices : `facturation/jetons.py`, seule source.

En Python (les codes, montants et références sont fictifs) :

```python
from datetime import date
from openpyxl import Workbook
from facturation import pcf_format as fmt

fmt.set_data_root("/chemin/vers/Factures")
wb = Workbook(); wb.remove(wb.active)
ws = fmt.clone_template(wb, "R_ABC010 Sept 2026", entite="ROSARI")
fmt.apply_emetteur(ws, entite="ROSARI")
fmt.apply_destinataire(ws, dest=fmt.get_destinataire("ABC", entite="ROSARI"), entite="ROSARI")
fmt.apply_metadata(ws, n_facture="R_ABC010", date_emission=date(2026, 10, 1),
                   entite="ROSARI", ref_bon_commande="BC-EXEMPLE-0001")
fmt.place_sessions(ws, "ABC", groups=[
    ("M1", "Statistiques — groupe A", [(date(2026, 9, 15), 3.5, 50)]),
], entite="ROSARI")
fmt.apply_mentions(ws, entite="ROSARI", date_emission=date(2026, 10, 1))  # échéance : +30 jours
fmt.apply_rib(ws, entite="ROSARI")
fmt.apply_print_setup(ws, entite="ROSARI")
wb.save("facture.xlsx")
print(fmt.post_mortem(ws, entite="ROSARI"))
```

L'entité est toujours un argument nommé (`entite=…`) : il n'y a pas d'entité par défaut. `apply_mentions` exige une ligne `Info` / `NDA` dans `MASTER.Coordonnées`.

## Gabarit

Une mise en page unique, `facturation/assets/PCF_facture_standard.xlsx`, pour toutes les entités : seules les informations de l'émetteur changent. Une entité peut avoir son propre gabarit `PCF_facture_<ENTITE>.xlsx`, prioritaire s'il existe. Plan des cellules, mentions, pièges : [references/FORMAT.md](references/FORMAT.md).

## Tests

```bash
python -m pytest                  # toute la banque (la porte)
python -m pytest -m unit          # fonctions pures : profil, agenda, MASTER, règles, clonage du gabarit
python -m pytest -m integration   # scripts et commande facturation
python -m pytest -m regression    # format et rendu des factures
python -m pytest -m recette       # facture complète, vérifiée sur le fichier relu
python -m pytest -m e2e tests/e2e # bout en bout en vrai navigateur (Playwright), voir ci-dessous
```

**Tests de bout en bout (F-33).** Ils ouvrent la page de suivi dans Chromium et rejouent un parcours complet (`preparer`, fichier de décisions fixe à la place du LLM, `valider`, `emettre`, `suivi`) sur données fictives. Playwright est une dépendance facultative :

```bash
python -m pip install -e ".[dev,e2e]"
python -m playwright install chromium     # une fois par poste : télécharge le navigateur
python -m pytest -m e2e tests/e2e
```

Sans Playwright, ces tests sont sautés et le reste de la banque tourne comme avant. Sans LibreOffice, le parcours produit son PDF par le convertisseur fictif des tests et le signale par un avertissement.

Tous les tests tournent sur des données fictives créées à la volée. Un défaut connu peut être marqué `xfail` strict : il reste visible dans le rapport et fait échouer la suite le jour où il est corrigé, pour rappeler de retirer le marqueur (les défauts T-FMT-07 du gabarit ont été corrigés par F-18). GitHub Actions rejoue la banque à chaque pull request et à chaque push sur `main`, `dev` et les branches de travail (`feat/**`, `fix/**`, `chore/**`), sous Windows et Ubuntu, avec Python 3.11 et 3.12. Le rendu PDF est sauté si LibreOffice est absent. Un job à part, facultatif, lance les tests de bout en bout sous Ubuntu.

## Documentation

| Fichier | Contenu |
|---|---|
| [references/ADR.md](references/ADR.md) | Décisions en vigueur, ADR001 à 043 |
| [references/ADR_NA.md](references/ADR_NA.md) | Décisions remplacées (`NA_ADRxxx`), pour la piste d'audit |
| [references/ROADMAP.md](references/ROADMAP.md) | Lots, critères de sortie, fonctionnalités et critères d'acceptation |
| [references/PLAN_ATTAQUE.md](references/PLAN_ATTAQUE.md) | Ordre, dépendances, fichiers et effort des fonctionnalités restantes, décisions attendues |
| [references/PROC00_pcf.md](references/PROC00_pcf.md) | Le protocole : aujourd'hui, puis la cible du lot 1 |
| [references/FORMAT.md](references/FORMAT.md) | Gabarit, mentions, invariants, API du module |
| [references/MASTER_SCHEMA.md](references/MASTER_SCHEMA.md) | Structure du MASTER : onglets et colonnes, ce que l'outil lit et écrit, onglets encore prévus |
| [references/ONBOARDING.md](references/ONBOARDING.md) | Ajouter une école |
| [references/GLOSSAIRE.md](references/GLOSSAIRE.md) | Vocabulaire du projet |
| [references/RECETTE_DOC.md](references/RECETTE_DOC.md) | Vérifier que la documentation suffit, sur un exemple fictif |
| [CHANGELOG.md](CHANGELOG.md) | Historique des versions |
| [references/INTERFACE_VALIDATION.md](references/INTERFACE_VALIDATION.md) | Interface de validation : générer, publier, relire les clics (F-80) |
| [references/FORMAT_DECISIONS.md](references/FORMAT_DECISIONS.md) | Sorties `--json` et fichier de décisions d'un LLM (F-61) : schéma versionné, refus, rejeu |

## Conventions

La méthode de travail (branches `main` / `dev` / `type/F-xx-…`, Conventional Commits, tickets, porte de tests, PR, release, déploiement) est dans [CONTRIBUTING.md](CONTRIBUTING.md) ; les règles des agents et les règles non négociables, dans [AGENTS.md](AGENTS.md). Claude Code lit les deux par `.claude/CLAUDE.md`.
