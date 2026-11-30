# ROADMAP — Lots, critères de sortie et fonctionnalités

**Dernière mise à jour** : 2026-11-30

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
| Recette sur une copie des vraies données (30/11/2026) | Sans règles au MASTER, aucune séance de novembre reconnue ; avec les règles prouvées, 10 sur 27. Restent à compléter le MASTER (F-21) et à traiter les constats (F-26 à F-29). |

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
| F-26 | Alertes et messages justes (nouveau, 30/11) | Indispensable | `💡 [proposé — à valider]` Sur des données fictives qui reproduisent chaque constat de la recette du 30/11 : une ligne facturée dont la séance est dans l'agenda mais non reconnue est dite « non reconnue », jamais « supprimée » ni « facturée absente de l'agenda », et ne déclenche pas « ne pas envoyer en l'état » ; une école dont tous les créneaux sont à classer n'est pas dite « sans séance » ; l'aperçu et le plan d'émission annoncent le même N° probable ; l'émission avertit, sans bloquer, quand une ligne de `Cours` aurait plus d'heures facturées que dispensées ; un blocage par verrou Excel nomme le fichier et sa date, et dit comment vérifier qu'il est orphelin ; aucune adresse de l'aperçu n'a de ponctuation doublée. |
| F-27 | Gabarit fidèle aux factures envoyées (nouveau, 30/11) | Indispensable | `💡 [proposé — à valider]` Une facture fictive émise par l'outil reprend les retouches du 25/11/2026, adaptées aux mentions de F-24 : zone d'impression et cadre de page sur les colonnes B à S de toute la facture, une page, Calibri partout, hauteur de l'en-tête du tableau et largeurs de colonnes des factures envoyées, IBAN réduit pour tenir dans sa cellule ; le n° de commande et la colonne « École » suivent le libellé choisi par Adrian ; les images de référence de F-18 sont mises à jour et vertes. |
| F-28 | Lancement sur les vraies données (nouveau, 30/11) | Indispensable | `💡 [proposé — à valider]` Sur une racine fictive qui reproduit les cas de la recette du 30/11 : le classeur existant d'une école est retrouvé même quand son dossier ne porte pas son code, et aucun second classeur n'est créé pour une école qui en a déjà un ; un mode d'heures « tranches », lues au MASTER, compte chaque tranche couverte pour sa valeur, quelle que soit la durée d'agenda ; après la reprise du registre, les factures déjà envoyées ou payées se marquent en une commande et ne déclenchent plus « ne pas envoyer en l'état ». |
| F-29 | Optimisation des temps de traitement (nouveau, 30/11) | Important | `💡 [proposé — à valider]` Chaque étape d'`emettre` et de `recontroler` journalise sa durée ; sur un classeur d'école fictif de 30 onglets, l'émission de deux factures prend au plus la moitié du temps mesuré avant correctif, sur la même machine ; classeurs, MASTER et PDF produits identiques, cellule pour cellule ; aucune garde retirée (sauvegarde, verrou, contrôle de fidélité, contrôle après écriture). |

#### Constats de la recette du 30/11/2026 (F-26 à F-29)

Recette faite sur une copie locale des vraies données, avec le code de `dev` du 30/11/2026 : rapprochement de novembre, rejeu d'une facture réelle de novembre, préparation de décembre. Le compte rendu, qui contient des données réelles, reste sur le poste d'Adrian, hors du dépôt. La facture rejouée ressort avec le même numéro, les mêmes séances et le même total que la vraie ; les écarts ci-dessous sont ceux qui restent à traiter dans le code.

**F-26 — Alertes et messages**
- `recontroler` et `audit` : une facture historique dont les séances sont dans l'agenda, mais non reconnues faute de règle, a donné 15 alertes « supprimée », avec « ne pas envoyer en l'état ». Piste : rapprocher les lignes historiques de toutes les séances de l'agenda, reconnues ou non (`apres_emission.py`, `audit.apparier`).
- `preparer` range dans « Écoles sans séance » des écoles dont les créneaux attendent dans la file à classer.
- « N° probable » : l'aperçu (`preparation.py`) ne lit que le MASTER ; le plan d'émission (`emission.numeros_connus`) lit aussi le journal, les pièces et les classeurs. Après la reprise du registre, l'aperçu annonçait un numéro et le plan d'émission le suivant.
- `Cours` : après une facture, une ligne est passée à plus d'heures facturées que dispensées (l'outil ne tient pas « Heures dispensées ») ; seul `scripts/check_coherence.py` l'a vu.
- Un verrou Excel (`~$…xlsx`) resté d'une session fermée bloque l'émission avec « classeur ouvert dans Excel », sans dire comment le lever.
- L'aperçu joint les deux lignes d'adresse par une virgule (`facture.apercu`) : une ligne qui finit déjà par une virgule, ou une ligne vide, donne une ponctuation doublée.

**F-27 — Gabarit**
- Retouches validées par Adrian le 25/11/2026 sur ses factures envoyées, jamais reportées dans `pcf_format` : cadre en B et S sur toute la hauteur (le gabarit n'a pas de trait en B ni en S des lignes 27 à 79), zone d'impression B1:S95 au lieu de A1:R94, une page ; Calibri partout ; ligne 19 (en-tête du tableau) à 75 pt ; largeurs de colonnes ; IBAN (D88) en « réduire pour ajuster » ; pénalités fusionnées sur la largeur de la facture (C93:R93).
- N° de commande : les factures envoyées portent « N° de commande : <réf> » dans une seule cellule (C14) ; le gabarit de F-24 imprime « Bon de commande : » en C14 et la référence en D14. Libellé à choisir par Adrian.
- Colonne « École » du tableau des séances : les factures envoyées portent le code suivi du nom usuel de l'école ; l'outil n'imprime que le code. Libellé à choisir par Adrian.

**F-28 — Lancement sur les vraies données**
- Plusieurs dossiers d'école portent le nom de l'école (avec une ville ou un programme), pas son code : `chemins.classeur_ecole` cherche `<ENTITE>/<CODE>/<ENTITE>_<CODE>.xlsx`, ne le trouve pas, et l'émission a créé un second classeur à côté du vrai. La numérotation ne lit alors pas les onglets du vrai classeur. Piste : un dossier lu au MASTER (onglet `Écoles`), et un refus quand un autre classeur de l'entité porte déjà des factures de l'école.
- Une école facture par tranches horaires fixes (chaque tranche compte pour sa valeur, quelle que soit sa durée réelle) : aucun mode d'heures ne le fait (agenda, coefficient, forfait).
- `registre initialiser --reprendre-historique` marque les factures reprises « émise », sans date ; `recontroler` dit alors « ne pas envoyer en l'état » pour des factures envoyées et payées depuis longtemps. `registre envoyee` et `registre payee` ne prennent qu'un N° à la fois.

**F-29 — Temps de traitement**
- `emettre` pour deux factures : 337 s, dont environ 120 s avant la première écriture journalisée (contrôles préalables), 99 s pour l'étape « classeur » d'une école dont le classeur a 30 onglets, et environ 41 s de rendu PDF. Pour comparaison, chaque autre commande prend 1 à 3 s, `recontroler` compris : la relecture de l'agenda n'explique pas les 120 s.
- Pistes, à confirmer par un profilage : nombre d'ouvertures complètes du classeur d'école par facture (numéros connus, contrôle de fidélité, enregistrement atomique, contrôle après écriture), alors qu'une lecture des seuls noms d'onglets et de la cellule du N° pourrait suffire à certaines étapes.

### Lot 2 — Appli

| Réf | Fonctionnalité | Priorité | Critère d'acceptation |
|---|---|---|---|
| F-30 | Application locale .exe (mis à jour le 23/11) | Important | Adrian prépare, valide et émet un mois entier sans ligne de commande : choix du mois et des écoles, relecture des aperçus et des différences, validation et suivi de l'émission, accès aux classeurs, PDF et résultats du contrôle. |
| F-31 | Classement assisté dans l'appli (mis à jour le 23/11) | Important | Une séance classée dans l'appli, et gardée comme règle par Adrian, est reconnue au lancement suivant. |
| F-32 | Brouillons de mail (mis à jour le 23/11) | Important | Après l'accord d'Adrian, un brouillon Gmail par facture, avec le PDF en pièce jointe ; aucun n'est envoyé. Condition : la connexion Gmail est acceptée (pas encore au 23/11/2026). |
| F-33 | Tests d'utilisation Playwright | Important | `pytest -m e2e` vert avant chaque version de l'appli. |
| F-34 | Installeur et guide d'installation (mis à jour le 23/11) | Important | Une installation sur un PC vierge aboutit en suivant le guide seul ; première recette sur deux postes. |
| F-35 | Tableau de bord de suivi (nouveau, 23/11) | Important | Vue des factures émises, envoyées, payées et échues, par école et par mois, lue dans le registre des factures. |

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

---

## Questions encore ouvertes

| Sujet | Ce qui reste à décider | Qui |
|---|---|---|
| Factures longues | La règle au-delà d'une page, après le pilote | Adrian |
| Facture historique auditée | La rectifier ou non (décision métier distincte, ADR030) | Adrian |
| Mention de franchise | Le libellé après le passage de la TVA au CIBS ; la citation du CGI reste admise jusqu'au 30/06/2028 (ADR030) | Avant le 30/06/2028 |
| Mentions de TVA | Si la franchise cesse ou si l'attestation d'exonération formation est accordée | Adrian, avec un expert-comptable |
| Rendu PDF (Q7) | LibreOffice suffit-il, ou faut-il Excel ? | Après le premier essai complet sur le PC habituel |
| Racine de données dans un dépôt git | La vraie racine contient un dossier `.git`, et l'outil refuse toute racine placée dans un dépôt (recette du 30/11/2026) : retirer ce dépôt de la racine, ou n'y refuser que le dépôt de l'outil ? | Adrian |
| Libellés de la facture (F-27) | « N° de commande » ou « Bon de commande » ; colonne « École » : code seul, ou code et nom usuel | Adrian |
| Lot 3 | École et mois de test, facture de référence de Parv (Q10), rapprochement des anciennes factures | À vérifier |
| Lot 4 | Premier parcours d'émission électronique ; plateforme imposée par une école ou non | À vérifier |
