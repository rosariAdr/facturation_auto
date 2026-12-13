"""sorties_json.py — Sorties `--json` des commandes de lecture (F-61).

Chaque sortie est un objet JSON écrit sur la sortie standard, en UTF-8, avec l'enveloppe :
`version_format` (`VERSION_FORMAT`), `commande`, `entite`, `code` (le code de retour de la
commande), puis les champs propres à la commande. Une erreur donne la même enveloppe avec
`erreur` (le message, aussi écrit sur la sortie d'erreur comme sans `--json`). Toutes les chaînes
passent par `journal.masquer` : aucune adresse n'y apparaît, sauf dans l'objet et le corps des mails de
`brouillons`, qui sont le texte à envoyer. Les montants sont des textes décimaux
(« 111.06 »), les dates en ISO. Format complet : `references/FORMAT_DECISIONS.md`.

Sans `--json`, l'affichage des commandes ne change pas.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from facturation import fichiers, journal

VERSION_FORMAT = 1


def document(commande: str, entite: str | None, code: int, **donnees: Any) -> dict[str, Any]:
    """Enveloppe commune, valeurs converties en JSON et masquées."""
    return journal.masquer(fichiers.en_json({"version_format": VERSION_FORMAT, "commande": commande,
                                             "entite": entite, "code": code, **donnees}))


def ecrire(doc: Mapping[str, Any]) -> None:
    """Écrit le document sur la sortie standard (UTF-8, indenté, clés dans l'ordre d'insertion)."""
    if hasattr(sys.stdout, "reconfigure"):   # redirigée sous Windows, elle serait en cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


def sortir(commande: str, entite: str | None, code: int, **donnees: Any) -> int:
    """`ecrire(document(...))`, puis rend `code` (pour `return sortir(...)`)."""
    ecrire(document(commande, entite, code, **donnees))
    return code


def erreur(commande: str, entite: str | None, message: str, code: int = 1) -> int:
    """Document d'erreur ; rend `code`."""
    return sortir(commande, entite, code, erreur=str(message))


# ──────────────────────────────────────────────────────────────────────
# Préparation du mois
# ──────────────────────────────────────────────────────────────────────


def preparation(preparation, *, etats: Mapping[str, str], taches: Sequence[str], dossier) -> dict[str, Any]:
    """Champs de `preparer --json` et `apercu --json` : ce que montre l'aperçu global, en données."""
    from facturation import chemins
    from facturation import preparation as prp

    courts = {cle: court for court, cle in prp.numeros_courts(preparation).items()}
    brouillons = []
    for b in preparation.brouillons:
        brouillons.append({
            "identifiant": b.identifiant, "numero_court": courts.get(b.identifiant, ""), "ecole": b.ecole,
            "ecole_label": b.ecole_label, "statut": b.statut, "etat": etats.get(b.identifiant, ""),
            "periode": {"du": b.periode[0], "au": b.periode[1], "libelle": b.periode_label},
            "contrat": b.contrat, "bon_commande": b.bon_commande, "date_emission": b.date_emission,
            "echeance": b.echeance, "numero_probable": b.numero_probable, "total_heures": b.total_heures,
            "total_ht": b.total_ht, "empreinte": b.empreinte, "blocages": list(b.blocages),
            "avertissements": list(b.avertissements),
            "lignes": [{
                "cle_seance": l.cle_seance, "numero_court": courts.get(l.cle_seance, ""), "date": l.date,
                "debut": l.debut, "fin": l.fin, "intitule": l.intitule, "module": l.module,
                "promotion": l.promotion, "cle_tarif": l.cle_tarif, "classee_par": l.classee_par,
                "heures": l.heures, "taux": l.taux, "montant": l.montant,
            } for l in b.lignes],
        })
    return {
        "mois": preparation.mois, "prepare_le": preparation.prepare_le, "dossier": dossier,
        "a_faire": list(taches), "brouillons": brouillons,
        "a_classer": [{
            "cle_seance": chemins.cle_seance(a.seance), "numero_court": courts.get(chemins.cle_seance(a.seance), ""),
            "date": a.seance.date, "debut": a.seance.debut, "fin": a.seance.fin, "intitule": a.seance.intitule,
            "raison": a.raison,
        } for a in preparation.a_classer],
        "deja_facturees": [{"cle_seance": d.cle_seance, "ecole": d.ecole, "date": d.date, "n_facture": d.n_facture,
                            "certitude": d.certitude} for d in preparation.deja_facturees],
        "exclues": [{"cle_seance": e.cle_seance, "ecole": e.ecole, "raison": e.raison, "decision": e.decision}
                    for e in preparation.exclues],
        "ecoles_sans_regle": list(preparation.ecoles_sans_regle),
        "ecoles_non_preparees": [{"ecole": e.ecole, "raison": e.raison} for e in preparation.ecoles_non_preparees],
        "modules_in_progress": [{"school": m.school, "contract": m.contract, "first_session": m.first_session,
                                 "last_session": m.last_session, "sessions": m.sessions}
                                for m in preparation.modules_in_progress],
        "deja_emises": [{"identifiant": i, "n_facture": n, "change": c} for i, n, c in preparation.deja_emises],
    }
