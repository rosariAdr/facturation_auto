"""jetons.py — Jetons du design system : la seule source des couleurs, polices et espacements (F-35).

Toute page produite par l'outil (aujourd'hui la page de suivi, `facturation suivi`) lit ses
valeurs ici, par les variables CSS que rend `variables_css()` : aucune couleur, police ou
marge n'est écrite en dur ailleurs (décision d'Adrian du 10/12/2026 : une seule source, mieux
en cas de mise à jour).

Règles du design system :
- **un seul accent** (`accent`), réservé à ce qui attend une action d'Adrian (facture échue,
  anomalie) : l'état `urgent` est le seul à le porter ;
- **jamais la couleur seule** : chaque état porte un mot et une forme (`ETATS`), chaque origine
  d'un chiffre une forme distincte (`ORIGINES`), pour une page lisible en noir et blanc ;
- **un seul vocabulaire d'états** : fait, en cours, à faire, urgent, bloqué ;
- **trois origines** toujours visibles : calculé par le moteur, proposé par le LLM, validé par
  Adrian ;
- **hors ligne** : les polices Geist, Geist Mono et Instrument Serif sont utilisées si elles sont
  installées sur le poste, sinon les polices système de repli ; aucune police n'est téléchargée.
"""

from __future__ import annotations

from dataclasses import dataclass

COULEURS: dict[str, str] = {
    "papier": "#f5f5f5",
    "encre": "#2d3142",
    "attenue": "#4f5d75",
    "accent": "#bf4520",
    "doux": "#5a6580",
}

POLICES: dict[str, str] = {
    "texte": '"Geist", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    "chiffres": '"Geist Mono", ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", monospace',
    "titres": '"Instrument Serif", Georgia, "Times New Roman", serif',
}

ESPACEMENTS: dict[str, str] = {
    "xs": "4px",
    "s": "8px",
    "m": "16px",
    "l": "24px",
    "xl": "40px",
}

# États : le même vocabulaire partout. `urgent` est le seul état qui porte l'accent.
FAIT, EN_COURS, A_FAIRE, URGENT, BLOQUE = "fait", "en cours", "à faire", "urgent", "bloqué"


@dataclass(frozen=True)
class Forme:
    """Un état ou une origine : son mot, son symbole et sa classe CSS."""

    mot: str
    symbole: str
    classe: str


ETATS: dict[str, Forme] = {
    FAIT: Forme(FAIT, "●", "fait"),
    EN_COURS: Forme(EN_COURS, "→", "en-cours"),
    A_FAIRE: Forme(A_FAIRE, "○", "a-faire"),
    URGENT: Forme(URGENT, "▲", "urgent"),
    BLOQUE: Forme(BLOQUE, "⊘", "bloque"),
}

# Origines d'un chiffre : trois formes distinctes (carré plein, losange en pointillés, coche cerclée).
MOTEUR, LLM, ADRIAN = "moteur", "llm", "adrian"
ORIGINES: dict[str, Forme] = {
    MOTEUR: Forme("calculé par le moteur", "■", "moteur"),
    LLM: Forme("proposé par le LLM", "◇", "llm"),
    ADRIAN: Forme("validé par Adrian", "✓", "adrian"),
}


def variables_css() -> str:
    """Bloc `:root { … }` des variables CSS : `--couleur-<nom>`, `--police-<nom>`, `--espace-<nom>`."""
    lignes = [f"  --couleur-{nom}: {valeur};" for nom, valeur in COULEURS.items()]
    lignes += [f"  --police-{nom}: {valeur};" for nom, valeur in POLICES.items()]
    lignes += [f"  --espace-{nom}: {valeur};" for nom, valeur in ESPACEMENTS.items()]
    return ":root {\n" + "\n".join(lignes) + "\n}\n"
