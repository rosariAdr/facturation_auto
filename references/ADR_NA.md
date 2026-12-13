# ADR qui ne sont plus en vigueur

**Dernière mise à jour** : 2026-12-11

> Décisions entièrement remplacées, sorties de [ADR.md](ADR.md) le 11/12/2026 pour qu'un lecteur, humain ou LLM, ne lise là-bas que les décisions en vigueur (choix d'Adrian). Chacune garde son numéro d'origine, préfixé `NA_`, pour la piste d'audit, et renvoie vers celle qui la remplace. Le texte est celui d'origine. Une décision remplacée seulement en partie reste dans ADR.md.

## Index

| # | Sujet | Remplacée par |
|---|---|---|
| NA_ADR008 | Multi-utilisateur KAUR gelé | Remplacée par ADR014 |
| NA_ADR009 | Conventions horaires formalisées en table | Remplacée par ADR016 |
| NA_ADR017 | Lancement en fin de mois | Remplacée par ADR024, puis ADR027 |
| NA_ADR020 | Appli du lot 2 : appli web locale empaquetée en .exe | Remplacée par ADR040 |
| NA_ADR022 | Documentation : Notion pour piloter, le dépôt pour la référence technique | Remplacée par ADR025 |
| NA_ADR024 | Lancement le 25 sur le mois entier, émission au 1er | Remplacée par ADR027 |

---

## NA_ADR008 — Multi-utilisateur KAUR gelé pour stabilisation

**N'est plus en vigueur** : remplacée par ADR014. Texte d'origine conservé pour la piste d'audit.

**Date** : 2026-05-04
**Statut** : **Remplacé par ADR014** (26/10/2026)

### Contexte
Faut-il une interface dédiée pour Parv (KAUR) afin qu'elle lance ses propres facturations ?

### Décision (historique)
Gelé : Adrian opère pour les deux entités, pas d'interface séparée.

### Alternatives écartées à l'époque
- Streamlit comme interface : complexité avant stabilité
- Claude Code chez Parv : prématuré

---

## NA_ADR009 — Conventions horaires formalisées en table

**N'est plus en vigueur** : remplacée par ADR016. Texte d'origine conservé pour la piste d'audit.

**Date** : 2026-05-04
**Statut** : **Repris par ADR016** (26/10/2026) : les conventions deviennent les colonnes « Mode heures » et « Valeur » de l'onglet Correspondances.

### Contexte
Connaissance métier critique éparpillée. Exemples (rendus fictifs le 23/11/2026) :
- École A, module X : 8 h d'agenda = 8 h facturées (1:1)
- École A, module Y : 9 h d'agenda = 7 h facturées (pause non facturée)
- École B : 9 h d'agenda = 8 h facturées (1 h de pause)

Risque : oubli, divergence entre sessions de travail, calculs faux.

### Décision
Une table des conventions dans chaque MASTER, lue par le PCF, qui applique le coefficient automatiquement.

### Conséquences
- Source unique pour les conventions, calcul sans intervention humaine, justification documentée

### Alternatives écartées
- Prose dans `CONTEXT.md` : non exploitable par un script
- Valeurs codées en dur dans le module : pas évolutif

---

## NA_ADR017 — Lancement en fin de mois, émission au 1er du mois suivant

**N'est plus en vigueur** : remplacée par ADR024, puis ADR027. Texte d'origine conservé pour la piste d'audit.

**Date** : 2026-10-26
**Statut** : **Remplacé par ADR024** (28/10/2026)

### Décision (historique)
L'outil tourne le dernier jour du mois sur le mois en cours ; les factures sont datées du 1er du mois suivant.

---

## NA_ADR020 — Appli du lot 2 : appli web locale empaquetée en .exe

**N'est plus en vigueur** : remplacée par ADR040. Texte d'origine conservé pour la piste d'audit.

**Date** : proposé le 2026-10-26, acté le 2026-10-29
**Statut** : Acté ; précisé par ADR032 (phase de design d'abord)

### Décision
Une interface servie en local par Python, empaquetée en .exe avec PyInstaller. Le choix entre NiceGUI et FastAPI + HTMX se fait au démarrage du lot 2, après la phase de design (ADR032).

### Conséquences
- Testable par Playwright comme une page web, une seule langue pour tout le projet, aucun serveur distant

---

## NA_ADR022 — Documentation : Notion pour piloter, le dépôt pour la référence technique

**N'est plus en vigueur** : remplacée par ADR025. Texte d'origine conservé pour la piste d'audit.

**Date** : 2026-10-26
**Statut** : **Remplacé par ADR025** (23/11/2026)

### Décision (historique)
Notion portait cadrage, planification, décisions, banque de tests et journal de bord ; le dépôt gardait la référence technique, et renvoyait à Notion pour les décisions à partir de l'ADR012.

---

## NA_ADR024 — Lancement le 25 sur le mois entier, émission au 1er du mois suivant (remplace ADR017)

**N'est plus en vigueur** : remplacée par ADR027. Texte d'origine conservé pour la piste d'audit.

**Date** : 2026-10-28
**Statut** : **Remplacé par ADR027** (23/11/2026). Restent valables : préparation du mois entier, date d'émission au 1er du mois suivant, aucun envoi par l'outil.

### Décision (historique)
L'outil préparait les factures le 25 de chaque mois, pour le mois en cours tout entier : séances déjà tenues et séances encore prévues. Factures datées du 1er du mois suivant. Du 25 au 1er, Adrian vérifiait et programmait l'envoi lui-même. Heure du lancement : 16 h (Q6, 29/10/2026).

### Conséquences reprises par ADR027
- L'aperçu distingue les séances tenues des séances à venir et peut être régénéré jusqu'à la validation
- Après émission, une séance facturée puis annulée est signalée par l'audit et se corrige par un avoir, jamais en modifiant une facture émise (F-23)
