<!-- Titre : type(scope): description courte (F-xx). Aucune attribution d'outil dans cette description (CONTRIBUTING §3). -->

## Quoi

<!-- Tickets F-xx traités et changements clés. -->

## Pourquoi

<!-- Le critère d'acceptation, l'ADR ou le constat qui motive la PR. -->

## Comment

<!-- Choix d'implémentation ; une ligne « Décidé : … » par choix mineur tranché par l'agent. -->

## Tests

<!-- Commande lancée et résultat ; garde principale cassée une fois (laquelle, comment). -->

## Checklist de fin de session

- [ ] Porte verte (`python -m pytest -m "not e2e"`)
- [ ] CHANGELOG : entrée sous `[Unreleased]`
- [ ] ROADMAP : critère du ticket à jour
- [ ] Fiche Notion à jour
- [ ] Aucune donnée réelle, aucun fichier de debug ni de sortie commité
- [ ] `git status` propre après le dernier commit
