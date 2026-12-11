# DEPLOIEMENT — Mettre à jour le poste de facturation

**Dernière mise à jour** : 2026-12-11

> Procédure décidée par Adrian le 11/12/2026 (ADR041). Elle est faite par Claude dans une session Remote Control sur le poste, **avec l'accord d'Adrian à chaque fois**, puisque c'est son poste réel. Une personne peut la suivre à la main.

## Quelle version tourne où

| Poste | Rôle | Version |
|---|---|---|
| Poste de facturation | Prépare, valide, **émet** ; porte la tâche planifiée | `dev` pendant le sprint de décembre 2026 ; à partir de `v0.2.0`, le dernier tag de `main` |
| Second poste | Prépare et consulte ; **n'émet jamais** (ADR032) ; pas de tâche planifiée | La même version que le poste de facturation |

Un seul poste émet : deux postes qui émettent pourraient consommer deux fois le même numéro de facture.

## Avant

1. Aucune émission en cours : `facturation etat` ne montre aucune facture « en émission ». Sinon, terminer ou reprendre l'émission avec l'ancienne version.
2. Noter la version en place : `git -C <clone> describe --tags --always` et `git -C <clone> status --short` (le clone doit être propre ; un fichier local non suivi, comme `/CLAUDE.md`, est sans effet).

## Mettre à jour

```bash
cd <clone>
git fetch --tags origin
git checkout vX.Y.Z            # ou : git checkout dev && git pull --ff-only (pendant le sprint)
python -m pip install -e ".[dev]"
```

## Vérifier

```bash
facturation profil verifier     # profil, MASTER, agenda et tâche planifiée : aucune ERREUR
facturation tache etat          # tâche installée, interpréteur trouvé
python -m pytest -m "not e2e" -q   # facultatif : la banque sur le poste
```

## Compte rendu

Une ligne dans le journal de bord (Notion) : date, poste, version avant, version après, résultat de `profil verifier`. Les messages de l'outil ne montrent jamais l'adresse iCal ni de coordonnée : ils peuvent être recopiés tels quels.

## Revenir en arrière

`git checkout <version notée avant>` puis `python -m pip install -e ".[dev]"`. Les données (MASTER, journaux, `_sorties/`) ne dépendent pas de la version installée : rien à restaurer, sauf si une émission a eu lieu entre-temps (alors ne rien défaire, signaler).
