"""Mois de référence fictifs (F-70) : des mois complets, émis par le parcours de l'outil, puis figés et rejoués.

Aucune donnée réelle : écoles, codes, taux, références de contrat et de bon de commande inventés ; agenda
.ics fictif construit à la volée (`tests.aide_preparation.ics`) ; MASTER fictif par les fabriques de
`tests.conftest` (`creer_master`, via `tests.aide_preparation.master_standard`). Chaque jeu reproduit un cas
réel connu de la facturation :

| Jeu | Mois | Cas couverts |
|---|---|---|
| `JURY_TRANCHES` | 2026-09 | séances à l'agenda (ABC) ; jury au forfait : 7 h d'agenda → 7,5 h (JUR, F-13) ; mode tranches (TRA, F-13b) ; réunion exclue par décision |
| `BON_COMMANDE_DELAI` | 2026-10 | école à bon de commande, une facture par ligne de bon, colonne Jour masquée (BCO, F-14) ; délai « le 15 du mois suivant » (QZE, F-69) |
| `COURS_AJOUTE` | 2026-11 | cours ajouté en cours d'année, facturé sous le même contrat et le même bon de commande (CRS), à la suite d'une facture d'octobre déjà au MASTER (R_CRS001) |

`emettre_mois` émet le mois fictif comme le parcours e2e (F-33), sans navigateur, par la commande
`facturation` : `preparer` → `decisions appliquer --oui` (fichier fixe, à la place du LLM) → `preparer` →
`valider --oui --empreinte` → `emettre --oui` (PDF par le convertisseur fictif des tests d'émission).
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from facturation import config
from tests import aide_preparation as ap

S = ap.SeanceFictive


def commande(*arguments: str) -> tuple[int, str]:
    """Lance `facturation …` (`cli.main`) ; rend (code, sortie standard + sortie d'erreur)."""
    from facturation import cli

    sortie, erreurs = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreurs):
        try:
            code = cli.main(list(arguments))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, sortie.getvalue() + erreurs.getvalue()


def sortie_json(*arguments: str) -> tuple[int, dict]:
    """Lance une commande `--json` ; rend (code, document JSON de la sortie standard)."""
    from facturation import cli

    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = cli.main(list(arguments))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, json.loads(sortie.getvalue())


def ajouter_destinataires(chemin_master: Path, *codes: str) -> None:
    """Ajoute à `Coordonnées` une ligne `Destinataire` fictive par code (dénomination et adresse inventées)."""
    wb = load_workbook(chemin_master)
    ws = wb["Coordonnées"]
    for code in codes:
        ws.append(["Destinataire", code, f"ÉCOLE FICTIVE {code}", f"{len(code)} rue de l'Essai",
                   "00000 VILLE-FICTIVE", "France", f"compta@{code.lower()}.example"])
    wb.save(chemin_master)


def ajouter_tranches(chemin_master: Path, ecole: str, grille: str) -> None:
    """Colonne facultative « Tranches » de `Règles_facturation` (F-13b), remplie pour l'école."""
    wb = load_workbook(chemin_master)
    ws = wb["Règles_facturation"]
    colonne = ws.max_column + 1
    ws.cell(1, colonne, "Tranches")
    for rang in range(2, ws.max_row + 1):
        if ws.cell(rang, 1).value == ecole:
            ws.cell(rang, colonne, grille)
    wb.save(chemin_master)


@dataclass(frozen=True)
class Jeu:
    """Un mois fictif complet : agenda, MASTER et décisions fixes ; `attendus` : N° → (école, total HT)."""

    nom: str
    mois: str
    seances: Sequence[ap.SeanceFictive]
    master: dict[str, Any]
    destinataires: Sequence[str] = ()
    tranches: dict[str, str] = field(default_factory=dict)
    decisions: Callable[[], list[dict[str, Any]]] = list
    attendus: dict[str, tuple[str, str]] = field(default_factory=dict)


def _ecole(code: str) -> dict[str, str]:
    return {"École": f"ÉCOLE FICTIVE {code}", "Code facturation": code}


def _decision(nature: str, cible: str, **champs: Any) -> dict[str, Any]:
    return {"nature": nature, "cible": cible, "confiance": 0.95, "modele": "decisions-fixes-f70",
            "source": {"piece": "jeu fictif", "raisonnement": "décision fixe du mois de référence"}, **champs}


# ── 2026-09 : agenda, jury au forfait, tranches ─────────────────────────────────────────────────────────
REUNION_SEPT = S("sept-reunion", "2026-09-16", "13:00", "14:00", "Réunion pédagogique")
JURY_TRANCHES = Jeu(
    nom="jury-tranches",
    mois="2026-09",
    seances=(
        S("sept-abc-1", "2026-09-08", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
        S("sept-abc-2", "2026-09-22", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
        S("sept-jur-1", "2026-09-24", "09:00", "16:00", "Jury de soutenance"),            # 7 h → 7,5 h
        S("sept-tra-1", "2026-09-10", "09:00", "11:15", "Algèbre B1"),                    # tranche 9 h–11 h : 2 h
        S("sept-tra-2", "2026-09-17", "09:00", "13:15", "Algèbre B1"),                    # deux tranches : 4 h
        REUNION_SEPT,
    ),
    master={
        "regles": [ap.regle("ABC", **{"Délai de paiement": "45 jours fin de mois"}), ap.regle("JUR"),
                   ap.regle("TRA")],
        "correspondances": [
            ap.correspondance("#ABC-M1-STATS", "code", "ABC", "Statistiques", "M1"),
            ap.correspondance("Jury de soutenance", "exact", "JUR", "Jury", "M2", mode="forfait", valeur=7.5),
            ap.correspondance("Algèbre B1", "exact", "TRA", "Algèbre", "B1", mode="tranches"),
        ],
        "tarifs": [ap.tarif("ABC", "Statistiques", "M1", 12.34), ap.tarif("JUR", "Jury", "M2", 40),
                   ap.tarif("TRA", "Algèbre", "B1", 30)],
        "ecoles": [_ecole("ABC"), _ecole("JUR"), _ecole("TRA")],
        "factures": [],
    },
    destinataires=("JUR", "TRA"),
    tranches={"TRA": "09:00-11:00=2 ; 11:15-13:15=2"},
    decisions=lambda: [_decision("exclure", ap.cle(REUNION_SEPT), raison="réunion interne non facturée")],
    attendus={"R_ABC001": ("ABC", "74.04"), "R_JUR001": ("JUR", "300.00"), "R_TRA001": ("TRA", "180.00")},
)

# ── 2026-10 : bon de commande (une facture par ligne), délai « le 15 du mois suivant » ─────────────────
BC_LIGNE_1, BC_LIGNE_2 = "BC-FICTIF-0001 L1", "BC-FICTIF-0001 L2"
BON_COMMANDE_DELAI = Jeu(
    nom="bon-commande-delai",
    mois="2026-10",
    seances=(
        S("oct-bco-1", "2026-10-06", "09:00", "12:00", "Gestion de projet M1"),
        S("oct-bco-2", "2026-10-13", "09:00", "12:00", "Gestion de projet M1"),
        S("oct-bco-3", "2026-10-08", "14:00", "16:00", "Finance M2"),
        S("oct-qze-1", "2026-10-15", "10:00", "12:00", "Économétrie L3"),
        S("oct-qze-2", "2026-10-29", "10:00", "12:00", "Économétrie L3"),
    ),
    master={
        "regles": [
            ap.regle("BCO", **{"N° de contrat": "LIGNE-1", "Une facture par contrat": "oui",
                               "Bon de commande requis": "oui", "Colonne Jour": "masquée"}),
            ap.regle("BCO", **{"N° de contrat": "LIGNE-2", "Une facture par contrat": "oui",
                               "Bon de commande requis": "oui", "Colonne Jour": "masquée"}),
            ap.regle("QZE", **{"Délai de paiement": "le 15 du mois suivant"}),
        ],
        "correspondances": [
            ap.correspondance("Gestion de projet M1", "exact", "BCO", "Gestion de projet", "M1"),
            ap.correspondance("Finance M2", "exact", "BCO", "Finance", "M2"),
            ap.correspondance("Économétrie L3", "exact", "QZE", "Économétrie", "L3"),
        ],
        "tarifs": [ap.tarif("BCO", "Gestion de projet", "M1", 50, "LIGNE-1"),
                   ap.tarif("BCO", "Finance", "M2", 55, "LIGNE-2"),
                   ap.tarif("QZE", "Économétrie", "L3", 35)],
        "ecoles": [_ecole("BCO"), _ecole("QZE")],
        "factures": [],
    },
    destinataires=("BCO", "QZE"),
    decisions=lambda: [_decision("bon_commande", "BCO-2026-10-LIGNE1", bon_commande=BC_LIGNE_1),
                       _decision("bon_commande", "BCO-2026-10-LIGNE2", bon_commande=BC_LIGNE_2)],
    attendus={"R_BCO001": ("BCO", "300.00"), "R_BCO002": ("BCO", "110.00"), "R_QZE001": ("QZE", "140.00")},
)

# ── 2026-11 : cours ajouté en cours d'année, même contrat et même bon de commande ──────────────────────
BC_CRS = "BC-FICTIF-0002"
COURS_AJOUTE = Jeu(
    nom="cours-ajoute",
    mois="2026-11",
    seances=(
        S("nov-crs-1", "2026-11-04", "09:00", "12:00", "Statistiques M1"),
        S("nov-crs-2", "2026-11-18", "09:00", "12:00", "Statistiques M1"),
        S("nov-crs-3", "2026-11-25", "14:00", "16:00", "Remise à niveau M1"),       # module ajouté en novembre
    ),
    master={
        "regles": [ap.regle("CRS", **{"N° de contrat": "CT-FICTIF-01", "Bon de commande requis": "oui"})],
        "correspondances": [
            ap.correspondance("Statistiques M1", "exact", "CRS", "Statistiques", "M1"),
            ap.correspondance("Remise à niveau M1", "exact", "CRS", "Remise à niveau", "M1"),
        ],
        "tarifs": [ap.tarif("CRS", "Statistiques", "M1", 45, "CT-FICTIF-01"),
                   ap.tarif("CRS", "Remise à niveau", "M1", 45, "CT-FICTIF-01")],
        "ecoles": [_ecole("CRS")],
        # Facture d'octobre déjà émise : novembre suit la série (R_CRS002).
        "sessions": [{"Date_log": "2026-11-01", "École": "CRS", "Période_facture": "Octobre 2026",
                      "N°_Facture": "R_CRS001", "Date_séance": datetime(2026, 10, 14), "Début": "09:00",
                      "Fin": "12:00", "Durée_h": 3, "Promotion": "M1", "Module / UE": "Statistiques", "Taux": 45,
                      "Total HT": 135, "Summary calendrier verbatim": "Statistiques M1"}],
        "factures": [{"N° facture": "R_CRS001", "École": "CRS", "Contrat": "CT-FICTIF-01", "Période": "Octobre 2026",
                      "Date d'émission": datetime(2026, 11, 1), "Échéance": datetime(2026, 12, 1), "Total HT": 135,
                      "Statut": "émise"}],
    },
    destinataires=("CRS",),
    decisions=lambda: [_decision("bon_commande", "CRS-2026-11", bon_commande=BC_CRS)],
    attendus={"R_CRS002": ("CRS", "360.00")},
)

JEUX = (JURY_TRANCHES, BON_COMMANDE_DELAI, COURS_AJOUTE)


@dataclass
class MoisEmis:
    """Un mois fictif émis : profil, agenda et arguments communs des commandes."""

    profil: config.Profil
    agenda: Path
    jeu: Jeu

    @property
    def commun(self) -> tuple[str, ...]:
        return ("--profil", str(self.profil.chemin))


def installer(tmp_path: Path, jeu: Jeu) -> MoisEmis:
    """Racine fictive du jeu (`tmp_path/donnees`), profil et agenda .ics."""
    # Une ligne de `Cours` par tarif, aux heures dispensées larges : l'émission tient le suivi sans avertir.
    cours = [[t["École"], t["Module / Matière"], t["Classe / Programme"], 100, 100, 0, 100, "", "", "En cours"]
             for t in jeu.master["tarifs"]]
    p = ap.installer(tmp_path, cours=cours, **jeu.master)
    if jeu.destinataires:
        ajouter_destinataires(p.master, *jeu.destinataires)
    for ecole, grille in jeu.tranches.items():
        ajouter_tranches(p.master, ecole, grille)
    agenda = tmp_path / f"agenda_{jeu.nom}.ics"
    agenda.write_bytes(ap.ics(jeu.seances))
    return MoisEmis(p, agenda, jeu)


def emettre_mois(tmp_path: Path, jeu: Jeu) -> MoisEmis:
    """Émet le mois fictif par le parcours de l'outil, sans navigateur ni LibreOffice (convertisseur PDF
    fictif) ; vérifie les N° et totaux émis."""
    import pytest

    from tests.aide_emission import faux_convertisseur

    with pytest.MonkeyPatch.context() as monkeypatch:
        faux_convertisseur(monkeypatch)
        return _emettre(tmp_path, jeu)


def _emettre(tmp_path: Path, jeu: Jeu) -> MoisEmis:
    m = installer(tmp_path, jeu)
    mois = ("--mois", jeu.mois)
    agenda = ("--fichier", str(m.agenda))
    code, sortie = commande("preparer", *mois, *agenda, "--json", *m.commun)
    assert code in (0, 3), sortie
    decisions = jeu.decisions()
    if decisions:
        fichier = tmp_path / f"decisions_{jeu.nom}.json"
        fichier.write_text(json.dumps({"version_format": 1, "mois": jeu.mois, "decisions": decisions},
                                      ensure_ascii=False), encoding="utf-8")
        code, sortie = commande("decisions", "appliquer", str(fichier), "--oui", "--json", *m.commun)
        assert code == 0, sortie
        code, sortie = commande("preparer", *mois, *agenda, "--json", *m.commun)
    prep = json.loads(sortie)
    assert prep["a_classer"] == [], prep["a_classer"]
    for b in prep["brouillons"]:
        assert b["blocages"] == [], (b["identifiant"], b["blocages"])
        code, sortie = commande("valider", *mois, "--facture", b["identifiant"], "--oui",
                                "--empreinte", b["empreinte"][:12], *agenda, *m.commun)
        assert code in (0, 3) and "« oui » enregistré" in sortie, sortie
    code, sortie = commande("emettre", *mois, *agenda, "--oui", *m.commun)
    assert code == 0, sortie
    code, sortie = commande("registre", "--mois", jeu.mois, "--json", *m.commun)
    emises = {f["n_facture"]: (f["ecole"], Decimal(f["total_ht"])) for f in json.loads(sortie)["factures"]}
    assert emises == {n: (e, Decimal(t)) for n, (e, t) in jeu.attendus.items()}, sortie
    return m


def copier(emis: MoisEmis, tmp_path: Path) -> MoisEmis:
    """Copie d'un mois émis (racine de données et agenda) dans `tmp_path`, avec son propre profil : chaque
    test part du même mois émis sans le refaire."""
    racine = tmp_path / "donnees"
    shutil.copytree(emis.profil.racine, racine)
    agenda = tmp_path / emis.agenda.name
    shutil.copy2(emis.agenda, agenda)
    return MoisEmis(ap.profil(tmp_path, racine), agenda, emis.jeu)
