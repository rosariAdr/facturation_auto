"""F-64 — Limites du rejeu vues au premier rejeu sur les vraies données : ce qui n'est pas un défaut de facturation
ne compte pas comme un écart.

Sur des mois de référence fictifs émis par l'outil (`tests.recette.mois.jeux`), puis figés et rejoués :
- école à bon de commande sans décision `bon_commande` dans la copie : la référence est reprise de la facture
  émise par une décision de la copie (même chemin que `decisions appliquer`), zéro écart, une info ; une
  référence différente fournie par `--decisions` prime et reste un écart ;
- facture dont toutes les séances sont hors du mois rejoué : « non rejouable », info, pas d'écart ; facture
  dont une partie des séances est hors du mois : seules celles du mois sont comparées, les autres sont des
  infos ;
- école passée « Plus tard » dans `Règles_facturation` au moment du rejeu : info « école hors du lot ou
  reportée », pas d'écart ;
- compteur « séances reconnues / séances des factures rejouables », dans le rapport et le résumé.

Gardes cassées une fois (CONTRIBUTING § 7), chacune rouge puis rétablie :
- reprise du bon de commande désactivée (aucun bon manquant cherché) → `test_po_taken_from_issued_invoice` et
  `test_po_from_decisions_file_wins` rouges (blocage et bon de commande en écart) ;
- décisions actives de la copie ignorées par la reprise → `test_po_from_decisions_file_wins` rouge (la
  référence du fichier ne primait plus) ;
- classement « hors du mois » désactivé (`SchoolScope.in_window` toujours vrai) →
  `test_invoice_with_sessions_of_another_month`, `test_old_expected_file_without_marker_is_still_classified`
  et `test_invoice_partly_outside_the_month` rouges ;
- test « hors du lot » désactivé (`out_of_batch` toujours faux) → `test_school_postponed_is_info` rouge ;
- compteur compté sur toutes les séances attendues → `test_recognised_sessions_counter` rouge.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from facturation import chemins, rejeu
from tests.aide_emission import pcf_restaure  # noqa: F401 — fixture
from tests.recette.mois import jeux

pytestmark = [pytest.mark.recette, pytest.mark.usefixtures("pcf_restaure")]


@pytest.fixture(scope="module")
def september(tmp_path_factory) -> jeux.MoisEmis:
    return jeux.emettre_mois(tmp_path_factory.mktemp("september"), jeux.JURY_TRANCHES)


@pytest.fixture(scope="module")
def october(tmp_path_factory) -> jeux.MoisEmis:
    return jeux.emettre_mois(tmp_path_factory.mktemp("october"), jeux.BON_COMMANDE_DELAI)


def _replay(m: jeux.MoisEmis, retouche=None, **options):
    return rejeu.rejouer(m.profil, m.jeu.mois, contenu_ics=m.agenda.read_bytes(), retouche=retouche, **options)


def _gaps(report, gravity=rejeu.ECART) -> set[tuple[str, str]]:
    return {(e.nature, e.n_facture) for e in report.ecarts if e.gravite == gravity}


def _append_row(path: Path, sheet: str, values: dict) -> None:
    """Ajoute une ligne à l'onglet, valeurs rangées par en-tête (MASTER fictif)."""
    wb = load_workbook(path)
    ws = wb[sheet]
    headers = [c.value for c in ws[1]]
    ws.append([values.get(h) for h in headers])
    wb.save(path)


def _drop_po_decisions(profile) -> None:
    """Retire, du journal du mois de la copie, les décisions `bon_commande` : comme un mois passé dont la
    référence avait été écrite autrement à l'époque."""
    journal = chemins.journal_mois(profile, "2026-10")
    kept = [line for line in journal.read_text("utf-8").splitlines()
            if json.loads(line).get("nature") != "bon_commande"]
    journal.write_text("".join(f"{line}\n" for line in kept), encoding="utf-8")


def _session(number: str, school: str, period: str, day: datetime, start: str, end: str, hours: float,
             rate: float, label: str, module: str, promotion: str) -> dict:
    return {"Date_log": "2026-10-01", "École": school, "Période_facture": period, "N°_Facture": number,
            "Date_séance": day, "Début": start, "Fin": end, "Durée_h": hours, "Promotion": promotion,
            "Module / UE": module, "Taux": rate, "Total HT": hours * rate, "Summary calendrier verbatim": label}


# ── Bon de commande ───────────────────────────────────────────────────────────────────────────────────


def test_po_taken_from_issued_invoice(october, tmp_path):
    m = jeux.copier(october, tmp_path)
    rejeu.figer(m.profil, "2026-10")
    report = _replay(m, _drop_po_decisions, garder_copie=True)
    try:
        journal = report.copie / "donnees" / "ROSARI" / chemins.DOSSIER_SORTIES / "2026-10" / chemins.NOM_JOURNAL
        added = [json.loads(line) for line in journal.read_text("utf-8").splitlines()
                 if json.loads(line).get("nature") == "bon_commande"]
    finally:
        rejeu._supprimer_arbre(report.copie)
    # Même format que `decisions appliquer` : événement `decision` du journal du mois de la copie, avec provenance.
    assert sorted((d["type"], d["cible"], d["valeurs"]["bon_commande"], d["source"], d["modele"]) for d in added) == [
        ("decision", "BCO-2026-10-LIGNE1", jeux.BC_LIGNE_1, "facture émise R_BCO001", rejeu.MODELE_REJEU),
        ("decision", "BCO-2026-10-LIGNE2", jeux.BC_LIGNE_2, "facture émise R_BCO002", rejeu.MODELE_REJEU)]
    assert not (rejeu.dossier_recette(m.profil).parent / chemins.DOSSIER_SORTIES / "2026-10" / chemins.NOM_JOURNAL
                ).read_text("utf-8").count("facture émise")   # la vraie racine n'a rien reçu
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
    taken = sorted((e.n_facture, e.obtenu) for e in report.ecarts if e.nature == rejeu.BON_COMMANDE_REPRIS)
    assert taken == [("R_BCO001", jeux.BC_LIGNE_1), ("R_BCO002", jeux.BC_LIGNE_2)]
    assert all(e.gravite == rejeu.INFO for e in report.ecarts if e.nature == rejeu.BON_COMMANDE_REPRIS)
    assert "bon de commande repris de la facture émise" in rejeu.resume_texte(report)
    assert report.bons_repris == {"R_BCO001": jeux.BC_LIGNE_1, "R_BCO002": jeux.BC_LIGNE_2}


def test_po_from_decisions_file_wins(october, tmp_path):
    """Le fichier de décisions prime : une référence différente de la facture émise reste un écart ; un bon
    absent du fichier est repris de la facture émise."""
    m = jeux.copier(october, tmp_path)
    rejeu.figer(m.profil, "2026-10")
    code, output = jeux.commande("decisions", "journal", "--mois", "2026-10", *m.commun)
    assert code == 0, output
    export = json.loads(output)
    for decision in export["decisions"]:
        if decision["cible"].endswith("LIGNE2"):
            decision["bon_commande"] = "BC-FICTIF-9999"
    decisions = tmp_path / "decisions.json"
    decisions.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    report = _replay(m, decisions=decisions)
    assert _gaps(report) == {(rejeu.BON_COMMANDE, "R_BCO002")}
    assert not [e for e in report.ecarts if e.nature == rejeu.BON_COMMANDE_REPRIS]

    export["decisions"] = [d for d in export["decisions"] if not d["cible"].endswith("LIGNE2")]
    decisions.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    report = _replay(m, decisions=decisions)
    assert report.identique, report.ecarts
    assert report.bons_repris == {"R_BCO002": jeux.BC_LIGNE_2}


# ── Séances hors du mois ──────────────────────────────────────────────────────────────────────────────


def test_invoice_with_sessions_of_another_month(september, tmp_path):
    """Séances de juillet facturées sous la période de septembre : non rejouable, info, pas d'écart."""
    m = jeux.copier(september, tmp_path)
    for day in (datetime(2026, 7, 6), datetime(2026, 7, 13)):
        _append_row(m.profil.master, "Sessions", _session("R_ABC002", "ABC", "Septembre 2026", day, "09:00", "12:00",
                                                          3, 12.34, "Statistiques M1", "Statistiques", "M1"))
    _append_row(m.profil.master, "Factures", {"N° facture": "R_ABC002", "École": "ABC", "Période": "Septembre 2026",
                                              "Date d'émission": datetime(2026, 10, 1), "Total HT": 74.04,
                                              "Statut": "émise"})
    _, expected = rejeu.figer(m.profil, "2026-09")
    by_number = {f["n_facture"]: f for f in expected["factures"]}
    assert by_number["R_ABC002"]["non_rejouable"] == rejeu.SEANCES_HORS_DU_MOIS
    assert by_number["R_ABC001"].get("non_rejouable") is None

    report = _replay(m)
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
    assert (rejeu.NON_REJOUABLE, "R_ABC002") in _gaps(report, rejeu.INFO)
    line = next(f for f in report.factures if f["n_facture"] == "R_ABC002")
    assert line["statut"] == "non rejouable" and line["seances_hors_du_mois"] == 2
    assert (report.seances_reconnues, report.seances_rejouables) == (5, 5)


def test_old_expected_file_without_marker_is_still_classified(september, tmp_path):
    """Des attendus figés avant ce correctif (sans `non_rejouable`) se comparent sans refiger."""
    m = jeux.copier(september, tmp_path)
    for day in (datetime(2026, 7, 6),):
        _append_row(m.profil.master, "Sessions", _session("R_ABC002", "ABC", "Septembre 2026", day, "09:00", "12:00",
                                                          3, 12.34, "Statistiques M1", "Statistiques", "M1"))
    cible, expected = rejeu.figer(m.profil, "2026-09")
    for invoice in expected["factures"]:
        invoice.pop("non_rejouable", None)
    cible.write_text(json.dumps(expected, ensure_ascii=False), encoding="utf-8")
    report = _replay(m)
    assert report.identique, report.ecarts
    assert (rejeu.NON_REJOUABLE, "R_ABC002") in _gaps(report, rejeu.INFO)


def test_invoice_partly_outside_the_month(september, tmp_path):
    """Une séance de juillet sur la facture de septembre : seules les séances de septembre sont comparées."""
    m = jeux.copier(september, tmp_path)
    _append_row(m.profil.master, "Sessions", _session("R_TRA001", "TRA", "Septembre 2026", datetime(2026, 7, 9),
                                                      "09:00", "11:00", 2, 30, "Algèbre B1", "Algèbre", "B1"))
    rejeu.figer(m.profil, "2026-09")
    report = _replay(m)
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
    outside = [e for e in report.ecarts if e.nature == rejeu.SEANCE_HORS_DU_MOIS]
    assert [(e.n_facture, e.gravite, e.attendu["date"]) for e in outside] == [("R_TRA001", rejeu.INFO, "2026-07-09")]
    line = next(f for f in report.factures if f["n_facture"] == "R_TRA001")
    assert (line["statut"], line["seances_attendues"], line["seances_hors_du_mois"]) == ("identique", 2, 1)


# ── École hors du lot ou reportée ─────────────────────────────────────────────────────────────────────


def _postpone_jur(profile) -> None:
    wb = load_workbook(profile.master)
    ws = wb["Règles_facturation"]
    column = [c.value for c in ws[1]].index("Statut lot") + 1
    for row in range(2, ws.max_row + 1):
        if ws.cell(row, 1).value == "JUR":
            ws.cell(row, column).value = "Plus tard"
    wb.save(profile.master)


def test_school_postponed_is_info(september, tmp_path):
    m = jeux.copier(september, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    report = _replay(m, _postpone_jur)
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
    info = [e for e in report.ecarts if e.nature == rejeu.ECOLE_HORS_LOT]
    assert [(e.n_facture, e.gravite) for e in info] == [("R_JUR001", rejeu.INFO)]
    assert "facture faite hors outil" in info[0].detail
    line = next(f for f in report.factures if f["n_facture"] == "R_JUR001")
    assert line["statut"] == "non rejouable"
    assert (report.seances_reconnues, report.seances_rejouables) == (4, 4)


# ── Compteur ──────────────────────────────────────────────────────────────────────────────────────────


def test_recognised_sessions_counter(september, tmp_path):
    m = jeux.copier(september, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    report = _replay(m)
    assert (report.seances_reconnues, report.seances_rejouables) == (5, 5)
    assert "Séances reconnues : 5 / 5" in rejeu.resume_texte(report)
    data = json.loads(report.fichier.read_text("utf-8"))
    assert data["seances_reconnues"] == 5 and data["seances_rejouables"] == 5

    def drop_rule(copy):
        wb = load_workbook(copy.master)
        ws = wb["Correspondances"]
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "Algèbre B1":
                row[0].value = "Algèbre B2"
        wb.save(copy.master)

    report = _replay(m, drop_rule)
    assert (report.seances_reconnues, report.seances_rejouables) == (3, 5)
    assert "Séances reconnues : 3 / 5" in rejeu.resume_texte(report)


# ── Factures faites à la main, bon de commande non figé ────────────────────────────────────────────────
#
# Gardes cassées une fois (CONTRIBUTING § 7), chacune rouge puis rétablie :
# - `by_hand` ignoré par `classify_invoices` → `test_invoice_by_hand_is_info` rouge ;
# - blocage « bon de commande » toujours compté en écart → `test_po_not_frozen_is_info` rouge.


def _forget_all_mappings(profile) -> None:
    """Rend toutes les correspondances de la copie méconnaissables : les séances ne sont plus reconnues."""
    wb = load_workbook(profile.master)
    ws = wb["Correspondances"]
    for row in ws.iter_rows(min_row=2):
        value = row[0].value
        if value:
            row[0].value = f"{value}-ZZZ" if str(value).startswith("#") else f"{value} (renommé)"
    wb.save(profile.master)


def test_invoice_by_hand_is_info(september, tmp_path):
    m = jeux.copier(september, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    without = _replay(m, _forget_all_mappings)
    assert any(n == "R_JUR001" for _, n in _gaps(without))
    report = _replay(m, _forget_all_mappings, a_la_main=["R_JUR001"])
    assert not any(n == "R_JUR001" for _, n in _gaps(report))
    assert [(e.n_facture, e.gravite) for e in report.ecarts if e.nature == rejeu.INVOICED_BY_HAND] == \
        [("R_JUR001", rejeu.INFO)]
    assert next(f for f in report.factures if f["n_facture"] == "R_JUR001")["statut"] == "non rejouable"


def test_invoice_by_hand_from_file(september, tmp_path):
    m = jeux.copier(september, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    rejeu.by_hand_file(m.profil).write_text("# factures faites à la main\nR_JUR001  # jury\n", encoding="utf-8")
    assert rejeu.read_by_hand(m.profil) == {"R_JUR001"}
    report = _replay(m, _forget_all_mappings)
    assert not any(n == "R_JUR001" for _, n in _gaps(report))


def test_po_not_frozen_is_info(october, tmp_path):
    """Facture faite hors outil : aucune référence de bon figée, rien à reprendre ; le blocage du brouillon
    faute de bon devient une info, pas un écart."""
    m = jeux.copier(october, tmp_path)
    rejeu.figer(m.profil, "2026-10")
    path = rejeu.fichier_attendus(m.profil, "2026-10")
    data = json.loads(path.read_text("utf-8"))
    for invoice in data["factures"]:
        invoice["bon_commande"] = None
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    report = _replay(m, _drop_po_decisions)
    assert report.bons_repris == {}
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
    infos = sorted(e.n_facture for e in report.ecarts if e.nature == rejeu.PO_NOT_FROZEN)
    assert infos == ["R_BCO001", "R_BCO002"]
    assert all(e.gravite == rejeu.INFO for e in report.ecarts if e.nature == rejeu.PO_NOT_FROZEN)


# ── Défauts relevés à la revue d'avant v0.2.0 ─────────────────────────────────────────────────────────


def test_invoice_by_hand_keeps_its_sessions_invoiced(september, tmp_path):
    """Séances d'une facture faite à la main que le moteur reconnaît : la facture reste dans la copie, ses
    séances restent « déjà facturées » et ne donnent pas un brouillon en trop."""
    m = jeux.copier(september, tmp_path)
    rejeu.figer(m.profil, "2026-09")
    report = _replay(m, a_la_main=["R_JUR001"])
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]


def test_invoice_by_hand_po_not_taken(october, tmp_path):
    """Le bon d'une facture faite à la main n'est pas repris sur le brouillon d'une autre."""
    m = jeux.copier(october, tmp_path)
    rejeu.figer(m.profil, "2026-10")
    report = _replay(m, _drop_po_decisions, a_la_main=["R_BCO001"])
    assert report.bons_repris == {"R_BCO002": jeux.BC_LIGNE_2}
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]


def test_by_hand_file_from_notepad(september, tmp_path):
    """Fichier écrit par le Bloc-notes : UTF-8 avec BOM lu ; autre encodage refusé avec un message clair."""
    m = jeux.copier(september, tmp_path)
    path = rejeu.by_hand_file(m.profil)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("R_JUR001  # jury\n", encoding="utf-8-sig")
    assert rejeu.read_by_hand(m.profil) == {"R_JUR001"}
    path.write_bytes("R_JUR001  # à la main\n".encode("cp1252"))
    with pytest.raises(rejeu.RejeuImpossible, match="UTF-8"):
        rejeu.read_by_hand(m.profil)


def test_invoice_by_hand_does_not_block_its_school(september, tmp_path):
    """Une école avec une facture de l'outil et une facture faite à la main, même période et même contrat (vide) :
    la seconde n'a pas de pièce d'émission et ne bloque pas le brouillon de la première."""
    m = jeux.copier(september, tmp_path)
    wb = load_workbook(m.profil.master)
    ws = wb["Factures"]
    headers = [c.value for c in ws[1]]
    school = next(row for row in ws.iter_rows(min_row=2, values_only=True)
                  if row[headers.index("N° facture")] == "R_ABC001")
    ws.append([{"N° facture": "R_ABC009"}.get(h, v) for h, v in zip(headers, school)])
    wb.save(m.profil.master)
    rejeu.figer(m.profil, "2026-09")
    report = _replay(m, a_la_main=["R_ABC009"])
    assert report.identique, [(e.nature, e.n_facture, e.detail) for e in report.ecarts if e.gravite == rejeu.ECART]
