"""Tests de `facturation valider --fichier AGENDA.ics` (T-VAL-10).

La validation recalcule chaque brouillon à partir du MASTER, de l'agenda et des décisions (T-VAL-07).
Comme `preparer`, `audit` et `emettre`, la commande doit pouvoir lire un agenda local au lieu de le
télécharger : sans cela, un poste sans adresse iCal (données fictives, recette sur une copie) ne peut
rien valider. Données fictives (`tests.aide_emission`) ; le téléchargement est remplacé par un agenda
injoignable, pour prouver qu'il n'est jamais appelé quand `--fichier` est donné.
"""

from __future__ import annotations

import io

from tests.aide_emission import ABC, ECO, MOIS, agenda_fictif, contenu_emission, scenario, val
from tests.aide_preparation import brouillon


def _cli(arguments: list[str], capsys, *, entree: str | None = None, monkeypatch=None) -> tuple[int, str, str]:
    from facturation import cli

    if entree is not None:
        monkeypatch.setattr("sys.stdin", io.StringIO(entree))
    try:
        code = cli.main(arguments)
    except SystemExit as exc:
        code = exc.code
    sortie = capsys.readouterr()
    return code, sortie.out, sortie.err


def _agenda_local(tmp_path):
    chemin = tmp_path / "agenda_local.ics"
    chemin.write_bytes(contenu_emission())
    return chemin


def test_t_val_10_valider_une_facture_avec_un_agenda_local(tmp_path, monkeypatch, capsys):
    """T-VAL-10 — `valider --facture F1 --oui --empreinte <8> --fichier agenda.ics` : validée sans aucun
    téléchargement (agenda distant injoignable) ; code 3, ECO reste à valider."""
    appels = agenda_fictif(monkeypatch, injoignable=True)
    p, prep = scenario(tmp_path, valides=())

    code, sortie, erreur = _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin), "--fichier",
                                 str(_agenda_local(tmp_path)), "--facture", "F1", "--oui", "--empreinte",
                                 brouillon(prep, ABC).empreinte[:8]], capsys)

    assert code == 3, (sortie, erreur)
    assert set(val().validations(p, MOIS)) == {ABC}
    assert appels == []


def test_t_val_10_mode_interactif_avec_un_agenda_local(tmp_path, monkeypatch, capsys):
    """T-VAL-10 — `valider --fichier agenda.ics` sans décision : « oui » valide ABC, « passer » laisse ECO,
    sans téléchargement."""
    appels = agenda_fictif(monkeypatch, injoignable=True)
    p, prep = scenario(tmp_path, valides=())

    code, sortie, erreur = _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin), "--fichier",
                                 str(_agenda_local(tmp_path))], capsys, entree="oui\npasser\n",
                                monkeypatch=monkeypatch)

    assert code == 3, (sortie, erreur)
    validations = val().validations(p, MOIS)
    assert set(validations) == {ABC} and validations[ABC].empreinte == brouillon(prep, ABC).empreinte
    assert ECO not in validations
    assert appels == []


def test_t_val_10_agenda_local_introuvable(tmp_path, monkeypatch, capsys):
    """T-VAL-10 — fichier introuvable : `[ERREUR]` qui le nomme, code 1, rien d'enregistré, pas de trace."""
    agenda_fictif(monkeypatch, injoignable=True)
    p, prep = scenario(tmp_path, valides=())
    absent = tmp_path / "absent.ics"

    code, sortie, erreur = _cli(["valider", "--mois", MOIS, "--profil", str(p.chemin), "--fichier", str(absent),
                                 "--facture", "F1", "--oui", "--empreinte", brouillon(prep, ABC).empreinte[:8]],
                                capsys)

    assert code == 1, (sortie, erreur)
    assert "absent.ics" in erreur and "introuvable" in erreur
    assert "Traceback" not in erreur
    assert val().validations(p, MOIS) == {}
