"""F-33 — La page de suivi (F-35) ouverte en vrai navigateur, sur données fictives.

Jeu de `tests.integration.test_suivi` (écoles ABC, ECO, FUT, SRG ; montants inventés ; agenda .ics
fictif injecté, aucun accès réseau), page générée au 20/12/2026 à 16 h. Le navigateur vérifie ce
qu'une lecture du HTML ne voit pas : titre, tableaux exposés au rôle `table`, états lisibles en texte
(pas seulement en couleur), un seul accent réservé à l'action, aucune erreur de console, et une page
lisible sur un téléphone de 390 px sans défilement horizontal du corps.

Gardes cassées une fois (§ 5), puis rétablies :
- garde principale : la règle `.defile{overflow-x:auto}` retirée de `suivi._CSS` →
  `test_lisible_sur_telephone_sans_debordement` échoue (corps de 815 px pour 390 px) ;
- l'accent donné aussi à l'état « en cours » → `test_un_seul_accent_reserve_a_l_action` échoue
  (`horsEtatUrgent` non vide) ;
- le mot retiré de `suivi._etat` (symbole seul) → `test_page_tableaux_et_etats_lisibles` échoue.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright absent : python -m pip install -e \".[e2e]\"")

from playwright.sync_api import expect  # noqa: E402

from facturation import jetons, suivi  # noqa: E402
from tests import aide_preparation as ap  # noqa: E402
from tests.e2e.conftest import LARGEUR_TELEPHONE  # noqa: E402
from tests.integration.test_suivi import MAINTENANT, _installer  # noqa: E402

pytestmark = pytest.mark.e2e

BLOCS = ("factures", "heures", "anomalies", "ca", "volumes")
TABLEAUX = ("factures", "heures", "ca", "volumes")   # les anomalies sont une liste
MOTS_ETATS = tuple(f.mot for f in jetons.ETATS.values())


def _rgb(hexa: str) -> str:
    """`#bf4520` → `rgb(191, 69, 32)`, la forme que rend `getComputedStyle`."""
    r, v, b = (int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgb({r}, {v}, {b})"


@pytest.fixture
def page_suivi(tmp_path):
    p = _installer(tmp_path)
    modele = suivi.construire_modele(p, contenu_ics=ap.ics(), maintenant=MAINTENANT)
    return suivi.ecrire_page(p, modele)


def test_page_tableaux_et_etats_lisibles(page_suivi, ouvrir):
    ouverte = ouvrir(page_suivi)
    page = ouverte.page

    expect(page).to_have_title("Suivi de facturation — entité ROSARI")
    expect(page.get_by_role("heading", level=1)).to_have_text("Suivi de facturation — entité ROSARI")
    for bloc in BLOCS:
        section = page.locator(f"section#{bloc}")
        expect(section).to_be_visible()
        expect(section.get_by_role("heading", level=2)).to_be_visible()
    for bloc in TABLEAUX:
        expect(page.locator(f"section#{bloc}").get_by_role("table").first).to_be_visible()
    expect(page.locator("section#anomalies").get_by_role("listitem").first).to_be_visible()

    # La facture échue est en tête, avec le mot « échue » et l'état « urgent » écrits en clair.
    premiere = page.locator("section#factures").get_by_role("table").get_by_role("row").nth(1)
    expect(premiere).to_contain_text("R_ABC001")
    expect(premiere.get_by_role("cell").last).to_have_text(re.compile(r"urgent · échue \(\+\d+ j\)"))

    # Chaque cellule de la colonne « État » de chaque tableau porte un mot d'état, pas seulement une couleur.
    cellules = page.evaluate("""() => {
        const resultat = [];
        for (const table of document.querySelectorAll('table')) {
            const entetes = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
            const colonne = entetes.findIndex(t => t.startsWith('État'));
            if (colonne < 0) continue;
            for (const tr of table.querySelectorAll('tbody tr')) {
                resultat.push(tr.children[colonne].innerText.trim());
            }
        }
        return resultat;
    }""")
    assert len(cellules) >= 8, cellules
    sans_mot = [c for c in cellules if not any(c.startswith(f"{forme.symbole} {forme.mot}")
                                               for forme in jetons.ETATS.values())]
    assert sans_mot == [], f"cellules d'état sans mot lisible : {sans_mot}"

    # Partout (tuiles, légende, listes), un état rendu porte son mot, et le symbole est caché aux lecteurs d'écran.
    etats = page.locator("[data-etat]")
    assert etats.count() >= len(cellules)
    for i in range(etats.count()):
        etat = etats.nth(i)
        mot = etat.get_attribute("data-etat")
        assert mot in MOTS_ETATS
        expect(etat).to_contain_text(mot)
        expect(etat.locator("[aria-hidden='true']")).to_have_count(1)

    assert ouverte.erreurs == []


def test_un_seul_accent_reserve_a_l_action(page_suivi, ouvrir):
    page = ouvrir(page_suivi).page
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    accent = _rgb(jetons.COULEURS["accent"])
    palette = {_rgb(v) for v in jetons.COULEURS.values()}

    releve = page.evaluate("""(accent) => {
        const proprietes = ['color', 'background-color', 'border-top-color', 'border-right-color',
                            'border-bottom-color', 'border-left-color'];
        const couleurs = new Set();
        const accentues = [];
        const horsEtatUrgent = [];
        for (const el of document.body.querySelectorAll('*')) {
            const style = getComputedStyle(el);
            couleurs.add(style.color);
            const porte = proprietes.some(p => {
                if (p.startsWith('border') && style[p.replace('-color', '-style').replace(/-([a-z])/g,
                    (_, c) => c.toUpperCase())] === 'none') return false;
                return style.getPropertyValue(p) === accent;
            });
            if (!porte) continue;
            accentues.push(el.tagName);
            const dansUrgent = el.closest('[data-etat="urgent"]') || el.querySelector('[data-etat="urgent"]');
            if (!dansUrgent) horsEtatUrgent.push(el.outerHTML.slice(0, 160));
        }
        return {couleurs: [...couleurs], accentues, horsEtatUrgent};
    }""", accent)

    # L'accent existe (une facture échue et une anomalie attendent Adrian)…
    assert len(releve["accentues"]) >= 2, releve
    # … et seul ce qui porte l'état « urgent » (ou la tuile qui le contient) le reçoit.
    assert releve["horsEtatUrgent"] == [], releve["horsEtatUrgent"]
    # Aucune autre couleur de texte que celles des jetons : pas de second accent.
    assert set(releve["couleurs"]) <= palette, set(releve["couleurs"]) - palette


def test_lisible_sur_telephone_sans_debordement(page_suivi, ouvrir):
    ouverte = ouvrir(page_suivi, largeur=LARGEUR_TELEPHONE, hauteur=844)
    page = ouverte.page
    expect(page.locator("section#volumes").get_by_role("table")).to_be_attached()

    mesures = page.evaluate("""() => ({
        document: document.documentElement.scrollWidth,
        corps: document.body.scrollWidth,
        fenetre: document.documentElement.clientWidth,
        police: parseFloat(getComputedStyle(document.body).fontSize),
    })""")
    assert mesures["fenetre"] == LARGEUR_TELEPHONE
    assert mesures["document"] <= LARGEUR_TELEPHONE and mesures["corps"] <= LARGEUR_TELEPHONE, mesures
    assert mesures["police"] >= 14, mesures

    # Les tableaux restent entiers : chacun défile dans son cadre, sans couper de colonne.
    for bloc in TABLEAUX:
        table = page.locator(f"section#{bloc}").get_by_role("table").first
        expect(table).to_be_visible()
        expect(table.get_by_role("columnheader").first).to_be_visible()
    assert ouverte.erreurs == []
