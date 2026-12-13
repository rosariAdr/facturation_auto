"""Vérifie les conventions d'une PR ou d'un push (CONTRIBUTING §2, §3 et §10).

Refuse :
- une attribution d'outil dans un message de commit ou la description de la PR
  (`Co-authored-by: Claude`, `Claude-Session:`, « Generated with Claude Code », « Demandé par ») ;
- un titre de PR qui n'est pas au format `type(scope): description` ;
- un nom de branche hors convention (`type/F-xx-quelques-mots` ou `type/quelques-mots`) ;
- un commit dont l'auteur ou le committer est l'outil (nom « Claude » ou adresse
  `noreply@anthropic.com`) : à la fusion en squash, GitHub en tire un trailer `Co-authored-by`.

Usage (la CI passe le titre, la description et les messages par l'environnement ou des fichiers,
jamais dans la ligne de commande, pour qu'aucun texte de la PR ne soit interprété par le shell) :

    python scripts/check_conventions.py --branch "$HEAD_REF" --title-env PR_TITLE \
        --body-env PR_BODY --commits-range origin/dev..HEAD
    python scripts/check_conventions.py --commits-range HEAD~1..HEAD

Code 0 si tout est conforme, 1 sinon (chaque écart est écrit sur la sortie d'erreur).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

TYPES = ("feat", "fix", "test", "docs", "refactor", "perf", "style", "chore")

BRANCH_RE = re.compile(
    r"^(?:" + "|".join(TYPES) + r")/(?:F-\d+(?:-[a-z0-9]+)*|[a-z0-9]+(?:-[a-z0-9]+)*)$"
)
# Branches qui ne sont pas des branches de travail : la PR de release part de dev.
ALLOWED_BRANCHES = {"dev"}

TITLE_RE = re.compile(r"^(?:" + "|".join(TYPES) + r")(?:\([a-z0-9-]+\))?!?: \S.*$")

ATTRIBUTION_PATTERNS = (
    re.compile(r"^\s*co-authored-by:.*(?:claude|anthropic)", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*claude-session:", re.IGNORECASE | re.MULTILINE),
    re.compile(r"generated (?:with|by) \[?claude", re.IGNORECASE),
    re.compile(r"^\s*_?demandé par\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*_?requested by\b", re.IGNORECASE | re.MULTILINE),
)


# Commits fusionnés sur dev le 11/12/2026, avant ce contrôle : l'historique de dev ne se réécrit pas.
# Exemptés avec l'accord d'Adrian (13/12/2026). Liste fermée, rien ne s'y ajoute.
COMMITS_BEFORE_CHECK = {
    "906d7be6d0af372a81ca35293c66e69c81f2cee2",
    "ec38bc84946969e20104d5e1b5c42870b0d4ca21",
    "369661c8a8365647039e814abd4d28e6f8e4a0d2",
    "9f2e849deca1cbe299b12340bf5d9c5e455d8c3e",
    "b27c470b35181b6ee9e6290ed178981bbe3eb6d2",
    "2e14459f97ec50cf1bfb8aeaefda3160507ae1ba",
    "394e91565f6657412549822b784e0597970d9885",
    "979b146d1ccf8d21be9f806e52625112e7293c35",
    "e797784b9c891d7e9d75e258fb498bb95f2695a4",
}


def check_branch(name: str) -> list[str]:
    if name in ALLOWED_BRANCHES or BRANCH_RE.match(name):
        return []
    return [
        f"branche « {name} » hors convention : attendu type/F-xx-quelques-mots ou "
        f"type/quelques-mots, type parmi {', '.join(TYPES)} (CONTRIBUTING §2)"
    ]


def check_title(title: str) -> list[str]:
    if TITLE_RE.match(title.strip()):
        return []
    return [f"titre de PR « {title} » hors format type(scope): description (CONTRIBUTING §3)"]


def find_attributions(text: str) -> list[str]:
    found = []
    for pattern in ATTRIBUTION_PATTERNS:
        match = pattern.search(text)
        if match:
            found.append(match.group(0).strip())
    return found


def check_text(label: str, text: str) -> list[str]:
    return [
        f"{label} : attribution d'outil interdite « {line} » (CONTRIBUTING §3)"
        for line in find_attributions(text)
    ]


TOOL_IDENTITY_RE = re.compile(r"(?:^claude\b|noreply@anthropic\.com)", re.IGNORECASE)


def check_identity(sha: str, identities: list[str]) -> list[str]:
    return [
        f"commit {sha} : auteur ou committer « {who} » : configurer git user.name et user.email "
        "au nom d'Adrian avant de commiter (CONTRIBUTING §3)"
        for who in identities
        if TOOL_IDENTITY_RE.search(who)
    ]


def commit_identities(commit_range: str) -> list[tuple[str, list[str]]]:
    sortie = subprocess.run(
        ["git", "log", "--format=%h%x00%an <%ae>%x00%cn <%ce>%x1e", commit_range],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    result = []
    for bloc in sortie.split("\x1e"):
        bloc = bloc.strip("\n")
        if bloc:
            sha, author, committer = bloc.split("\x00")
            result.append((sha, sorted({author, committer})))
    return result


def commit_messages(commit_range: str) -> list[tuple[str, str]]:
    sortie = subprocess.run(
        ["git", "log", "--format=%H%x00%B%x1e", commit_range],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    commits = []
    for bloc in sortie.split("\x1e"):
        bloc = bloc.strip("\n")
        if bloc:
            sha, _, message = bloc.partition("\x00")
            if sha not in COMMITS_BEFORE_CHECK:
                commits.append((sha[:7], message))
    return commits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--branch", help="nom de la branche de la PR")
    parser.add_argument("--title-env", help="variable d'environnement qui contient le titre de la PR")
    parser.add_argument("--body-env", help="variable d'environnement qui contient la description")
    parser.add_argument("--commits-range", help="plage git des commits à vérifier (ex. origin/dev..HEAD)")
    args = parser.parse_args(argv)

    errors: list[str] = []
    if args.branch:
        errors += check_branch(args.branch)
    if args.title_env:
        title = os.environ.get(args.title_env, "")
        errors += check_title(title)
        errors += check_text("titre de la PR", title)
    if args.body_env:
        errors += check_text("description de la PR", os.environ.get(args.body_env, ""))
    if args.commits_range:
        for sha, message in commit_messages(args.commits_range):
            errors += check_text(f"commit {sha}", message)
        for sha, identities in commit_identities(args.commits_range):
            errors += check_identity(sha, identities)

    for error in errors:
        print(f"ERREUR : {error}", file=sys.stderr)
    if not errors:
        print("Conventions respectées.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
