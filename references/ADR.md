# ADR — Architecture Decision Records

**Dernière mise à jour** : 2026-12-11

> **Ce fichier fait foi pour toutes les décisions du projet** (ADR025). Il réunit les ADR001 à 011 (v1), les ADR012 à 024 (v2, rapatriés du journal de décisions Notion le 23/11/2026) et les décisions suivantes. Notion n'en garde que l'index.
>
> Une décision actée ne se réécrit pas : si elle change, un nouvel ADR la remplace et le statut de l'ancien est mis à jour. **Ce fichier ne garde que les décisions en vigueur**, entières ou en partie. Une décision entièrement remplacée passe dans [ADR_NA.md](ADR_NA.md), renommée `NA_ADRxxx` avec son numéro d'origine (piste d'audit), et un renvoi vers celle qui la remplace (choix d'Adrian du 11/12/2026). Format : **Contexte** → **Décision** → **Conséquences** → **Alternatives écartées**.
>
> Aucune donnée réelle ici (règle de `AGENTS.md` §7) : les exemples sont fictifs. Les règles propres à chaque école vivent dans le MASTER (ADR026).

---

## Index

Décisions en vigueur. Celles qui ne le sont plus (NA_ADR008, 009, 017, 020, 022, 024) sont dans [ADR_NA.md](ADR_NA.md).

| # | Sujet | Statut |
|---|---|---|
| ADR001 | Étanchéité totale ROSARI / KAUR | Acté |
| ADR002 | Numérotation `R_/K_<ECOLE><NNN>` | Acté, complété par ADR029 |
| ADR003 | Onglet Sessions en ajout seul | Acté, amendé le 26/10/2026 |
| ADR004 | Excel + openpyxl, pas HTML→PDF | Acté |
| ADR005 | Source de vérité = MASTER, pas l'agenda | Acté |
| ADR006 | Migration partielle Tiime/Shine après la v1.0 | Acté (intention), précisé par ADR033 |
| ADR007 | Dépôt Git privé géré par Claude Code | Acté ; modèle de branches remplacé par `AGENTS.md` §1 |
| ADR010 | Nomenclature des fichiers .md | Acté pour le dépôt ; `CONTEXT.md` abandonné (ADR026) |
| ADR011 | Onboarding d'une école en checklist | Acté |
| ADR012 | Exécution par le code, pas par MCP | Acté, amendé par ADR040 |
| ADR013 | Fichiers plats : ni base de données ni serveur | Acté |
| ADR014 | Multi-utilisateur par configuration | Acté (remplace ADR008) |
| ADR015 | Gabarit unique par entité + règles par école | Acté |
| ADR016 | Rapprochement agenda : code, sinon table Correspondances | Acté, précisé par ADR028 |
| ADR018 | Ordre de livraison : moteur, appli, Parv | Acté ; lot 2 redéfini par ADR040 (jonction LLM, plus d'appli) |
| ADR019 | Lecture de l'agenda par adresse iCal secrète | Acté |
| ADR021 | PDF par LibreOffice sans interface | Acté |
| ADR023 | Tests : pytest, Playwright et banque de tests documentée | Acté ; volet Playwright recentré par ADR040 sur la page de suivi et un parcours de bout en bout |
| ADR025 | La documentation fait foi dans le dépôt | Acté (23/11/2026) |
| ADR026 | Les règles réelles des écoles vivent uniquement dans le MASTER | Acté (23/11/2026) |
| ADR027 | Calendrier mensuel : préparation le 20, rappels, émission au 1er | Acté (23/11/2026), précisé par ADR035 |
| ADR028 | Classement des créneaux : file à classer, règles gardées au choix | Acté (23/11/2026) |
| ADR029 | Numérotation : codes conservés, aucun numéro réutilisé | Acté (23/11/2026) |
| ADR030 | Contenu légal de la facture | Acté (23/11/2026) |
| ADR031 | Émission : validation par facture, reprise, suivi d'envoi et de paiement | Acté (23/11/2026), précisé par ADR034 |
| ADR032 | Lot 2 : le design d'abord, deux postes, un seul écrivain | Remplacé par ADR040 pour l'appli et la phase de design ; un seul poste écrivain par MASTER et brouillons Gmail toujours en vigueur |
| ADR033 | Facturation électronique : Tiime pour la réception | Acté (23/11/2026) |
| ADR034 | État d'exécution et émission | Acté (28/11/2026) |
| ADR035 | Tâche quotidienne et notifications | Acté (28/11/2026) |
| ADR036 | Valeurs métier du lot 1 validées le 28/11/2026 | Acté (28/11/2026), point (b) tranché par ADR037 |
| ADR037 | Directives du 02/12/2026 : gabarit, tranches, dossiers, messages, calendrier | Acté (02/12/2026), critère de F-28 précisé par ADR038, D3 précisé par ADR039 |
| ADR038 | Facture d'une école rangée dans le classeur d'un autre dossier | Acté (03/12/2026) |
| ADR039 | Tranches horaires : couverture d'une tranche, séance entamée en file à classer | Acté (03/12/2026) |
| ADR040 | Le LLM fait la jonction, le code calcule (amende ADR012) | Acté (10/12/2026) |
| ADR041 | Règles de développement du 11/12/2026 : CONTRIBUTING.md, aucune attribution d'outil, release et déploiement (précise ADR023 et ADR025) | Acté (11/12/2026) |
| ADR042 | Un taux nouveau cité dans un contrat s'écrit seul ; un écart avec le MASTER va à Adrian, le contrat prime (précise ADR040) | Acté (11/12/2026) |
| ADR043 | Interface de validation : le pilote valide sur un clic de l'utilisateur, jamais n'émet | Acté (14/12/2026) |

---

# Décisions de la v1 (ADR001 à 011)

## ADR001 — Étanchéité totale ROSARI / KAUR

**Date** : 2026-04-22
**Statut** : Acté

### Contexte
Deux auto-entrepreneurs distincts (ROSARI et KAUR) avec deux SIRET et deux comptes bancaires séparés. Obligations comptables strictes : pas de mélange entre les deux entités.

### Décision
**MASTER séparés** (`ROSARI_MASTER.xlsx` + `KAUR_MASTER.xlsx`), **dossiers séparés**, **numérotations séparées**. Aucun croisement automatique.

### Conséquences
- Duplication de structure entre les deux entités (acceptable)
- Le code Python prend l'entité en paramètre explicitement
- La consolidation ne se fait que **côté tableau de bord**, en lecture seule

### Alternatives écartées
- MASTER unique avec colonne `Entité` : risque de croisement involontaire, fragilité comptable
- Tableaux de bord séparés : perte de la vision foyer

---

## ADR002 — Convention de numérotation `R_/K_<ECOLE><NNN>`

**Date** : 2026-04-26
**Statut** : Acté (à partir d'avril 2026) ; complété par ADR029 (codes, numéros manquants)

### Contexte
Avant : numérotation hétérogène (`ABC001`, `ECO002`, `1`, `2`…). Manque de lisibilité multi-entités.

### Décision
Format : `<PRÉFIXE_ENTITÉ>_<CODE_ÉCOLE><NNN>`
- `R_` pour ROSARI, `K_` pour KAUR
- Code école court, en majuscules
- Séquence de 3 chiffres **par école**, indépendante par entité

Exemples fictifs : `R_ABC001`, `K_ECO001`.

### Conséquences
- Lecture immédiate de l'entité et de l'école dans le numéro
- Séquences indépendantes par école, simples à incrémenter
- Compatibilité avec des services externes (Tiime, Shine) qui acceptent ce format

### Alternatives écartées
- Séquence globale par entité : perte de l'information école, gestion plus complexe
- Format avec année (`R_ABC_2026_001`) : trop verbeux

### Note
Les factures émises **avant avril 2026** conservent leur ancienne numérotation. Pas de renommage rétroactif.

---

## ADR003 — Onglet `Sessions` en ajout seul

**Date** : 2026-04-26
**Statut** : Acté ; amendé le 26/10/2026 (voir « Amendement »)

### Contexte
Besoin d'une piste d'audit des séances rattachées à chaque facture, pour un litige client ou un contrôle fiscal.

### Décision
Onglet `Sessions` dans chaque MASTER, en **ajout seul**. Schéma :
`Date_log | École | Période_facture | N°_Facture | Date_séance | Début | Fin | Durée_h | Promotion | Module/UE | Taux | Total HT | Summary calendrier verbatim`

### Amendement (26/10/2026, journal de décisions v2)
La mise à jour sur place est admise quand elle s'appuie sur le `N°_Facture` : une facture régénérée remplace ses propres lignes au lieu d'en ajouter de nouvelles, sinon chaque régénération duplique le journal et fausse les totaux. Hors de ce cas, aucune ligne n'est modifiée ni supprimée.

### Conséquences
- Croissance linéaire du fichier (acceptable pour 5 à 10 ans d'activité)
- Possibilité de retracer n'importe quelle facture
- Robustesse en cas de litige

### Alternatives écartées
- Un onglet par facture : multiplie les onglets, ingérable
- Stockage hors MASTER : casse le principe « MASTER = source de vérité »

---

## ADR004 — Excel + openpyxl, pas HTML→PDF

**Date** : 2026-05-04
**Statut** : Acté

### Contexte
Génération de factures sur des mises en page complexes (bandeau, encadrés, tableaux). Deux approches possibles :
1. Excel + openpyxl + export PDF
2. HTML + CSS + WeasyPrint (HTML→PDF)

### Décision
**Excel + openpyxl + LibreOffice en ligne de commande** pour l'export PDF.

### Conséquences
- Garde le contrôle sur les fichiers XLSX (édition manuelle possible si besoin)
- Compatibilité directe avec les attentes des clients
- Plus de friction sur la mise en forme via openpyxl (acceptée)
- Nécessite LibreOffice pour l'export PDF

### Alternatives écartées
- HTML→PDF : perte du XLSX éditable, dépendance à WeasyPrint
- Export Excel natif par macro VBA : non portable, dépendance à Microsoft Office

---

## ADR005 — Source de vérité = MASTER, pas l'agenda

**Date** : 2026-04-26
**Statut** : Acté

### Contexte
Confusion possible entre « ce qui est planifié dans l'agenda » et « ce qui doit être facturé ». Un cours peut être annulé, déplacé ou ajouté hors agenda.

### Décision
Le **MASTER** de chaque entité est la **source de vérité unique**. L'agenda sert à :
- détecter les séances pas encore reportées dans le MASTER ;
- documenter le `Summary calendrier verbatim` dans l'onglet `Sessions`.

### Conséquences
- Toute génération de facture consulte d'abord le MASTER
- Les écarts agenda ↔ MASTER sont normaux et documentés (séances annulées, ajoutées…)
- Les changements sont reportés dans le MASTER

### Alternatives écartées
- Agenda comme source : fragile (annulations non répercutées…)
- Double source : risque de divergence sans arbitrage clair

---

## ADR006 — Migration partielle Tiime/Shine envisagée (après la v1.0)

**Date** : 2026-05-04
**Statut** : Acté (intention long terme) ; précisé par ADR033 (Tiime retenue pour la réception des factures électroniques)

### Contexte
Outil maison utile, mais avec une charge de maintenance. Tiime ou Shine offrent la conformité fiscale et des déclarations simplifiées.

### Décision
**Approche hybride après la v1.0** :
- l'outil maison reste actif ;
- Tiime ou Shine peut être adopté **à la carte** pour certaines factures ;
- pas d'imposition d'un outil tiers : choix au cas par cas.

### Conséquences
- Réconciliation annuelle entre les deux côtés (export CSV → MASTER), F-52
- Risque de divergence à surveiller

### Alternatives écartées
- Migration totale vers un service tiers : perte du projet
- Refus de toute migration : friction de maintenance à long terme

---

## ADR007 — Dépôt Git privé géré par Claude Code

**Date** : 2026-05-04
**Statut** : Acté. Le modèle de branches ci-dessous est remplacé par celui de `AGENTS.md` §1 (`main` / `dev` / `feat|fix|chore/*`) depuis le 17/11/2026.

### Contexte
Versionner le projet pour la traçabilité, la sauvegarde et une collaboration future.

### Décision
- Dépôt **privé** d'abord, public à la v1.0 (avec données anonymisées)
- Convention d'origine : `main` (stable) / `develop` (en cours) / `feature/*` — remplacée, voir le statut
- Conventional Commits
- `.gitignore` strict : aucun `.xlsx` réel, seulement le gabarit et des exemples fictifs

### Conséquences
- Historique propre, retour arrière possible
- Avant le passage en public, vérifier que l'historique ne contient aucune donnée réelle

### Alternatives écartées
- Pas de versionnement : pas d'historique ni de retour arrière
- Dépôt public dès le départ : exposition prématurée

---

## ADR010 — Nomenclature des fichiers .md

**Date** : 2026-05-04
**Statut** : Acté pour le dépôt. La partie `CONTEXT.md` est abandonnée (ADR026) ; `TASKS.md` et `CLAUDE.md` restent des fichiers locaux sans règle propre (ADR025).

### Contexte
Cohérence entre projets personnels : un fichier permanent, un backlog, des tickets pour les gros chantiers, un fichier d'ADR.

### Décision
- ADR centralisés dans un seul fichier `ADR.md` (pas de dossier `DECISIONS/`)
- Tickets atomiques seulement pour les gros chantiers

### Conséquences
- Granularité contrôlée, pas d'explosion du nombre de fichiers

---

## ADR011 — Onboarding d'une école formalisé en checklist

**Date** : 2026-05-04
**Statut** : Acté

### Contexte
Ajouter une école demandait des étapes manuelles dispersées. Risque d'oubli systémique.

### Décision
`references/ONBOARDING.md` = checklist de A à Z : collecte légale → collecte pédagogique → création technique → facture pilote.

### Conséquences
- Onboarding reproductible ; liste claire des informations à demander à l'école

### Alternatives écartées
- Pas de processus formel : coordonnées manquantes, taux non documentés
- Process automatisé sans checklist : la collecte côté école reste humaine

---

# Décisions de la v2 (ADR012 à 024, rapatriées de Notion le 23/11/2026)

## ADR012 — Exécution par le code, pas par MCP

**Date** : 2026-10-26
**Statut** : Acté

### Contexte
La v1 s'appuyait sur Claude et ses connecteurs pour lire l'agenda et rapprocher les séances.

### Décision
Au moment de facturer, seul du code déterministe s'exécute : aucun appel MCP, aucun modèle d'IA. Claude sert à développer, tester et documenter.

### Conséquences
- Chaque règle métier devient une donnée (MASTER) ou du code testé
- Le résultat est reproductible et vérifiable
- Toute lecture d'un service extérieur (agenda, Gmail, banque) passe par du code ou par un fichier exporté

---

## ADR013 — Fichiers plats : ni base de données ni serveur

**Date** : 2026-10-26
**Statut** : Acté

### Décision
Données dans des classeurs Excel, configuration en TOML, état d'exécution en JSON Lines, tout sur le PC de l'utilisateur.

### Conséquences
- Rien à héberger ni à payer ; données lisibles et modifiables à la main
- Écriture concurrente évitée par un seul écrivain (l'outil) et une sauvegarde avant chaque écriture (voir ADR032 pour plusieurs postes)

---

## ADR014 — Multi-utilisateur par configuration (remplace ADR008)

**Date** : 2026-10-26
**Statut** : Acté

### Contexte
Adrian veut partager l'outil avec Parv (entité KAUR, son propre agenda), et peut-être d'autres formateurs plus tard.

### Décision
Chaque utilisateur a son profil local, son MASTER et son agenda ; aucune valeur d'entité en dur dans le code. Parv arrive au lot 3, les autres formateurs au lot 4.

### Conséquences
- Configuration par utilisateur construite dès le lot 0
- Étanchéité de l'ADR001 vérifiée par un test (T-CFG-01)

---

## ADR015 — Gabarit unique par entité + règles par école

**Date** : 2026-10-26
**Statut** : Acté

### Décision
Une seule mise en page, seules les informations de l'émetteur changent ; chaque école a ses règles (onglet Règles_facturation) ; un gabarit attitré n'est créé que si une école ne rentre pas dans le gabarit unique.

### Conséquences
- Une correction de format profite à toutes les écoles
- Les dérogations sont visibles dans les règles
- Depuis la v0.2, le gabarit commun est `facturation/assets/PCF_facture_standard.xlsx` ; un gabarit propre à une entité est prioritaire s'il existe (`references/FORMAT.md`)

---

## ADR016 — Rapprochement agenda : code, sinon table Correspondances (reprend ADR009)

**Date** : 2026-10-26
**Statut** : Acté (format exact du code : proposé) ; précisé par ADR028

### Décision
Un code écrit dans l'événement fait foi ; à défaut, l'intitulé est cherché dans l'onglet Correspondances (exact, puis par préfixe) ; sinon l'événement va dans la file à classer et n'est jamais facturé par défaut. Les conventions horaires de l'ADR009 deviennent les colonnes « Mode heures » et « Valeur » de Correspondances.

Format proposé du code : `#ÉCOLE-PROMO-MODULE` dans la description de l'événement, par exemple `#ABC-M1-STATS` (fictif).

### Conséquences
- L'agenda n'a pas besoin d'être modifié ; ajouter un code supprime toute ambiguïté

---

## ADR018 — Ordre de livraison : moteur, appli, Parv

**Date** : 2026-10-26
**Statut** : Acté

### Décision
Lot 1 : moteur, audit et planification pour toutes les écoles d'Adrian. Lot 2 : appli .exe. Lot 3 : Parv. La configuration multi-utilisateur est prévue dès le lot 0 pour ne rien réécrire. Détail des lots : `references/ROADMAP.md`.

---

## ADR019 — Lecture de l'agenda par adresse iCal secrète

**Date** : proposé le 2026-10-26, acté le 2026-10-29
**Statut** : Acté

### Contexte
Deux voies : l'adresse iCal secrète de l'agenda (aucun projet Google Cloud, aucune connexion OAuth, un simple fichier .ics à lire), ou l'API Google Agenda (temps réel, mais projet Google Cloud et application publiée en production pour éviter l'expiration des jetons à 7 jours).

### Décision
iCal pour le lot 1, derrière une interface qui permet de brancher l'API sans toucher au reste. L'adresse est rangée dans `agenda.secret`, à côté du profil, jamais affichée.

### Conséquences
- À vérifier au lot 1 : le délai de mise à jour du flux iCal après une modification d'agenda (test T-AGD-01)

---

## ADR021 — PDF par LibreOffice en mode sans interface

**Date** : proposé le 2026-10-26, acté le 2026-10-29
**Statut** : Acté

### Décision
LibreOffice en mode sans interface : gratuit, scriptable, même rendu chez Parv. Si le rendu diverge trop de celui d'Excel sur le PC d'Adrian, export par Excel en option (Q7, à juger lors du premier essai complet sur le PC habituel).

---

## ADR023 — Tests : pytest, Playwright et banque de tests documentée

**Date** : 2026-10-26
**Statut** : Acté

### Décision
Tests unitaires, d'intégration et de non-régression avec pytest ; tests d'utilisation de l'appli avec Playwright ; chaque test inscrit dans la banque de tests avec sa nature et son dernier résultat, pour être rejoué à chaque évolution.

---

# Décisions du cadrage du 23/11/2026 (ADR025 à 033)

Source : réponses d'Adrian au questionnaire de cadrage du 23/11/2026 et audit d'une facture émise, mené le 21/11/2026. Les précisions de mise en œuvre d'abord proposées à confirmer (ADR029, ADR031, ADR032) ont été validées par Adrian le 28/11/2026 (ADR036).

## ADR025 — La documentation fait foi dans le dépôt (remplace ADR022)

**Date** : 2026-11-23
**Statut** : Acté

### Contexte
Le dépôt (`AGENTS.md`) et le hub Notion se disaient chacun « source de vérité ». Les ADR012 à 024 n'existaient que dans Notion : un agent ou une personne qui découvrait le dépôt ne les voyait pas, et le hub n'était plus à jour.

### Décision
- Le **dépôt** fait foi pour : les conventions de travail (`AGENTS.md`), toutes les décisions (ce fichier), le comportement de l'outil (`references/`), la feuille de route et les critères d'acceptation (`references/ROADMAP.md`), le vocabulaire (`references/GLOSSAIRE.md`).
- **Notion** porte l'avancement : statut des fonctionnalités, banque de tests et derniers résultats, journal de bord, to-do. Il renvoie au dépôt pour les règles et ne recopie pas le texte des ADR.
- Le **MASTER** porte les données réelles (ADR026).
- Les fichiers locaux (`CLAUDE.md`, `memory/`, `TASKS.md`) ne portent aucune règle qui n'existe pas aussi dans le dépôt.

### Conséquences
- ADR012 à 024 rapatriés ici le 23/11/2026
- Une règle vit dans un seul fichier ; les autres y renvoient par un lien
- Un nouvel agent comprend le projet en lisant le dépôt seul ; `references/RECETTE_DOC.md` le vérifie

### Alternatives écartées
- Notion comme référence : non versionné, invisible sans connecteur, déjà en retard sur le dépôt
- Double tenue : divergence constatée le 22/11/2026

---

## ADR026 — Les règles réelles des écoles vivent uniquement dans le MASTER

**Date** : 2026-11-23
**Statut** : Acté

### Contexte
Taux, rythmes, heures facturables, mentions et canaux d'envoi propres à chaque école étaient éparpillés : MASTER, archives de conversations, mémoire de l'assistant, page Notion, `CONTEXT.md` prévu. Le dépôt n'accepte aucune donnée réelle.

### Décision
- Toute règle propre à une école est une donnée du MASTER de l'entité : `Tarifs`, `Règles_facturation`, `Correspondances`, `Coordonnées` (`references/MASTER_SCHEMA.md`).
- Le **contrat signé fait foi pour un taux** ; le MASTER en garde la référence (colonne « Réf. contrat » de `Tarifs`).
- La liste des écoles d'un lot (par exemple celles du lot 1) est une donnée du MASTER, pas du dépôt.
- `CONTEXT.md` n'est plus utilisé.

### Conséquences
- Le protocole, l'onboarding et `SKILL.md` ne renvoient plus à `CONTEXT.md`
- Toute autre source de taux (par exemple un tableau de bord du chiffre d'affaires tenu hors du dépôt) s'aligne sur le MASTER

### Alternatives écartées
- `CONTEXT.md` à côté du MASTER : de la prose, non exploitable par le code (ADR009)
- Règles dans le dépôt : interdit par `AGENTS.md` §7

---

## ADR027 — Calendrier mensuel : préparation le 20, rappels, émission au 1er (remplace ADR024)

**Date** : 2026-11-23
**Statut** : Acté ; précisé par ADR035 (tâche quotidienne et notifications)

### Contexte
Préparer le 25 laissait peu de marge, et des échéances d'école ont été manquées en octobre et novembre 2026. Adrian veut produire les factures en avance et être relancé tant qu'il n'a pas validé.

### Décision
- **Le 20** : l'outil prépare les factures du mois entier (séances tenues et séances encore prévues) et demande la validation par une notification Windows.
- **Le 25** : nouvelle notification de validation.
- **Du 28 au dernier jour du mois** : une notification par jour tant qu'une facture reste à valider.
- **Date d'émission** : le 1er du mois suivant (inchangée).
- Une école qui a son propre cycle ou une date limite plus tôt est préparée avant cette date, selon sa règle dans `Règles_facturation`.
- Si le PC est éteint, le lancement a lieu au démarrage de session suivant. L'heure reste un réglage du profil (16 h par défaut, Q6).
- L'outil n'envoie jamais rien : Adrian programme l'envoi lui-même.

### Conséquences
- Le profil passera du jour 25 au jour 20 par défaut avec F-20 ; le code accepte aujourd'hui un jour de 1 à 28 et vaut 25 par défaut
- Entre le 20 et la validation, l'aperçu signale les séances ajoutées, déplacées ou annulées dans l'agenda
- Une séance modifiée après émission est signalée, puis corrigée par un avoir (F-23)

### Alternatives écartées
- Le 25 (ADR024) : trop peu de marge
- La fin de mois (ADR017) : aucune marge

---

## ADR028 — Classement des créneaux : file à classer, règles gardées au choix (précise ADR016)

**Date** : 2026-11-23
**Statut** : Acté

### Décision
- Tout créneau de l'agenda des cours est candidat.
- Reconnu (code d'événement, puis `Correspondances`) : il entre dans l'aperçu.
- Non reconnu : il va dans la file à classer et n'est jamais facturé par défaut.
- Quand Adrian classe ou corrige une séance, il choisit si la correction devient une règle (une ligne de `Correspondances`) ou reste ponctuelle.

### Conséquences
- Le critère de F-12 (« classé une fois l'est automatiquement ensuite ») devient « classé et gardé comme règle » ; idem pour F-31

### Alternatives écartées
- Facturer d'office les créneaux non reconnus : risque de facturer une vacation ou une réunion
- Mémoriser toujours la correction : une exception ponctuelle deviendrait une règle

---

## ADR029 — Numérotation : codes conservés, aucun numéro réutilisé (complète ADR002)

**Date** : 2026-11-23
**Statut** : Acté

### Décision
- Format inchangé : `<préfixe d'entité>_<code école><NNN>` (ADR002).
- Les codes école existants sont conservés, quelle que soit leur longueur. Une nouvelle école reçoit un code de **3 lettres**, unique dans l'entité.
- Le numéro suivant est le plus grand numéro de la série plus un.
- Un numéro manquant n'est jamais réutilisé : sa raison est notée et la série continue après le plus grand numéro.
- Un numéro n'est attribué qu'à l'émission : un brouillon abandonné n'en consomme pas (F-15).
- Les séries antérieures à avril 2026 ne sont pas renommées.

### Conséquences
- La raison d'un numéro manquant est notée dans le registre des factures (onglet `Factures`, `references/MASTER_SCHEMA.md`)

### Alternatives écartées
- Tout passer à 3 lettres, anciennes écoles comprises : rupture de lecture des séries existantes
- Combler un trou après coup : casse l'ordre chronologique de la série

---

## ADR030 — Contenu légal de la facture

**Date** : 2026-11-23
**Statut** : Acté

### Contexte
L'audit, le 21/11/2026, d'une facture émise a relevé des mentions absentes ou imprécises : statut d'entrepreneur individuel, indemnité forfaitaire de recouvrement, échéance datée, libellé de TVA, références. Le questionnaire du 23/11/2026 a tranché la présentation.

### Décision
Toute facture porte :
1. **Émetteur** : nom et prénom suivis de « EI » (ou « Entrepreneur individuel »), adresse, SIRET, email, téléphone. Les deux entités sont des entrepreneurs individuels (KAUR confirmée le 25/11/2026) : un émetteur sans cette mention bloque l'émission.
2. **Client** : dénomination juridique de la société qui paie, telle qu'écrite au contrat (pas le nom commercial), et son adresse de facturation. Le n° de TVA du client n'est pas affiché quand il n'est pas requis (vérifié le 23/11/2026 pour l'école pilote ; à vérifier à l'onboarding de chaque école).
3. **Références**, sur trois lignes distinctes : n° de facture ; n° de contrat quand il existe ; n° de bon de commande quand l'école en a émis un. Une facture par contrat quand l'école en a plusieurs (règle d'école).
4. **Dates** : date d'émission (ADR027), dates des séances ou période, et une **date d'échéance explicite** : le délai du contrat ou de l'école ; à défaut, la date d'émission plus 30 jours.
5. **Totaux** : « Total HT », la mention de franchise, « Net à payer ». Pas de ligne « TVA : 0 € ». Les libellés « À payer TTC » et « Montant non assujetti à la TVA » sont retirés.
6. **TVA** : « TVA non applicable, article 293 B du Code général des impôts. » La TVA passe au Code des impositions sur les biens et services (CIBS) le 01/01/2027 ; les factures peuvent continuer à citer le CGI jusqu'au 30/06/2028 (BOI-RES-TVA-000253, vérifié le 23/11/2026). Le libellé est à revoir avant cette date. Aucune mention d'exonération formation (art. 261-4-4° a du CGI) tant que l'attestation n'est pas accordée (demande pas encore déposée au 23/11/2026).
7. **Paiement** : pénalités de retard à trois fois le taux d'intérêt légal, exigibles dès le lendemain de l'échéance, sans rappel préalable ; indemnité forfaitaire de 40 € pour frais de recouvrement, hors du net à payer ; « Pas d'escompte en cas de paiement anticipé ».
8. **N° de déclaration d'activité** (organisme de formation) sur toutes les factures, lu dans le MASTER.
9. **Mise en page** : la facture pilote tient sur une page. La règle pour les factures plus longues sera décidée après le pilote.
10. **Blocage** : si la valeur d'une mention obligatoire manque, l'émission de cette facture est bloquée (F-17).

Sources à consulter pour la recette : Code de commerce, articles L441-9 et L441-10 ; article 293 B du CGI ; fiches Service-Public Entreprendre F31808 (mentions obligatoires) et F23211 (délais et pénalités).

### Conséquences
- Gabarit et module : F-24 (`references/FORMAT.md`) ; données : `Coordonnées` et `Règles_facturation` (`references/MASTER_SCHEMA.md`) ; collecte : `references/ONBOARDING.md`
- S'applique à partir des factures de décembre 2026, préparées en décembre. Les factures d'octobre et de novembre 2026 sont envoyées en l'état (décision du 25/11/2026)
- La facture historique auditée reste un constat d'audit ; la rectifier est une décision métier distincte
- Si la franchise en base cesse (dépassement de seuil) ou si l'attestation d'exonération formation est accordée, les mentions de TVA changent : un nouvel ADR le décidera

### Alternatives écartées
- Afficher « TVA : 0 € » : non retenu, la mention de franchise suffit
- Garder « payable fin de mois » : échéance ambiguë

---

## ADR031 — Émission : validation par facture, reprise, suivi d'envoi et de paiement

**Date** : 2026-11-23
**Statut** : Acté ; précisé par ADR034 (état d'exécution et émission)

### Décision
- **Validation** : chaque facture est validée seule. Une facture incomplète est bloquée sans retenir les autres.
- **Reprise** : l'émission enchaîne des étapes (onglet du classeur, journal `Sessions`, suivi `Cours`, registre des factures, PDF, puis brouillon de mail au lot 2). L'état de chaque étape est consigné (journal d'exécution en JSON Lines, ADR013). Après un arrêt, l'outil montre où il en est et ne refait que les étapes restantes : une commande au lot 1, un bouton au lot 2.
- **Envoyée** : le mail envoyé depuis Gmail fait foi.
- **Payée** : Adrian reporte lui-même la date de paiement dans le MASTER.
- **Tableau de bord de suivi** : au lot 2 (F-35).

### Conséquences
- Tant que l'outil ne lit pas Gmail, Adrian reporte aussi la date d'envoi dans le MASTER
- Le préfixe « PAID » ajouté aux onglets réglés reste un usage de lecture, sans valeur de preuve
- Une facture échue et non payée devient visible dans le registre des factures (F-25)

---

## ADR032 — Lot 2 : le design d'abord, deux postes, un seul écrivain (précise ADR020)

**Date** : 2026-11-23
**Statut** : Acté

### Décision
- Après le lot 1 et **avant tout développement d'écran**, une phase de design : parcours écran par écran, maquettes cliquables, charte et couleurs, essai avec Adrian sur un vrai mois.
- L'outil de design est libre (ChatGPT est envisagé). Aucune donnée réelle n'y est partagée : seulement des données fictives. Les livrables reviennent dans le dépôt, dans `references/design/`, sous une forme lisible par un agent (Markdown, images, HTML).
- Le choix NiceGUI ou FastAPI + HTMX (ADR020) se fait après cette phase.
- Première recette de l'appli sur deux postes Windows : celui d'Adrian et celui de Parv, avec des données fictives tant que le lot 3 n'a pas commencé.
- Un seul poste écrit dans un MASTER donné à la fois.
- Brouillons Gmail : la connexion de l'outil à Gmail n'est pas encore acceptée (23/11/2026). Quand elle le sera, un brouillon par facture, avec le PDF seul en pièce jointe.

### Conséquences
- Les critères de sortie du lot 2 comprennent : usage rapide, comparaison des factures pour valider vite, mails écrits avec leur pièce jointe, tableau de bord de suivi (`references/ROADMAP.md`)

---

## ADR033 — Facturation électronique : Tiime pour la réception (précise ADR006)

**Date** : 2026-11-23
**Statut** : Acté

### Décision
- Tiime est la plateforme agréée retenue.
- Réception des factures électroniques : à tester (pas encore fait au 23/11/2026).
- Émission : plateforme et premier parcours à décider avant l'échéance d'émission de septembre 2027 (F-51).

### Conséquences
- Le pont avec l'outil (F-52) et la conformité de l'émission (F-51) restent au lot 4

---

# Décisions du 28/11/2026 (ADR034 à 036)

Source : validation, par Adrian, le 28/11/2026, des choix appliqués au lot 1 en attendant sa décision (`AGENTS.md` §0), avec l'avis de l'expert-comptable sur les factures abandonnées et les séances modifiées après émission.

## ADR034 — État d'exécution et émission (précise ADR031)

**Date** : 2026-11-28
**Statut** : Acté

### Contexte
ADR031 demande une validation par facture et une émission qui reprend après un arrêt sans rien refaire ni doubler. F-17 l'a réalisée ; ses choix de mise en œuvre attendaient la validation d'Adrian.

### Décision
- **État d'exécution en fichiers plats** (ADR013), sous `_sorties/` : le journal du mois (`_sorties/<AAAA-MM>/journal.jsonl` : préparations, décisions, validations) et le journal des écritures (`_sorties/journal.jsonl` : chaque étape d'émission, abandons, onglets refaits, registre, correspondances), en JSON Lines et en ajout seul ; les pièces d'émission, un fichier JSON par numéro (`_sorties/emissions/<N°>.json`, puis `<N°>.final.json`). Un seul schéma pour tous les journaux, figé dans `facturation/journal.py`.
- **Validation liée à l'empreinte** : « oui » porte sur l'empreinte de l'aperçu relu (au moins ses 8 premiers caractères), jamais sur un nom. La validation recalcule le brouillon ; si son contenu change ensuite, elle est périmée et la facture passe « à revalider ». Aucun numéro n'est attribué à la validation.
- **Numéro réservé par la pièce d'émission** : le numéro suivant (ADR029) est réservé en créant la pièce en exclusif, sous le verrou du MASTER. Une pièce n'est jamais supprimée ni recréée ; une émission arrêtée reprend sous le même numéro, en sondant chaque étape sur le disque.
- **Recontrôle avant tout numéro** : agenda relu une fois par exécution, MASTER frais, empreinte égale à celle de la validation, fidélité du MASTER et du classeur de l'école. Une facture qui a changé, ou qu'un enregistrement abîmerait, est bloquée sans consommer de numéro.
- **Abandon sans réutilisation du numéro** : seule une facture « en émission », jamais envoyée, peut être abandonnée (`facturation emettre --abandonner N° --raison …`). Sa ligne `Factures` passe « abandonnée » avec la raison, sa pièce et son PDF sont rangés dans `_sorties/emissions/abandonnees/`, et son numéro n'est jamais réutilisé. Le brouillon doit être revalidé pour être émis sous le numéro suivant.
- L'outil n'envoie rien : l'émission se termine par `a_envoyer.txt` et « Rien n'a été envoyé ».

### Conséquences
- Implémenté par F-17 : `facturation valider`, `facturation emettre` (avec `--abandonner` et `--refaire-onglet`) et `facturation etat` (`facturation/validation.py`, `emission.py`, `journal.py`)
- Une facture émise n'est jamais modifiée : une séance modifiée après émission se corrige par un avoir (F-23, ADR036)

---

## ADR035 — Tâche quotidienne et notifications (précise ADR027)

**Date** : 2026-11-28
**Statut** : Acté

### Contexte
ADR027 fixe le calendrier : préparation le 20, rappels le 25 puis chaque jour du 28 à la fin du mois. Reste à dire comment l'outil s'en charge seul, sans session Claude et sans jamais décider à la place d'Adrian.

### Décision
- Une **tâche planifiée Windows quotidienne**, à 16 h (réglage du profil), dans la session Windows ouverte, décide seule de ce qu'il y a à faire ce jour-là : préparer (le 20, ADR027) ou rappeler (le 25, puis chaque jour du 28 à la fin du mois, tant qu'une facture reste à valider).
- **Rattrapage** : si le PC était éteint, l'action manquée est faite au démarrage de session suivant (ADR027).
- **École à cycle** : préparée seule 5 jours avant sa date limite d'envoi (`Règles_facturation`).
- **Notifications** Windows sans montant ni nom d'école.
- **Jamais de validation ni d'émission automatique** : la tâche prépare et rappelle ; valider et émettre restent des commandes lancées par Adrian.
- Chaque exécution est notée au journal de la tâche, à côté du profil, même en cas d'échec (schéma de `facturation/journal.py`).

### Conséquences
- Implémenté par F-20 : `facturation tache installer | desinstaller | etat | executer` (`facturation/planification.py`, `notification.py`) ; le jour de préparation par défaut du profil passe de 25 à 20
- La date d'émission d'une école à cycle reste ouverte (ADR036, point a)

---

## ADR036 — Valeurs métier du lot 1 validées le 28/11/2026

**Date** : 2026-11-28
**Statut** : Acté

### Contexte
Pendant le lot 1, les choix que les décisions et les contrats ne tranchaient pas ont été appliqués en attendant la validation d'Adrian, et marqués comme propositions dans la documentation, le code et les tests (`AGENTS.md` §0). Le 28/11/2026, Adrian les a validés, sauf deux points.

### Décision
Questions du lot 1 (numérotation du questionnaire du 28/11/2026 ; entre parenthèses, le n° de la question dans les contrats des tickets) :
- **Q1** : le suivi `Cours` est tenu par l'émission (F-17b).
- **Q2** : les factures faites à la main pendant la bascule sont reportées dans `Factures` et dans `Sessions` ; `facturation registre initialiser --reprendre-historique` complète le registre depuis `Sessions`.
- **Q3** : le bon de commande annuel d'une école se note dans `Règles_facturation`. Les écoles « une facture par ligne de bon de commande » passent par un script dédié au lot 1, sur le modèle de `examples/factures_par_bon_de_commande.py` (pas encore réalisé).
- **Q4** : une école au rythme « fin de module » est facturée à la main au lot 1 ; la préparation la liste « à préparer à la main ».
- **Q5** (Q-A1) : une école à cycle est préparée 5 jours avant sa date limite d'envoi (ADR035).
- **Q6** (Q-A4) : « N jours fin de mois » = date de facture + N jours, puis fin de ce mois-là.
- **Q7** (Q-I2) : l'audit couvre par défaut la période du 1er du mois M−3 à hier.
- **Q8** : la tâche planifiée tourne dans la session Windows ouverte, à 16 h (ADR035).
- **Q9** (Q-D7) : les aperçus sont en texte seulement.

Avis de l'expert-comptable :
- une facture numérotée mais jamais envoyée est abandonnée, sans réutiliser son numéro (ADR029, ADR034) ;
- une séance modifiée après émission se corrige par un avoir (F-23) ;
- une facture émise n'est jamais modifiée.

Choix techniques des tickets : les « lectures retenues » et les « constats de revue » appliqués au lot 1, consignés dans les docstrings du code et des tests et dans `CHANGELOG.md`, sont validés tels quels.

Points restés ouverts :
- **(a) Date d'émission des écoles à cycle** (Q-A2) : le 1er du mois suivant pour toutes les écoles (ADR027), donc après la date limite d'envoi d'une école à cycle ; la préparation se contente d'un avertissement.
- **(b) Mention de TVA** : imprimée depuis la constante `MENTION_TVA` de `facturation/pcf_format.py`, et non depuis la ligne `TVA` de l'onglet `Info` du MASTER. À revoir pour la bascule vers la mention d'exonération formation (art. 261-4-4° a du CGI), une fois l'attestation 3511-SD obtenue (ADR030).

### Conséquences
- Les marqueurs de proposition sont retirés de la documentation, du code et des tests le 29/11/2026. Ils ne restent que sur la convention elle-même et les propositions d'outillage non réalisées d'`AGENTS.md`, et sur une question encore ouverte d'un test (T-HRS-03)
- Les points (a) et (b) restent à trancher par Adrian ; un changement de mention de TVA passera par un nouvel ADR (ADR030)

---

## ADR037 — Directives du 02/12/2026 : gabarit, tranches, dossiers, messages, calendrier

**Date** : 2026-12-02
**Statut** : Acté ; revient sur un choix de F-18 (cadre de page) ; tranche le point (b) de l'ADR036

### Contexte
Les recettes sur copie des 30/11 et 01/12/2026 ont laissé des décisions à Adrian (D1 à D12 de `references/PLAN_ATTAQUE.md`). Il les a rendues le 02/12/2026 sur une page de directives privée, hors du dépôt. Les valeurs propres à chaque école (taux, règles, correspondances) vont au MASTER (ADR026) et ne sont pas reprises ici.

### Décision
- **D1, cadre de page** : la facture reprend le cadre des colonnes B à S et la zone d'impression des factures retouchées le 25/11/2026. Le retrait du cadre décidé par F-18 est abandonné ; `references/FORMAT.md` suit (F-27).
- **D2, libellés** : le n° de commande s'imprime « N° de commande : <réf> » dans une seule cellule ; la colonne « École » imprime le libellé de l'onglet `Écoles`, réglé au MASTER école par école ; le tableau des séances porte les horaires de chaque créneau ; l'euro ne s'écrit que d'une façon sur la page (F-27).
- **D3, tranches horaires** : les bornes et la valeur des tranches d'une école se lisent dans une colonne de `Règles_facturation` ; chaque tranche couverte par une séance compte pour sa valeur ; une séance plus courte qu'une tranche, ou hors tranche, va dans la file à classer, jamais à zéro heure (F-13b).
- **D4, dossiers d'école** : le dossier d'une école se lit dans une nouvelle colonne « Dossier » de l'onglet `Écoles` ; aucun dossier n'est renommé (F-28).
- **D5, racine dans un dépôt git** : Adrian retire le dépôt de sa racine de données. L'outil continue de refuser toute racine placée dans un dépôt, et `profil verifier` le signale (F-26b).
- **D6** : l'email de contact se lit dans le seul onglet `Écoles` ; l'outil ne tient ni « Statut » ni « Heures dispensées » de `Cours`, il avertit seulement (F-26b) ; l'IBAN, le BIC et le SIRET sont masqués en partie partout où l'outil les affiche ou les journalise (nouveau ticket F-26c).
- **D7** : les critères d'acceptation de F-13b, F-26, F-26b, F-27, F-28 et F-29 sont acceptés tels quels.
- **D8** : la mention de TVA reste imprimée depuis la constante `MENTION_TVA` (point (b) de l'ADR036) ; la bascule vers la mention d'exonération formation passera par un changement de code et un nouvel ADR. La date d'émission des écoles à cycle (point (a)) reste ouverte.
- **Calendrier** : le premier mois réel se fait dès que tout est prêt, sans date fixe ; préparation le 20 (ADR027 confirmé) ; au plus deux sessions d'agent en parallèle, chacune sur ses propres fichiers. Référence de gain : environ 6 h de facturation à la main par mois.
- **Lots suivants** : ordre appli, Parv, puis plus tard (ADR018 confirmé). La phase de design (ADR032) commence quand le lot 1 est fini et les fonctionnalités de l'appli choisies ; maquettes avec ChatGPT et Claude ; NiceGUI ou FastAPI + HTMX choisi après la phase de design. La connexion de l'outil à Gmail est acceptée, pour des brouillons seulement (F-32). Tiime est retenue pour l'émission électronique comme pour la réception (ADR033).

### Conséquences
- Les tags de proposition des six tickets sont retirés de `references/ROADMAP.md` ; les questions tranchées en sortent.
- Nouveau ticket F-26c (masquage) au lot 1.
- Le profil d'Adrian, qui fixe encore le 25, passe au 20 (hors dépôt).
- Restent ouverts : date d'émission des écoles à cycle ; école, mois et facture de référence du lot 3 ; date du test de réception sur Tiime.

### Alternatives écartées
- Onglet dédié aux tranches (proposé) : écarté au profit d'une colonne de `Règles_facturation`.
- Renommer les dossiers d'école au code : écarté (colonne « Dossier »).
- Tenir « Statut » et « Heures dispensées » de `Cours` : écarté.

---

## ADR038 — Facture d'une école rangée dans le classeur d'un autre dossier

**Date** : 2026-12-03
**Statut** : Acté ; précise le critère de F-28 accepté par l'ADR037 (D7) ; le refus quand plusieurs classeurs portent la série est décidé (validé par délégation d'Adrian le 10/12/2026)

### Contexte
Le critère de F-28 accepté le 02/12/2026 voulait que l'émission refuse de créer un classeur quand un autre classeur de l'entité porte déjà des factures de l'école. Pendant F-28, le cas s'est précisé : une école sans classeur à elle, dont un onglet de sa série (ex. fictif `R_ABC009`) est rangé dans le classeur d'une autre école. Adrian a tranché le 03/12/2026.

### Décision
- Une facture d'une école ne devrait pas se trouver dans le classeur d'une autre école. Si le cas se présente, la nouvelle facture entre dans le classeur qui porte déjà la série, à la suite (`R_ABC010` après `R_ABC009`), et son PDF à côté. Aucun second classeur n'est créé.
- Une alerte, non bloquante, s'affiche dans l'aperçu et à l'émission : ce qui a été trouvé, ce qui a été fait, ce qu'il faut trancher (renseigner la colonne « Dossier » de l'école, ou déplacer l'onglet s'il est mal rangé). Elle est notée dans le journal de l'émission.
- Décidé (validé par délégation d'Adrian le 10/12/2026) : Si plusieurs classeurs d'autres dossiers portent la série, l'outil refuse et ne choisit pas.

### Conséquences
- Critère de F-28 mis à jour dans `references/ROADMAP.md` ; code livré par F-28 (PR n° 35).
- Le classeur retenu sert partout : aperçu, numérotation, écriture, PDF.
- Une émission reprise dont le classeur a changé depuis la réservation du N° est bloquée : rien n'est écrit ailleurs.

### Alternatives écartées
- Refuser l'émission (critère accepté le 02/12/2026) : remplacé par la décision ci-dessus.
- Créer un nouveau classeur dans un dossier au nom du code : c'est le défaut constaté à la recette (deux classeurs pour une école).

---

## ADR039 — Tranches horaires : couverture d'une tranche, séance entamée en file à classer

**Date** : 2026-12-03
**Statut** : Acté (03/12/2026), décision d'Adrian ; précise D3 de l'ADR037. La syntaxe de la colonne « Tranches » et sa combinaison avec la colonne « Mode heures » de `Correspondances` sont décidées (validées par délégation d'Adrian le 10/12/2026)

### Contexte
D3 (ADR037) veut que les bornes et la valeur des tranches d'une école se lisent dans une colonne de `Règles_facturation`, que chaque tranche couverte compte pour sa valeur, et qu'une séance plus courte qu'une tranche, ou hors tranche, aille dans la file à classer. Pendant F-13b, deux points restaient ouverts : ce que veut dire « couvrir », et le sort d'une séance qui couvre une tranche et en entame une autre sans la couvrir (exemple fictif : séance de 9 h à 12 h, tranches `09:00-11:00=2` et `11:15-13:15=2`). Ce second point change les heures facturées (2 h, ou rien tant qu'Adrian n'a pas classé la séance). Adrian a tranché le 03/12/2026.

### Décision
- Les tranches sont propres à chaque école et à chaque utilisateur. Elles se lisent dans le seul onglet `Règles_facturation` du MASTER de l'utilisateur (un MASTER par profil et par entité, ADR001, ADR014) : aucune valeur par défaut, aucune table commune, rien en dur dans le code. Deux utilisateurs peuvent avoir des tranches différentes pour la même école.
- Par défaut, les heures ne sont pas tranchées. C'est l'utilisateur qui décrit, pour une école, chaque tranche par son créneau et sa valeur (exemple fictif : `09:00-12:30=3`, « de 9 h à 12 h 30, 3 heures comptées »). Sans tranches au MASTER pour une école, les modes agenda, coefficient et forfait ne changent pas.
- Une séance couvre une tranche si elle commence au plus tard au début de la tranche et finit au plus tôt à sa fin, heures de l'agenda. Chaque tranche couverte compte pour sa valeur, quelle que soit la durée d'agenda ; deux tranches couvertes en comptent deux ; le temps d'agenda hors des tranches ne compte pas (avec `09:00-11:00=2 ; 11:15-13:15=2`, des séances de 9 h de 2 h 15 et de 4 h 30 comptent 2 h et 4 h).
- Une séance qui ne couvre aucune tranche va dans la file à classer, jamais à zéro heure.
- Une séance qui entame une tranche sans la couvrir va dans la file à classer, même si elle en couvre une autre : l'outil ne découpe jamais une séance de lui-même. Finir à l'heure où une tranche commence, ou commencer à l'heure où elle finit, n'est pas l'entamer.
- Décidé (validé par délégation d'Adrian le 10/12/2026) : Une séance qui ne finit pas le jour où elle commence (au-delà de minuit, de 22 h à 1 h, ou un seul événement du lundi au mardi) va dans la file à classer, raison « au-delà de minuit » : les tranches ne se placent que sur le jour où la séance commence, et l'outil ne la découpe jamais ni ne la facture en partie. Finir à minuit pile ne dépasse pas (constat de la revue de la PR #38, 07/12/2026).

### Conséquences
- Code livré par F-13b : `heures.tranches_couvertes` et `heures.tranches_entamees`, `heures.depasse_minuit`, raisons « hors tranche », « tranche entamée » et « au-delà de minuit » de la file à classer (`classement.py`), lecture de la colonne par `regles.lire_tranches` et `regles.tranches_de_l_ecole`.
- `references/MASTER_SCHEMA.md` décrit la colonne facultative « Tranches » de `Règles_facturation` et le mode `tranches` de `Correspondances`.
- La séance mise à classer se classe à la main (`facturation classer`, décision du mois), par exemple au forfait.

### Alternatives écartées
- Compter les tranches couvertes et ignorer la tranche entamée (lecture littérale du critère de F-13b) : écartée, elle découperait la séance à la place de l'utilisateur.
- Grille de tranches commune ou par défaut, dans le code ou partagée entre utilisateurs : écartée, les tranches dépendent de l'école et de l'utilisateur.

---

# Décisions du 10/12/2026 (ADR040)

## ADR040 — Le LLM fait la jonction, le code calcule (amende ADR012)

**Date** : 2026-12-10
**Statut** : Acté (10/12/2026), décision d'Adrian ; amende ADR012 ; remplace ADR020 et, pour l'appli et la phase de design, ADR032 ; lot 2 de l'ADR018 redéfini ; volet Playwright de l'ADR023 recentré (11/12/2026)

### Contexte
L'ADR012 voulait qu'au moment de facturer seul du code déterministe s'exécute, sans aucun modèle d'IA. La recette sur copie des vraies données a montré que le blocage n'est pas le calcul, mais le lien entre des sources que le code lit mal : l'agenda et la façon dont il est tenu, la fiche de l'entrepreneur, les règles de chaque école, les contrats et les bons de commande. Sans règles au MASTER, aucune séance n'est reconnue (`references/ROADMAP.md`, constats du 30/11 et du 01/12/2026). Le lot 2 prévoyait une appli .exe (ADR020, ADR032) pour piloter l'outil sans ligne de commande.

### Décision
- **Architecture hybride.** Du code déterministe aux deux bouts : lecture de l'agenda, calcul des heures et des montants, numérotation, classeur XLSX et PDF, registre, contrôles. Au milieu, un LLM fait la **jonction** entre l'agenda, la fiche de l'entrepreneur, les règles de l'école, la façon de tenir l'agenda, les contrats et les bons de commande.
- **Le LLM choisit, il n'écrit pas de valeur.** Il lit, propose et choisit uniquement parmi des lignes existantes du MASTER (`Correspondances`, `Tarifs`, `Règles_facturation`). Il n'écrit jamais un montant, un taux ni un numéro de facture. Le moteur refuse toute décision qui sort du MASTER.
- **Interface ouverte.** Les décisions passent par un fichier JSON que lit le moteur, quel que soit le modèle qui l'a écrit. Claude d'abord ; un modèle local (Ollama) ou entraîné reste possible plus tard, sans réécrire le moteur : reporté, pas abandonné.
- **Autonomie.** Le LLM applique seul une décision dont la confiance est d'au moins 90 % ; en dessous, il demande à Adrian. Toute décision est journalisée avec sa source, sa confiance et le modèle qui l'a prise.
- **Règles des écoles.** Le LLM les propose à partir des contrats, des bons de commande et des factures passées. Si les taux divergent, le bon de commande fait foi et l'écart est signalé. Adrian ne relit que les lignes sous 90 %.
- **Contrat et cours ajoutés en cours d'année.** Les contrats prévoient que le volume d'heures et la liste des cours peuvent changer. Un cours ajouté en cours d'année se facture sous le même numéro de contrat et le même numéro de commande : ce n'est pas un écart à signaler (précision d'Adrian du 11/12/2026).
- **Bons de commande.** Le LLM vérifie la référence dans les mails d'Adrian avant de la proposer ; confirmée, elle suit le seuil de 90 % comme les autres décisions (11/12/2026, en remplacement de la règle du 10/12 qui la soumettait toujours à Adrian). Lever le blocage « période déjà facturée hors outil » reste réservé à Adrian.
- **Une seule source pour les taux : le MASTER.** Les copies tenues ailleurs (récapitulatif mensuel, suivi du chiffre d'affaires) lisent le MASTER.
- **Validation humaine inchangée.** Chaque facture est validée par Adrian avant émission (protocole PCF, étapes 1, 4 et 6, `references/PROC00_pcf.md`). Les mails restent des brouillons, jamais envoyés automatiquement.
- **Le LLM tourne sur le PC d'Adrian** (Claude Code), pas dans le cloud : il atteint le moteur et les données locales.
- **Pas d'application.** L'appli .exe (ADR020, ADR032, F-30) est abandonnée : le terminal et le LLM suffisent. Un tableau de suivi reste prévu, en page HTML régénérée par le moteur, branchée à une base Notion pour la traçabilité.
- **Tests de bout en bout gardés (Playwright, ADR023).** F-33 est recentré (choix d'Adrian du 11/12/2026) : la page de suivi ouverte en vrai navigateur, et un parcours complet sur données fictives (préparer, décisions, valider, émettre, suivi). Le LLM n'est pas dans ces tests : ils rejouent un fichier de décisions fixe, pour rester reproductibles.

### Conséquences
- L'ADR012 est amendé : au moment de facturer, un LLM peut intervenir, mais seulement pour choisir des lignes du MASTER par le fichier de décisions ; tout ce qui donne un montant, un taux ou un numéro reste du code testé. Les autres points de l'ADR012 tiennent (règles en données ou en code testé, résultat reproductible à décisions égales).
- Le moteur gagne des sorties lisibles par le LLM (JSON) et la lecture d'un fichier de décisions qu'il contrôle contre le MASTER avant tout calcul.
- Le lot 2 devient « Jonction LLM » : nouvelles fonctionnalités F-60 à F-68 (`references/ROADMAP.md`, note du 10/12/2026). F-30 est abandonné et F-33 recentré sur le bout en bout ; la phase de design de l'ADR032 n'a plus d'objet.
- `AGENTS.md` §7 suit : le calcul reste dans du code testé ; l'E2E Playwright porte sur la page de suivi et le parcours complet.
- Écriture des règles proposées au MASTER (décidé par Adrian le 10/12/2026) : une validation groupée de la liste complète la première fois, puis, par accord donné d'avance, écriture sans nouvelle question si l'aperçu sur copie ne change aucun montant des brouillons en cours ; sinon arrêt et écart montré. Sauvegarde datée du MASTER avant chaque écriture. La règle « aperçu avant toute écriture » (`AGENTS.md` §7) reste donc respectée.

### Alternatives écartées
- **Tout en code, sans modèle (ADR012 tel quel)** : les correspondances, règles et taux à écrire à la main restent le premier blocage.
- **Laisser le LLM calculer ou écrire les montants** : écarté, le résultat ne serait plus reproductible ni vérifiable.
- **Lier le moteur à un seul modèle** : écarté au profit du fichier de décisions JSON, lisible quel que soit le modèle.
- **Appli .exe (ADR020, ADR032)** : abandonnée, le terminal et le LLM suffisent.
- **LLM dans le cloud** : écarté, il n'atteindrait ni le moteur ni les données locales.

---

## ADR041 — Règles de développement du 11/12/2026 (précise ADR023 et ADR025)

**Date** : 2026-12-11
**Statut** : Acté (11/12/2026), décision d'Adrian (formulaire du 11/12/2026)

### Contexte
Des commits fusionnés sur `dev` le 10 et le 11/12/2026 portaient un trailer `Co-authored-by: Claude`, alors qu'`AGENTS.md` l'interdisait déjà : `CLAUDE.md`, qui importait `AGENTS.md`, n'était pas versionné, et une session dans le cloud ne lisait donc pas les règles. Adrian a voulu remettre à plat la méthode à partir de celle qu'il avait fiabilisée sur un projet précédent, en ne gardant que ce qui vaut pour ce dépôt. Deux règles se contredisaient (taille des PR, qui fusionne) ; la release et le déploiement n'étaient écrits nulle part (aucun tag, `main` resté au lot 0).

### Décision
- **Deux fichiers** : `CONTRIBUTING.md` pour la méthode (branches, nommage, commits, tickets, DoD, tests, PR, release, déploiement) ; `AGENTS.md` pour les règles des agents et les non négociables. `.claude/CLAUDE.md`, versionné, importe les deux.
- **Aucune attribution d'outil** dans les commits, les messages de squash et les descriptions de PR (ni trailer, ni pied, ni ligne « Demandé par »). Un job de CI le vérifie, avec le titre de la PR et le nom de la branche. L'historique déjà fusionné n'est pas réécrit.
- **Git** : l'agent fusionne vers `dev` (squash) quand la porte, la CI et la revue sont vertes ; une PR porte 2 ou 3 tickets liés ; plusieurs sessions en parallèle sont permises avec les garde-fous d'`AGENTS.md` §3 ; branche `type/F-xx-quelques-mots`, préfixe = type de commit.
- **Tickets** : `F-xx` seul numéro de travail (les numéros propres aux plans de sprint sont abandonnés) ; taille et maturité ajoutées aux fiches Notion ; priorité en trois niveaux.
- **Notion mis à jour à chaque PR** (précise ADR025, qui le mettait à jour par vague).
- **Tests de bout en bout à la release** (précise ADR023 et ADR040) : hors de la porte des PR vers `dev`, condition de la PR `dev → main`.
- **Release** : un lot = une version `0.X`, tag à chaque `dev → main` ; grille de recette (`references/RECETTE.md`) sur une copie des vraies données ; première release `v0.2.0` après la recette de décembre 2026.
- **Déploiement** : procédure `references/DEPLOIEMENT.md`, faite par Claude en Remote Control avec l'accord d'Adrian ; le poste de facturation tourne sur `dev` pendant le sprint, puis sur le dernier tag ; un seul poste émet (ADR032). Inventaire des tâches planifiées : `references/TACHES_PLANIFIEES.md`.
- **Code** : noms en anglais pour le code neuf, le code existant renommé plus tard en une fois (F-70) ; couverture mesurée en CI sans seuil ; règle MASTER et profil recommandée, pas bloquante ; ruff et pre-commit reportés.

### Conséquences
- `AGENTS.md` est réduit ; le « process allégé » du 10/12 est absorbé dans `CONTRIBUTING.md`.
- `origin/develop` et les branches déjà fusionnées sont supprimées ; la branche d'une PR est supprimée à la fusion.
- Un seuil de couverture bloquant pourra venir plus tard.

### Alternatives écartées
- **Tout garder dans `AGENTS.md`** : une personne qui découvre le dépôt cherche d'abord `CONTRIBUTING.md`.
- **Adrian commite lui-même** (méthode du projet précédent) : trop lent pour le rythme du sprint.
- **Réécrire l'historique de `dev`** : casserait les branches en cours et les clones des deux postes.

---

## ADR042 — Un taux nouveau cité dans un contrat s'écrit seul (précise ADR040)

**Date** : 2026-12-11
**Statut** : Acté (11/12/2026), décision d'Adrian ; précise ADR040

### Contexte
Avec F-60 et F-63, le LLM propose des lignes du MASTER à partir des pièces. La première version gardait toute écriture d'un taux pour Adrian, quelle que soit la confiance, par prudence envers ADR040 (« le LLM n'écrit pas un taux sans l'accord d'Adrian »). Or le taux d'un cours nouveau se lit mot pour mot dans le contrat ou le bon de commande : le soumettre à chaque fois retarde la préparation sans rien vérifier de plus que ce que le moteur contrôle déjà (valeur lue dans l'extrait de la pièce, aperçu sur copie).

### Décision
- **Taux nouveau cité dans un contrat ou un bon de commande** : une ligne de `Tarifs` ajoutée, dont le taux se lit dans l'extrait de la pièce, suit le seuil de 0,90 comme les autres lignes. Elle est écrite seule si elle ne porte aucun conflit et si l'aperçu ne change aucun montant des brouillons en cours.
- **Écart entre ce qui est posé et la pièce** : un taux déjà au MASTER qui diffère du contrat va toujours à Adrian. Le contrat prime : la proposition porte la valeur du contrat, et Adrian tranche.
- **Inchangé** : un taux tiré d'un mail ou d'une facture passée, un `Montant HT` de `Devis`, tout conflit entre pièces (le bon de commande fait foi) et toute proposition qui change un montant d'un brouillon vont à Adrian.

### Conséquences
- `proposed_rules.new_rate_from_contract` ; T-RGP-01 écrit désormais la fiche complète du contrat d'essai, T-RGP-15 garde la règle par type de pièce.
- Le skill pilote et `references/FORMAT_DECISIONS.md` § 11 suivent.

## ADR043 — Interface de validation : le pilote valide sur un clic de l'utilisateur

**Date** : 2026-12-14
**Statut** : Acté (14/12/2026), décision d'Adrian ; précise la règle 2 du skill pilote (F-62)

### Contexte
Valider un mois demandait de lire l'aperçu du moteur en terminal, puis de taper une commande `valider` par facture avec son empreinte : « trop indigeste en lignes de commandes ». Adrian a choisi une page privée (Artifact) où ses clics s'enregistrent, que le pilote relit pour lancer les commandes.

### Décision
- **Une page par entité et par mois**, générée par `facturation interface --html` sur la préparation courante, publiée en Artifact privé depuis le compte de l'utilisateur (la base d'un Artifact n'est pas partagée entre comptes).
- **Un clic ne porte qu'un choix** (facture à valider, ligne choisie pour un créneau, oui ou non à une question), jamais un montant, un taux ni des heures.
- **Le pilote valide seulement sur un clic Valider** de l'utilisateur, avec l'empreinte que la page lui a montrée (`valider --oui --empreinte`) ; une empreinte qui ne correspond plus n'est pas validée, la page est republiée. Les créneaux et les questions deviennent un fichier de décisions (confiance 1, modèle `humain`) appliqué par `decisions appliquer`.
- **Inchangé** : `emettre` reste à l'utilisateur, depuis le poste de facturation (ADR032) ; aucun mail n'est envoyé ; `inclure` d'une facture reste à demander.

### Conséquences
- `facturation/interface.py`, commande `facturation interface` (F-80) ; format : `references/FORMAT_DECISIONS.md` § 12 ; procédure : `references/INTERFACE_VALIDATION.md`.
- Règle 2 du skill pilote : la seule exception à « jamais `valider` à la place de l'utilisateur ».

### Alternatives écartées
- Copier-coller des commandes depuis la page : gardé en secours seulement (« Copier pour le pilote »).
- Valider depuis la page sans passer par le moteur : impossible, la page n'a pas accès au poste, et la validation doit rester contrôlée par l'empreinte.
