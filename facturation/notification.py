"""notification.py — Notifications Windows de la tâche planifiée (F-20, ADR027).

Une notification dit des nombres, le mois et la commande à lancer, **sans montant ni nom ni code
d'école** : elle peut s'afficher sur l'écran de verrouillage (Q-H4). Exemple :

    Factures de décembre : 2 à valider, 1 bloquée, 2 créneaux à classer.
    Lancez : facturation valider --mois 2026-12

`notifier` affiche un toast WinRT par PowerShell, sous l'identifiant d'application de PowerShell.
Le script est fixe : le titre et le message passent par les variables d'environnement
`FACTURATION_TITRE` et `FACTURATION_MESSAGE`, jamais dans le texte du script (anti-injection).

Contrat : contrats des vagues 3 à 5, § 11.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING

from facturation import chemins

if TYPE_CHECKING:
    from facturation.planification import Action
    from facturation.validation import Reste

DRAPEAUX_POWERSHELL = (
    "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
)
# Identifiant d'application (AUMID) de Windows PowerShell : un toast exige une application connue.
_APPLICATION = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_SCRIPT = "; ".join((
    "$ErrorActionPreference = 'Stop'",
    "$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]",
    "$modele = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
    "[Windows.UI.Notifications.ToastTemplateType]::ToastText02)",
    "$textes = $modele.GetElementsByTagName('text')",
    "$null = $textes.Item(0).AppendChild($modele.CreateTextNode($env:FACTURATION_TITRE))",
    "$null = $textes.Item(1).AppendChild($modele.CreateTextNode($env:FACTURATION_MESSAGE))",
    f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{_APPLICATION}')"
    ".Show([Windows.UI.Notifications.ToastNotification]::new($modele))",
))


def notifier(titre: str, message: str, *, delai_s: int = 30,
             lancer: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> bool:
    """Affiche une notification Windows ; True si PowerShell a rendu 0. Hors Windows : False.

    Ne lève jamais : un lancement impossible, un délai dépassé ou un code non nul rendent False.
    """
    if sys.platform != "win32":
        return False
    env = {**os.environ, "FACTURATION_TITRE": titre, "FACTURATION_MESSAGE": message}
    try:
        resultat = lancer(
            ["powershell.exe", *DRAPEAUX_POWERSHELL, _SCRIPT], env=env, capture_output=True, timeout=delai_s,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # aucune console sous pythonw
        )
    except Exception:  # noqa: BLE001 — une notification ne fait jamais échouer la tâche
        return False
    return getattr(resultat, "returncode", 1) == 0


def _pluriel(n: int, singulier: str, pluriel: str) -> str:
    return f"{n} {singulier if n == 1 else pluriel}"


def texte_notification(action: "Action", *, reste: "Reste", echues: int = 0, signalements: int = 0) -> tuple[str, str]:
    """(titre, message) d'une préparation ou d'un rappel : des nombres, le mois et la commande.

    Le motif de l'action (qui peut nommer une école à cycle) n'entre jamais dans le texte.
    """
    debut, _ = chemins.mois_valide(action.mois)
    nom = chemins.NOMS_MOIS[debut.month - 1]
    de = "d'" if nom[0] in "aeiou" else "de "
    comptes = [
        (len(reste.a_valider), "à valider", "à valider"),
        (len(reste.a_revalider), "à revalider", "à revalider"),
        (len(reste.a_corriger), "à corriger", "à corriger"),
        (len(reste.bloquees), "bloquée", "bloquées"),
        (reste.a_classer, "créneau à classer", "créneaux à classer"),
    ]
    parties = [_pluriel(n, s, p) for n, s, p in comptes if n]
    message = f"Factures {de}{nom} : {', '.join(parties) if parties else 'rien en attente'}."
    suivi = [_pluriel(n, s, p) for n, s, p in ((echues, "facture échue", "factures échues"),
                                              (signalements, "signalement ouvert", "signalements ouverts")) if n]
    if suivi:
        message += f" Aussi : {', '.join(suivi)}."
    message += f" Lancez : facturation valider --mois {action.mois}"
    titre = "Facturation — brouillons préparés" if action.nature == "préparer" else "Facturation — rappel"
    return titre, message


def texte_date_limite_illisible(nombre: int, *, jour: int) -> tuple[str, str]:
    """(titre, message) d'une `Date limite d'envoi` illisible, sans code d'école (Q-H4) : la commande
    `facturation profil verifier` nomme l'école, l'onglet et la colonne à corriger."""
    return ("Facturation — date limite illisible",
            f"{_pluriel(nombre, 'école à cycle', 'écoles à cycle')} : date limite d'envoi illisible, préparation "
            f"le {jour} avec les autres. Lancez : facturation profil verifier")


def texte_echec() -> tuple[str, str]:
    """(titre, message) d'une exécution en échec : « Facturation — échec : voir le journal »."""
    return "Facturation — échec", "Voir le journal de la tâche (journal_tache.jsonl, à côté du profil)."
