"""Non-régression du format des factures (banque de tests : T-FMT-01 à T-FMT-08).

T-FMT-01 à 06 reprennent les tests de la v1 (`scripts/test_pcf_format.py`), sur un
MASTER fictif. T-FMT-07 trace les défauts relevés le 26/10/2026 ; ses marqueurs xfail
sont retirés : c'est un critère d'acceptation de F-18 (fiabilisation du gabarit), suite
des tests dans `test_gabarit.py` (T-FMT-09 et suivants).
"""

from __future__ import annotations

import re
import subprocess
from datetime import date

import pytest
from openpyxl import Workbook

from facturation import pcf_format as fmt
from facturation.verification import trouver_libreoffice
from tests.empreinte import ecarts, empreinte_cellules, empreinte_feuille

pytestmark = pytest.mark.regression


def _classeur() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def test_t_fmt_01_clone_du_gabarit(racine_fictive):
    """T-FMT-01 — le gabarit versionné est vide de coordonnées, sa structure est intacte."""
    ws = fmt.clone_template(_classeur(), "TEST_CLONE", entite="ROSARI")
    pm = fmt.post_mortem(ws, entite="ROSARI")
    assert pm["total_formule"] == "=SUM(Q20:R79)"
    assert pm["emetteur_nom"] is None
    assert pm["iban"] is None
    assert pm["destinataire_nom"] is None


def test_t_fmt_02_coordonnees_injectees(racine_fictive):
    """T-FMT-02 — émetteur, SIRET, IBAN et BIC injectés depuis le MASTER."""
    ws = fmt.clone_template(_classeur(), "TEST_COORDS", entite="ROSARI")
    fmt.apply_emetteur(ws, entite="ROSARI")
    fmt.apply_metadata(ws, n_facture="R_TEST002", date_emission=date(2026, 4, 30), entite="ROSARI")
    fmt.apply_rib(ws, entite="ROSARI")
    pm = fmt.post_mortem(ws, entite="ROSARI")
    assert pm["emetteur_nom"] == "FORMATEUR FICTIF ROSARI EI"
    assert pm["siret"] == "00000000000000"
    assert pm["iban"].startswith("FR76")
    assert pm["bic"] == "TESTFRPP"
    assert ws["C16"].value == "N° SIRET :"
    assert ws["C17"].value == "N° de Facture :"


def test_t_fmt_03_destinataire_complet(racine_fictive):
    """T-FMT-03 — la rue ne disparaît pas dans la fusion M7:P8."""
    ws = fmt.clone_template(_classeur(), "TEST_DEST", entite="ROSARI")
    dest = {
        "nom": "ECOLE TEST", "adresse_l1": "1 rue de l'Exemple",
        "adresse_l2": "00000 TESTVILLE", "adresse_l3": "France", "email": "compta@ecole-test.example",
    }
    fmt.apply_destinataire(ws, dest=dest, entite="ROSARI")
    lues = [ws.cell(row=r, column=13).value for r in range(7, 11)]
    assert lues == ["ECOLE TEST", "1 rue de l'Exemple", "00000 TESTVILLE, France", "compta@ecole-test.example"]


def test_t_fmt_04_destinataire_vide(racine_fictive):
    """T-FMT-04 — dest=None laisse l'encadré, sans aucune valeur."""
    ws = fmt.clone_template(_classeur(), "TEST_DEST_VIDE", entite="ROSARI")
    fmt.apply_destinataire(ws, dest=None, entite="ROSARI")
    assert all(ws.cell(row=r, column=13).value is None for r in range(7, 11))


def test_t_fmt_05_une_seance(racine_fictive):
    """T-FMT-05 — une séance : ligne 20 remplie, 21 à 79 masquées, formule correcte."""
    ws = fmt.clone_template(_classeur(), "TEST_1_SESSION", entite="ROSARI")
    fmt.apply_metadata(ws, n_facture="R_TEST005", date_emission=date(2026, 4, 30), entite="ROSARI")
    groups = [("M1 S1", "Module A", [(date(2026, 3, 12), 3.5, 12.34)])]
    fmt.place_sessions(ws, ecole_name="ÉCOLE FICTIVE B", groups=groups, entite="ROSARI")
    pm = fmt.post_mortem(ws, entite="ROSARI")
    assert pm["n_facture"] == "R_TEST005"
    assert pm["ecole"] == "ÉCOLE FICTIVE B"
    assert pm["premier_libelle"] == "Module A"
    assert "30/04/2026" in str(pm["titre"])
    assert sum(1 for r in range(21, 80) if ws.row_dimensions[r].hidden) == 59
    assert ws.cell(row=20, column=13).value == 3.5
    assert ws.cell(row=20, column=15).value == 12.34
    assert ws.cell(row=20, column=17).value == "=O20*M20"


def test_t_fmt_06_bon_de_commande_et_jour_masque(racine_fictive):
    """T-FMT-06 — « N° de commande : <réf> » dans la seule cellule C14, sans fusion sur la ligne (F-27,
    ADR037 D2 ; garde cassée une fois), colonnes Jour masquées à la demande."""
    ws = fmt.clone_template(_classeur(), "TEST_BC", entite="ROSARI")
    fmt.apply_metadata(
        ws, n_facture="R_TEST006", date_emission=date(2026, 7, 31),
        entite="ROSARI", ref_bon_commande="BC-EXEMPLE-0002",
    )
    fmt.place_sessions(
        ws, ecole_name="ÉCOLE FICTIVE A",
        groups=[("M1 S1", "[2026][M1 S1][Module A][18H]", [(date(2026, 7, 31), 18, 90)])],
        entite="ROSARI", masquer_jour=True,
    )
    fmt.apply_print_setup(ws, entite="ROSARI")
    assert ws["C14"].value == "N° de commande : BC-EXEMPLE-0002"
    assert ws["D14"].value is None
    assert not [str(p) for p in ws.merged_cells.ranges if p.min_row <= 14 <= p.max_row]
    assert ws.column_dimensions["K"].hidden and ws.column_dimensions["L"].hidden
    assert ws.page_setup.orientation == "portrait"
    assert ws.print_area


def test_gabarit_standard_pour_toute_entite(tmp_path):
    """ADR015 — une entité sans gabarit propre utilise le gabarit standard."""
    assert fmt.gabarit_pour("ROSARI") == fmt.GABARIT_STANDARD
    assert fmt.gabarit_pour("KAUR") == fmt.GABARIT_STANDARD
    with pytest.raises(ValueError):
        fmt.gabarit_pour("rosari")
    with pytest.raises(ValueError):
        fmt.gabarit_pour("STANDARD")


def test_t_fmt_08_clone_fidele_au_gabarit():
    """T-FMT-08 — le clone reproduit tout le gabarit : chaque cellule (valeur, police,
    remplissage, bordure, alignement, protection, format de nombre, préfixe texte, style
    nommé), aucune cellule en trop ni en moins, fusions, largeurs et hauteurs, lignes et
    colonnes masquées, mise en page, marges, impression, en-têtes et pieds, vue, volets.

    Garde-fou de l'optimisation du 29/10/2026 (un style recopié une fois puis réutilisé) et
    de la lecture du gabarit mise en cache : le second clone sort du cache.
    """
    from openpyxl import load_workbook

    source = load_workbook(fmt.GABARIT_STANDARD)["MODELE"]
    wb = _classeur()
    premier = fmt.clone_template(wb, "TEST_FIDELITE_1", entite="ROSARI")
    second = fmt.clone_template(wb, "TEST_FIDELITE_2", entite="ROSARI")
    cellules, feuille = empreinte_cellules(source), empreinte_feuille(source)
    for clone in (premier, second):
        obtenu = empreinte_cellules(clone)
        assert obtenu == cellules, f"{clone.title} : {ecarts(cellules, obtenu)}"
        obtenu = empreinte_feuille(clone)
        assert obtenu == feuille, f"{clone.title} : {ecarts(feuille, obtenu)}"


def _facture_17_seances(racine):
    """Facture fictive longue, complète comme la facture pilote : 17 séances, 4 modules répartis
    sur 3 promotions, bon de commande, contrat et mentions légales (ADR030) ; deux créneaux par jour
    pour les modules B, C et D, chacun avec son horaire (F-27)."""
    wb = _classeur()
    ws = fmt.clone_template(wb, "R_ECO999 Sept 2026", entite="ROSARI")
    fmt.apply_emetteur(ws, entite="ROSARI")
    fmt.apply_destinataire(ws, dest=fmt.get_destinataire("ECO", entite="ROSARI"), entite="ROSARI")
    fmt.apply_metadata(
        ws, n_facture="R_ECO999", date_emission=date(2026, 10, 1), entite="ROSARI",
        ref_bon_commande="BC-EXEMPLE-0001", ref_contrat="CT-EXEMPLE-0001",
    )
    j = lambda n: date(2026, 9, n)  # noqa: E731
    matin, apres_midi = "09:00–12:30", "13:30–17:00"

    def deux_par_jour(jours, taux):
        return [(j(n), 3.5, taux, h) for n in jours for h in (matin, apres_midi)]

    groups = [
        ("M1 S1", "Module A : notions fondamentales du cours", [(j(n), 3.5, 12.34, matin) for n in (9, 11, 15, 21, 28)]),
        ("M2 S1", "Module B : remise à niveau et exercices guidés", deux_par_jour((16, 17), 12.34)),
        ("M2 S1", "Module C : atelier de mise en pratique sur cas fictifs", deux_par_jour((18,), 12.34)),
        ("M2 S2", "Module D : synthèse et évaluation", deux_par_jour((23, 24, 25), 65)),
    ]
    fmt.place_sessions(ws, ecole_name="ÉCOLE FICTIVE B", groups=groups, entite="ROSARI")
    fmt.apply_mentions(ws, entite="ROSARI", date_emission=date(2026, 10, 1))
    fmt.apply_rib(ws, entite="ROSARI")
    fmt.apply_print_setup(ws, entite="ROSARI")
    return wb, ws


def test_t_fmt_07a_formats_homogenes_sur_toutes_les_lignes(racine_fictive):
    """T-FMT-07a — heures, taux et totaux gardent le même format au-delà de la 7e séance."""
    _, ws = _facture_17_seances(racine_fictive)
    cols = {"heures": 13, "taux": 15, "total": 17}
    reference = {nom: ws.cell(row=20, column=c).number_format for nom, c in cols.items()}
    for r in range(20, 37):
        for nom, c in cols.items():
            assert ws.cell(row=r, column=c).number_format == reference[nom], (r, nom)


@pytest.mark.skipif(trouver_libreoffice() is None, reason="LibreOffice absent")
def test_t_fmt_07b_rendu_pdf_sur_une_page(racine_fictive, tmp_path):
    """T-FMT-07b — la facture de 17 séances tient sur une page, mentions légales et horaires des créneaux
    sous la date compris (F-27 ; leur transmission depuis l'agenda est F-27b)."""
    wb, _ = _facture_17_seances(racine_fictive)
    xlsx = tmp_path / "R_ECO999.xlsx"
    wb.save(xlsx)
    subprocess.run(
        [str(trouver_libreoffice()), "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(xlsx)],
        check=True, capture_output=True, timeout=180,
    )
    pdf = (tmp_path / "R_ECO999.pdf").read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)", pdf))
    assert pages == 1, f"{pages} pages"
