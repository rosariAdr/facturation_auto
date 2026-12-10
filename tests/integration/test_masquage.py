"""F-26c — l'IBAN, le BIC et le SIRET masqués à l'écran et dans les journaux (ADR037 D6).

Parcours complet sur un profil fictif : tâche planifiée du 20/12/2026 (préparation et journal de la tâche),
puis les commandes lancées dans le processus (`cli.main`) : `preparer`, `apercu`, `valider`, `emettre
--dry-run` (plan), `emettre` (état d'émission), `etat` et `profil verifier`. Aucune donnée réelle : le MASTER
fictif du jeu standard, aux coordonnées remplacées par celles de ce module (IBAN à la clé de contrôle juste,
banque 99999 ; BIC de 8 caractères et SIRET inventés). Aucun LibreOffice : le PDF vient du convertisseur
fictif, donc la valeur complète se vérifie dans le classeur et par le contrôle après écriture.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import fichiers
from tests import aide_preparation as aide
from tests.aide_emission import (
    ABC, ECO, MOIS, N_ABC, ONGLET_ABC, agenda_fictif, classeur_abc, contenu_emission, emettre, faux_convertisseur, installer,
    preparer_mois, prp, valider_dans_le_journal,
)
from tests.aide_emission import pcf_restaure  # noqa: F401  (fixture)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("pcf_restaure")]

IBAN = "FR39 9999 9876 5432 1098 7654 321"
BIC = "FICTFRPP"
SIRET = "98765432100017"
ENTIERS = (IBAN, IBAN.replace(" ", ""), BIC, SIRET)
IBAN_MASQUE, BIC_MASQUE, SIRET_MASQUE = "FR39 **** **** **** **** ***4 321", "FI****PP", "987********017"
# Taux du jeu standard passé de 60 à 12,34 €/h (Q3, revue du lot 1) : l'empreinte recalculée par le code
# de fix/lot-r1, qui rendait encore 5e185c75… sur l'ancien taux, donc sans changement du calcul.
EMPREINTE_ABC_AVANT_F26C = "a783de84567895be925f27bae30c0ab19c776ed87a7c92cd08a084aa60bee30a"


def _installer(tmp_path: Path):
    p = installer(tmp_path)
    for nom, valeur in (("IBAN", IBAN), ("BIC", BIC), ("SIRET", SIRET)):
        aide.changer_info(p.master, "ROSARI", nom, valeur)
    return p


def _cli(capsys, *arguments: str) -> tuple[int, str]:
    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code
    sortie = capsys.readouterr()
    return code, sortie.out + sortie.err


def _entiers_dans(texte: str) -> list[str]:
    return [valeur for valeur in ENTIERS if valeur in texte]


def _cellules_rib(chemin: Path, onglet: str) -> set:
    ws = load_workbook(chemin, data_only=True)[onglet]
    return {c.value for ligne in ws.iter_rows() for c in ligne if c.value is not None}


def test_f26c_parcours_complet_aucune_sortie_ni_journal_ne_montre_les_coordonnees(tmp_path, monkeypatch, capsys):
    """F-26c (critère d'acceptation) — sur tout un parcours fictif, aucune sortie console (aperçus, plan et état
    d'émission, `etat`, `profil verifier`) ni aucun journal ou aperçu texte ne contient l'IBAN (avec ou sans
    espaces), le BIC ou le SIRET entier ; l'aperçu les montre masqués. Le classeur, le MASTER et le brouillon
    gardent la valeur complète, et le contrôle après écriture, qui la compare, laisse la facture partir."""
    from facturation import chemins, planification

    faux_convertisseur(monkeypatch)
    agenda_fictif(monkeypatch)  # `valider` relit l'agenda
    p = _installer(tmp_path)
    agenda = tmp_path / "agenda_fictif.ics"
    agenda.write_bytes(contenu_emission())
    profil = ("--profil", str(p.chemin))

    tache = planification.executer_tache(p.chemin, maintenant=aide.MAINTENANT, notifier=lambda titre, message: True,
                                         attendre=lambda secondes: None, contenu_ics=contenu_emission())
    assert tache.code in (0, 3) and tache.actions, tache
    sorties = [_cli(capsys, "preparer", "--mois", MOIS, "--fichier", str(agenda), *profil),
               _cli(capsys, "apercu", "--mois", MOIS, *profil),
               _cli(capsys, "apercu", "--mois", MOIS, "--facture", "F1", *profil)]
    for b in prp().lire_preparation(p, MOIS).brouillons:
        sorties.append(_cli(capsys, "valider", "--mois", MOIS, "--facture", b.identifiant, "--oui",
                            "--empreinte", b.empreinte[:8], *profil))
    sorties += [_cli(capsys, "emettre", "--mois", MOIS, "--fichier", str(agenda), "--dry-run", "--oui", *profil),
                _cli(capsys, "emettre", "--mois", MOIS, "--fichier", str(agenda), "--oui", *profil),
                _cli(capsys, "etat", "--mois", MOIS, *profil),
                _cli(capsys, "profil", "verifier", *profil)]

    console = "\n".join(texte for _, texte in sorties)
    assert _entiers_dans(console) == [], console
    assert IBAN_MASQUE in console and BIC_MASQUE in console and SIRET_MASQUE in console, console
    assert "émise" in sorties[-2][1] and N_ABC in sorties[-2][1], "\n=====\n".join(f"{c}: {t}" for c, t in sorties)
    journaux = sorted(f for f in tmp_path.rglob("*") if f.suffix in (".jsonl", ".txt", ".log", ".csv"))
    assert chemins.journal_tache(p.chemin) in journaux and any(f.suffix == ".txt" for f in journaux), journaux
    fuites = {f.relative_to(tmp_path).as_posix(): _entiers_dans(f.read_text(encoding="utf-8")) for f in journaux}
    assert {f: v for f, v in fuites.items() if v} == {}, fuites

    assert {IBAN, BIC, SIRET} <= _cellules_rib(classeur_abc(p), ONGLET_ABC)
    assert {IBAN, BIC, SIRET} <= _cellules_rib(p.master, "Coordonnées")
    relus = {b.identifiant: b for b in prp().lire_preparation(p, MOIS).brouillons}
    assert relus[ABC].info == {"SIRET": SIRET, "IBAN": IBAN, "BIC": BIC}


def test_f26c_empreinte_et_brouillon_inchanges(tmp_path):
    """F-26c (garde) — le masquage ne touche ni le contenu d'un brouillon ni son empreinte : celle du brouillon
    ABC du jeu standard est celle calculée sur `dev` avant F-26c (e2c2f5c, recalculée pour le taux fictif de Q3), et le brouillon garde le SIRET,
    l'IBAN et le BIC complets. Sinon, un brouillon déjà validé serait refusé à l'émission."""
    p = installer(tmp_path)
    abc = aide.brouillon(aide.preparer(p), ABC)
    assert abc.info == {"SIRET": aide.SIRET_FICTIF, "IBAN": aide.IBAN_FICTIF, "BIC": aide.BIC_FICTIF}
    assert abc.empreinte == prp().empreinte_brouillon(abc) == EMPREINTE_ABC_AVANT_F26C


def test_f26c_ecart_avec_le_brouillon_valide_masque(tmp_path, monkeypatch):
    """F-26c — l'écart entre l'onglet émis et le brouillon validé (état et journal d'émission) compare l'IBAN
    complet, mais l'affiche masqué : ni l'IBAN validé ni celui trouvé dans l'onglet ne s'y lisent en entier."""
    from facturation import emission

    faux_convertisseur(monkeypatch)
    p = _installer(tmp_path)
    prep = preparer_mois(p)
    valider_dans_le_journal(p, prep, ABC, ECO)
    emettre(p)
    wb = load_workbook(classeur_abc(p))
    ws = wb[ONGLET_ABC]
    autre = "FR76 0000 0000 0000 0000 0000 000"
    cellule = next(c for ligne in ws.iter_rows() for c in ligne if c.value == IBAN)
    cellule.value = autre

    ecarts = emission._ecarts_brouillon(ws, aide.brouillon(prep, ABC))

    assert len(ecarts) == 1 and ecarts[0].startswith("ERREUR sur cellule iban"), ecarts
    assert IBAN_MASQUE in ecarts[0] and "FR76 **** **** **** **** ***0 000" in ecarts[0], ecarts
    assert _entiers_dans(ecarts[0]) == [] and autre not in ecarts[0], ecarts
    assert fichiers.masquer_secrets(ecarts[0]) == ecarts[0]


def test_f26c_journal_masque_l_iban_d_un_message(tmp_path):
    """F-26c (filet) — un événement dont un champ cite l'IBAN, avec ou sans espaces (message d'une erreur imprévue,
    trace), s'écrit au journal l'IBAN masqué : tout journal passe par `masquer_secrets`."""
    from facturation import journal

    chemin = tmp_path / "journal_tache.jsonl"
    journal.ajouter_evenement(chemin, "echec", poste="poste-fictif", entite="ROSARI", execution="0123456789ab",
                              type_erreur="ValueError", message=f"IBAN refusé : {IBAN}",
                              trace=f"Traceback (fictif)\nValueError: {IBAN.replace(' ', '')}")
    texte = chemin.read_text(encoding="utf-8")
    assert _entiers_dans(texte) == [] and IBAN_MASQUE in texte, texte
