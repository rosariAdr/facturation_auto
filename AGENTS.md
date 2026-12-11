# AGENTS.md — Conventions de travail (facturation_auto)

> **Source de vérité unique des conventions de ce dépôt.** Lue nativement par **Codex**, et par **Claude Code** via `CLAUDE.md`, qui l'importe (`@AGENTS.md`).
> **Socle commun** — les §0 à §6 sont le socle partagé par tous les projets : même texte partout, à quelques valeurs près (nom de la branche stable, contenu de la commande `porte`, outils de test), toutes rappelées en §7. La §7 est propre à ce dépôt.
> En cas de conflit entre ce fichier et le code : **s'arrêter et signaler**, ne jamais trancher en silence.

---

## 0. Règles pour les agents (Claude & Codex)

- **AGENTS.md fait foi.** Si une **valeur métier** manque (taux, montant, coordonnée, règle d'un client, contenu destiné à un tiers), **demander — ne jamais inventer**.
- **Décisions : l'agent tranche le mineur, Adrian garde le majeur** (décidé par Adrian le 10/12/2026, pour qu'il n'ait plus de décisions mineures à prendre).
  - **L'agent décide seul**, sans question ni 💡, tout choix réversible et sans effet métier : nommage, structure du code, format d'un message ou d'un affichage, seuils et valeurs techniques, tests, outillage, CI, découpage des lots et des PR, ordre des tickets, comportement prudent devant un cas limite (refuser plutôt que deviner). Il l'écrit en une ligne dans la PR ou la doc (« Décidé : … ») ; la revue du lot peut le revoir.
  - **Adrian décide** : ce qui change l'argent, les données réelles ou ce qu'un tiers reçoit (taux, montants, mentions légales, contenu d'un document envoyé), une action irréversible ou hors dépôt (écriture dans de vraies données, envoi, suppression), une règle non négociable du §7, le périmètre visible d'une fonctionnalité, `main`, les tags et les releases. Ces questions-là sont taguées `💡 [proposé — à valider]` et regroupées en **une seule liste par vague**.
  - Dans le doute, l'agent prend l'option la plus prudente et réversible, la note « Décidé », et continue.
- **Un agent = un ticket = une branche à la fois.** Deux agents ne travaillent jamais sur les mêmes fichiers en parallèle.
- **Revue croisée.** Faire relire le diff d'un agent par l'autre (ex. `/code-review` côté Claude) avant d'ouvrir la PR.
- **Git : l'agent gère jusqu'à `dev`** (décidé par Adrian) : commit, push, PR et fusion en squash vers `dev` une fois la porte et la CI vertes. **Aucun footer `Co-Authored-By`.**
- **Jamais** de commit direct sur `main`/`dev` ; `dev → main` et les tags restent à Adrian (l'agent propose).

### Plusieurs agents en parallèle

- **Le brief écrit le périmètre** : les fichiers que l'agent possède, et ceux auxquels il ne touche pas.
- **Un port de test par copie.** Chaque copie du dépôt (worktree) qui lance les tests fixe son port (`PORT_E2E=3101`, `3102`…). Sinon `reuseExistingServer` fait lire le serveur d'une autre copie, et la porte voit des tests verts sur un code qui n'est pas le sien.
- **Aucun relevé depuis une branche** (nombre de tests, couverture, compteurs) : il est périmé dès la fusion suivante. Les relevés se font une fois, sur `dev`, après la dernière fusion.
- **Fichiers partagés** (CHANGELOG, journal) : ajouter en fin de section ; un conflit se résout en gardant les deux côtés.
- **Numérotation partagée** (tickets, ADR) : le brief annonce le dernier numéro attribué, et on vérifie qu'un ID est libre avant de le poser. En cas de collision, celui qui est déjà fusionné garde son numéro.

---

## 1. Workflow Git

```
main  ← stable, taggué (vX.Y.Z) — PR depuis dev uniquement
  └── dev  ← intégration continue — PR depuis les branches de travail
        ├── feat/<TICKET_ID>      (ex. feat/F-18-gabarit)
        ├── fix/<description>     (ex. fix/arrondi-sessions)
        └── chore/<description>   (maintenance, docs, deps, outillage)
```

- Pas de commit direct sur `main` ni `dev` → **tout passe par PR**.
- Une PR = un ticket (ou un lot cohérent de petits tickets liés).
- Branches de travail → `dev` : **squash merge**. `dev → main` : **merge classique** (préserve l'historique). Tag à chaque release.
- **Resync obligatoire après chaque `dev → main`** :
  ```bash
  git checkout dev && git merge --ff-only main && git push origin dev
  ```
  Check qui doit passer : `git log --oneline main..dev` **vide**.
- `wip:` autorisé pour un commit de session interrompue sur une branche de travail (squashé à la PR).

---

## 2. Conventional Commits

Format : `type(scope): description courte`

| Type | Quand l'utiliser |
|---|---|
| `feat` | nouvelle fonctionnalité visible |
| `fix` | correction de bug |
| `test` | ajout/modif de tests sans changement de code prod |
| `refactor` | restructuration sans changement de comportement |
| `chore` | maintenance, deps, scripts, config |
| `docs` | documentation seule |
| `style` | formatage (rien sur la logique) |
| `perf` | optimisation de performance |

Les **scopes** et la **langue des messages** sont propres au projet → voir §7.

---

## 3. Definition of Done (par type de ticket)

Vérifier **tous** les critères du type avant de fermer un ticket.

- **Feature (logique)** — code au pattern existant · **test unitaire** (logique pure) · **test fonctionnel** (action d'état) · **scénario** si la feature entre dans une boucle · **porte verte** (§5) · doc d'état à jour.
- **Feature (UI)** — respecte le design system / tokens · **smoke test de rendu** · pas de régression sur les écrans voisins · accessibilité minimum (`alt`, contraste) · capture si pertinent.
- **Bug fix** — **test de régression écrit AVANT le fix (TDD strict)** : il échoue d'abord, c'est ce qui prouve qu'il garde (§5) · tests verts après · stack trace originale notée dans le commit si pertinent.
- **Refactor** — tests existants verts (zéro changement de comportement) · pas de nouvelle dépendance injustifiée · taille du livrable stable (±5 %).
- **Data / contenu** — **test de structure** (champs requis, IDs uniques, références valides) · nommage cohérent (§7).
- **Docs / process** — markdown lisible · liens internes valides · CHANGELOG mis à jour si impact workflow.

---

## 4. Process de Pull Request

**Branche de travail → `dev`**
1. **Porte verte** (§5) sur la branche.
2. Push la branche (`git push -u origin <branche>`).
3. PR titrée **comme un commit** (`type(scope): …`).
4. Description = lien vers le ticket + changements clés + **comment tester** (étapes) + captures si UI. Une branche apporte ses tests, ou la PR dit pourquoi elle n'en a pas besoin.
5. Revue croisée (`/code-review` côté Claude) + auto-review du diff → **squash merge**.

**`dev → main` (release)**
1. `dev` porte une suite de features cohérente (pas un mix incomplet).
2. **🚦 Gate de release obligatoire** : porte verte sur `dev` + recette E2E du projet (§7) — sine qua non.
3. CHANGELOG : `[Unreleased] → [vX.Y.Z] - AAAA-MM-JJ`.
4. PR `dev → main` → **merge classique** → `git tag vX.Y.Z && git push --tags` → **resync `dev`** (§1).

---

## 5. Tests

**Pyramide** (unitaire → fonctionnel → scénarios → UI) :
- **Unitaire** — logique pure, testable sans mock (à côté du source).
- **Fonctionnel** — actions d'état / API (fichiers dédiés par domaine).
- **Scénarios** — multi-actions qui simulent un parcours réel.
- **UI** — rendu + navigation (smoke test obligatoire sur les flux critiques).

**Couverture visée** : logique pure ~90 % · le reste ≥ 80 % (au moins un test par action ou fonction publique) · UI = smoke + flux critiques.

**La porte — une seule commande avant toute fusion.**
- `porte` enchaîne tout ce qui doit être vert (lint/format, typage s'il y en a, tests, build, e2e) et **s'arrête à la première erreur**. Commande exacte : §7.
- On fusionne **parce que la porte est verte**, pas parce que le travail est fini — même pour un petit changement.
- Si un test échoue, on corrige le code — **jamais le test**, sauf à écrire pourquoi le test avait tort.
- La même commande tourne en local, dans le hook et en CI (§6) : ce qui est vert ici est vert là-bas.

**Une garde ne vaut que cassée au moins une fois.**
- Avant d'affirmer qu'un test protège quelque chose, le faire **échouer exprès** (casser le code ou l'attente), constater le rouge, puis rétablir.
- Obligatoire pour les **assertions négatives** (« n'apparaît pas », `toHaveCount(0)`, `not.toBeVisible()`, `assert x not in …`) : sur un mauvais sélecteur, elles passent à vide.

**E2E — Playwright (standard dès qu'il y a une interface).**
- Les parcours critiques se valident en **Playwright**, en vrai navigateur, et font partie de la porte.
- Tests **déterministes** : attendre les éléments (`await expect(locator)`), jamais de `waitForTimeout` fixe ; sélecteurs par rôle / `data-testid`, pas par classe CSS.
- Port paramétrable (`PORT_E2E`, §0) et serveur forcé en IPv4 (`127.0.0.1`) : sous Windows, `localhost` peut résoudre en `::1`.
- Parcours couverts et état du portage : §7.

---

## 6. Garde-fous (enforcement)

Les règles ci-dessus sont du *contexte* qu'un agent peut ne pas suivre. Pour les rendre **imposées** :

- **Pre-commit** : formatage + lint des fichiers indexés (outil et état : §7).
- **`/code-review`** (Claude Code) avant chaque PR — il lit ce fichier et `CLAUDE.md`.
- *Idée, non engagée* : **Hook `PreToolUse`** pour imposer les règles dures : bloquer `git push` sur `main`/`dev`, refuser un nom de branche hors convention, et **exiger la porte verte avant un commit/merge**. (`/hooks` ou `.claude/settings.json`.)
- **CI** : exécute la même commande `porte` à chaque PR (état : §7).

---

## 7. Spécifique à ce dépôt (facturation_auto)

> **La seule section à remplacer pour réutiliser ce fichier dans un autre projet.**

- **Objet** : factures mensuelles d'un formateur indépendant, à partir de son agenda de cours, des tarifs de chaque école et d'un gabarit XLSX. Le protocole **PCF** (7 étapes) garde des **validations humaines aux étapes 1, 4 et 6** — voir `references/PROC00_pcf.md`.
- **Stack** : Python ≥ 3.11, paquet `facturation-auto` (commande `facturation`), `openpyxl`, `Pillow` (sans lui, openpyxl perd sans prévenir les images d'un classeur qu'il réenregistre), `icalendar` et `recurring-ical-events` (lecture de l'agenda, F-10) ; LibreOffice pour le PDF. Installation : `python -m pip install -e ".[dev]"`.
- **Branche stable** : `main`. Intégration sur `dev`, créée depuis `main` le 17 novembre 2026. Ce modèle remplace l'ancien `main` / `develop` / `feature/*` ; `origin/develop`, identique à `main`, ne sert plus.
- **IDs de ticket** : `F-xx` fonctionnalité (critères dans `references/ROADMAP.md`, statuts dans Notion), `T-XXX-NN` test, `ADRxxx` décision (`references/ADR.md` pour celles en vigueur, `references/ADR_NA.md` pour celles remplacées, préfixées `NA_` ; dernier attribué : ADR040), `Qx` question ouverte. Branche : `feat/F-18-gabarit`.
- **Porte** : `python -m pytest` — toute la banque (marqueurs `unit`, `integration`, `regression`, `recette`, `e2e`), environ une minute et demie en CI et sur un poste rapide (96 s mesurées le 18 novembre 2026), de 1 min 20 à 3 min 30 sur le PC d'Adrian selon l'état du poste (77 s et 214 s le 23 novembre 2026, sur le code de `dev` en 50f0c42). `xfail_strict` : un défaut connu marqué `xfail` qui se met à passer fait échouer la suite, pour rappeler de retirer le marqueur. *Idée, non engagée* : y ajouter `ruff check` + `ruff format --check` derrière un `scripts/porte.py`.
- **E2E** : Playwright gardé, recentré par ADR040 (11/12/2026) sur la page de suivi ouverte en vrai navigateur et sur un parcours complet sur données fictives (préparer, décisions, valider, émettre, suivi), avec un fichier de décisions fixe à la place du LLM (F-33). Marqueur `e2e`, dossier `tests/e2e/`, extra `e2e` (`pip install -e ".[e2e]"` puis `python -m playwright install chromium`) ; sautés sans Playwright. Parcours couverts (11/12/2026) : page de suivi en Chromium (titre, tableaux par rôle, états écrits en toutes lettres, un seul accent réservé à l'urgent, aucune erreur de console, lisible à 390 px sans débordement du corps) ; parcours complet `preparer` → `decisions appliquer --oui` (fichier fixe) → `preparer` → `valider --oui --empreinte` → `emettre --oui` → `suivi`, puis la page montre les deux factures émises (PDF par LibreOffice, sinon convertisseur fictif signalé). CI : job `e2e` sous Ubuntu, facultatif (`continue-on-error`).
- **CI** : `.github/workflows/tests.yml` rejoue la banque à chaque PR et à chaque push sur `main`, `dev`, `feat/**`, `fix/**` et `chore/**` (rendu PDF sauté si LibreOffice est absent) — c'est déjà l'équivalent de la porte. Un push sur `main` ou `dev` la rejoue sous Windows et Ubuntu, avec Python 3.11 et 3.12 ; une PR ou une branche de travail, sous Windows et Python 3.12 seulement, la configuration du poste (voir « Process allégé »).
- **Pre-commit** : aucun. *Idée, non engagée* : `pre-commit` + `ruff`.
- **Revue (décidée par Adrian le 03/12/2026)** :
  - **Chaque PR → `dev`** reçoit une revue courte : un relecteur (ou `/code-review`, niveau moyen) lit le diff au regard du critère du ticket, sans agents de vérification ; l'agent qui fusionne vérifie lui-même chaque constat dans le code.
  - **Seuls bloquent** une sortie fausse, une régression ou une règle de ce fichier enfreinte. Les tests manquants, formulations et défauts antérieurs à la PR vont dans le journal de bord (Notion), sous « À reprendre à la revue du lot », sans aller-retour avec la session.
  - **Exception** : une PR qui touche les montants, la numérotation ou l'écriture dans le MASTER ou un classeur d'école a une revue renforcée tout de suite (plusieurs angles, constats vérifiés), car Adrian facture avec le code de `dev`.
  - **Gate de release** (§4) : en plus de la porte, une revue complète du lot sur tout le diff depuis le dernier tag (plusieurs angles, constats vérifiés), qui reprend aussi la liste « À reprendre à la revue du lot ». Ses défauts deviennent des tickets avant `dev → main`.
- **Process allégé — en vigueur depuis le 10/12/2026 (décidé par Adrian, après l'essai sur F-29 du 09/12/2026).** Il prime sur les règles plus lourdes de ce fichier (revue, tests, porte pendant le développement, sessions parallèles du plan d'attaque).
  - **Lots** : une session porte 2 ou 3 tickets liés, regroupés par zone de code, dans une seule PR (§4 « lot cohérent ») ; une seule session de code à la fois, pour éviter les rebases.
  - **Tests ciblés, écrits au fil du code** : pour chaque ticket, un parcours sur données fictives qui vérifie son critère ; des tests unitaires seulement pour la logique délicate (calculs, montants, numérotation, lecture du MASTER) ; pas de listes exhaustives de cas limites. Systématique : un test qui prouve qu'un brouillon déjà validé reste valide (empreinte inchangée), sauf changement voulu et annoncé.
  - **Garde cassée une fois** (§5) : seulement la garde principale du critère de chaque ticket, notée dans la PR.
  - **Porte** : pendant le développement, seuls les tests touchés (`pytest -k`, fichiers visés) ; la banque complète une fois avant le push, puis la CI.
  - **Revue** : courte par défaut ; renforcée (montants, numérotation, écriture dans le MASTER ou un classeur) par un seul relecteur, constats vérifiés par l'agent qui fusionne.
  - **Notion** : mis à jour une fois par vague (fiches, journal), pas à chaque PR.
  - **💡** : seulement pour les décisions majeures (§0), en une seule liste à la fin de chaque vague ; le mineur est « Décidé » par l'agent.
  - **Recette** : à la fin d'un lot, sur une copie des vraies données (pour le lot 1 : la facturation de décembre), hors dépôt.
- **Scopes de commit** (relevés dans l'historique et complétés) : `format`, `gabarit`, `profil`, `agenda`, `master`, `cli`, `pdf`, `tests`, `ci`, `git`, et `lotN` pour le livrable d'un lot. Messages **en français**.
- **Règles non négociables** :
  - **Aucune donnée réelle dans le dépôt** — ni nom d'école, adresse, SIRET, IBAN, montant ou coordonnée —, y compris dans les tests et les exemples (données fictives créées à la volée). Les données métier vivent hors dépôt, dans la *racine de données*.
  - **Secrets hors dépôt** : profil dans `%APPDATA%\facturation\profil.toml`, adresse iCal dans `agenda.secret` à côté — **jamais affichée**.
  - **Aperçu avant toute écriture** dans le MASTER ou un classeur d'école (`--dry-run`), puis **validation explicite**.
  - **Jamais d'email envoyé automatiquement** : brouillons seulement.
  - **Ne jamais inventer** un taux, une coordonnée ou un volume horaire : demander.
  - Le calcul reste dans du code testé (heures, montants, numérotation, écritures, contrôles) ; un LLM ne fait que choisir parmi des lignes existantes du MASTER, par un fichier de décisions que le moteur contrôle, et n'écrit jamais un montant, un taux ni un numéro (ADR040) ; des fichiers plats, pas de base de données.
  - Les entités ne se mélangent jamais (préfixes de facture `R_` / `K_`).
  - Documentation et messages de l'outil **en français**.
- **Fichiers locaux, jamais commités** : `CLAUDE.md`, `CLAUDE.local.md`, `CONTEXT.md`, `TASKS.md`, `dashboard.html`, `memory/`, `_archives/`, `.claude/settings.local.json` (ignorés par `.gitignore`), `installer_poste.*` et `.claude/worktrees/` (exclusion locale `.git/info/exclude`). Ce fichier-ci, lui, est versionné : il ne contient aucune donnée.
- **Où vit quoi (ADR025)** : le dépôt fait foi pour les décisions, les règles de l'outil, la feuille de route et les critères d'acceptation ; Notion porte l'avancement (statuts, banque de tests, journal de bord) ; le MASTER porte les données réelles, dont les règles de chaque école (ADR026). Les fichiers locaux ne portent aucune règle propre.
- **Docs de référence** : `README.md` · `references/ADR.md` (décisions en vigueur, ADR001–040) · `references/ADR_NA.md` (décisions remplacées, `NA_ADRxxx`) · `references/ROADMAP.md` (lots, critères F-xx) · `references/PLAN_ATTAQUE.md` (ordre et vagues) · `references/PROC00_pcf.md` · `references/FORMAT.md` · `references/MASTER_SCHEMA.md` · `references/ONBOARDING.md` · `references/GLOSSAIRE.md` · `references/RECETTE_DOC.md` · `CHANGELOG.md` · `SKILL.md`.
