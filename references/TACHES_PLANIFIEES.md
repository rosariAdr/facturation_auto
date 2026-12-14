# TACHES_PLANIFIEES — Ce qui tourne tout seul

**Dernière mise à jour** : 2026-12-14 (taux lus dans l'export, arrêt du job du 25, rappels du pilote)

> Inventaire décidé par Adrian le 11/12/2026 (ADR041) : ce qui tourne, où, quand, sur quelle version, et comment l'arrêter. Aucun taux, aucune adresse, aucun identifiant d'agenda ici : les prompts des tâches dans le cloud en contiennent et restent hors dépôt.

| Tâche | Où | Quand (heure de Paris) | Ce qu'elle fait | Version | Arrêter |
|---|---|---|---|---|---|
| Tâche du moteur (`facturation tache executer`, F-20) | Planificateur de Windows du poste de facturation | À l'heure du profil et à l'ouverture de session ; décide seule selon la date | À chaque déclenchement, rafraîchit l'export des taux `<racine>/<ENTITE>/_sorties/taux/taux.json` (F-67 ; journalisé `export_taux` ; un échec ne notifie rien et n'empêche pas la suite). Prépare le mois le 20 (ou au premier démarrage qui suit), rappelle le 25 puis chaque jour du 28 à la fin du mois tant qu'une facture reste à valider ; une notification par jour au plus ; jamais de validation ni d'émission (ADR027, ADR035) | Le code installé sur le poste (voir `DEPLOIEMENT.md`) | `facturation tache desinstaller` |
| « Pré-facturation mensuelle » | Tâche planifiée Claude, dans le cloud | Le 25 à 8 h 37 | Récapitulatif de pré-facturation par école, brouillon de mail et tâches de to-do, **sans le moteur**. Depuis le 11/12/2026, les taux ROSARI sont lus dans `_sorties/taux/taux.json` sur Drive (F-67) ; ceux de KAUR restent dans le prompt (pas encore d'export KAUR) | Aucune : n'appelle pas le moteur | Désactiver la tâche dans Claude. **Décidé le 10/12/2026 : tourne en double un mois (décembre 2026), puis arrêt** ; accord d'Adrian du 13/12/2026 pour la désactiver après le passage du 25/12, un rappel est posé le 26/12 |
| « CA & heures » | Tâche planifiée Claude, dans le cloud | Le 20 à 8 h 30 : mensuelle, malgré le nom « quotidien » (choix d'Adrian du 11/12/2026) | Heures et chiffre d'affaires de l'année depuis l'agenda ; taux lus dans `_sorties/taux/taux.json` sur Drive depuis le 11/12/2026 (F-67) | Aucune : n'appelle pas le moteur | Désactiver la tâche dans Claude (elle ne se modifie que depuis sa propre conversation) |
| Rappels du pilote (V2) | Rappels ponctuels de Claude, dans le cloud | 14/12 et 15/12/2026 (émission de décembre), 26/12/2026 (arrêt de « Pré-facturation mensuelle »), 20/01/2027 à 8 h 45 (session pilote de janvier, après la préparation de 8 h du poste) | Ne font rien seuls : ils rouvrent le fil de travail pour que Claude propose la suite ; validation, émission et envoi restent à Adrian | Aucune | Les supprimer dans Claude |

## À faire

- **Une seule source pour les taux** (F-67, ADR040) : fait le 11/12/2026 pour les taux ROSARI, les deux tâches dans le cloud lisent l'export `<racine>/<ENTITE>/_sorties/taux/taux.json` (format : `FORMAT_DECISIONS.md` § 9), vérifient `exporte_le` (plus de 2 jours : le signaler) et ne complètent jamais un taux `null`. Reste : les taux KAUR de « Pré-facturation mensuelle », tant que le moteur n'exporte pas ceux de KAUR (lot 3).
- **Session pilote du 20** (accord A d'Adrian, 13/12/2026) : le but est qu'une tâche lance seule la session pilote sur le poste après la préparation de 8 h. En attendant un vrai déclenchement, c'est un rappel du 20/01/2027 qui la lance.
- Fraîcheur de l'export : la date du dernier rafraîchissement est dans `exporte_le` ; un échec est dans le journal de la tâche (`journal_tache.jsonl`, à côté du profil, événement `export_taux`).
- À chaque tâche ajoutée, retirée ou déplacée : mettre ce tableau à jour dans la même PR, ou dans une PR `docs` si la tâche vit hors dépôt.
