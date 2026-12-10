# PLAN D'ATTAQUE — Du lot 1 au lot 4

**Dernière mise à jour** : 2026-12-02 (directives d'Adrian intégrées)

> Ce fichier donne l'**ordre**, les **dépendances**, les **fichiers possédés** et l'**effort** de chaque fonctionnalité restante. Les critères d'acceptation sont dans `references/ROADMAP.md`, qui fait foi ; les statuts sont dans Notion (ADR025).
>
> Adrian a rendu ses directives le 02/12/2026 (ADR037) : décisions D1 à D8, critères acceptés, ordre des lots confirmé. Les estimations ne sont pas des mesures : elles supposent un agent par ticket et une porte de 2 à 4 min sur machine calme. Les découpages en fichiers des lots 2 à 4 se reverront à l'entrée de chaque lot.
>
> Aucune donnée réelle ici : les décisions d'Adrian qui portent des valeurs (taux, écoles, dates) sont recueillies hors du dépôt, puis écrites dans le MASTER (ADR026).

---

## 1. Le but

**Un mois facturé correctement avec l'outil**, le premier mois où tout est prêt, sans date fixe (ADR037) : préparation le 20, aperçus validés par Adrian, émission, PDF, MASTER à jour, aucun envoi automatique. Référence de gain : environ 6 h de facturation à la main par mois.

Chemin critique :

```
Vague 1 : F-26 ‖ F-26b ─> Vague 2 : F-27 ‖ F-28 ─> Vague 3 : F-13b ‖ F-27b, puis F-26c ─> Vague 4 : F-29 ─┐
                                                                                                           ├─> Recette n° 3 sur copie ─> Lancement réel
Données du MASTER (F-21) + poste prêt (§4) ────────────────────────────────────────────────────────────────┘
```

Ce qui ne dépend d'aucun code : F-21 et la préparation du poste. Sans règles au MASTER, l'outil ne reconnaît aucune séance, quel que soit l'état du code (recette du 30/11/2026). C'est le premier préalable.

---

## 2. Décisions (rendues le 02/12/2026, ADR037)

| # | Décision | Réponse | Ticket |
|---|---|---|---|
| D1 | Cadre de page | Cadre B:S des factures du 25/11 repris (retour sur F-18) | F-27 |
| D2 | Libellés et tableau | « N° de commande : <réf> » dans une cellule ; colonne « École » = libellé de `Écoles` ; horaires ajoutés ; une seule écriture de l'euro | F-27 |
| D3 | Tranches horaires | Colonne de `Règles_facturation` ; chaque tranche couverte compte ; séance courte ou hors tranche → file à classer | F-13b |
| D4 | Dossiers d'école | Colonne « Dossier » dans `Écoles` | F-28 |
| D5 | Racine dans un dépôt git | Adrian retire le `.git` ; l'outil le signale toujours | F-26b, §4 |
| D6 | Email, `Cours`, coordonnées bancaires | Une seule source (`Écoles`) ; avertissement seulement ; masquage partiel | F-26b, F-26c |
| D7 | Critères des six tickets | Acceptés | tous |
| D8 | TVA ; date d'émission des écoles à cycle | Mention en constante ; date d'émission **encore ouverte** | — |
| D9 | Lot 2 | Design quand le lot 1 est fini et les fonctionnalités choisies, avec ChatGPT et Claude ; techno après le design | lot 2 |
| D10 | Gmail | Accepté, brouillons seulement | F-32 |
| D11 | Lot 3 : école, mois et facture de référence de Parv | **encore ouvert** | lot 3 |
| D12 | Lot 4 | Tiime pour l'émission ; date du test de réception **encore ouverte** | F-51 |

---

## 3. Lot 1 — Finir le moteur

### Vagues

Au plus deux sessions en parallèle (ADR037). Ordre de priorité confirmé : F-26b, F-26, F-28, F-27, F-13b, F-29, F-22.

| Vague | Tickets (en parallèle) | Condition de départ |
|---|---|---|
| 1 | F-26 ‖ F-26b | aucune — lancée le 02/12/2026 |
| 2 | F-27 ‖ F-28 | vague 1 fusionnée (fichiers communs) |
| 3 | F-13b ‖ F-27b, puis F-26c à la place de F-27b | vague 2 fusionnée ; F-26c après F-27b (tous deux touchent `facture.py`) |
| 4 | F-29 seul | F-28, F-26b et F-26c fusionnés (fichiers communs) |
| après | F-22 (non bloquante) | après le premier mois réel ; pertinence à réévaluer |

### Fichiers possédés

Règle (AGENTS.md §0) : un agent, une branche, un worktree, un port de test par ticket ; le brief donne cette liste ; `CHANGELOG.md` et `MASTER_SCHEMA.md` s'ajoutent en fin de section.

| Ticket | Possède | Ne touche pas | Dépend de |
|---|---|---|---|
| F-26 | `apres_emission.py`, `audit.py`, `preparation.py` (« sans séance », file à classer, N° probable) | `emission.py`, `registre.py`, `verification.py` | — |
| F-26b | `verification.py`, `registre.py` et `commandes/registre.py` (messages), `planification.py` (`tache etat`), `facture.py` (adresse), `master.py` (message de verrou), `cours.py` (avertissement) | `preparation.py`, `audit.py`, `pcf_format.py` | — |
| F-27 | `pcf_format.py`, `references/FORMAT.md`, `tests/regression/test_gabarit.py`, `test_format.py` (décisions dans l'ADR037) | tout le reste | — |
| F-27b | `preparation.py` (horaire dans `Brouillon.groupes` et la spec), `facture.py` (`construire_groupes`), `emission.py` si la spec y passe | `pcf_format.py`, `heures.py` | F-27 et F-28 fusionnés |
| F-28 | `chemins.py`, `emission.py` (`_classeur`, `numeros_connus`), `preparation.py` (`fichier_sortie`), `registre.py` (marquage groupé), `references/MASTER_SCHEMA.md` | `pcf_format.py`, `heures.py` | F-26 et F-26b fusionnés |
| F-29 | `emission.py`, `master.py` (`fidelite_aller_retour`), `pdf.py`, `journal.py` | `pcf_format.py`, `heures.py` | F-28, F-26b et F-26c fusionnés |
| F-13b | `heures.py`, `classement.py` (modes), `regles.py` (lecture de la colonne des tranches), `references/MASTER_SCHEMA.md` (une ligne) | `emission.py`, `preparation.py`, `facture.py` | — |
| F-26c | `fichiers.py` (masquage, à côté des adresses masquées), `facture.py` (aperçu), sorties console des commandes | `heures.py`, `regles.py`, `classement.py`, `emission.py` | F-26b fusionné |

### Effort et test rouge de départ

| Ticket | Temps d'agent | Tokens | Test rouge de départ |
|---|---|---|---|
| F-26 | 1 h 30 – 2 h 30 | 250 k – 400 k | agenda fictif, séance facturée non reconnue (même jour, mêmes horaires) : `recontroler` et `audit` disent « non reconnue », pas « supprimée » ; une séance retirée reste « supprimée » ; école à cycle : total de la file = total de l'avertissement |
| F-26b | 1 h – 2 h | 200 k – 350 k | racine fictive avec `.git` : `profil verifier` le signale ; `~$` à côté d'un classeur d'école : signalé avec sa date ; registre vide : `registre --trous` le dit |
| F-27 | 1 h 30 – 2 h 30 | 250 k – 400 k | facture fictive : zone d'impression, fusions et hauteurs attendues ; rendu PDF regardé par Adrian |
| F-27b | 45 min – 1 h 15 | 120 k – 200 k | facture fictive préparée puis émise : horaire de chaque créneau dans le tableau, une page ; spec sans horaire inchangée |
| F-28 | 1 h 30 – 2 h | 250 k – 350 k | dossier d'école qui ne porte pas son code : aucun second classeur, PDF au même endroit |
| F-29 | 1 h – 2 h | 200 k – 300 k | compteur de `load_workbook` sur le classeur d'école pendant une émission : au plus la moitié du compte actuel |
| F-13b | 45 min – 1 h 15 | 120 k – 200 k | séances fictives de 2 h, 2 h 15, 4 h 15, 4 h 30 : heures attendues selon D3 |
| F-26c | 45 min – 1 h 30 | 120 k – 250 k | parcours fictif complet : aucun journal ni sortie console ne contient l'IBAN fictif en entier |
| Revue croisée, par PR | 5 – 10 min | 100 k – 150 k | un seul relecteur, questions fermées |
| **Total lot 1** | **8 h – 13 h** | **1,6 – 2,8 M** | 2 à 3 jours calendaires |

Si le budget manque : F-26b (évite de lancer à l'aveugle), F-26 (fausses alertes), F-28, F-27, F-13b, F-26c, puis F-29 (gênant, pas bloquant : 109 s pour deux factures sur machine calme).

### Vérification de chaque ticket

1. Un test sur données fictives qui reproduit le constat, **rouge d'abord** ; le rouge est noté dans la PR.
2. Le correctif ; le test passe au vert.
3. Assertion négative (« jamais dite supprimée », « aucun second classeur ») : casser le code une fois, constater le rouge, rétablir.
4. Porte `python -m pytest` verte, lancée seule sur machine calme.
5. Revue selon `AGENTS.md` §7 (courte par défaut, renforcée si le ticket touche les montants, la numérotation ou l'écriture dans le MASTER ou un classeur), squash dans `dev`, branche supprimée, statut Notion à jour.

---

## 4. Lancement réel

### Ce qu'Adrian règle sur ses vraies données (hors dépôt)

| # | Quoi | Vérification |
|---|---|---|
| 1 | Chemin de la racine dans le profil (le dossier a changé de nom) | `facturation profil verifier` : « dossier trouvé » |
| 2 | `.git` dans la racine des données : Adrian le retire (D5) | `facturation preparer --mois AAAA-MM` ne refuse plus (il n'écrit que sous `_sorties/`) |
| 3 | Verrou Excel resté dans le dossier d'une école | fichier `~$…xlsx` supprimé, Excel fermé partout |
| 4 | **F-21** : `Correspondances`, `Règles_facturation`, tarifs manquants, coordonnées et contrat d'une école absente du MASTER | `profil verifier` sans alerte ; `preparer --mois AAAA-MM` reconnaît les séances |
| 5 | Registre repris : dates d'émission, d'envoi et de paiement | après F-28 (marquage groupé), sinon une par une |
| 6 | Jour de lancement du profil : passer de 25 à 20 (ADR037) | `profil verifier`, point « Lancement » |
| 7 | Temps d'un mois fait à la main : environ 6 h (ADR037) | fait |

Toute écriture dans le MASTER passe par un aperçu et une validation explicite d'Adrian (AGENTS.md §7).

### Recette n° 3 sur copie, puis premier mois réel

1. Recette sur une copie locale, avec les outils de la recette du 01/12, sur machine calme. Attendu : aucun signalement « supprimée » à tort, aucun dossier créé au code d'une école, la facture rejouée identique à la vraie.
2. Premier mois réel : préparation le 20 (ou le jour choisi), aperçus validés par Adrian, émission, PDF, brouillons à la main ; contrôle de l'agenda la veille de l'envoi.
3. Critère de succès : chaque facture du mois est juste (lignes, heures, taux, total, mentions de l'ADR030), émise par l'outil, sans retouche à la main.

---

## 5. Lot 2 — L'appli

Condition d'entrée : lot 1 sorti (un mois réel facturé) et phase de design terminée (ADR032). La phase de design commence quand le lot 1 est fini et les fonctionnalités de l'appli choisies, avec ChatGPT et Claude (ADR037).

| Ordre | Ticket | Dépend de | Possède (proposé) | Effort |
|---|---|---|---|---|
| 0 | Phase de design | lot 1 sorti ; fonctionnalités choisies | `references/design/` | 2 – 4 h d'agent, plus des séances avec Adrian |
| 1 | Choix NiceGUI ou FastAPI + HTMX, ADR | phase de design | `references/ADR.md` | 30 min |
| 2 | F-30 Application locale | choix fait | `facturation/appli/` (nouveau), `pyproject.toml` | 10 – 18 h |
| 2 ‖ | F-33 Tests Playwright | squelette de F-30 | `tests/e2e/`, `conftest.py` (port `PORT_E2E`, `127.0.0.1`) | 3 – 5 h |
| 3 | F-31 Classement assisté | F-30 | écran de la file à classer ; `decisions.py` en lecture | 2 – 4 h |
| 3 ‖ | F-35 Tableau de bord | F-30 ; registre (F-25, fait) | écran du registre ; `registre.py` en lecture | 2 – 4 h |
| 4 | F-34 Installeur et guide | F-30 | spec PyInstaller, `references/INSTALLATION.md` | 3 – 5 h, plus une recette sur deux postes |
| 5 | F-32 Brouillons de mail | F-30 (Gmail accepté le 02/12) | module Gmail (brouillons seulement) | 3 – 5 h |
| **Total** | | | | **25 – 45 h d'agent** |

Règles propres au lot : aucun écran ne contourne l'aperçu et la validation ; un seul poste écrit dans un MASTER à la fois ; aucun envoi de mail.

---

## 6. Lot 3 — Parv (entité KAUR)

Condition d'entrée : D11 ; appli installable (F-34) ou ligne de commande, au choix de Parv.

| Ordre | Ticket | Dépend de | Possède (proposé) | Effort |
|---|---|---|---|---|
| 1 | F-41 Profil et données KAUR | D11 | tests d'étanchéité ROSARI / KAUR (ADR001) | 1 – 2 h |
| 2 | F-40 Gabarit KAUR | facture de référence de Parv | gabarit KAUR, `tests/regression/` | 2 – 4 h |
| 3 | F-42 Prise en main | F-40, F-41 | guide de Parv | 1 mois ensemble, puis un mois seule |

---

## 7. Lot 4 — Plus tard

| Ordre | Ticket | Dépend de | Effort | Échéance |
|---|---|---|---|---|
| 1 | F-51 Conformité facturation électronique | test de réception sur Tiime (hors code, faisable dès maintenant, date à fixer) ; émission par Tiime (ADR037) | 4 – 8 h | émission conforme avant septembre 2027 |
| 2 | F-52 Pont Tiime / Shine | F-51 | 3 – 6 h | — |
| 3 | F-50 Ouverture à d'autres formateurs | un cycle réussi pour les deux entités, un testeur de plus | 3 – 5 h (documentation) | — |

---

## 8. Exécution en sessions parallèles

- Depuis le 10/12/2026 (process allégé, `AGENTS.md` §7) : une seule session de code à la fois, qui porte un lot de 2 ou 3 tickets liés. Avant : une vague = au plus deux sessions, chacune dans son propre worktree, sur les fichiers de la §3 et un port de test distinct (`PORT_E2E=3101`, `3102` dès le lot 2).
- Chaque session : test rouge, correctif, porte verte, PR vers `dev`. La session principale relit, fusionne en squash et met Notion à jour.
- La vague suivante part quand la précédente est fusionnée sur `dev`.
- Les relevés (nombre de tests, durée de la porte) se font une fois sur `dev`, après la dernière fusion de la vague.
- `dev → main` et les tags restent à Adrian.
