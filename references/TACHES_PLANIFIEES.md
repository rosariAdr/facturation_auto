# TACHES_PLANIFIEES — Ce qui tourne tout seul

**Dernière mise à jour** : 2026-12-11

> Inventaire décidé par Adrian le 11/12/2026 (ADR041) : ce qui tourne, où, quand, sur quelle version, et comment l'arrêter. Aucun taux, aucune adresse, aucun identifiant d'agenda ici : les prompts des tâches dans le cloud en contiennent et restent hors dépôt.

| Tâche | Où | Quand (heure de Paris) | Ce qu'elle fait | Version | Arrêter |
|---|---|---|---|---|---|
| Tâche du moteur (`facturation tache executer`, F-20) | Planificateur de Windows du poste de facturation | À l'heure du profil et à l'ouverture de session ; décide seule selon la date | Prépare le mois le 20 (ou au premier démarrage qui suit), rappelle le 25 puis chaque jour du 28 à la fin du mois tant qu'une facture reste à valider ; une notification par jour au plus ; jamais de validation ni d'émission (ADR027, ADR035) | Le code installé sur le poste (voir `DEPLOIEMENT.md`) | `facturation tache desinstaller` |
| « Pré-facturation mensuelle » | Tâche planifiée Claude, dans le cloud | Le 25 à 8 h 37 | Récapitulatif de pré-facturation par école, brouillon de mail et tâches de to-do, **sans le moteur**, avec ses propres copies des taux | Aucune : n'appelle pas le moteur | Désactiver la tâche dans Claude. **Décidé le 10/12/2026 : tourne en double un mois (décembre 2026), puis arrêt** |
| « CA & heures » | Tâche planifiée Claude, dans le cloud | Le 20 à 8 h 30 (le nom dit « quotidien » : à vérifier) | Heures et chiffre d'affaires de l'année depuis l'agenda, avec ses propres copies des taux | Aucune : n'appelle pas le moteur | Désactiver la tâche dans Claude |

## À faire

- **Une seule source pour les taux** (F-67, ADR040) : les deux tâches dans le cloud gardent leurs copies des taux tant que F-67 n'est pas livré ; ensuite, elles lisent le MASTER ou s'arrêtent.
- À chaque tâche ajoutée, retirée ou déplacée : mettre ce tableau à jour dans la même PR, ou dans une PR `docs` si la tâche vit hors dépôt.
