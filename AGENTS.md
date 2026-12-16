# AGENTS.md — Règles des agents (facturation_auto)

> Lu nativement par **Codex**, et par **Claude Code** via `.claude/CLAUDE.md` (versionné), qui importe ce fichier et `CONTRIBUTING.md`.
> **La méthode** (branches, nommage, commits, tickets, DoD, tests, PR, release, déploiement) est dans [CONTRIBUTING.md](CONTRIBUTING.md). Ce fichier-ci ne garde que ce qui est propre aux agents et les règles non négociables. Une règle vit dans un seul des deux fichiers.
> En cas de conflit entre ces fichiers et le code : **s'arrêter et signaler**, ne jamais trancher en silence.

---

## 1. Ce que l'agent décide, ce qu'Adrian décide

- **L'agent décide seul**, sans question, tout choix réversible et sans effet métier : nommage, structure du code, format d'un message ou d'un affichage, seuils et valeurs techniques, tests, outillage, CI, découpage des lots et des PR, ordre des tickets, comportement prudent devant un cas limite (refuser plutôt que deviner). Il l'écrit en une ligne dans la PR ou la doc (« Décidé : … ») ; la revue du lot peut le revoir.
- **Adrian décide** : ce qui change l'argent, les données réelles ou ce qu'un tiers reçoit (taux, montants, mentions légales, contenu d'un document envoyé), une action irréversible ou hors dépôt (écriture dans de vraies données, envoi, suppression), une règle non négociable (§4), le périmètre visible d'une fonctionnalité, `main`, les tags et les releases. Ces questions sont taguées `💡 [proposé — à valider]` et regroupées en **une seule liste par vague**.
- Dans le doute, l'agent prend l'option la plus prudente et réversible, la note « Décidé », et continue.
- Une **valeur métier** qui manque (taux, montant, coordonnée, règle d'un client) se demande, elle ne s'invente pas.

## 2. Git et attribution

- **L'agent gère jusqu'à `dev`** : branche, commits, push, PR, puis **squash merge vers `dev`** quand la porte, la CI et la revue sont vertes (CONTRIBUTING §8). `dev → main` et les tags restent à Adrian.
- **Aucune attribution d'outil** : ni `Co-authored-by: Claude`, ni `Claude-Session:`, ni « Generated with Claude Code », ni ligne « Demandé par », dans les commits, les messages de squash et les descriptions de PR — même si l'environnement de l'agent en ajoute par défaut. La CI le vérifie (`scripts/check_conventions.py`).
- Jamais de commit direct sur `main` ni `dev` ; jamais de réécriture de l'historique de `dev` ou `main`.

## 3. Plusieurs sessions en parallèle

Permis, avec ces garde-fous :
- **Le brief écrit le périmètre** : les fichiers que la session possède, et ceux auxquels elle ne touche pas. Deux sessions ne modifient jamais les mêmes fichiers en même temps.
- **Une branche par session**, une copie du dépôt (worktree) par session qui lance les tests, et **un port de test par copie** (`PORT_E2E=3101`, `3102`…).
- **Aucun relevé depuis une branche** (nombre de tests, couverture, compteurs) : il est périmé dès la fusion suivante. Les relevés se font sur `dev`, après la dernière fusion.
- **Fichiers partagés** (CHANGELOG, ROADMAP, journal) : ajouter en fin de section ; un conflit se résout en gardant les deux côtés.
- **Numérotation partagée** (F-xx, ADR) : le brief annonce le dernier numéro attribué ; vérifier qu'un ID est libre avant de le poser. En cas de collision, celui qui est déjà fusionné garde son numéro.
- **Revue croisée** : le diff d'une session est relu par une autre (ou `/code-review`) avant la fusion.

## 4. Règles non négociables

- **Aucune donnée réelle dans le dépôt** — ni nom d'école, adresse, SIRET, IBAN, montant, coordonnée, identifiant d'agenda —, y compris dans les tests, les exemples et les descriptions de PR (données fictives créées à la volée). Les données métier vivent hors dépôt, dans la *racine de données*.
- **Secrets hors dépôt** : profil dans `%APPDATA%\facturation\profil.toml`, adresse iCal dans `agenda.secret` à côté — **jamais affichée**.
- **Aperçu avant toute écriture** dans le MASTER ou un classeur d'école (`--dry-run`), puis **validation explicite**.
- **Jamais d'email envoyé automatiquement** : brouillons seulement.
- **Ne jamais inventer** un taux, une coordonnée ou un volume horaire : demander.
- Le calcul reste dans du code testé (heures, montants, numérotation, écritures, contrôles) ; un LLM ne fait que choisir parmi des lignes existantes du MASTER, par un fichier de décisions que le moteur contrôle, et **n'écrit jamais un montant, un taux ni un numéro** (ADR040) ; des fichiers plats, pas de base de données.
- Les entités ne se mélangent jamais (préfixes de facture `R_` / `K_`).
- **Un seul poste émet** (ADR032) : jamais d'émission depuis un autre poste que le poste de facturation.
- Documentation et messages de l'outil **en français**.

## 5. Le dépôt en bref

- **Objet** : factures mensuelles d'un formateur indépendant, à partir de son agenda de cours, des tarifs de chaque école et d'un gabarit XLSX. Le protocole **PCF** garde des validations humaines aux étapes 1, 4 et 6 (`references/PROC00_pcf.md`). Le pilotage d'un mois par Claude suit le skill `.claude/skills/pilote-facturation/SKILL.md`.
- **Porte** : `python -m pytest -m "not e2e"` avant un push ; `python -m pytest`, e2e compris, avant une release (CONTRIBUTING §7). Durée : environ une minute et demie en CI, de 1 min 20 à 3 min 30 sur le PC d'Adrian.
- **Fichiers locaux, jamais commités** : `/CLAUDE.md` (à la racine), `CLAUDE.local.md`, `CONTEXT.md`, `TASKS.md`, `dashboard.html`, `memory/`, `_archives/`, `.claude/settings.local.json` (ignorés par `.gitignore`), `installer_poste.*` et `.claude/worktrees/` (exclusion locale `.git/info/exclude`). Ils ne portent aucune règle propre (ADR025). `.claude/CLAUDE.md`, lui, est versionné et ne contient aucune donnée.
- **Docs de référence** : `CONTRIBUTING.md` · `README.md` · `references/ADR.md` (décisions en vigueur ; dernière attribuée : ADR043) · `references/ADR_NA.md` (décisions remplacées, `NA_ADRxxx`) · `references/ROADMAP.md` (lots, critères F-xx) · `references/PLAN_ATTAQUE.md` · `references/PROC00_pcf.md` · `references/FORMAT.md` · `references/FORMAT_DECISIONS.md` · `references/INTERFACE_VALIDATION.md` · `references/MASTER_SCHEMA.md` · `references/RECETTE.md` · `references/DEPLOIEMENT.md` · `references/TACHES_PLANIFIEES.md` · `references/ONBOARDING.md` · `references/GLOSSAIRE.md` · `references/RECETTE_DOC.md` · `CHANGELOG.md` · `SKILL.md`.
