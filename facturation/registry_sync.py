"""registry_sync.py — Lignes du registre pour la base Notion « Registre des factures » (F-68, ADR040).

Le moteur ne parle pas à Notion : il prépare, pour chaque ligne de l'onglet `Factures`, exactement
les propriétés de la base Notion, et c'est Claude qui les recopie avec son connecteur (skill pilote,
« Recopier le registre dans Notion »). Le MASTER fait foi ; la base Notion n'en est qu'une copie.

- `notion_rows(lignes, entite=…, aujourd_hui=…)` : une ligne par facture, avec sa clé stable (le N°,
  forme de comparaison du registre), son empreinte et ses propriétés Notion ;
- `row_fingerprint(proprietes)` : sha256 des propriétés, `Recopié le` et `Empreinte` exclus ;
- `notion_status(ligne, aujourd_hui=…)` : le statut dans le vocabulaire de la base.

Lectures retenues (Décidé, F-68) :
- clé stable : `registre.cle_numero` du N° (majuscules, sans espaces ni tiret bas avant le rang) ;
  c'est aussi la valeur de la propriété titre `N° facture`, pour que la recherche d'une ligne Notion
  ne dépende pas de la façon dont le N° est saisi au MASTER ;
- statut : celui que montre `facturation registre` (`registre.statut_affiche`), sauf « à compléter »,
  absent de la base, qui devient « émise » (la ligne existe au registre : la facture est émise ; ses
  dates manquent, ce que `facturation registre` signale déjà) ;
- `Montant TTC` : le `Total HT` du registre, arrondi au centime, en nombre ; les factures portent la
  mention de franchise (art. 293 B du CGI), sans TVA : TTC = HT tant que la franchise s'applique ;
- `Mois facturé` : `AAAA-MM` quand la période du registre désigne un mois (« Déc 2026 », « 12/2026 »,
  date Excel), sinon la période telle qu'écrite ;
- `Recopié le` : le jour de la sortie ; exclu de l'empreinte, qui ne change que si une valeur recopiée
  change (une facture qui devient échue change donc l'empreinte, et la ligne Notion est mise à jour) ;
- `Empreinte` : propriété texte de la base (validée par Adrian le 11/12/2026), égale à l'empreinte de la
  ligne ; elle permet de repérer dans Notion une ligne qui ne correspond plus au MASTER.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from facturation import fichiers, heures, registre
from facturation.registre import LigneRegistre

NOTION_BASE = "Registre des factures"
COL_NUMBER = "N° facture"
COL_ENTITY = "Entité"
COL_SCHOOL = "École"
COL_MONTH = "Mois facturé"
COL_ISSUED = "Date d'émission"
COL_DUE = "Échéance"
COL_AMOUNT = "Montant TTC"
COL_STATUS = "Statut"
COL_SENT = "Date d'envoi"
COL_PAID = "Date de paiement"
COL_COPIED = "Recopié le"
COL_FINGERPRINT = "Empreinte"
NOTION_COLUMNS = (COL_NUMBER, COL_ENTITY, COL_SCHOOL, COL_MONTH, COL_ISSUED, COL_DUE, COL_AMOUNT, COL_STATUS,
                  COL_SENT, COL_PAID, COL_COPIED, COL_FINGERPRINT)
_NOT_FINGERPRINTED = (COL_COPIED, COL_FINGERPRINT)
NOTION_STATUSES = (registre.EMISE, registre.ENVOYEE, registre.PAYEE, registre.ECHUE, registre.ABANDONNEE,
                   registre.EN_EMISSION)
_DATE_TEXT_RE = re.compile(r"(\d{4})-(\d{2})-\d{2}(?:[ T]00:00(?::00)?)?")


def notion_status(ligne: LigneRegistre, *, aujourd_hui: date) -> str:
    """Statut de la ligne dans le vocabulaire de la base Notion (`NOTION_STATUSES`)."""
    statut = registre.statut_affiche(ligne, aujourd_hui=aujourd_hui)
    return registre.EMISE if statut == registre.A_COMPLETER else statut


def billed_month(periode: str) -> str:
    """`AAAA-MM` si la période désigne un mois, sinon la période telle qu'écrite."""
    from facturation.commandes.registre import _mois_de_la_periode

    designe = _mois_de_la_periode(periode or "")
    if designe is None:
        trouve = _DATE_TEXT_RE.fullmatch((periode or "").strip())
        if trouve and 1 <= int(trouve.group(2)) <= 12:
            designe = int(trouve.group(1)), int(trouve.group(2))
    return f"{designe[0]}-{designe[1]:02d}" if designe else (periode or "")


def row_fingerprint(proprietes: Mapping[str, Any]) -> str:
    """sha256 des propriétés Notion d'une ligne, `Recopié le` et `Empreinte` exclus (montant écrit en texte)."""
    valeurs = {cle: (str(valeur) if isinstance(valeur, float) else valeur)
               for cle, valeur in proprietes.items() if cle not in _NOT_FINGERPRINTED}
    return fichiers.empreinte(valeurs)


def _iso(jour: date | None) -> str | None:
    return jour.isoformat() if jour is not None else None


def notion_properties(ligne: LigneRegistre, *, entite: str, aujourd_hui: date) -> dict[str, Any]:
    """Les douze propriétés de la base Notion pour une ligne du registre, dans l'ordre de la base."""
    montant = None if ligne.total_ht is None else float(heures.arrondi_centime(ligne.total_ht))
    proprietes = {
        COL_NUMBER: registre.cle_numero(ligne.n_facture),
        COL_ENTITY: entite,
        COL_SCHOOL: ligne.ecole,
        COL_MONTH: billed_month(ligne.periode),
        COL_ISSUED: _iso(ligne.date_emission),
        COL_DUE: _iso(ligne.echeance),
        COL_AMOUNT: montant,
        COL_STATUS: notion_status(ligne, aujourd_hui=aujourd_hui),
        COL_SENT: _iso(ligne.date_envoi),
        COL_PAID: _iso(ligne.date_paiement),
        COL_COPIED: aujourd_hui.isoformat(),
    }
    proprietes[COL_FINGERPRINT] = row_fingerprint(proprietes)
    return proprietes


def notion_rows(lignes: Sequence[LigneRegistre], *, entite: str, aujourd_hui: date) -> list[dict[str, Any]]:
    """Une entrée par ligne du registre : `cle`, `empreinte`, `proprietes` (ordre de la feuille)."""
    rows = []
    for ligne in lignes:
        proprietes = notion_properties(ligne, entite=entite, aujourd_hui=aujourd_hui)
        rows.append({"cle": proprietes[COL_NUMBER], "empreinte": proprietes[COL_FINGERPRINT],
                     "proprietes": proprietes})
    return rows
