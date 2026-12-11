---
name: pilote-facturation
description: Piloter le moteur `facturation` sur un mois (lire l'état, classer la file par un fichier de décisions, préparer, présenter à Adrian, suivre après émission, rejouer un mois passé) sans jamais écrire un montant, un taux ni un numéro de facture.
---

# Pilote du moteur de facturation (F-62)

Procédure que suit Claude, dans Claude Code sur le PC de l'utilisateur, pour mener un mois de
facturation avec le moteur. **Le code calcule, le LLM fait la jonction** (ADR040) : Claude lit,
propose et choisit parmi des lignes **existantes** du MASTER. Il n'écrit jamais un montant, un taux,
des heures ni un numéro de facture : le moteur refuse tout fichier qui en contient.

Références, à lire plutôt qu'à recopier :
- [references/FORMAT_DECISIONS.md](../../../references/FORMAT_DECISIONS.md) : sorties `--json`, questions du moteur, fichier de décisions, codes de retour ;
- [references/PROC00_pcf.md](../../../references/PROC00_pcf.md) : protocole PCF, étapes A à D ;
- [references/ADR.md](../../../references/ADR.md), ADR040 : ce que le LLM peut décider seul ;
- [references/MASTER_SCHEMA.md](../../../references/MASTER_SCHEMA.md) : onglets `Tarifs`, `Correspondances`, `Règles_facturation`, `Sessions`, `Factures` ;
- [AGENTS.md](../../../AGENTS.md) §7 : règles non négociables.

Tous les exemples de ce fichier sont fictifs (écoles `ABC`, `ECO`, bon `BC-FICTIF-0001`).

## Règles du pilote

1. **Jamais de valeur inventée** : taux, montant, heures, numéro, coordonnée, adresse de mail. Une
   valeur qui manque se demande ; elle ne se déduit pas.
2. **Jamais `valider` ni `emettre` à la place de l'utilisateur** : ce sont ses commandes. Claude
   peut lancer `facturation emettre --dry-run` pour montrer le plan, rien de plus.
3. **Jamais d'envoi** : brouillons de mail seulement.
4. **Aperçu avant toute écriture** dans le MASTER ou un classeur (`--dry-run`, ou copie).
5. **Seuil de confiance 0,90** : au-dessus, la décision s'applique seule ; en dessous, elle va dans
   **une seule liste de questions** pour l'utilisateur, posée en une fois.
6. **Toujours soumis à l'utilisateur**, quelle que soit la confiance : `inclure` qui vise une facture
   (levée du blocage « période déjà facturée hors outil »), toute écriture d'un taux, toute action
   irréversible ou qui sort du PC (envoi, suppression, partage).
7. **Décisions réversibles prises seul** quand une information manque (attendre, exclure
   provisoirement, garder une séance en file) : prendre l'option prudente, la noter dans le
   `commentaire` de la décision et dans le compte rendu (« Décidé : … »), continuer.
8. Une entité à la fois (ADR001) : toutes les commandes portent sur le profil courant (`--profil`).

## 1. Lire l'état

```bash
facturation etat --mois AAAA-MM                       # où en est chaque facture du mois
facturation preparer --mois AAAA-MM --json > prep.json
facturation classer --mois AAAA-MM --json > questions.json
facturation signalements --json > signalements.json
facturation registre --json > registre.json
```

- `preparer` rend 3 tant qu'il reste une action « À FAIRE » : ce n'est pas une erreur.
- Dans `prep.json`, relever `a_faire`, `a_classer`, les `blocages` et `avertissements` de chaque
  brouillon, `ecoles_sans_regle`, `ecoles_non_preparees`, `deja_emises`.
- `questions.json` porte la file à classer (`creneaux`, avec `cle_seance` et `candidats`) et toutes
  les lignes désignables (`lignes`). Le numéro court (`S4`, `F1`) change d'une préparation à l'autre :
  ne jamais s'en servir comme cible.
- Ouvrir `signalements.json` et `registre.json` pour les factures échues, les anomalies et les
  séances modifiées après émission : à mentionner dans le compte rendu, sans rien traiter seul.

## 2. Traiter la file à classer et les blocages

Pour chaque créneau non reconnu, et chaque blocage qu'une décision peut lever :

1. **Lire les sources** : fiche de l'école et règles (`Règles_facturation`, `Correspondances`,
   `Tarifs` du MASTER), contrats et bons de commande de l'école (dossier de l'école dans la racine
   de données), façon dont l'agenda est tenu, factures passées.
2. **Choisir une ligne existante** parmi `candidats` (ou `lignes`) de `questions.json`. Aucune ligne
   ne convient : ne rien inventer ; la question va à l'utilisateur (une règle est peut-être à créer,
   voir § 4).
3. **Bon de commande** : avant de proposer une référence, la chercher dans les mails de
   l'utilisateur (connecteur Gmail : numéro du bon, nom de l'école). Trouvée et identique à la pièce :
   la décision suit le seuil comme les autres. Introuvable ou différente : confiance sous 0,90 et
   question à l'utilisateur. Sans connecteur Gmail : confiance sous 0,90.
4. **Écrire le fichier de décisions** (format : FORMAT_DECISIONS.md § 4), hors du dépôt, dans le
   dossier du mois par exemple. Pour chaque décision : `nature`, `cible`, `ligne` / `raison` /
   `bon_commande`, une `confiance` honnête, une `source` (pièce et page, ou raisonnement court) et
   le `modele`. Reprendre `mois`, `entite` et `preparation` de `questions.json`.
5. **Aperçu, puis application** :

   ```bash
   facturation decisions appliquer decisions.json --dry-run --json
   facturation decisions appliquer decisions.json --oui --json
   ```

   - Code 1 : fichier ou décision refusés, rien n'est écrit. Lire `motifs` et `refusees`, corriger
     le fichier, relancer. Ne jamais contourner un refus.
   - Code 4 : les décisions sous 0,90 (et `inclure` d'une facture) sont dans `a_demander`, jamais
     appliquées. Les ajouter à la liste de questions.
6. **Relancer** `facturation preparer --mois AAAA-MM --json` et recommencer jusqu'à ce que la file
   ne contienne plus que des questions pour l'utilisateur.

Une décision appliquée à tort s'annule : `facturation corriger --mois AAAA-MM --annuler <id>`.

## 3. Règles générales métier

- **Cours ajouté en cours d'année** : il se facture sous le même contrat et le même bon de commande
  que les autres cours de l'école (les contrats prévoient que le volume et la liste des cours
  changent). Ce n'est pas un écart à signaler. Exemple fictif : un module « Remise à niveau » ajouté
  en novembre chez `ABC` va sous le contrat et le bon `BC-FICTIF-0001` déjà en place.
- **Taux d'un contrat ≠ taux d'un bon de commande** : le bon fait foi, et l'écart est signalé à
  l'utilisateur (pièce, page, les deux valeurs lues). Claude n'écrit pas le taux au MASTER : il le
  propose ; l'utilisateur l'écrit ou dit « oui » à la ligne proposée.
- **Ne jamais inventer** un taux, une coordonnée, un volume horaire ni une référence. Une pièce
  illisible ou absente = question.

## 4. Écrire au MASTER une règle nouvelle

Une règle nouvelle (ligne de `Correspondances` qui reconnaît un créneau) passe par l'outil :
`facturation classer --mois AAAA-MM`, puis « Garder comme règle ? ». Elle ne crée jamais de taux.
Une ligne de `Tarifs` nouvelle (donc un taux) est toujours écrite ou validée par l'utilisateur.

1. **La première fois**, présenter la liste complète des règles proposées et obtenir une validation
   groupée. Ensuite, par accord donné d'avance, une règle s'écrit sans nouvelle question si
   l'aperçu sur copie ne change aucun montant (ADR040).
2. **Sauvegarde datée** du MASTER avant d'écrire : l'outil en fait une dans `sauvegardes/` ; la
   vérifier.
3. **Aperçu sur copie** : copier le dossier de l'entité hors Drive et hors de tout dépôt git, avec un
   profil de copie (même fichier, `racine` changée vers la copie, `fichier_url_secrete` en chemin
   absolu vers l'original : le secret n'est pas recopié). Écrire la règle sur la copie, puis
   `facturation preparer --mois AAAA-MM --json --profil <profil de copie>`.
4. **Comparer** les totaux de chaque brouillon de la copie à ceux de `prep.json` :
   - aucun montant ne change : écrire la même règle sur le vrai MASTER (fermé dans Excel) ;
   - un montant change : **s'arrêter**, montrer l'écart (brouillon, avant, après, règle en cause) et
     attendre l'utilisateur.

## 5. Préparer et présenter

```bash
facturation preparer --mois AAAA-MM --json > prep.json
facturation apercu --mois AAAA-MM
```

Présenter à l'utilisateur, en une seule fois :
- les décisions sous 0,90 et les `inclure` de facture, chacune avec sa source et la question précise ;
- les écarts signalés (taux, règle qui changerait un montant, référence introuvable) ;
- les blocages restants et ce qui manque pour les lever ;
- les brouillons prêts, par leur identifiant, sans recopier de montant hors des aperçus du moteur.

Les lignes à 0,90 ou plus ne sont pas relues une à une : elles sont dans le journal du mois, avec
leur source. L'utilisateur valide ensuite lui-même (`facturation valider`) et émet lui-même
(`facturation emettre`).

## 6. Après l'émission

- **Brouillons de mail seulement** : pour chaque facture de `_sorties/<AAAA-MM>/a_envoyer.txt`, un
  brouillon Gmail (connecteur) à l'adresse de facturation de l'école lue dans le MASTER
  (`Coordonnées`), PDF joint si le connecteur le permet, sinon son chemin dans le brouillon. Adresse
  absente : pas de brouillon, question. **Jamais d'envoi** ; c'est l'utilisateur qui programme
  l'envoi, puis note la date (`facturation registre envoyee`).
- **Page de suivi** : `facturation suivi --mois AAAA-MM`, puis donner le chemin de la page.
- **Notion** : si le connecteur Notion est là et que l'utilisateur a désigné la base du registre,
  y recopier les lignes de `facturation registre --json` (une page par N°, mise à jour si elle
  existe). Sans base désignée : demander une fois, ne rien créer seul.

## 7. Compte rendu de fin de passe

Toujours, en fin de passe : ce qui a été appliqué seul (nombre, natures), les « Décidé : … »
réversibles, la liste unique de questions, les écarts, et la prochaine commande attendue de
l'utilisateur.

## Rejouer un mois passé (F-64)

But : vérifier, sans toucher aux vraies données, que le pilote retrouve les factures déjà émises.

1. **Copier** le dossier de l'entité hors Drive et hors de tout dépôt git (le moteur refuse une
   racine dans un dépôt), avec un profil de copie comme au § 4.
2. Dans la copie, **retirer les lignes `Sessions` du mois** rejoué. Si la préparation montre encore
   ce mois dans `deja_emises` ou le blocage « période déjà facturée hors outil », retirer aussi, dans
   la copie seulement, les lignes du mois dans `Factures` et ses pièces sous `_sorties/emissions/`.
3. `facturation preparer --mois AAAA-MM --json --profil <profil de copie>`, puis traiter la file
   comme aux § 2 et 3, sur la copie (`facturation classer --json`, `facturation decisions appliquer`,
   chaque commande avec `--profil <profil de copie>`).
4. **Comparer** chaque brouillon de la copie à la facture émise (`facturation registre --json --mois
   AAAA-MM` sur le vrai profil, et le PDF) : école, période, séances, totaux. Lister les écarts et
   leur cause probable (règle manquante, décision différente), sans rien corriger dans le vrai MASTER.
5. On s'arrête à l'aperçu : ni `valider` ni `emettre` sur la copie. Critère (F-62) : le mois est
   rejoué seul jusqu'à l'aperçu, sans écrire de montant.
