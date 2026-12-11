# ROADMAP — Lots, critères de sortie et fonctionnalités

**Dernière mise à jour** : 2026-12-11

> Ce fichier fait foi pour le découpage en lots, les critères de sortie et les critères d'acceptation des fonctionnalités (ADR025). Le **statut** de chaque fonctionnalité (à faire, en cours, bloqué, fait) et les derniers résultats de tests vivent dans Notion (base « Fonctionnalités », « Banque de tests »).
>
> Aucune école n'est nommée ici : la liste des écoles d'un lot est une donnée du MASTER (onglet `Règles_facturation`, ADR026). « L'école pilote » désigne l'école choisie pour le premier parcours complet.

---

## Où en est le projet (30/11/2026)

| Élément | État |
|---|---|
| Lot 0 — socle | Livré le 29/10/2026 : paquet, profil, vérification de l'installation, tests, CI. Correctifs du 21/11/2026 fusionnés sur `dev` (voir `CHANGELOG.md`). |
| Lot 1 — moteur | Code fusionné sur `dev` le 30/11/2026 ; démonstration de bout en bout verte sur données fictives. Statut de chaque fonctionnalité dans Notion. |
| Factures d'octobre et de novembre 2026 | Envoyées en l'état le 25/11/2026, avec l'outil actuel ; les mentions de l'ADR030 (F-24) s'appliquent à partir des factures de décembre. |
| Recette sur une copie des vraies données (30/11/2026, relancée le 01/12/2026) | Sans règles au MASTER, aucune séance de novembre reconnue ; avec les règles prouvées, 10 sur 27. La relance redonne les mêmes résultats. Restent à compléter le MASTER (F-21) et à traiter les constats (F-13b, F-26, F-26b, F-27, F-28, F-29), plus le masquage décidé le 02/12 (F-26c). Ordre de travail : `references/PLAN_ATTAQUE.md`. |

Ce qui est disponible aujourd'hui, et ce qui ne l'est pas : `README.md`, section « Ce que l'outil fait aujourd'hui ».

---

## Lots

| Lot | Objectif | Critère de sortie | Jalon |
|---|---|---|---|
| **0 — Socle** | Un dépôt propre, configurable et testé | Dépôt en place, `pytest` vert en CI, documentation à jour | Atteint le 29/10/2026 |
| **1 — Moteur** | Agenda → aperçus → factures pour les écoles marquées « Lot 1 » dans le MASTER ; audit ; préparation planifiée | 1. Parcours complet sur l'école pilote : lecture de l'agenda, aperçu, validation, classeur XLSX, MASTER à jour, PDF. 2. Aperçus pour toutes les écoles du lot 1, les cas particuliers d'abord traités à la main puis intégrés. 3. Mentions de l'ADR030 sur toutes les factures. La recette septembre–octobre (F-22) ne bloque pas la sortie. | Aperçus globaux dès que F-10 est prête ; pas de date fixe |
| **2 — Appli** | Tout piloter depuis un .exe, sans ligne de commande | **Condition d'entrée** : phase de design terminée (ADR032). **Sortie** : parcours Playwright au vert ; un mois entier validé depuis l'appli ; usage rapide ; comparaison des factures pour valider vite ; brouillons de mail avec PDF (quand Gmail est accepté) ; tableau de bord de suivi ; installation sur deux postes (celui d'Adrian et celui de Parv). | À fixer après le lot 1 |
| **3 — Parv** | Parv facture seule ses écoles (entité KAUR) | Premier mois préparé ensemble ; le mois suivant, Parv émet un mois complet sans aide | À fixer |
| **4 — Plus tard** | Facturation électronique, pont avec un service tiers, ouverture | Réception testée sur Tiime ; émission électronique conforme avant l'échéance de septembre 2027 ; ouverture à d'autres formateurs après un cycle réussi pour les deux entités, avec un testeur de plus | Septembre 2027 pour l'émission électronique |

> **Note du 10/12/2026 (ADR040).** Le lot 2 est renommé **« Jonction LLM »** : un LLM, sur le PC d'Adrian, fait le lien entre l'agenda, la fiche de l'entrepreneur, les règles des écoles, les contrats et les bons de commande, en choisissant parmi des lignes du MASTER ; le code calcule toujours. Il n'y a plus d'appli : **F-30** (application .exe) est abandonné et la phase de design ci-dessous n'a plus d'objet. **F-33** (tests Playwright) est gardé et recentré le 11/12/2026 sur la page de suivi et un parcours complet sur données fictives. Le tableau de suivi reste prévu, en page HTML régénérée par le moteur, branchée à une base Notion pour la traçabilité. Les lignes du tableau des lots, les actions de l'appli et les critères ci-dessous restent tels qu'écrits, pour l'historique ; leurs critères seront repris par ticket.
>
> Nouvelles fonctionnalités, critères à écrire :
> - **Lot 2 — Jonction LLM** : **F-60** fiches école proposées par le LLM ; **F-61** sorties JSON et fichier de décisions ; **F-62** skill pilote ; **F-63** lecture continue des contrats ; **F-64** jeu d'essai des mois passés (rejeu automatique, fait le 11/12/2026) ; **F-65** suivi des bons de commande ; **F-66** relances de paiement en brouillon ; **F-67** source unique des taux (fait le 11/12/2026, côté dépôt) ; **F-68** registre recopié dans Notion (fait le 11/12/2026) ; **F-71** mois de référence fictifs (fait le 11/12/2026).
> - **Lot 3 — Parv** : **F-43** règles manquantes pour KAUR.
> - **Lot 4 — Plus tard** : **F-53** ajout d'école guidé ; **F-54** offre et licence.

### Actions de la première version de l'appli (lot 2)
Choisir le mois et les écoles ; relire les aperçus et les différences ; valider et suivre l'émission ; ouvrir les classeurs, les PDF et les résultats du contrôle.

### Phase de design (entrée du lot 2)
Parcours écran par écran, maquettes cliquables, charte et couleurs, essai avec Adrian sur un vrai mois. Outil libre, sans donnée réelle ; livrables déposés dans le dépôt (ADR032).

---

## Fonctionnalités et critères d'acceptation

Priorités : **Indispensable**, **Important**, **Souhaitable**. « Mis à jour le 23/11 » signale un critère modifié par le cadrage du 23/11/2026.

### Lot 0 — Socle

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-01 | Dépôt GitHub privé et conventions | Indispensable | Dépôt privé, branches `main` et `dev`, clonable sur le PC d'Adrian, aucune donnée réelle dans l'historique. |
| F-02 | Configuration par utilisateur | Indispensable | Deux profils fictifs différents produisent chacun leurs sorties dans leur propre dossier ; un profil incomplet donne un message qui nomme le champ manquant. |
| F-03 | Banque de tests et intégration continue | Indispensable | `pytest` rejoue toute la banque en une commande ; la CI est verte sur `dev` ; chaque test figure dans la banque de tests. |
| F-04 | Documentation autoportante (mis à jour le 23/11) | Important | Une personne ou un agent qui n'a pas suivi le projet reprend le travail en lisant le dépôt seul, sans reposer de question déjà tranchée (`references/RECETTE_DOC.md`). |

### Lot 1 — Moteur

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-10 | Lecture de l'agenda | Indispensable | Sur un .ics fictif avec récurrences, exceptions (séances déplacées ou annulées) et changement d'heure, la liste des séances (date, début, fin, durée, intitulé, description) est exacte. |
| F-11 | Lecture et écriture sûres du MASTER | Indispensable | Un MASTER mal formé produit une erreur qui nomme l'onglet et la colonne ; aucune écriture sans sauvegarde préalable. |
| F-12 | Classement des séances (mis à jour le 23/11) | Indispensable | 100 % des séances de la période classées ou mises dans la file à classer, aucune facturée par erreur ; quand Adrian classe ou corrige une séance, il choisit si la règle est gardée ; une règle gardée s'applique au lancement suivant (ADR028). |
| F-13 | Heures facturables | Indispensable | Un forfait de jury : 7 h d'agenda donnent 7,5 h facturées ; une journée 9 h–17 h avec un coefficient 7/8 donne 7 h ; sans règle, les heures facturées sont celles de l'agenda. |
| F-14 | Règles de facturation par école (mis à jour le 23/11) | Indispensable | Une école sans rythme renseigné est facturée chaque mois ; une école à bons de commande produit une facture par ligne, colonne Jour masquée ; une école sans bon de commande reçu est préparée puis bloquée ; une école en fin de module n'est facturée qu'à la fin ; une école à cycle propre est préparée avant sa date limite ; une facture par contrat quand la règle le demande. |
| F-15 | Numérotation automatique (mis à jour le 23/11) | Indispensable | Après `R_ABC007`, la facture suivante de l'école est `R_ABC008` ; un brouillon abandonné ne consomme pas de numéro ; aucun doublon ; un numéro manquant n'est jamais réutilisé et sa raison est notée (ADR029). |
| F-16 | Préparation multi-écoles des brouillons (mis à jour le 23/11) | Indispensable | Un mois préparé le 20 : un brouillon par école du lot 1 (ou par contrat) couvrant tout le mois ; séances tenues et à venir distinguées ; les totaux de l'aperçu égalent la somme heures × taux de chaque ligne ; une relance après modification de l'agenda remplace les brouillons sans doublon et montre les différences. |
| F-17 | Émission après validation (mis à jour le 23/11) | Indispensable | Chaque facture est validée seule ; une facture incomplète est bloquée sans retenir les autres ; rejouer l'émission ne duplique rien ; après un arrêt, l'état est affiché et seules les étapes restantes sont refaites ; le contrôle après écriture (émetteur, destinataire, SIRET, IBAN, total, mentions) est vert pour chaque facture (ADR031). |
| F-18 | Fiabilisation du gabarit (mis à jour le 23/11) | Indispensable | T-FMT-07 au vert ; rendu PDF de 1, 7, 17 et 40 séances conforme aux images de référence ; la facture pilote tient sur une page ; mentions toujours présentes sur la dernière page ; une dénomination ou une mention longue n'est pas coupée. |
| F-19 | Audit agenda ↔ facturé | Indispensable | Sur une période de référence, le rapport liste les séances tenues non facturées, et aucun écart pour l'école pilote. |
| F-20 | Préparation planifiée et rappels (mis à jour le 23/11) | Indispensable | Préparation le 20 avec notification Windows ; rappel le 25 ; rappel quotidien du 28 à la fin du mois tant qu'une facture reste à valider ; tâche installée en une commande, déclenchée au premier démarrage de session si le PC était éteint, sans session Claude, avec un journal d'exécution même en cas d'échec (ADR027). |
| F-21 | Compléter le MASTER pour toutes les écoles | Indispensable | Chaque école du lot 1 a des coordonnées complètes (dénomination juridique), un tarif avec sa référence de contrat, une règle et au moins une correspondance. |
| F-22 | Recette septembre–octobre 2026 (mis à jour le 23/11) | Important | Non bloquante : l'école pilote est identique à ses trois factures de septembre–octobre (lignes, heures, taux, totaux) ; chaque autre école : facture juste ou blocage motivé. Pertinence à réévaluer après les premiers aperçus. |
| F-23 | Séances modifiées après émission et avoirs (mis à jour le 23/11) | Important | D'abord : une séance supprimée ou modifiée après émission est signalée avec la facture et la séance concernées. Ensuite : elle donne un avoir correct ; la facture d'origine reste intacte. |
| F-24 | Mentions légales et échéance (nouveau, 23/11) | Indispensable | Sur une facture fictive : émetteur suivi de « EI » ; client sous sa dénomination juridique ; n° de contrat et n° de bon de commande sur des lignes distinctes du n° de facture ; échéance datée ; « Total HT », mention 293 B, « Net à payer » ; pénalités exigibles dès le lendemain de l'échéance ; indemnité de 40 € ; « Pas d'escompte » ; n° de déclaration d'activité ; ni « Montant non assujetti à la TVA » ni « À payer TTC » ; une valeur manquante bloque l'émission (ADR030). |
| F-25 | Suivi d'envoi et de paiement (nouveau, 23/11) | Important | Le registre des factures (onglet `Factures`) porte, pour chaque facture, son échéance, sa date d'envoi et sa date de paiement ; une facture échue et non payée est signalée (ADR031). |
| F-13b | Mode d'heures « tranches » (nouveau, 01/12) | Indispensable | Sur des séances fictives : un mode d'heures « tranches », dont les bornes et la valeur sont lues dans une colonne de `Règles_facturation` (ADR037), compte chaque tranche couverte pour sa valeur, quelle que soit la durée d'agenda ; une séance qui couvre deux tranches en compte deux ; une séance qui n'en couvre aucune va dans la file à classer, jamais à zéro heure ; les modes agenda, coefficient et forfait donnent les mêmes heures qu'avant. |
| F-26 | Séances non reconnues : alertes justes (nouveau, 30/11) | Indispensable | Sur des données fictives qui reproduisent les constats de la recette : une ligne facturée dont la séance est dans l'agenda (même jour, mêmes horaires) mais non reconnue est dite « non reconnue » par `recontroler` et par `audit`, jamais « supprimée » ni « facturée absente de l'agenda » ; une séance vraiment retirée de l'agenda reste dite « supprimée » ; une école dont des créneaux attendent dans la file à classer n'est pas dite « sans séance » ; la file à classer sépare les créneaux du mois de ceux que la fenêtre d'une école à cycle ajoute, et son total est celui de l'avertissement ; l'aperçu et le plan d'émission annoncent le même N° probable, y compris pour un N° connu du seul journal ou d'un onglet de classeur. |
| F-26b | Diagnostic avant lancement et messages (nouveau, 01/12) | Indispensable | Sur des données fictives, `profil verifier` signale, sans rien écrire : une racine placée dans un dépôt git (que les autres commandes refusent) ; un fichier de verrou Excel à côté du MASTER ou d'un classeur d'école, avec sa date ; des onglets `Règles_facturation` ou `Correspondances` vides ; une école à cycle du lot sans date limite d'envoi ; et il ne signale plus « sans coordonnées » une école hors facturation ou remise à plus tard. Le blocage d'émission par verrou donne la date du fichier. `registre --trous` dit qu'un registre est vide au lieu de rassurer ; `registre` signale « à compléter » une facture sans date d'émission ni échéance. `tache etat` répond en français quand la tâche n'est pas installée. L'émission avertit, sans bloquer, quand une ligne de `Cours` aurait plus d'heures facturées que dispensées. Aucune adresse de l'aperçu n'a de ponctuation doublée ni pendante. |
| F-27 | Gabarit fidèle aux factures envoyées (nouveau, 30/11) | Indispensable | Revient sur un choix de F-18 (cadre B:S retiré, `references/FORMAT.md`), avec l'accord d'Adrian (ADR037). Une facture fictive émise par l'outil reprend les retouches du 25/11/2026, adaptées aux mentions de F-24 : zone d'impression et cadre de page sur les colonnes B à S de toute la facture ; mêmes fusions (titre, n° de commande, mention de TVA, pénalités sur la largeur de la facture) et mêmes hauteurs de lignes que les factures envoyées ; hauteur de l'en-tête du tableau et largeurs de colonnes ; IBAN réduit pour tenir dans sa cellule ; « N° de commande : <réf> » dans une seule cellule ; horaires de chaque créneau dans le tableau des séances, sans que la facture pilote dépasse une page (le gabarit les imprime ; leur transmission depuis l'agenda est F-27b) ; une seule écriture de l'euro sur la page. Non-régression : une page, Calibri partout (déjà acquis, T-FMT-20a). Preuve : les tests de mise en page de `tests/regression/test_gabarit.py` mis à jour, et les images de référence prévues par F-18 si elles existent alors. |
| F-27b | Horaires dans la facture (nouveau, 03/12) | Indispensable | Découpé de F-27 le 03/12/2026 : le gabarit de F-27 imprime un horaire facultatif par séance, mais la spec ne porte que la date, les heures et le taux. Une facture fictive préparée puis émise par l'outil porte l'horaire de chaque créneau, lu dans l'agenda, dans le tableau des séances ; la facture pilote tient sur une page ; une facture sans horaire (spec plus ancienne) s'émet comme avant. |
| F-28 | Dossiers d'école et registre repris (nouveau, 30/11) | Indispensable | Sur une racine fictive qui reproduit les cas de la recette : le classeur existant d'une école est retrouvé même quand son dossier ne porte pas son code (dossier lu dans une nouvelle colonne « Dossier » de l'onglet `Écoles`, à décrire dans `MASTER_SCHEMA.md`, ADR037) ; le PDF et le fichier annoncé par l'aperçu vont dans ce même dossier ; quand l'école n'a pas de classeur et qu'un seul autre classeur de l'entité porte déjà sa série, la facture y entre à la suite, avec une alerte qui dit quoi trancher, sans créer de second classeur ; si plusieurs classeurs portent la série, l'émission refuse (ADR038) ; la numérotation lit les onglets du classeur retrouvé. Après `registre initialiser --reprendre-historique`, plusieurs factures se marquent envoyées ou payées en une commande, avec aperçu et validation ; une facture marquée ne déclenche plus « ne pas envoyer en l'état ». |
| F-29 | Temps de traitement de l'émission (nouveau, 30/11) | Important | Le recontrôle préalable, la sonde et chaque étape d'`emettre` journalisent leur durée en millisecondes. Test déterministe : sur un classeur d'école fictif généré par le test (16 onglets d'environ 1 000 lignes sur 26 colonnes, cellules mises en forme mais presque toutes vides, aucune donnée réelle), le nombre de chargements complets du classeur par facture est compté et ne dépasse pas la moitié du compte relevé avant correctif. Mesure relative, hors porte : médiane de trois émissions avant et après, dans la même session, sur machine calme. Classeur et MASTER produits identiques (valeurs, formules, fusions, zones d'impression, styles), à date fixée ; PDF comparés par nombre de pages et texte extrait. Aucune garde retirée : un contrôle de fidélité par classeur et par exécution reste admis si l'empreinte du fichier n'a pas changé entre le recontrôle et l'écriture. |
| F-26c | Coordonnées bancaires masquées à l'écran (nouveau, 02/12) | Important | Sur des données fictives : partout où l'outil affiche ou journalise l'IBAN, le BIC ou le SIRET (aperçus à la console et en texte, plan et état d'émission, `profil verifier`, journaux d'exécution de la tâche planifiée), la valeur est masquée en partie (au plus ses 4 premiers et ses 4 derniers caractères visibles) ; le classeur, le PDF, le MASTER et le contrôle après écriture gardent la valeur complète ; aucun journal produit par un parcours complet fictif ne contient l'IBAN fictif en entier (ADR037). |

#### Constats des recettes du 30/11 et du 01/12/2026 (F-13b, F-26 à F-29)

Deux passes sur une copie locale des vraies données, avec le code de `dev` du 30/11/2026 (be24841) : rapprochement de novembre, rejeu d'une facture réelle de novembre, préparation de décembre. La seconde passe (01/12/2026, machine calme, même agenda, mêmes données) redonne les mêmes résultats que la première ; seuls changent les effets de la date du jour et les durées. Les comptes rendus, qui contiennent des données réelles, restent sur le poste d'Adrian, hors du dépôt. La facture rejouée ressort avec le même numéro, les mêmes séances et le même total que la vraie. Les constats ci-dessous sont des défauts de l'outil ; ce qui relevait d'une décision d'Adrian a été tranché le 02/12/2026 (ADR037), et ce qui relève des données, dans F-21.

**F-26 — Séances non reconnues**
- `recontroler` : une facture historique dont les séances sont dans l'agenda (même jour, mêmes horaires), mais non reconnues faute de règle, a donné 15 signalements « supprimée » (reproduit le 01/12). `audit`, sans aucune règle au MASTER, dit de même « facturée absente de l'agenda » (8 lignes). Cause : seules les séances classées sont rapprochées des lignes de `Sessions` (`apres_emission._classees`, `audit.apparier`, qui regroupe par école). Piste : avant de dire « supprimée » ou « facturée absente », chercher la ligne parmi les séances non reconnues, par date et horaires, sans école, et créer une nature « non reconnue ».
- « ne pas envoyer en l'état » ne vient pas de la non-reconnaissance : il s'ajoute à tout signalement d'une facture sans date d'envoi ni de paiement (`apres_emission.a_ne_pas_envoyer`), ce qui est le cas de toutes les factures d'un registre repris (F-28).
- `preparer` range dans « Écoles sans séance » des écoles dont des créneaux attendent dans la file à classer.
- File à classer : quand une école à cycle élargit la fenêtre de lecture, la file reprend les créneaux non reconnus de toutes les écoles hors du mois civil (35 créneaux affichés, pour un avertissement qui en annonce 17 « dans la période »), et un même créneau revient deux mois de suite.
- « N° probable » : l'aperçu (`preparation.py`) lit le MASTER et les pièces d'émission ; le plan d'émission (`emission.numeros_connus`) lit en plus le journal des écritures et les onglets des classeurs du dossier de l'école. L'écart vu le 30/11 venait de la recette elle-même (un événement de journal resté après la remise à l'état d'avant) et n'a pas reparu le 01/12 ; il reste possible pour tout N° connu du journal ou d'un onglet, mais absent du MASTER.

**F-26b — Diagnostic avant lancement et messages**
- `profil verifier` répond « dossier trouvé » pour une racine placée dans un dépôt git, que `preparer`, `emettre`, `valider`, `audit`, `registre` et `recontroler` refusent ensuite (`chemins.refuser_racine_dans_un_depot` n'est pas appelée par `verification._verifier_donnees`).
- `profil verifier` ne cherche le fichier de verrou `~$…xlsx` que pour le MASTER : celui d'un classeur d'école n'apparaît qu'à l'émission, après la validation. Le message de blocage (`master.verifier_classeur_non_ouvert`) nomme déjà le fichier et dit de le supprimer s'il n'est ouvert sur aucun poste ; il lui manque la date du fichier.
- Rien ne dit que `Règles_facturation` et `Correspondances` sont vides : `preparer` répond « aucune facture à préparer », avec tous les créneaux à classer. C'est la première cause de la recette (aucune séance reconnue).
- Une école à cycle du lot sans date limite d'envoi perd en silence sa préparation anticipée ; seule une date illisible est signalée.
- `profil verifier` signale « sans coordonnées » une école hors facturation ou remise à plus tard : fausse alerte permanente.
- `registre --trous`, sur un registre vide, répond qu'aucun numéro ne manque, alors que `registre` relève au même moment les factures de `Sessions` absentes du registre. Après la reprise, `registre` annonce « 0 anomalie » pour des factures sans date d'émission ni échéance.
- `tache etat` affiche tel quel le message anglais du Planificateur de tâches quand la tâche n'est pas installée.
- `Cours` : après une facture, une ligne est passée à plus d'heures facturées que dispensées (l'outil ne tient pas « Heures dispensées ») ; seul `scripts/check_coherence.py` l'a vu.
- L'aperçu joint les deux lignes d'adresse par une virgule (`facture.apercu`) : une ligne qui finit déjà par une virgule donne une virgule doublée ; une ligne vide donnerait une virgule pendante.

**F-27 — Gabarit**
- Retouches validées par Adrian le 25/11/2026 sur ses factures envoyées, et absentes de `pcf_format` : cadre en B et S sur toute la hauteur, zone d'impression B1:S95 au lieu de A1:R94 (`_zone_impression`), ligne 19 (en-tête du tableau) à 75 pt, largeurs de colonnes, IBAN (D88) en « réduire pour ajuster », pénalités fusionnées sur la largeur de la facture (C93:R93 au lieu de C93:K93). Autres écarts : titre fusionné en B2:S3 (B2:R3 dans l'outil), fusion D14:H14 ajoutée par l'outil, fusion de la mention de TVA (C85), hauteurs des lignes 84 à 86 et 92 à 94, 196 cellules au style différent.
- Le cadre B:S n'est pas un oubli : `_aligner_cadre_sur_la_zone_imprimee` le retire exprès (choix de F-18, `references/FORMAT.md`). F-27 revient sur ce choix et touche aussi `FORMAT.md`.
- « Une page » et « Calibri partout » sont déjà appliqués par l'outil : critères de non-régression seulement.
- N° de commande : les factures retouchées portent « N° de commande : <réf> » dans la seule cellule C14 ; l'outil imprime « Bon de commande : » en C14 et la référence en D14:H14 (`LIBELLE_BON_COMMANDE`, depuis le lot 0 ; T-FMT-06 le vérifie).
- Colonne « École » : l'outil imprime le libellé de l'onglet `Écoles` (le code, s'il est vide). Pour l'école rejouée, ce libellé est le code : c'est une donnée à régler au MASTER, pas un défaut, à condition de vérifier que ce libellé ne sert pas de clé ailleurs (`heures.py` le lit comme alias).
- Aucune image de référence n'est versionnée (prévues par F-18).

**F-28 — Dossiers d'école et registre repris**
- Cinq dossiers d'école sur onze portent le nom de l'école (avec une ville ou un programme), pas son code. `chemins.classeur_ecole` cherche `<ENTITE>/<CODE>/<ENTITE>_<CODE>.xlsx`, ne le trouve pas, et l'émission a créé un second classeur, et son PDF (`chemins.pdf_facture`), dans un nouveau dossier au nom du code (reproduit le 01/12). Le `fichier_sortie` de l'aperçu suit le même schéma. `emission.numeros_connus` ne lit alors que les classeurs de ce nouveau dossier ; dans la recette, le MASTER a suffi à donner le bon numéro.
- `registre initialiser --reprendre-historique` marque les factures reprises « émise », sans aucune date ; `registre envoyee` et `registre payee` ne prennent qu'un N° à la fois. Les dates elles-mêmes sont à saisir par Adrian.

**F-13b — Tranches horaires**
- Une école facture par tranches horaires fixes (chaque tranche compte pour sa valeur, quelle que soit sa durée réelle). `heures.MODES` ne connaît qu'agenda, coefficient et forfait : un coefficient unique ne convient pas à toutes les durées, un forfait par intitulé est fragile.

**F-29 — Temps de traitement**
- `emettre` pour deux factures, dont une dans un classeur de 16 onglets et d'environ 350 000 cellules mises en forme, dont un millier seulement ont une valeur : 337 s le 30/11, sur un poste chargé par d'autres travaux ; 109 s le 01/12, sur machine calme. Détail du 01/12 : 22 s avant la première écriture journalisée, 7 s de sonde non journalisée, 39 s pour l'étape « classeur », 24 s pour les deux PDF, 8 s de contrôle. Les autres commandes prennent 1 à 3 s.
- D'après la revue du code du 30/11 : par facture, le classeur d'école est chargé en entier neuf fois et enregistré trois fois (fidélité aller-retour au recontrôle puis avant l'écriture, sonde, écriture, relecture, PDF, contrôle). Un chargement complet de ce classeur prend 7 s sur machine calme (26 s mesurées le 30/11 sous charge), contre moins d'une seconde en lecture seule : le coût vient des cellules vides mises en forme, pas des données. `numeros_connus` et la relecture de l'enregistrement atomique sont déjà en lecture seule.
- Le recontrôle préalable et la sonde ne sont pas journalisés ; l'horodatage du journal est à la seconde.
- Une émission de deux factures crée quatre sauvegardes du MASTER et une du classeur.

**Ce que les recettes disent d'elles-mêmes** (pour la prochaine) : durées mesurées sous charge trois fois trop longues ; porte lancée pendant que des agents tournaient (28 min, un échec de rendu PDF qui passe seul) ; un rapport annonçait 30 onglets pour 16. Une recette se mesure sur machine calme, et ses chiffres se relisent contre les fichiers.

### Lot 2 — Appli

> Lot renommé « Jonction LLM » le 10/12/2026 (ADR040) : F-30 abandonné, F-33 recentré sur le bout en bout ; nouvelles fonctionnalités F-60 à F-68, voir la note sous le tableau des lots.

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-30 | Application locale .exe (mis à jour le 23/11) | Important | Adrian prépare, valide et émet un mois entier sans ligne de commande : choix du mois et des écoles, relecture des aperçus et des différences, validation et suivi de l'émission, accès aux classeurs, PDF et résultats du contrôle. |
| F-31 | Classement assisté dans l'appli (mis à jour le 23/11) | Important | Une séance classée dans l'appli, et gardée comme règle par Adrian, est reconnue au lancement suivant. |
| F-32 | Brouillons de mail (mis à jour le 11/12/2026, ADR040) | Important | `facturation brouillons [--mois] [--json]` prépare un brouillon par facture émise du mois et pas encore notée envoyée au registre : destinataires de la colonne « Email contact » de `Écoles` (jamais inventés : absents ou illisibles, le brouillon est bloqué avec la raison, code 3), objet et corps tirés des gabarits `[mails]` du profil ou des gabarits par défaut, PDF émis en pièce jointe (disparu ou changé : bloqué), canal d'envoi de la règle (autre qu'un mail : « pas de mail : déposer sur <canal> », sans destinataire). Le moteur ne parle pas à Gmail : Claude crée les brouillons avec le connecteur, en brouillon seulement ; rien n'est envoyé ni écrit dans le MASTER ; `_sorties/<AAAA-MM>/brouillons.json` (format : `references/FORMAT_DECISIONS.md` § 7). |
| F-66 | Relances de paiement en brouillon (nouveau, 11/12/2026) | Important | `facturation brouillons --relances [--json]` prépare une relance par facture du registre envoyée, non payée, non abandonnée, dont l'échéance est dépassée d'au moins 30 jours (niveau 1) ou 45 jours (niveau 2) ; rien avant 30 jours ; destinataires et blocages comme F-32 ; gabarits `objet_relance` et `corps_relance` du profil (variables `{niveau}`, `{jours_retard}` en plus) ; rien n'est envoyé ; `_sorties/<AAAA-MM>/relances.json`. |
| F-33 | Tests de bout en bout Playwright (recentré le 11/12/2026) | Important | `pytest -m e2e` vert avant chaque version : la page de suivi s'ouvre en vrai navigateur (tableaux, états lisibles sans la couleur) ; un parcours complet sur données fictives (préparer, fichier de décisions fixe, valider, émettre, suivi) aboutit. **Fait le 11/12/2026** : `tests/e2e/` (page de suivi, parcours complet) ; job CI `e2e` facultatif. |
| F-34 | Installeur et guide d'installation (mis à jour le 23/11) | Important | Une installation sur un PC vierge aboutit en suivant le guide seul ; première recette sur deux postes. |
| F-35 | Tableau de bord de suivi (nouveau, 23/11) | Important | Vue des factures émises, envoyées, payées et échues, par école et par mois, lue dans le registre des factures. |
| F-65 | Suivi des bons de commande (11/12/2026) | Important | La page de suivi montre, par bon de commande, les heures commandées, facturées et restantes, sans alerte. |
| F-62 | Skill pilote (nouveau, 11/12/2026) | Important | Le LLM rejoue un mois passé seul jusqu'à l'aperçu en suivant le skill, sans écrire de montant. Skill : `.claude/skills/pilote-facturation/SKILL.md`. |
| F-64 | Rejeu des mois passés (11/12/2026) | Important | `facturation rejouer figer --mois AAAA-MM` fige, sans écrire dans le MASTER, les attendus des factures émises du mois (N°, école, séances, heures, taux, échéance, total) sous `<racine>/<ENTITE>/_recette/attendus/`, hors dépôt, sans écraser un fichier existant sauf `--remplacer` ; `facturation rejouer --mois AAAA-MM [--decisions F] [--json]` prépare le mois sur une copie hors de tout dépôt git, jusqu'à l'aperçu (jamais de validation ni d'émission), compare chaque brouillon aux attendus et écrit un rapport sous `_recette/rapports/` où chaque écart a une nature et une cause probable ; code 0 identique, 5 écarts, 6 attendus absents ; le MASTER réel garde son empreinte et la vraie racine ne reçoit que le rapport ; aucun IBAN, BIC ni SIRET affiché. Critère de recette sur les vraies données (reformulé le 11/12/2026, au lieu d'un nombre fixe de séances par mois) : **toutes les séances des factures rejouables sont reconnues** (compteur `seances_reconnues` / `seances_rejouables` du rapport), et aucun écart ; une facture aux séances hors du mois, ou d'une école hors du lot ou reportée, n'est pas rejouable (info), et une facture pluri-mensuelle n'est rattachée à aucun mois ; un bon de commande absent des décisions de la copie est repris de la facture émise. **Fait le 11/12/2026** : `facturation/rejeu.py`, `facturation/commandes/rejouer.py`. |
| F-71 | Mois de référence fictifs (nouveau, 11/12/2026) | Important | Sur des mois complets fictifs émis par le parcours de l'outil (jury au forfait 7 h → 7,5 h, mode tranches, école à bon de commande avec une facture par ligne, délai « le 15 du mois suivant », cours ajouté en cours d'année sous le même contrat et le même bon de commande), `rejouer figer` puis `rejouer` donnent zéro écart ; un taux, une règle d'heures, une correspondance, un délai ou un N° changés dans la copie donnent l'écart attendu. **Fait le 11/12/2026** : `tests/recette/mois/`. |
| F-67 | Source unique des taux (11/12/2026) | Important | Un changement de taux se fait une seule fois, dans le MASTER ; le script de CA et tout récapitulatif lisent cette valeur ; aucun taux n'est plus écrit en dur hors du MASTER. **Fait le 11/12/2026 (dépôt)** : `facturation taux [--json] [--exporter]` lit l'onglet `Tarifs` et écrit `<racine>/<ENTITE>/_sorties/taux/taux.json` (horodaté, empreinte du MASTER, sans SIRET, IBAN ni BIC), rafraîchi par la tâche planifiée du poste (`references/FORMAT_DECISIONS.md` § 9). Reste hors dépôt : le prompt des deux tâches dans le cloud, qui doivent lire ce fichier sur Drive (`references/TACHES_PLANIFIEES.md`). |
| F-68 | Registre recopié dans Notion (11/12/2026) | Important | Après une émission, chaque facture du registre a sa ligne dans la base Notion (numéro, école, mois, échéance, envoi, paiement) ; rejouer la synchronisation ne crée pas de doublon. **Fait le 11/12/2026** : `facturation registre --notion` sort, par facture, sa clé (le N°), son empreinte et les propriétés de la base « Registre des factures » ; Claude recopie selon le skill pilote, en créant ou mettant à jour seulement les lignes dont les valeurs diffèrent, sans jamais supprimer (`references/FORMAT_DECISIONS.md` § 10). |

### Lot 3 — Parv

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-40 | Gabarit KAUR | Indispensable | Tests de format KAUR au vert ; Parv valide le rendu. |
| F-41 | Profil et données KAUR | Indispensable | Aucune donnée ROSARI visible ni écrite depuis le profil KAUR (ADR001). |
| F-42 | Prise en main par Parv (mis à jour le 23/11) | Important | Premier mois préparé ensemble ; le mois suivant, Parv émet un mois complet sans aide. |

### Lot 4 — Plus tard

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-50 | Ouverture à d'autres formateurs (mis à jour le 23/11) | Souhaitable | Condition d'entrée : un cycle réussi pour les deux entités, avec un testeur de plus. Critère : un formateur extérieur installe et facture un mois avec la seule documentation. |
| F-51 | Conformité facturation électronique (mis à jour le 23/11) | Important | La réception est testée sur Tiime ; une facture émise par l'outil est acceptée par la plateforme retenue (ADR033). |
| F-52 | Pont Tiime / Shine | Souhaitable | Réconciliation annuelle sans écart entre l'outil et le service tiers. |
| F-70 | Code renommé en anglais (nouveau, 11/12/2026, ADR041) | Souhaitable | Les fonctions, variables, modules et fichiers de test du paquet portent des noms anglais ; documentation, messages de l'outil et sorties restent en français ; banque de tests verte sans changer un seul test de comportement ; une PR par zone de code. |

---

## Questions encore ouvertes

| Sujet | Ce qui reste à décider | Qui |
|---|---|---|
| Factures longues | La règle au-delà d'une page, après le pilote | Adrian |
| Facture historique auditée | La rectifier ou non (décision métier distincte, ADR030) | Adrian |
| Mention de franchise | Le libellé après le passage de la TVA au CIBS ; la citation du CGI reste admise jusqu'au 30/06/2028 (ADR030) | Avant le 30/06/2028 |
| Mentions de TVA | Si la franchise cesse ou si l'attestation d'exonération formation est accordée | Adrian, avec un expert-comptable |
| Rendu PDF (Q7) | LibreOffice suffit-il, ou faut-il Excel ? | Après le premier essai complet sur le PC habituel |
| Date d'émission des écoles à cycle | Aujourd'hui le 1er du mois suivant, donc après la date limite d'envoi de l'école (ADR036, point a) | Adrian |
| Série d'une école dans plusieurs classeurs | L'outil refuse d'émettre quand plusieurs classeurs d'autres dossiers portent la série d'une école sans classeur à elle (proposé, ADR038) : à valider | Adrian |
| Lot 3 | École et mois de test, facture de référence de Parv (Q10), rapprochement des anciennes factures | Adrian |
| Lot 4 | Date du test de réception sur Tiime ; premier parcours d'émission électronique (Tiime retenue pour l'émission, ADR037) | Adrian |

Tranchées le 02/12/2026 (ADR037) : racine dans un dépôt git, libellés et cadre de la facture, présentation du tableau des séances, tranches horaires, dossiers d'école, email de contact, onglet `Cours`, coordonnées bancaires à l'écran.
