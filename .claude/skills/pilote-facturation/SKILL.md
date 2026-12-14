---
name: pilote-facturation
description: Piloter le moteur `facturation` sur un mois (lire l'état, classer la file par un fichier de décisions, proposer les règles d'une pièce nouvelle, préparer, présenter à Adrian, suivre après émission, recopier le registre dans Notion, rejouer un mois passé) sans jamais écrire un montant, un taux ni un numéro de facture sans son accord.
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
- [references/MASTER_SCHEMA.md](../../../references/MASTER_SCHEMA.md) : onglets `Écoles`, `Tarifs`, `Correspondances`, `Règles_facturation`, `Devis`, `Sessions`, `Factures` ;
- [AGENTS.md](../../../AGENTS.md) §4 : règles non négociables.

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
   (levée du blocage « période déjà facturée hors outil »), toute modification d'un taux ou d'un
   montant existant (écart entre le MASTER et la pièce : le contrat prime, l'utilisateur tranche), un
   taux tiré d'un mail ou d'une facture passée, tout conflit entre pièces, toute action irréversible ou qui sort du PC (envoi, suppression, partage).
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
- Date d'émission (F-75) : par défaut le 1er du mois suivant. Si l'utilisateur demande une autre date,
  `facturation preparer --mois AAAA-MM --date-emission JJ/MM/AAAA --json` ; elle se garde aux
  préparations suivantes du mois, et `--date-emission defaut` y revient. Ne jamais la choisir seul.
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
- **Taux nouveau cité dans un contrat ou un bon de commande** (ADR042) : une ligne de `Tarifs`
  ajoutée, dont le taux se lit mot pour mot dans la pièce, suit le seuil de 0,90 comme les autres
  lignes, si l'aperçu ne change aucun montant des brouillons. **Taux déjà posé au MASTER qui diffère
  de la pièce** : le contrat prime, mais Claude demande à l'utilisateur avant de le modifier.
- **Ne jamais inventer** un taux, une coordonnée, un volume horaire ni une référence. Une pièce
  illisible ou absente = question.

## 4. Écrire au MASTER une règle nouvelle

Une règle qui reconnaît un créneau se garde par `facturation classer --mois AAAA-MM` (« Garder comme
règle ? »). Toute autre ligne du MASTER tirée d'une pièce (école, règles, tarif, correspondance, bon
de commande) passe par `facturation regles proposer` : section suivante. Jamais d'écriture du MASTER
à la main ni par un script hors dépôt.

## Lire une pièce nouvelle (F-63) et proposer une fiche école (F-60)

À chaque pièce nouvelle (contrat, avenant, bon de commande, mail qui donne un taux ou un délai), et
pour toute école sans fiche complète au MASTER. Format : FORMAT_DECISIONS.md § 11.

1. **Où chercher** : le dossier de l'école dans la racine de données (sous-dossier Contrats, bons de
   commande), puis Gmail (connecteur : nom de l'école, n° du contrat ou du bon, « taux », « tarif »).
   Les factures passées confirment un taux ou un délai déjà pratiqué.
2. **Remplir le fichier de règles proposées**, hors du dépôt : une proposition par ligne du MASTER
   (`ajouter`, ou `modifier` par clé stable ; jamais de suppression), avec sa pièce (`type`,
   `reference`, `date`, `extrait` court **où se lit la valeur** : le moteur refuse une valeur absente de
   l'extrait), une `confiance` honnête et le `modele`. Rien d'inventé : un taux, une adresse, un
   volume illisibles = pas de proposition, une question. Aucune coordonnée bancaire.
3. **Conflit entre pièces** (contrat ≠ bon de commande) : proposer la valeur du bon, qui fait foi, et
   décrire l'écart dans `conflits` (valeur lue dans chaque pièce) ; la ligne ira à l'utilisateur.
4. **Aperçu, puis écriture** :

   ```bash
   facturation regles proposer --fichier regles.json --dry-run --json
   facturation regles proposer --fichier regles.json --oui --json
   ```

   - Code 1 : fichier ou proposition refusés, rien n'est écrit ; lire `motifs` ou `refusees`, corriger.
   - Code 2 avec `sauvegarde` : MASTER **écrit**, contrôle en échec ; ne pas relancer, montrer `erreur`.
   - Code 7 : les propositions de `a_demander` ne sont pas écrites : sous 0,90, taux ou montant
     existant modifié, référence de bon remplacée, `Valeur` hors de l'extrait, taux tiré d'une autre pièce qu'un contrat ou un bon, `Montant HT` de `Devis`,
     conflit, montant d'un brouillon changé (`brouillons_changes`), ou dépendance. Les autres sont
     écrites (sauvegarde dans `sauvegardes/`, journal des écritures). La première fois, faire valider
     la liste complète par l'utilisateur avant `--oui` (ADR040).
5. **Questions** : reprendre `questions` du rapport dans la liste unique de la passe (§ 7), avec la
   pièce et l'écart. Une ligne à demander que l'utilisateur accepte, il la saisit lui-même dans
   le MASTER : l'outil ne l'écrit pas. Puis `facturation preparer --mois AAAA-MM --json`.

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

- **Brouillons de mail seulement** : `facturation brouillons --mois AAAA-MM --json` (F-32) donne,
  pour chaque facture émise non encore envoyée, le destinataire lu dans le MASTER, l'objet, le corps
  et le PDF à joindre. Un brouillon Gmail (connecteur) par facture « prêt », PDF joint ; « bloqué » :
  pas de brouillon, question ; « pas de mail » : dire où déposer la facture. **Jamais d'envoi** ;
  c'est l'utilisateur qui envoie, puis note la date (`facturation registre envoyee`).
- **Règles d'écriture des mails** (F-79), pour toutes les écoles : reprendre l'objet et le corps du
  moteur sans les enrichir. **Aucun montant** dans le corps d'un mail, et **aucune date d'échéance**
  dans le mail d'envoi d'une facture : le ton paraît comminatoire, et le PDF joint porte les deux.
  Une relance (F-66) cite l'échéance, qui est son objet, jamais le montant. Si le profil remplace
  les gabarits (`[mails]`) par un texte qui cite `{montant}` ou `{echeance}`, le signaler à
  l'utilisateur plutôt que de le recopier.
- **Page de suivi** : `facturation suivi --mois AAAA-MM`, puis donner le chemin de la page.
- **Notion** : recopier le registre dans la base Notion (section « Recopier le registre dans Notion
  (F-68) » ci-dessous).

## 7. Compte rendu de fin de passe

Toujours, en fin de passe : ce qui a été appliqué seul (nombre, natures), les « Décidé : … »
réversibles, la liste unique de questions, les écarts, et la prochaine commande attendue de
l'utilisateur.

## Rejouer un mois passé (F-64)

But : vérifier, sans toucher aux vraies données, que le moteur retrouve les factures déjà émises. Les
mois rejoués forment une suite de non-régression : à relancer après chaque mise à jour de l'outil ou du
MASTER.

1. **Figer une fois** les attendus du mois (lecture seule du MASTER, du registre et des pièces) :
   `facturation rejouer figer --mois AAAA-MM`. Ils vont dans `_recette/attendus/<AAAA-MM>.json`, à côté
   des données, hors du dépôt ; un fichier déjà figé n'est remplacé qu'avec `--remplacer`.
2. **Rejouer** : `facturation rejouer --mois AAAA-MM --json`. Le moteur copie le dossier de l'entité hors
   de tout dépôt git, retire dans la copie seulement les traces des factures du mois, prépare le mois sur
   la copie avec l'agenda du profil, puis compare chaque brouillon aux attendus. Les décisions déjà
   prises pour ce mois restent dans la copie.
3. **Rejeu par le pilote** (critère de F-62) : écrire un fichier de décisions sur les questions de la
   copie (`--garder-copie`, puis `facturation classer --json` avec un profil de copie), ou partir de
   `facturation decisions journal --mois AAAA-MM`, puis
   `facturation rejouer --mois AAAA-MM --decisions decisions.json --json` : le fichier remplace les
   décisions du mois dans la copie.
4. **Lire le rapport** (`_recette/rapports/<AAAA-MM>_<horodatage>.json`) : code 0 identique, 5 écarts,
   6 attendus absents. Chaque écart porte sa nature (séance manquante, en trop, non reconnue, heures,
   taux, total, numéro, échéance, contrat, bon de commande, blocage, école sans brouillon) et une cause
   probable. Les présenter à l'utilisateur sans rien corriger dans le vrai MASTER. Ne sont pas des écarts,
   mais des infos (limites du rejeu) : un bon de commande repris de la facture émise (la copie n'avait pas
   de décision `bon_commande`), une facture non rejouable (séances hors du mois, ou école hors du lot ou
   reportée : facture faite hors outil), une séance hors du mois sur une facture du mois, une journée
   découpée autrement, une facture faite à la main à chaque fois (N° listé dans `_recette/a_la_main.txt`
   ou `--a-la-main`), un bon de commande non figé (facture faite hors outil). Le critère est
   « Séances reconnues : x / y » avec x = y (toutes les séances des factures rejouables) et zéro écart.
5. Le rejeu s'arrête à l'aperçu : il ne valide ni n'émet jamais, et n'écrit dans la vraie racine que son
   rapport.

## Recopier le registre dans Notion (F-68)

Le moteur ne parle pas à Notion : il sort les lignes, Claude les recopie avec le connecteur Notion. Le
MASTER fait foi ; la base n'est qu'une copie. À faire après chaque émission et après chaque
`facturation registre envoyee` ou `payee`, ou à la demande.

- Base : « Registre des factures », source de données `collection://4332cdbb-4757-8183-a10b-000bee02bd0b`.
- Format de la sortie : FORMAT_DECISIONS.md § 10.

1. `facturation registre --notion --profil <profil> > registre_notion.json` (code 1 : registre illisible,
   ne rien recopier ; lire `erreur`). Une entité à la fois : la colonne `Entité` sépare ROSARI et KAUR.
2. Lire les lignes existantes de la base (une requête sur la source de données, pas une recherche par
   page), et les indexer par `N° facture` **et** `Entité`.
3. Pour chaque entrée de `lignes` :
   - aucune ligne Notion de ce `cle` pour cette entité : **créer** la page avec exactement `proprietes`
     (titre `N° facture` = `cle`) ;
   - une ligne existe : comparer sa propriété `Empreinte` à `empreinte` (la base la porte depuis le
     11/12/2026 ; vide, comparer les dix autres propriétés, `Recopié le` mis à part, dates au jour
     près, `Montant TTC` au centime, vide = `null`). **Identiques : ne rien écrire**, pas même
     `Recopié le`. Différentes : mettre à jour les propriétés, `Empreinte` et `Recopié le` compris ;
   - plusieurs lignes Notion pour un même `cle` et une même entité : n'en modifier aucune, le signaler.
4. **Ne jamais supprimer ni archiver** une ligne Notion, même absente de la sortie (facture retirée du
   registre, autre entité) : la lister dans le compte rendu.
5. Ne jamais écrire dans la base une valeur qui ne vient pas de la sortie : ni montant recalculé, ni
   statut déduit, ni date complétée. Un statut hors de `statuts` ne peut pas sortir du moteur ; s'il
   apparaît, s'arrêter et le signaler.
6. Compte rendu : nombre de lignes créées, mises à jour, inchangées ; doublons et lignes orphelines
   trouvés dans Notion.

Rejouer la recopie ne crée pas de doublon : la clé est le N° (stable), et une ligne à jour n'est pas
réécrite.

