# Contribuer à facturation_auto

Ce fichier fixe **la méthode** : branches, nommage, commits, tickets, Definition of Done, tests, PR, release, déploiement. Il vaut pour une personne comme pour un agent.

- Règles propres aux agents (Claude Code, Codex) et règles non négociables : [AGENTS.md](AGENTS.md).
- Décisions et leurs raisons : [references/ADR.md](references/ADR.md) ; ces règles-ci ont été arrêtées par Adrian le 11/12/2026 (ADR041).
- Lots et critères d'acceptation : [references/ROADMAP.md](references/ROADMAP.md).

En cas de conflit entre ce fichier, `AGENTS.md` et le code : s'arrêter et signaler, ne jamais trancher en silence.

---

## 1. Installer et lancer les tests

```bash
python -m pip install -e ".[dev]"          # paquet + pytest, pytest-cov
python -m pytest -m "not e2e"              # la porte d'une PR (§7)
python -m pip install -e ".[dev,e2e]"      # pour les tests de bout en bout
python -m playwright install chromium
python -m pytest                           # la porte de release, e2e compris
```

Stack : Python ≥ 3.11, `openpyxl` (épinglé en 3.1.x), `Pillow`, `icalendar`, `recurring-ical-events` ; LibreOffice pour le PDF. Détail : [README.md](README.md).

---

## 2. Branches

```
main  ← stable, taggué vX.Y.Z — PR depuis dev uniquement
  └── dev  ← intégration — PR depuis les branches de travail
        ├── feat/F-65-bons-de-commande-suivi
        ├── fix/arrondi-sessions
        ├── test/F-33-e2e-playwright
        ├── docs/contributing
        └── chore/ci-matrice
```

- **Le préfixe est le type du commit** : `feat`, `fix`, `test`, `docs`, `refactor`, `perf`, `style`, `chore`.
- **Nom** : `type/F-xx-quelques-mots` quand la branche porte un ticket (le numéro du premier ticket du lot), sinon `type/quelques-mots`. Minuscules, mots séparés par des tirets, sans accent.
- **Aucun commit direct sur `main` ni sur `dev`** : tout passe par une PR.
- **Une PR porte 2 ou 3 tickets liés** (même zone de code), ou un seul ticket s'il est gros. Une PR ne mélange pas deux zones sans rapport.
- Branches de travail → `dev` : **squash merge**. `dev → main` : **merge classique**. La branche est supprimée à la fusion (réglage du dépôt).
- **Resynchroniser `dev` après chaque `dev → main`** :
  ```bash
  git checkout dev && git merge --ff-only main && git push origin dev
  git log --oneline main..dev    # doit être vide
  ```
- Un commit `wip:` est permis sur une branche de travail pour une session interrompue ; il disparaît au squash.
- **Qui fait quoi** : l'agent crée la branche, commite, pousse, ouvre la PR et **la fusionne vers `dev`** quand la porte, la CI et la revue (§8) sont vertes. `dev → main`, les tags et les releases restent à Adrian (l'agent propose).

---

## 3. Commits

Format **Conventional Commits**, en français : `type(scope): description courte`.

| Type | Quand |
|---|---|
| `feat` | fonctionnalité visible (commande, sortie, page) |
| `fix` | correction de bug |
| `test` | tests seuls, sans changement de code de production |
| `refactor` | restructuration sans changement de comportement |
| `perf` | optimisation |
| `docs` | documentation seule |
| `style` | formatage seul |
| `chore` | maintenance, dépendances, CI, outillage |

**Scopes** (liste ouverte : un scope nouveau s'ajoute ici dans la même PR) : `agenda`, `brouillons`, `ci`, `cli`, `decisions`, `e2e`, `format`, `gabarit`, `git`, `interface`, `master`, `pdf`, `profil`, `regles`, `registre`, `skill`, `suivi`, `taux`, `tests`, `lotN` (livrable d'un lot), `release`.

Exemples :
```
feat(suivi): heures des bons de commande sur la page de suivi (F-65)
fix(cli): dry-run respecté par abandonner et refaire-onglet
test(e2e): parcours complet sur données fictives (F-33)
docs(git): règles de développement du 11/12/2026
```

**Aucune attribution d'outil, ni dans les commits ni dans les PR** : pas de `Co-authored-by: Claude`, pas de `Claude-Session:`, pas de « Generated with Claude Code », pas de ligne « Demandé par ». Si une trace est utile, un hash de commit ou de session suffit. La CI refuse une PR qui en contient (§10).

**Identité des commits** : tout commit est fait sous l'identité d'Adrian. Un agent configure `git config user.name` et `user.email` dans sa copie du dépôt avant son premier commit : un commit signé par l'outil (nom « Claude », adresse `noreply@anthropic.com`) suffit pour que GitHub ajoute un trailer `Co-authored-by` au squash. La CI refuse aussi ces commits. Les PR s'ouvrent et se modifient avec le gh du poste de facturation (session Remote Control), car l'outil GitHub des sessions dans le cloud ajoute un pied à toute description de PR.

---

## 4. Tickets

**Identifiants**

| Préfixe | Quoi | Où |
|---|---|---|
| `F-xx` | fonctionnalité ou chantier | critères dans `references/ROADMAP.md`, avancement dans Notion « Fonctionnalités » |
| `T-XXX-NN` | test de la banque | `tests/`, banque de tests dans Notion |
| `ADRxxx` | décision | `references/ADR.md` (en vigueur), `references/ADR_NA.md` (remplacées, `NA_ADRxxx`) |
| `Qx` | question ouverte | `references/ROADMAP.md`, « Questions encore ouvertes » |

Le `F-xx` est le seul numéro de travail : il figure dans la branche, le titre de la PR et les commits. Les plans de sprint citent des `F-xx`, ils n'ont pas de numérotation propre.

**Créer un ticket**

1. **Vérifier que l'ID est libre** dans `references/ROADMAP.md` et dans Notion avant de le poser. En cas de collision, le ticket déjà fusionné garde son numéro.
2. **Ligne dans la ROADMAP** (lot, titre, priorité, critère d'acceptation) et **fiche Notion** avec ses quatre axes :
   - **Priorité** : Indispensable · Important · Souhaitable ;
   - **Taille** : XS · S · M · L · XL ;
   - **Maturité** : 🟢 Prêt (codable sans arbitrage) · 🟡 À affiner (une décision ou un critère reste ouvert) · ✂️ À découper (plus gros que L, ou plusieurs livrables) · ⛔ Bloqué (dépendance non levée) ;
   - **Statut** : À faire · En cours · Bloqué · Fait · Abandonné.
3. **Contenu minimum** : un titre explicite et un **critère d'acceptation vérifiable**. À partir de M : une description lisible sans contexte.
4. Un ticket neuf part en 🟡 tant qu'une décision reste ouverte. On ne code pas un ticket 🟡, ✂️ ou ⛔.

**Notion suit chaque PR** : la PR qui démarre un ticket le passe « En cours », celle qui le termine le passe « Fait », dans le même travail que la fusion.

---

## 5. Definition of Done

Vérifier tous les critères du type avant de fusionner.

**Feature (moteur, CLI)**
- [ ] Code au pattern existant ; le calcul (heures, montants, numéros, écritures) reste dans du code testé.
- [ ] Un parcours sur données fictives qui vérifie le critère d'acceptation (`tests/integration/`).
- [ ] Tests unitaires pour la logique délicate (calculs, montants, numérotation, lecture du MASTER).
- [ ] Un brouillon déjà validé garde son empreinte, sauf changement voulu et annoncé.
- [ ] La garde principale du critère cassée une fois, notée dans la PR (§7).
- [ ] `--json` et `--dry-run` respectés si la commande les propose.
- [ ] README (« Ce que l'outil fait aujourd'hui »), `references/` et CHANGELOG à jour.

**Page de suivi (HTML)**
- [ ] États lisibles sans la couleur, tableaux balisés, lisible à 390 px.
- [ ] Le test de bout en bout de la page passe (`pytest -m e2e`) avant la release.

**Bug**
- [ ] **Test de régression écrit avant le correctif** : il échoue d'abord, puis passe.
- [ ] Vérifié sur un MASTER ou un profil ancien si le bug touche ce qu'on lit.
- [ ] Message ou trace d'origine dans le commit si c'est utile.

**Refactor**
- [ ] Tests existants verts, sans les modifier.
- [ ] Aucune dépendance nouvelle sans raison écrite dans la PR.

**Règle métier ou schéma du MASTER** — voir §6.

**Docs et process**
- [ ] Markdown lisible, liens internes valides.
- [ ] CHANGELOG mis à jour si le workflow change.

---

## 6. Règle MASTER et profil (recommandée)

L'équivalent de la « règle save » : le MASTER et le profil réels d'Adrian ne doivent pas casser à la mise à jour du moteur. Quand le code lit un **nouvel onglet, une nouvelle colonne ou un nouveau champ de profil** :

1. `references/MASTER_SCHEMA.md` ou `examples/profil_exemple.toml` est mis à jour dans la même PR ;
2. un MASTER ou un profil qui ne l'a pas encore **reste lu** : valeur par défaut, ou message clair qui dit quoi ajouter, jamais un plantage ;
3. un test de régression le prouve sur un classeur fictif sans la nouveauté.

Règle recommandée, pas bloquante : si elle n'est pas suivie, la PR dit pourquoi.

---

## 7. Tests

**Ce qu'on écrit** (tests ciblés, au fil du code)
- Un parcours sur données fictives par critère de ticket ; des tests unitaires pour la logique délicate ; pas de listes exhaustives de cas limites.
- Toujours des **données fictives** créées à la volée (écoles `ABC`, `ECO`, bon `BC-FICTIF-0001`) : jamais de donnée réelle.
- Marqueurs : `unit`, `integration`, `regression`, `recette`, `e2e`.

**Une garde ne vaut que cassée une fois** : pour la garde principale de chaque ticket, casser le code ou l'attente exprès, voir le rouge, rétablir, et le noter dans la PR. Obligatoire pour une assertion négative (« n'apparaît pas », `not in`).

**La porte**
- Pendant le développement : seuls les tests touchés (`pytest -k`, fichiers visés).
- **Avant le push** : `python -m pytest -m "not e2e"`, toute la banque sauf le bout en bout.
- **Avant une release** : `python -m pytest` avec Playwright installé, e2e compris (§9).
- Un test qui échoue se corrige dans le code, jamais dans le test, sauf à écrire pourquoi le test avait tort.
- `xfail_strict` : un défaut connu marqué `xfail` qui se met à passer fait échouer la suite.

**Bout en bout (Playwright, F-33)** : la page de suivi en vrai navigateur et un parcours complet (`preparer`, fichier de décisions fixe à la place du LLM, `valider`, `emettre`, `suivi`). Attendre les éléments, jamais de délai fixe ; sélecteurs par rôle ; serveur sur `127.0.0.1` et port `PORT_E2E` propre à chaque copie du dépôt.

**Couverture** : mesurée en CI et affichée dans le résumé du job, sans seuil bloquant pour l'instant.

---

## 8. Pull requests

**Branche de travail → `dev`**
1. Porte verte (§7), puis `git push -u origin <branche>`.
2. Titre **au format d'un commit** : `type(scope): …`, avec les `F-xx`.
3. Description suivant le modèle [.github/pull_request_template.md](.github/pull_request_template.md) : Quoi, Pourquoi, Comment (lignes « Décidé : … »), Tests (commande lancée, garde cassée), et la **checklist de fin de session** cochée.
4. **Revue courte** par défaut : un relecteur (ou `/code-review`, niveau moyen) lit le diff au regard du critère du ticket. Seuls bloquent une sortie fausse, une régression ou une règle enfreinte ; le reste va au journal de bord (Notion), « À reprendre à la revue du lot ».
5. **Revue renforcée** tout de suite si la PR touche les montants, la numérotation ou l'écriture dans le MASTER ou un classeur d'école : un relecteur, plusieurs angles, chaque constat vérifié par l'agent qui fusionne.
6. CI verte → **squash merge** par l'agent, avec un message de squash propre (titre de la PR, sans trailer).
7. Fiche Notion mise à jour (§4).

**Checklist de fin de session** (dans la description de PR)
- [ ] Porte verte (`python -m pytest -m "not e2e"`)
- [ ] CHANGELOG : entrée sous `[Unreleased]`
- [ ] ROADMAP : critère du ticket à jour
- [ ] Fiche Notion à jour
- [ ] Aucune donnée réelle, aucun fichier de debug ni de sortie commité
- [ ] `git status` propre après le dernier commit

---

## 9. Release (`dev → main`)

**Numérotation** : un lot = une version `0.X`. Lot 1 et début du lot 2 → `v0.2.0` ; lot 2 → `v0.3.0` ; `v1.0.0` quand Parv facture avec l'outil. Un correctif sur `main` entre deux lots → `v0.X.Y`.

**Gate de release, sine qua non**
1. `dev` porte une suite cohérente (pas un lot à moitié).
2. Porte complète verte, **e2e compris** (le job e2e de la CI tourne sur la PR vers `main`).
3. **Revue complète du lot** sur tout le diff depuis le dernier tag (plusieurs angles, constats vérifiés), qui reprend la liste « À reprendre à la revue du lot ». Ses défauts deviennent des tickets.
4. **Grille de recette** [references/RECETTE.md](references/RECETTE.md) déroulée sur une copie des vraies données, chaque scénario coché avec la date et le hash du commit. Pas de PR `dev → main` sans grille complète, ou échecs acceptés par Adrian et mis en tickets.
5. CHANGELOG : `[Unreleased]` → `[vX.Y.Z] - AAAA-MM-JJ` ; version de `pyproject.toml` mise à jour.

**Ensuite** : PR `dev → main` titrée `chore(release): vX.Y.Z` → merge classique (Adrian) → `git tag vX.Y.Z && git push --tags` → resync `dev` (§2) → déploiement (§11).

Première release : `v0.2.0`, après la recette de décembre 2026.

---

## 10. Garde-fous automatiques

- **CI** (`.github/workflows/tests.yml`) : la banque à chaque PR et à chaque push sur une branche de travail (Windows, Python 3.12), sous Windows et Ubuntu avec Python 3.11 et 3.12 sur `dev` et `main` ; couverture affichée ; e2e sur les PR vers `main`, les pushs sur `main` et à la demande.
- **Conventions** (`scripts/check_conventions.py`, job `conventions`) : refuse une PR dont un commit ou la description porte une attribution d'outil (§3), dont le titre n'est pas au format, ou dont la branche est hors convention (§2).
- **Protection de `main` et `dev`** sur GitHub quand le plan du dépôt le permet : PR obligatoire et CI verte pour fusionner.
- **`/code-review`** avant chaque PR.
- **`.claude/CLAUDE.md`**, versionné : il importe `AGENTS.md` et ce fichier, pour que toute session Claude Code, y compris dans le cloud, lise les règles.
- Formatage et lint automatiques (ruff, pre-commit) : pas maintenant, à reprendre après le sprint.

---

## 11. Déploiement et tâches planifiées

- Mettre à jour le poste de facturation : [references/DEPLOIEMENT.md](references/DEPLOIEMENT.md). Pendant le sprint de décembre, le poste tourne sur `dev` ; à partir de `v0.2.0`, sur le dernier tag de `main`.
- **Un seul poste émet** (ADR032) : le poste de facturation. Le second poste prépare et consulte, il n'émet jamais.
- Ce qui tourne tout seul, où, quand, et comment l'arrêter : [references/TACHES_PLANIFIEES.md](references/TACHES_PLANIFIEES.md).

---

## 12. Conventions de code

- **Python standard** : fonctions, variables et modules en `snake_case`, classes en `PascalCase`, constantes en `MAJUSCULES`.
- **Noms en anglais pour le code neuf** (fonctions, variables, modules, fichiers de test). Le code existant, nommé en français, garde ses noms jusqu'au renommage d'ensemble (F-70) ; une PR ne renomme pas en passant.
- **En français** : la documentation, les docstrings et commentaires, les messages de l'outil et ses sorties, les messages de commit et les PR.
- Montants en `Decimal`, jamais en `float` ; arrondi une seule fois, au centime.
- Le paquet `facturation/` porte la logique ; `facturation/commandes/` les sous-commandes ; `scripts/` les outils annexes.

---

## 13. Documentation et décisions

- **Une règle vit dans un seul fichier** ; les autres y renvoient par un lien (ADR025).
- Le dépôt fait foi pour les règles, les décisions et les critères ; Notion porte l'avancement (mis à jour à chaque PR, §4) ; le MASTER porte les données réelles.
- **ADR** : une décision structurante (architecture, règle métier, process) a son ADR dans `references/ADR.md` : date, statut, contexte, décision, conséquences, alternatives écartées. Numéro suivant : vérifier le dernier attribué dans l'index.
- Une ADR entièrement remplacée passe dans `references/ADR_NA.md`, préfixée `NA_` avec son numéro d'origine, et renvoie vers celle qui la remplace. Une ADR remplacée en partie reste dans `ADR.md`.
- CHANGELOG au format Keep a Changelog : une entrée sous `[Unreleased]` dans chaque PR.
