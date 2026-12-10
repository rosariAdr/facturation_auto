# REVUE_LOT1 — Revue complète du lot 1 (gate de release)

**Date** : 2026-12-10

> Revue exigée par `AGENTS.md` §4 et §7 (« Gate de release ») avant `dev → main`. Ses défauts deviennent des tickets. Aucun code n'a été corrigé pendant la revue, et aucune donnée réelle n'a été lue ni écrite. Les reproductions ont été faites sur des données fictives, avec des scripts gardés hors du dépôt.

---

## 1. Périmètre et méthode

- **Diff** : `origin/main..origin/dev`, avec `dev` en 5a0d12f. Aucun tag n'existe encore. Il couvre 115 fichiers, dont environ 21 600 lignes de code dans `facturation/` et les tests. Il comprend le lot 1 entier : F-10 à F-29, F-13b, F-16a, F-16b, F-17b, F-26b, F-26c, F-27b, P-0a et P-0b.
- **Quatre angles**, avec un relecteur par angle :
  1. justesse des montants, des heures et de la numérotation ;
  2. écriture dans le MASTER et dans les classeurs d'école (aperçu avant écriture, reprise, rien en double, aucune perte) ;
  3. secrets et données réelles (dépôt et historique, masquage de l'IBAN, du BIC, du SIRET et de l'adresse iCal) ;
  4. régressions et tests qui ne gardent rien (gardes cassées exprès sur une copie du code).
- **Vérification** : la session de revue a relu dans le code chaque constat retenu ici, à la ligne citée. Elle a écarté ce qui ne se reproduit pas (§6).
- **Journal de bord** (Notion) : les 29 points « À reprendre à la revue du lot » des entrées du 03/12 au 09/12/2026 sont repris un par un au §6.
- **Porte sur `dev`** : la CI de 5a0d12f (run 48453448162) est verte sur les 4 configurations, avec 2 193 tests réussis et 12 sautés. Les 12 tests sautés sont des rendus PDF : la CI n'a pas LibreOffice (R-11).
- **Catégories** :
  - **Bloquant** : sortie fausse, régression, ou règle d'`AGENTS.md` enfreinte. À corriger avant `dev → main`.
  - **Avant le premier mois réel** : risque réel pour la facturation de décembre, sans être faux à coup sûr.
  - **Plus tard** : le reste.

## 2. En bref

| Catégorie | Constats |
|---|---|
| Bloquant | 2 (R-01, R-02) |
| Avant le premier mois réel | 9 (R-03 à R-11) |
| Plus tard | 20 (R-12 à R-31) |

Aucune erreur de calcul n'a été trouvée dans les montants : arrondi unique, total égal à la formule du classeur, regroupement « jour », tranches, changement d'heure. Aucune n'a été trouvée non plus dans les écritures ordinaires : sauvegarde, verrou, écriture atomique, sondes de reprise, N° jamais attribué deux fois par deux émissions. Aucune régression non annoncée. L'arbre de `dev` ne contient aucune donnée réelle.

Les deux bloquants enfreignent chacun une règle non négociable d'`AGENTS.md` §7. Leur correctif tient en quelques lignes.

---

## 3. Bloquants

### R-01 — `emettre --abandonner` et `--refaire-onglet` écrivent malgré `--dry-run`
- **Où** : `facturation/commandes/emettre.py:364-367`. Ces deux branches partent avant le test `if args.dry_run` (l. 391), et ni `_abandonner` ni `_refaire_onglet` ne lisent `dry_run`.
- **Scénario** : une facture est « en émission ». La commande `facturation emettre --abandonner R_ABC001 --raison x --dry-run --oui` l'abandonne pour de vrai. Le MASTER est réécrit, une sauvegarde est créée, la pièce passe dans `abandonnees/` et un événement est ajouté au journal. Sans `--oui`, la question est posée alors que l'utilisateur croit faire un essai à blanc. `--refaire-onglet` suit le même chemin.
- **Preuve** : reproduit sur une racine fictive (pour l'abandon) et lu dans le code (pour `--refaire-onglet`).
- **Règle** : `AGENTS.md` §7, « Aperçu avant toute écriture dans le MASTER ou un classeur d'école (`--dry-run`) ».
- **Correctif** : traiter `--dry-run` avant ces deux branches, avec un aperçu seul puis le code 0.

### R-02 — L'adresse iCal est recopiée si elle est collée dans une mauvaise clé du profil
- **Où** : `facturation/config.py:183` (`[agenda] source`) et `:206` (`fuseau`). Même motif `{valeur!r}` aux lignes 177, 222, 227 et 233. Le message est affiché par `profil verifier`, `agenda lire`, `preparer`, `emettre`, `etat` et `registre` (`commandes/__init__.py:83`, `commandes/profil.py:77` et `:92`, `commandes/agenda.py:54`).
- **Scénario** : Adrian écrit l'adresse iCal dans `source = "…"`, en croyant que « source » la désigne. Le message « Profil invalide … [agenda] source : '<adresse>' invalide » l'affiche alors en entier.
- **Ce qui est déjà masqué** : seule `fichier_url_secrete` est protégée (c4dacd8), et le journal de la tâche planifiée masque l'adresse (`planification.py:391`).
- **Preuve** : reproduit avec une adresse fictive, pour les deux clés, dans les six commandes.
- **Règle** : `AGENTS.md` §7 et ADR019, adresse iCal « jamais affichée ». Le défaut est antérieur au lot : ces lignes n'ont pas changé depuis `main`. Il est retenu bloquant parce qu'il enfreint une règle dure et que le correctif tient en une ligne.
- **Correctif** : passer le message par `fichiers.masquer_secrets` dans `ProfilInvalide.__init__`.

---

## 4. À corriger avant le premier mois réel

### R-03 — Un N° de facture peut être redonné (journal J19, élargi)
- **Où** : `facturation/emission.py:671-677`. `numeros_connus` ne lit que les classeurs du dossier de l'école et du dossier du classeur retenu. Les autres dossiers de l'entité ne sont parcourus (`_autres_classeurs_de_l_ecole`, l. 552-575) que si le classeur attendu n'existe pas. Dans ce parcours, un classeur illisible est sauté sans rien dire (`except Exception: continue`, l. 567-568).
- **Scénarios** :
  - A : l'école ABC a son classeur, mais un onglet « R_ABC002 » est rangé par erreur dans le classeur d'une autre école et ne figure pas au MASTER. Le N° annoncé pour ABC est R_ABC002, déjà porté par une autre facture.
  - B : ABC n'a pas de classeur, et le seul classeur qui porte sa série est illisible. La série repart à R_ABC001.
- **Preuve** : les deux scénarios sont reproduits sur des racines fictives.
- **Pourquoi pas bloquant** : il faut un onglet rangé hors de son dossier et absent du MASTER, ou un classeur abîmé. Lors des recettes, le MASTER a suffi à donner le bon numéro. À vérifier pendant la recette n° 3 : aucun N° présent dans un classeur ne manque au MASTER.
- **Correctif** : relever toujours la série de l'école dans tous les classeurs de l'entité. Un classeur illisible bloque l'école au lieu d'être sauté.

### R-04 — Montants du PDF au format de la langue du poste (J24)
- **Où** : `facturation/pcf_format.py:422`. `FORMAT_EUROS = '#,##0.00\ "€"'` ne porte aucun code de langue, et LibreOffice est lancé sans langue imposée (`pdf.py:149-153`).
- **Effet** : sur le PC d'Adrian, dont Windows n'est pas en français, le PDF imprime « 3,675.00 € ». Une école française peut lire 3,675 €.
- **Preuve** : reproduit. Avec le préfixe `[$-40C]`, le même PDF imprime « 3 675,00 € ». Les heures, qui gardent le format du gabarit, sont probablement touchées aussi : à vérifier dans le ticket.
- **Question** : Q1, ce que reçoivent les écoles.
- **Correctif** : `[$-40C]` devant le format des montants et devant celui des heures.

### R-05 — Une cellule « Tranches » illisible bloque toutes les écoles (J8)
- **Où** : `facturation/regles.py:500-503`. `_lire_regle` contrôle les tranches et ajoute l'erreur à celles de tout l'onglet.
- **Effet** : `regles_par_ecole` échoue, donc la préparation de toutes les écoles, le recontrôle de l'émission (`emission.py:1349-1357`) et `a_envoyer`. C'est contraire à l'ADR031 (« sans retenir les autres »). Une école en tranches est prévue dès décembre.
- **Preuve** : reproduit. L'école AAA, sans tranches, n'est plus lue à cause de l'école BBB.
- **Correctif** : retirer ce contrôle. `tranches_de_l_ecole` le refait dans `classer` et ne met à classer que les séances de l'école en cause.

### R-06 — Contrôle de fidélité du MASTER gardé en cache sans sha256 (J2)
- **Où** : `facturation/emission.py:1309-1312`. `_pertes_du_master` est calculé une fois par exécution ; il est réutilisé aux lignes 1561 et 1667, et par `cours.etape_cours`.
- **Scénario** : pendant le rendu PDF de la première facture, le verrou est relâché. Adrian ouvre le MASTER, y ajoute une image, une forme ou une validation, l'enregistre et le ferme. La finalisation et la facture suivante réécrivent le MASTER avec le résultat gardé en cache (« rien à perdre »). L'ajout est perdu sans refus ; il ne reste que dans la sauvegarde.
- **Preuve** : reproduit (un dessin présent avant, absent en fin d'exécution, deux factures émises).
- **Correctif** : indexer le cache par sha256, comme `_refuser_perte_classeur` le fait pour le classeur d'école. Le sha256 des écritures de l'outil est noté comme sain, pour ne pas refaire les 10 s du contrôle à chaque bloc.

### R-07 — Texte enrichi perdu sans alerte à chaque enregistrement
- **Où** : aucun `load_workbook` de `facturation/` n'utilise `rich_text=True` (`emission.py:1478`, `:1510`, `cours.py:241`, `decisions.py:631`, `registre.py:1135`, etc.). `master.fidelite_aller_retour` (l. 908) ne compte pas les blocs de texte enrichi.
- **Scénario** : une cellule du MASTER, ou d'un ancien onglet d'un classeur d'école, porte un texte en partie en gras ou en couleur. Le contrôle de fidélité ne signale rien, l'outil enregistre, et la mise en forme disparaît. Elle ne reste que dans la sauvegarde.
- **Preuve** : reproduit sur un classeur fictif.
- **Pourquoi pas bloquant** : le défaut est antérieur au lot, et on ne sait pas encore si les vrais classeurs ont du texte enrichi. À vérifier pendant la recette n° 3, sur la copie : chercher des blocs `<r>` dans `xl/sharedStrings.xml`. S'il y en a, le ticket devient bloquant.
- **Correctif** : charger avec `rich_text=True` partout où l'on enregistre, et compter les blocs de texte enrichi dans l'inventaire de fidélité.

### R-08 — Colonne Jour masquée : l'horaire entre quand même dans l'empreinte (J11)
- **Où** : `facturation/preparation.py:1316` (`horaires=True` toujours), `:1592` (empreinte) et `:1696-1698` (différence affichée).
- **Effet** : pour une école à colonne Jour masquée, rien n'est imprimé de plus, puisque la spec est identique. Pourtant un brouillon préparé avant F-27b est à revalider, avec une différence fausse : « horaires des créneaux : absents → imprimés sous la date ».
- **Preuve** : reproduit.
- **Pourquoi avant décembre** : les brouillons de décembre sont à repréparer après F-27b (journal du 09/12) ; le message trompera à ce moment-là.
- **Correctif** : `horaires=regle.colonne_jour != "masquée"`. R-24 se traite dans le même ticket.

### R-09 — Le rechargement d'un classeur modifié pendant l'émission n'est gardé par aucun test (F-29)
- **Où** : `facturation/emission.py:1507`, `if wb is None or sha_controle != sha_charge`.
- **Effet** : si ce test régresse, une modification faite dans Excel entre la sonde et l'écriture est perdue sans message. Aujourd'hui le code est juste.
- **Preuve** : condition réduite à `if wb is None:` dans une copie du code : 136 tests restent verts. `test_fidelite_refaite_si_le_classeur_change_avant_l_ecriture` garde la fidélité, pas ce rechargement.
- **Correctif** : un test qui modifie le classeur entre la sonde et l'écriture, puis vérifie que la modification survit.

### R-10 — La doc demande `preparer --dry-run`, qui n'existe pas
- **Où** : `references/PLAN_ATTAQUE.md` §4, lignes 111 et 113 (« Ce qu'Adrian règle sur ses vraies données »). `preparer` n'a pas d'option `--dry-run` (`facturation/commandes/preparer.py:37-43`). Argparse rend le code 2, « unrecognized arguments », qu'Adrian peut prendre pour un refus de la racine.
- **Preuve** : vérifié contre le parseur. Toutes les autres commandes citées dans README, SKILL, ONBOARDING, PROC00 et `references/` existent.
- **Correctif** : écrire `facturation preparer --mois AAAA-MM`. `preparer` n'écrit rien dans le MASTER, seulement sous `_sorties/`.

### R-11 — 12 tests sautés à chaque CI, dont la garde « une page » de F-27b
- **Où** : `.github/workflows/tests.yml` n'installe pas LibreOffice. Sont sautés T-HOR-17 (une page, critère de F-27b), 7 rendus de `test_gabarit.py`, `test_format.py:188` et 2 tests de `test_pdf.py`.
- **Preuve** : journal de la run 48453448162. T-HOR-17 passe sur le poste de revue, où LibreOffice est installé (22 s).
- **Correctif** :
  - avant `dev → main`, lancer une fois la banque complète sur un poste qui a LibreOffice et vérifier « 0 skipped », hors du saut propre à une plateforme (`test_chemins.py:294`) ;
  - plus tard, installer LibreOffice dans le job Windows de la CI (chore).

---

## 5. Plus tard

| Réf. | Constat | Où | Preuve |
|---|---|---|---|
| R-12 | Refus « plusieurs classeurs » (J20) : quand un second classeur porte la série d'une école rangée chez une autre, `etat` et `emettre`, même `--dry-run`, rendent 1 pour tout le mois. Dans `traiter`, la facture est « en échec » au lieu de « bloquée ». Ni trace Python, ni écriture. | `emission.py:989` (`_etat_d_une_piece` → `chemins.pdf_facture`), `ecrire_a_envoyer` | reproduit |
| R-13 | « Dossier » qui vaut `_sorties.` ou `sauvegardes.` accepté (reste de J17). Windows retire le point final, donc le classeur et le PDF vont dans le dossier technique. La casse, les espaces, `./`, `../` et un chemin absolu sont bien refusés. | `chemins.py:252` | reproduit |
| R-14 | Deux factures donnent quatre sauvegardes du MASTER (blocs A et B), et la fidélité du MASTER coûte environ 10 s par exécution (J1). Rien n'est perdu. | `emission.py:1711`, `:1729` | reproduit |
| R-15 | `classeur_ecole` reparcourt tous les classeurs de l'entité à chaque appel quand le classeur attendu manque : 10 parcours pour deux factures, en permanence pour une école rangée chez une autre (J21). Coût seulement. | `chemins.py`, `emission.py:552-575` | reproduit |
| R-16 | Un onglet écrit avant F-27 ou F-27b et repris après la mise à jour est dit non conforme. Si l'étape `master` est faite, seul l'abandon reste possible (J22). Aucune émission réelle n'a eu lieu avant F-27 : rien ne change pour décembre. Règle à écrire dans `PROC00_pcf.md` : ne jamais mettre l'outil à jour avec une facture « en émission ». | `facture.verifier_onglet`, `emission._classeur` | lu dans le code |
| R-17 | Une décision dont la cible contient un IBAN valide est refusée avec un message faux, « contient une adresse » (J5). Quasi inatteignable : les UID d'agenda sont en minuscules. | `decisions.py:411` | reproduit |
| R-18 | L'exemple Python du README imprime `post_mortem`, donc l'IBAN, le BIC et le SIRET en clair. | `README.md:163`, `pcf_format.py:1142-1149` | lu dans le code |
| R-19 | Le filet `masquer_secrets` ne repère pas un IBAN à clé fausse, en minuscules, découpé comme un RIB ou avec des tirets, ni le BIC ni le SIRET (J4). Aucun chemin concret trouvé : l'aperçu et les écarts masquent ces valeurs sans condition. Le risque porte sur un message d'erreur imprévu dans le journal de la tâche. | `fichiers.py:56-58`, `:167` ; `planification.py:402` | reproduit au niveau de la fonction |
| R-20 | Le masquage du relevé de `nouvelle_facture.py` n'est gardé par aucun test. Remplacer `affichable(cle, valeur)` par `valeur` laisse 179 tests verts. | `facture.py:781` | garde cassée |
| R-21 | Aucun test ne lit le texte d'un vrai PDF (convertisseur fictif ; J6). Le classeur, dont sort le PDF, est vérifié. À regarder à l'œil sur les PDF de la recette n° 3. | `tests/integration/test_masquage.py` | lu dans le code |
| R-22 | `facturation classer` et les décisions gardées n'acceptent pas le mode « tranches » (J9). Une séance d'une école en tranches se classe au forfait (ADR039). | `classement.py:110`, `:601` ; `commandes/classer.py:233` | lu dans le code |
| R-23 | Une seule grille de tranches par école ; des grilles différentes selon le contrat sont refusées, et leurs séances partent à classer (J10). Rien de faux. | `regles.py:452-460` | reproduit |
| R-24 | Un brouillon d'avant F-27b refusé à la validation ou au recontrôle est attribué à « MASTER, agenda (ou décisions) », pas à la mise à jour de l'outil (J12). Se traite avec R-08. | `validation.py:275-280`, `emission.py:1388-1392` | lu dans le code |
| R-25 | Le recontrôle après émission (F-23) ne voit pas une fin de créneau changée à heures égales (forfait, tranches), alors que l'horaire est imprimé (J13). `preparer` la voit. | `apres_emission.py:378-381` ; `chemins.py:128` | lu dans le code |
| R-26 | `emission.py` importe `numerotation._rangs`, une fonction privée (J18). Se traite avec R-03. | `emission.py:95` | lu dans le code |
| R-27 | `audit` : deux lignes `Sessions` identiques, dont le créneau est dans l'agenda mais à classer, forment un doublon dit « absent de l'agenda » (J26). Le doublon reste signalé. | `audit.py:864-867` | lu dans le code |
| R-28 | Trois conditions du critère de F-26 ne sont gardées par aucun test (J27, J28, J29). Le code est juste aujourd'hui. Voir le détail sous le tableau. | `preparation.py:1477`, `apres_emission.py:442`, `audit.py:981` | trois gardes cassées |
| R-29 | Tests de F-27b trop lâches (J14). Voir le détail sous le tableau. | `tests/integration/test_horaires.py` | lu dans le code |
| R-30 | Noms de tests restés sur les anciennes plages : `…_c94_k94`, `…_jusqu_a_la_ligne_94` (J23). | `tests/regression/test_mentions.py` | lu dans le code |
| R-31 | Chaque branche de travail lance la CI deux fois, au push et à la PR (J3). `AGENTS.md:145` annonce une porte d'environ 1 min 30 ; la CI mesure 6 min 42 à 11 min 15 pour la banque. | `.github/workflows/tests.yml`, `AGENTS.md` §7 | journal des runs |

**Détail de R-28.** Pour chaque condition, la copie du code a été modifiée et les tests sont restés verts :

| Condition | Modification | Tests verts |
|---|---|---|
| « dans sa période » (`preparation.py:1477`) | `en_attente = bool(a_classer)` | 400 |
| « ni classées ni engagées » (`apres_emission.py:442`) | réduite à `k not in vues` | 161 |
| « un créneau ne couvre qu'une ligne » (`audit.py:981`) | condition retirée | 100 |

Elles ne bloquent pas : `AGENTS.md` §7 range les tests manquants hors des bloquants.

**Détail de R-29.**
- T-HOR-15 (l. 222-225) ne vérifie pas la raison du blocage, et son test `"horaires" in d.detail` est trop large.
- `all()` porte sur une liste peut-être vide aux lignes 134 et 168.
- Le regroupement « jour » n'est pas vérifié jusque dans l'onglet émis.
- L'aperçu d'un brouillon bloqué avec horaire n'est pas testé.
- Les numéros T-HOR-06 à 09 manquent.

---

## 6. Journal de bord : « À reprendre à la revue du lot »

| # | Point du journal (entrée) | Statut | Renvoi |
|---|---|---|---|
| J1 | Fidélité (~10 s) et quatre sauvegardes du MASTER (F-29, 09/12) | confirmé | R-14 |
| J2 | Cache de fidélité du MASTER sans sha256 (F-29) | confirmé, peut perdre un ajout | R-06 |
| J3 | CI lancée deux fois par branche ; banque de 17 min sur un poste chargé | confirmé (7 à 11 min en CI) | R-31 |
| J4 | Masquage dans un texte libre limité aux IBAN à clé juste (F-26c) | limite confirmée, aucun chemin de fuite trouvé | R-19 |
| J5 | Cible de décision contenant un IBAN refusée (F-26c) | confirmé | R-17 |
| J6 | Aucun vrai PDF produit par les tests (F-26c) | confirmé | R-21 |
| J7 | T-PRP-33 et T-FAC-04 réécrits (F-26c) | vérifié : ils gardent toujours un écart unique et reconnaissable ; le contenu complet est gardé par `test_f26c_empreinte_et_brouillon_inchanges` | rien à faire |
| J8 | Cellule « Tranches » illisible → tout l'onglet échoue (F-13b) | confirmé | R-05 |
| J9 | `classer` sans le mode « tranches » (F-13b) | confirmé | R-22 |
| J10 | Une seule grille par école (F-13b) | confirmé | R-23 |
| J11 | Colonne Jour masquée et empreinte (F-27b) | confirmé | R-08 |
| J12 | Refus attribué à « agenda ou MASTER » (F-27b) | confirmé | R-24 |
| J13 | Recontrôle après émission aveugle à un horaire changé à heures égales (F-27b) | confirmé | R-25 |
| J14 | Tests de F-27b lâches ; T-HOR-17 sauté sans LibreOffice | confirmé | R-29, R-11 |
| J15 | « heure de Paris » au lieu du fuseau du profil | déjà corrigé (708d0fb) ; reste une docstring de test exacte sur le jeu fictif | rien à faire |
| J16 | Taux d'exemple qui coïncidait avec un vrai taux | déjà corrigé dans l'arbre (708d0fb) ; l'ancien taux reste dans l'historique | Q2 |
| J17 | « Dossier » `_sorties` ou `sauvegardes` non refusé (F-28) | corrigé en partie : le point final passe encore | R-13 |
| J18 | Import de `numerotation._rangs` | confirmé | R-26 |
| J19 | Classeur illisible d'un autre dossier sauté → N° redonnable | confirmé et élargi | R-03 |
| J20 | Refus « plusieurs classeurs » non converti en `EmissionBloquee` | confirmé ; effet réel : le mois entier est refusé par `etat` et `emettre` | R-12 |
| J21 | `classeur_ecole` relit tous les classeurs | confirmé (coût) | R-15 |
| J22 | Onglet d'avant F-27 signalé à la reprise | confirmé (lu dans le code) | R-16 |
| J23 | Noms de tests sur les anciennes plages | confirmé | R-30 |
| J24 | Montants du PDF dans la langue de LibreOffice | confirmé et reproduit | R-04 |
| J25 | Colonne Jour en texte quand un horaire est donné | non reproduit : seul `pcf_format.verifier` relit cette cellule, et il gère le texte (`_texte_jour`) | écarté |
| J26 | Doublon dit « absent de l'agenda » dans `audit` | confirmé | R-27 |
| J27 | « dans sa période » sans garde (F-26) | confirmé (garde cassée) | R-28 |
| J28 | « ni classées ni engagées » sans garde (F-26) | confirmé (garde cassée) | R-28 |
| J29 | « un créneau ne couvre qu'une ligne » sans garde (F-26) | confirmé (garde cassée) | R-28 |

## 7. Vérifié sans défaut

- **Montants** :
  - arrondi une seule fois au centime ;
  - total du brouillon égal au `=SUM` du classeur, recontrôlé à l'émission (`_ecarts_montant`) ;
  - regroupement « jour » cohérent ;
  - registre tolérant à l'arrondi par ligne de `Sessions`.
- **Heures** : tranches couvertes (ADR039) et changement d'heure (heure locale pour la comparaison, instants pour la durée).
- **Numéros** :
  - même N° probable dans l'aperçu et dans le plan d'émission ;
  - reprise sur pièce sans renuméroter ;
  - N° abandonné jamais redonné ;
  - préfixes `R_` / `K_` filtrés partout ;
  - pas de double attribution entre deux émissions (pièce exclusive relue sous verrou).
- **Écritures** :
  - verrou retiré en cas d'erreur ;
  - sauvegarde avant chaque écriture du MASTER et du classeur ;
  - écriture atomique avec `fsync` ;
  - sondes de reprise des étapes `numero`, `classeur`, `master`, `cours` et `finalisation` ;
  - cache sha256 du classeur d'école (F-29) rechargé dès que le fichier change ;
  - `--dry-run` du plan d'émission ;
  - aperçu puis « oui » pour `registre` et `classer` ;
  - onglet `Cours` jamais sous 0 et sans double compte.
- **Secrets** :
  - parcours fictif complet (tâche, `preparer`, `apercu`, `valider`, `emettre`, `etat`, `profil verifier`, `registre`, `signalements`) avec quatre formes d'IBAN : aucun IBAN, BIC ni SIRET entier à la console ni dans les journaux et aperçus. Seuls les brouillons et les pièces gardent la valeur complète, comme le prévoit l'ADR037 D6 ;
  - les erreurs réseau de l'agenda ne donnent que la classe de l'erreur ;
  - l'adresse est saisie par `getpass`.
- **Données réelles** :
  - l'arbre de `dev` n'en contient aucune ;
  - les IBAN, BIC, SIRET, emails, téléphones, codes postaux et adresses iCal du diff et de son historique sont fictifs ;
  - le gabarit ne contient que des libellés ;
  - les messages de commit sont propres.
- **Gardes cassées qui gardent bien** : dans chaque cas, au moins un test passe au rouge.
  - N° abandonné jamais réutilisé ;
  - séance déjà dans `Sessions` écartée ;
  - sonde qui tiendrait pour fait un onglet non conforme ;
  - refus « plusieurs classeurs » ;
  - tranches couvertes comptées pour leur valeur.
- **Régressions** : aucune non annoncée.
  - `scripts/nouvelle_facture.py` et `check_coherence.py` gardent leurs options ;
  - l'entité devenue argument nommé de `pcf_format` est annoncée ;
  - un profil à `jour = 25` reste valide ;
  - `porte` tourne en entier en CI, sans marqueur exclu, sans `continue-on-error` et sans `xfail` restant.

---

## 8. Lots de correctifs proposés

Les tickets suivent le process allégé : 2 ou 3 tickets liés par lot, une seule session de code à la fois. Les numéros F-30 et suivants sont pris par le lot 2. Chaque correctif reçoit donc la lettre suivante libre du ticket qu'il reprend ; aucun de ces numéros n'existe dans le dépôt au 10/12/2026.

### Avant `dev → main`

**Lot R1 — Règles dures** (revue courte)
- **F-17c** : `emettre --dry-run` respecté par `--abandonner` et `--refaire-onglet`, avec aperçu seul (R-01). Fichier : `commandes/emettre.py`.
- **F-02b** : un profil invalide ne recopie jamais l'adresse iCal, quelle que soit la clé (R-02). Fichier : `config.py`.
- Sans ticket, dans la même PR : `preparer --dry-run` remplacé dans `PLAN_ATTAQUE.md` §4 (R-10).
- Puis, au gate : la banque complète sur un poste qui a LibreOffice, « 0 skipped » (R-11).

### Avant la préparation de décembre et la recette n° 3

**Lot R2 — Numérotation et fidélité des écritures** (revue renforcée : numérotation, écriture dans le MASTER et les classeurs)
- **F-15b** : série relevée dans tous les classeurs de l'entité ; un classeur illisible bloque l'école ; `_rangs` rendu public (R-03, R-26). Fichiers : `emission.py`, `numerotation.py`.
- **F-11b** : fidélité du MASTER indexée par sha256 ; test du rechargement d'un classeur modifié entre la sonde et l'écriture (R-06, R-09). Fichiers : `emission.py`, `cours.py`.
- **F-11c** : texte enrichi gardé à l'enregistrement et compté par la fidélité (R-07). Fichiers : `master.py` et les `load_workbook` qui précèdent un enregistrement.

**Lot R3 — Préparation et facture** (revue renforcée : montants)
- **F-13c** : une cellule « Tranches » illisible ne retient que son école (R-05). Fichier : `regles.py`.
- **F-27c** : horaire dans l'empreinte seulement si la colonne Jour est imprimée ; message de revalidation qui nomme la mise à jour de l'outil (R-08, R-24). Fichiers : `preparation.py`, `validation.py`, `emission.py` (message).
- **F-27d** : montants et heures du PDF au format français, si Adrian le confirme (R-04, Q1). Fichier : `pcf_format.py`.

### Plus tard (après le premier mois réel)

| Lot | Tickets | Constats |
|---|---|---|
| R4 — Émission et dossiers | **F-28b** : refus « plusieurs classeurs » par facture, sans retenir le mois ; point final refusé ; recherche des classeurs en un seul parcours. **F-29b** : une sauvegarde du MASTER par exécution, fidélité allégée. | R-12, R-13, R-15 ; R-14 |
| R5 — Masquage | **F-26d** : filet de masquage par les valeurs exactes de la ligne `Info` ; exemple du README ; test du relevé de `nouvelle_facture` ; message de cible refusée. | R-17 à R-20 |
| R6 — Gardes et recontrôle | **F-26e** : gardes des trois conditions de F-26 et doublon de l'audit. **F-27e** : recontrôle après émission sensible à l'horaire ; tests de F-27b resserrés ; noms des tests de mentions. | R-27, R-28 ; R-25, R-29, R-30 |
| R7 — Tranches (à la demande) | **F-13d** : `classer` en mode « tranches » ; une grille par contrat. | R-22, R-23 |
| Sans ticket (chore) | Règle « pas de mise à jour avec une facture en émission » dans `PROC00_pcf.md` ; PDF regardés à l'œil à la recette ; LibreOffice dans la CI ; durée de la porte dans `AGENTS.md` ; un seul déclenchement de CI par branche. | R-16, R-21, R-11 (suite), R-31 |

## 9. Questions pour Adrian

Seules les décisions majeures sont posées ici (`AGENTS.md` §0, règle du 10/12/2026) : argent, données réelles, ce qu'un tiers reçoit, irréversible.

- **Q1 — Format des montants sur les factures envoyées (R-04).** Le PDF imprime aujourd'hui « 3,675.00 € » sur ton poste. Proposition : format français « 3 675,00 € », quelle que soit la langue du poste.
- **Q2 — Données réelles dans l'historique git.** L'arbre de `dev` est propre, et la fusion `dev → main` nettoiera celui de `main`. Restent dans l'historique :
  - côté `main` : un ancien exemple portant le nom d'une vraie école et ses N°, des noms et un code d'école réels, une ville et un code postal de campus, et l'ancien taux réel d'un exemple ;
  - dans les commits du lot : ce taux (0906775, 382c93d, e2c2f5c, retiré par 708d0fb) et un code d'école réel (8c8b28d, 5830cb1, retiré par 26f9c43).

  Les purger demande de réécrire l'historique et de forcer `main`, ce qui est irréversible. Proposition : les garder tant que le dépôt reste privé, et purger avant toute ouverture (F-50).
- **Q3 — Taux des tests.** Les tests utilisent 45, 50, 60, 70 et 33,33 €/h, et des totaux de 90 €. L'un d'eux coïncide-t-il avec un vrai taux ? Si oui, il passe à une valeur manifestement fictive, comme 12,34 €/h.

## 10. Décidé pendant la revue

Choix mineurs tranchés par la session de revue (`AGENTS.md` §0, règle du 10/12/2026) :

- **R-28** (trois conditions de F-26 sans garde) est classé « plus tard », pas bloquant. Le code est juste, et `AGENTS.md` §7 range les tests manquants hors des bloquants. Le relecteur le proposait bloquant.
- **R-02** est classé bloquant bien qu'il soit antérieur au lot : il enfreint une règle dure, pour un correctif d'une ligne.
- **R-03** est classé « avant le premier mois réel » et non bloquant. Il demande un onglet rangé hors de son dossier et absent du MASTER, ou un classeur abîmé. La recette n° 3 vérifie qu'aucun N° de classeur ne manque au MASTER.
- **R-08** est classé « avant le premier mois réel » : les brouillons de décembre sont à repréparer après F-27b.
- **Numérotation des tickets** : lettre suivante libre du ticket repris, puisque F-30 et suivants appartiennent au lot 2.

## 11. Ce que la revue ne couvre pas

- Les écoles à bons de commande (`examples/factures_par_bon_de_commande.py`) et le détail d'`audit.py` hors J26, lus en surface seulement.
- Le verrou et `os.replace` sous Google Drive avec deux postes.
- Le texte d'un vrai PDF produit par LibreOffice (R-21) et les diffs des commits de fusion.
- Onze marqueurs `💡 [proposé — à valider]` restent dans le code : `apres_emission.py`, `audit.py`, `commandes/signalements.py`, `cours.py` (deux), `emission.py`, `fichiers.py`, `planification.py`, `preparation.py` (deux), `verification.py`. Ils sont à solder avant `dev → main`. Selon la règle du 10/12/2026, la session principale tranche les mineurs et ne pose à Adrian que les majeurs.
