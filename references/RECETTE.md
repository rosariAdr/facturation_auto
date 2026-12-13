# RECETTE — Grille de recette avant une release

**Dernière mise à jour** : 2026-12-13

> Condition de toute PR `dev → main` (CONTRIBUTING §9, ADR041). La grille se déroule **sur une copie des vraies données**, hors dépôt, avec le code du commit candidat. Chaque ligne est cochée avec la date et le hash du commit. Pas de release sans grille complète, ou échecs acceptés par Adrian et mis en tickets. Les résultats chiffrés (montants, écoles) restent hors dépôt : ici, seulement « OK », « KO » et le ticket ouvert.
>
> À ne pas confondre avec [RECETTE_DOC.md](RECETTE_DOC.md), qui vérifie que la documentation suffit à un nouveau venu.

## Avant de commencer

- Copie datée de la racine de données (MASTER, classeurs d'école) dans un dossier de recette ; profil de recette qui pointe vers cette copie.
- Code installé au commit candidat (`git rev-parse --short HEAD`), `facturation profil verifier` sans erreur.
- Porte complète verte, e2e compris, et revue complète du lot faite.

## Scénarios

| # | Scénario | Attendu | Date | Commit | Résultat |
|---|---|---|---|---|---|
| S1 | `facturation preparer` sur le mois de la recette | Une facture par école ou contrat ; aucune séance réelle oubliée ni inventée ; file à classer expliquée | 13/12/2026 | 45feaee | OK |
| S2 | Classement de la file par un fichier de décisions (`decisions appliquer --dry-run`, puis `--oui`) | Seules des lignes existantes du MASTER ; < 0,90 renvoyé « à demander » ; journal complet | 13/12/2026 | 45feaee | OK |
| S3 | `facturation apercu` et comparaison aux factures attendues | Heures, taux et totaux identiques à ce qu'Adrian aurait facturé à la main | 13/12/2026 | 45feaee | OK |
| S4 | `facturation valider` sur chaque facture | Empreinte enregistrée ; une facture modifiée après validation est bloquée | 13/12/2026 | 45feaee | OK |
| S5 | `facturation emettre`, arrêté au milieu puis relancé | Numéros suivis sans trou ni doublon ; reprise sans rien refaire ; PDF conformes au gabarit | 13/12/2026 | 45feaee | OK |
| S6 | `facturation brouillons` et `--relances` | Destinataires lus dans `Écoles` ; rien n'est envoyé ; blocages expliqués | 13/12/2026 | 45feaee | OK |
| S7 | `facturation suivi` | Factures émises, échues, heures non facturées et bons de commande justes | 13/12/2026 | 45feaee | OK |
| S8 | `facturation recontroler` après une séance déplacée dans l'agenda de recette | Signalement ouvert avec l'écart ; rien n'est modifié | 13/12/2026 | 45feaee | OK |
| S9 | `facturation tache executer --simuler` sur les dates du 20, du 25 et du 28 | Actions annoncées conformes à ADR027 ; aucune validation ni émission | 13/12/2026 | 45feaee | OK |
| S10 | Rejeu d'un mois passé (F-64) sur la copie | Mêmes montants que les factures réellement émises | 13/12/2026 | 45feaee | OK |

## Compte rendu

| Release | Date | Commit | Résultat | Tickets ouverts |
|---|---|---|---|---|
| v0.2.0 | 13/12/2026 | 45feaee | OK (10 scénarios sur 10) | aucun |
