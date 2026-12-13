"""F-33 — Parcours complet sur données fictives, de l'agenda à la page de suivi, en vrai navigateur.

`preparer` → fichier de décisions FIXE (`decisions appliquer --oui`, à la place du LLM, ADR040) →
`preparer` relancé → `valider --oui --empreinte` → `emettre --oui` → `suivi`, chaque étape par la
commande `facturation` (`facturation.cli.main`) ; puis la page de suivi s'ouvre dans Chromium et
montre les deux factures émises.

Données fictives : écoles ABC et ECO du jeu standard (`tests.aide_preparation`), agenda .ics fictif
lu par `--fichier` (aucun accès réseau). Le mois est septembre 2026, déjà passé : les échéances
(1er novembre et 30 novembre 2026) sont toujours dépassées, la page montre donc les deux factures
« échue », le même résultat quel que soit le jour du test.

PDF : par LibreOffice s'il est installé ; sinon le convertisseur fictif des tests d'émission
(`tests.aide_emission.faux_convertisseur`) le remplace, et seul le rendu PDF n'est pas éprouvé (le
test le signale par un avertissement pytest). Le reste du parcours tourne à l'identique.

Garde principale cassée une fois (§ 5) : l'émission remplacée par `emettre --dry-run` (rien
n'est émis), le registre reste vide et la page n'a plus de tableau des factures → le test échoue sur
`to_have_count(3)` à l'étape 7, puis rétabli.
"""

from __future__ import annotations

import json
import re
import urllib.request
import warnings

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright absent : python -m pip install -e \".[e2e]\"")

from playwright.sync_api import expect  # noqa: E402

from facturation import chemins, verification  # noqa: E402
from tests import aide_preparation as ap  # noqa: E402
from tests.integration.test_cours import cours_fictif  # noqa: E402

pytestmark = pytest.mark.e2e

MOIS = "2026-09"
S = ap.SeanceFictive
REUNION = S("inconnu-1", "2026-09-17", "13:00", "14:00", "Réunion pédagogique")
AGENDA = (
    S("abc-1", "2026-09-08", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
    S("abc-2", "2026-09-15", "09:00", "12:00", "Statistiques M1", "#ABC-M1-STATS"),
    S("eco-1", "2026-09-10", "14:00", "17:00", "Économie L3"),
    REUNION,
)

# Fichier de décisions fixe, tel qu'un LLM l'écrirait (references/FORMAT_DECISIONS.md) : il exclut la
# réunion, seul créneau non reconnu. Aucun montant, aucun taux, aucun numéro.
DECISIONS = {
    "version_format": 1,
    "mois": MOIS,
    "decisions": [{
        "nature": "exclure",
        "cible": ap.cle(REUNION),
        "raison": "réunion interne non facturée (convention fictive)",
        "confiance": 0.95,
        "modele": "decisions-fixes-e2e",
        "source": {"piece": "agenda", "raisonnement": "réunion d'équipe, hors cours"},
    }],
}


@pytest.fixture(autouse=True)
def _sans_reseau(monkeypatch):
    def refuser(*args, **kwargs):
        raise AssertionError("accès réseau interdit : l'agenda fictif est lu par --fichier")

    monkeypatch.setattr(urllib.request, "urlopen", refuser)


@pytest.fixture
def pdf_par(monkeypatch) -> str:
    """« LibreOffice » s'il est installé ; sinon le convertisseur fictif des tests d'émission."""
    if verification.trouver_libreoffice() is not None:
        return "LibreOffice"
    from tests.aide_emission import faux_convertisseur

    faux_convertisseur(monkeypatch)
    warnings.warn("LibreOffice absent : PDF du parcours e2e produit par le convertisseur fictif, rendu non éprouvé",
                  stacklevel=1)
    return "convertisseur fictif"


def _commande(capsys, *arguments: str) -> tuple[int, str]:
    from facturation import cli

    try:
        code = cli.main(list(arguments))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    capture = capsys.readouterr()
    return code, capture.out + capture.err


def test_parcours_preparer_decisions_valider_emettre_suivi(tmp_path, capsys, ouvrir, pdf_par):
    p = ap.installer(tmp_path, regles=[ap.regle("ABC", **{"Délai de paiement": "45 jours fin de mois"}),
                                       ap.regle("ECO")],
                     factures=[], cours=cours_fictif())
    agenda = tmp_path / "agenda_fictif.ics"
    agenda.write_bytes(ap.ics(AGENDA))
    decisions = tmp_path / "decisions_fixes.json"
    decisions.write_text(json.dumps(DECISIONS, ensure_ascii=False), encoding="utf-8")
    commun = ("--profil", str(p.chemin))
    mois = ("--mois", MOIS)

    # 1. Préparer : deux brouillons, la réunion attend une décision (code 3).
    code, sortie = _commande(capsys, "preparer", *mois, "--fichier", str(agenda), "--json", *commun)
    assert code == 3, sortie
    prep = json.loads(sortie)
    assert {b["identifiant"] for b in prep["brouillons"]} == {"ABC-2026-09", "ECO-2026-09"}
    assert [a["cle_seance"] for a in prep["a_classer"]] == [ap.cle(REUNION)]

    # 2. Fichier de décisions fixe, à la place du LLM : appliqué seul (confiance ≥ 0,90).
    code, sortie = _commande(capsys, "decisions", "appliquer", str(decisions), "--oui", "--json", *commun)
    assert code == 0, sortie
    rapport = json.loads(sortie)
    assert [d["cible"] for d in rapport["a_appliquer"]] == [ap.cle(REUNION)]
    assert len(rapport["appliquees"]) == 1 and rapport["a_demander"] == [] and rapport["refusees"] == []

    # 3. Préparer à nouveau : plus rien à classer, la réunion est exclue.
    code, sortie = _commande(capsys, "preparer", *mois, "--fichier", str(agenda), "--json", *commun)
    prep = json.loads(sortie)
    assert prep["a_classer"] == [] and [e["cle_seance"] for e in prep["exclues"]] == [ap.cle(REUNION)]
    brouillons = {b["identifiant"]: b for b in prep["brouillons"]}
    assert (brouillons["ABC-2026-09"]["total_ht"], brouillons["ECO-2026-09"]["total_ht"]) == ("74.04", "135.00")

    # 4. Valider chaque aperçu relu, par son empreinte.
    for identifiant in ("ABC-2026-09", "ECO-2026-09"):
        code, sortie = _commande(capsys, "valider", *mois, "--facture", identifiant, "--oui",
                                 "--empreinte", brouillons[identifiant]["empreinte"][:12],
                                 "--fichier", str(agenda), *commun)
        assert code in (0, 3) and "« oui » enregistré" in sortie, sortie
    assert "Reste : rien à valider" in sortie

    # 5. Émettre : numéros, classeurs, MASTER, PDF ; rien n'est envoyé.
    code, sortie = _commande(capsys, "emettre", *mois, "--fichier", str(agenda), "--oui", *commun)
    assert code == 0, f"PDF par {pdf_par}\n{sortie}"
    assert re.search(r"émise\s+: R_ABC001", sortie) and re.search(r"émise\s+: R_ECO001", sortie), sortie
    assert "Rien n'a été envoyé" in sortie
    for ecole, numero in (("ABC", "R_ABC001"), ("ECO", "R_ECO001")):
        pdf = chemins.pdf_facture(p, ecole, chemins.onglet_facture(numero, chemins.libelle_periode(MOIS)))
        assert pdf.is_file() and pdf.read_bytes().startswith(b"%PDF-"), pdf

    # 6. Suivi : la page est écrite ; deux factures échues attendent Adrian (code 3).
    code, sortie = _commande(capsys, "suivi", "--fichier", str(agenda), *commun)
    page_html = p.dossier_sorties / "suivi" / "suivi.html"
    assert code == 3 and f"Page écrite : {page_html}" in sortie, sortie

    # 7. La page, ouverte dans le navigateur, montre les factures émises, montants et état en clair.
    ouverte = ouvrir(page_html)
    page = ouverte.page
    expect(page).to_have_title("Suivi de facturation — entité ROSARI")
    factures = page.locator("section#factures").get_by_role("table")
    expect(factures.get_by_role("row")).to_have_count(3)   # en-tête + deux factures
    for numero, ecole, montant in (("R_ABC001", "ABC", "74,04 €"), ("R_ECO001", "ECO", "135,00 €")):
        ligne = factures.get_by_role("row").filter(has=page.get_by_role("cell", name=numero, exact=True))
        expect(ligne).to_have_count(1)
        expect(ligne.get_by_role("cell").nth(1)).to_have_text(ecole)
        expect(ligne.get_by_role("cell").nth(2)).to_have_text(MOIS)
        expect(ligne.get_by_role("cell").nth(6)).to_have_text(montant)
        expect(ligne.get_by_role("cell").last).to_have_text(re.compile(r"urgent · échue \(\+\d+ j\)"))
    ca = page.locator("section#ca").get_by_role("table")
    expect(ca.get_by_role("row").filter(has_text="Total")).to_contain_text("209,04 €")
    assert ouverte.erreurs == []
