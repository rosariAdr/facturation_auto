"""Skill pilote du moteur (F-62) : présence, front matter, commandes citées.

Le skill `.claude/skills/pilote-facturation/SKILL.md` guide un LLM dans Claude Code. Il ne doit
citer que des commandes `facturation <x>` que le parseur connaît : une commande renommée ou retirée
casserait la procédure en silence.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from facturation import cli

RACINE = Path(__file__).resolve().parents[2]
SKILL = RACINE / ".claude" / "skills" / "pilote-facturation" / "SKILL.md"


def _texte() -> str:
    return SKILL.read_text(encoding="utf-8")


def _front_matter(texte: str) -> dict[str, str]:
    assert texte.startswith("---\n"), "le skill doit commencer par un front matter"
    fin = texte.index("\n---\n", 4)
    champs: dict[str, str] = {}
    for ligne in texte[4:fin].splitlines():
        cle, _, valeur = ligne.partition(":")
        champs[cle.strip()] = valeur.strip()
    return champs


def _sous_commandes(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser] | None:
    for action in parser._actions:  # noqa: SLF001 — seul accès aux sous-commandes d'argparse
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            return dict(action.choices)
    return None


def _commandes_citees(texte: str) -> list[tuple[str, ...]]:
    """`facturation <mot> [<mot>]` dans le code du skill (blocs et `code` en ligne)."""
    code = re.findall(r"```.*?```", texte, flags=re.S) + re.findall(r"`[^`\n]+`", texte)
    citees = []
    for morceau in code:
        for m in re.finditer(r"\bfacturation\s+([a-z][a-z_-]*)(?:\s+([a-z][a-z_-]*))?", morceau):
            citees.append(tuple(g for g in m.groups() if g))
    return citees


def test_skill_existe_et_front_matter_valide():
    assert SKILL.is_file()
    texte = _texte()
    champs = _front_matter(texte)
    assert champs.get("name") == "pilote-facturation"
    description = champs.get("description", "")
    assert description and "\n" not in description
    assert len(texte.splitlines()) < 250


def test_commandes_citees_existent_dans_le_parseur():
    commandes = _sous_commandes(cli._parser())  # noqa: SLF001
    assert commandes
    citees = _commandes_citees(_texte())
    assert len(citees) >= 10, "le skill cite les commandes du moteur"
    inconnues = []
    for cite in citees:
        sous = commandes.get(cite[0])
        if sous is None:
            inconnues.append(" ".join(cite))
            continue
        actions = _sous_commandes(sous)
        if len(cite) == 2 and actions is not None and cite[1] not in actions:
            inconnues.append(" ".join(cite))
    assert not inconnues, f"commandes absentes du parseur : {sorted(set(inconnues))}"


def test_skill_sans_valeur_monetaire():
    assert "€" not in _texte()
