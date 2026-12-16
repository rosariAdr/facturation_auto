# Interface de validation (F-80, ADR043)

Une page privée, publiée en Artifact à chaque passe du pilote, où l'utilisateur voit les factures du mois, comprend chaque blocage, classe les créneaux, tranche les questions et valide d'un clic. Le pilote relit ensuite ses clics et lance les commandes. **Rien n'est émis ni envoyé depuis la page.**

Format des données : `references/FORMAT_DECISIONS.md` § 12. Code : `facturation/interface.py`, commande `facturation interface`.

## 1. Générer et publier

```bash
facturation preparer --mois AAAA-MM --json > prep.json
facturation interface --mois AAAA-MM --html [--decisions decisions.json]
```

`--html` écrit `<racine>/<ENTITE>/_sorties/<AAAA-MM>/interface.html` (jamais dans le dépôt) et affiche son chemin. `--decisions` ajoute les décisions de confiance < 0,90 du fichier de la passe comme questions.

Publier la page en Artifact privé, **un par entité et par mois** (si l'outil de publication refuse le dossier de la racine de données, copier d'abord la page dans un dossier de travail de la session) :
1. lire `_sorties/<AAAA-MM>/interface_slug.txt` ; s'il existe, republier sur ce slug (`publish_files` avec `slug` et `base_version` lu par `get_artifact`) ; sinon créer l'Artifact et écrire son slug dans ce fichier ;
2. `declare_capabilities` avec `{"db": {}}` (une seule fois suffit, il se garde aux republications) ;
3. donner le lien à l'utilisateur.

Chaque utilisateur (Adrian pour ROSARI, Parv pour KAUR) publie depuis son propre compte Claude : la base d'un Artifact n'est pas partagée entre comptes, et la page ne contient rien de propre à une entité.

## 2. Ce que fait la page

- **Bandeau** : factures prêtes à valider, bloquées, créneaux à classer, questions.
- **Une carte par facture** : école, période, heures et total du moteur, séances, chaque blocage avec sa cause en clair et ce qui le lève. Le bouton « Valider » est désactivé tant que la facture est bloquée ou déjà validée.
- **Créneaux à classer** : les lignes candidates du MASTER en boutons, plus « Aucun ne convient ».
- **Questions** : oui ou non, avec la source et la confiance.
- **« J'ai fini »**, et **« Copier pour le pilote »** en secours (base indisponible).

Chaque clic écrit un document `clics/<AAAA-MM>__<type>_<cible>` de la base de l'Artifact (caractères hors `A-Z a-z 0-9 _ -` remplacés par `_`) : `type` (`facture`, `creneau`, `question`, `fini`), `cible`, `choix`, `mois`, `entite`, `preparation`, `quand`, plus `empreinte` pour une facture et `nature`, `proposition` pour une question. Un clic ne porte jamais de montant, de taux ni d'heures. Un nouveau clic sur le même élément remplace le précédent.

## 3. Relire les clics

Quand l'utilisateur dit « j'ai fini » (ou que `clics/<AAAA-MM>__fini_fini` existe) :

1. `db_list` de la collection `clics` ; garder les documents du mois, et écrire leurs `data` en liste JSON dans `clics.json`, hors du dépôt.
2. Transformer :
   ```bash
   facturation interface clics --mois AAAA-MM --fichier clics.json --sortie decisions_clics.json
   ```
   La sortie liste `validations` (avec la commande et l'empreinte vue), `perimes` (facture changée ou créneau qui n'est plus à classer), `sans_suite` (« aucun ne convient », « non ») et écrit le fichier de décisions (confiance 1, modèle `humain`, source « clic de l'utilisateur dans l'interface, <quand> »). Un clic d'une autre entité refuse tout (ADR001).
3. Décisions : `facturation decisions appliquer decisions_clics.json --dry-run --json`, puis `--oui --json`. Un `inclure` de facture reste « à demander » (règle 6 du skill) : le reposer à l'utilisateur.
4. Validations : pour chacune, la commande de la sortie, telle quelle :
   `facturation valider --mois AAAA-MM --facture ID --oui --empreinte X`.
   C'est la seule exception à la règle 2 du skill (ADR043) : un clic Valider de l'utilisateur, à l'empreinte qu'il a vue. Si `valider` refuse l'empreinte, ne pas réessayer : la carte est republiée et l'utilisateur reclique.
5. Relancer `facturation preparer --mois AAAA-MM --json`, régénérer la page, la republier sur le même slug.
6. Marquer les clics traités : supprimer avec `db_write` (`delete`, avec `ifVersion`) les documents relus. Une page republiée ne réaffiche que les clics de sa propre préparation.

Restent hors de la page : `emettre` (l'utilisateur, ADR032), les brouillons de mail et les `« aucun ne convient »`, qui reviennent en question dans le compte rendu.
