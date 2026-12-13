"""rates.py — Taux du MASTER, seule source des taux (F-67, ADR040).

Le MASTER porte les taux dans l'onglet `Tarifs` (MASTER_SCHEMA). Ce module les lit, avec ce qui
qualifie chaque taux (école, module, classe, clé tarif, unité, base HT, référence de contrat, notes),
et en fait un document JSON que d'autres lecteurs reprennent tel quel au lieu de garder leur propre
copie des taux : `facturation taux --exporter` l'écrit sous `<racine>/<ENTITE>/_sorties/taux/taux.json`,
et la tâche planifiée du poste le rafraîchit chaque jour (`planification.py`).

- `read_rates(profil)` : lit le MASTER (lecture seule, jamais d'écriture) et rend un `RatesExport` ;
- `export_fields(export)` : les champs du document (`--json` et fichier) ;
- `write_export(chemin, document)` : écriture atomique du document ;
- `export_path(profil)` : `_sorties/taux/taux.json`.

Lectures retenues (Décidé, F-67) :
- un taux se lit comme à la préparation (`heures._taux_lu`) : nombre, ou texte « 60 €/h » ; un taux
  vide, illisible, nul ou négatif n'est jamais deviné : la ligne est exportée avec `taux_ht: null` et
  son erreur, et la commande rend 3 ;
- un onglet `Tarifs` absent ou ignoré (colonne exigée manquante) refuse l'export (code 1) : un fichier
  sans aucun taux ferait croire aux lecteurs que les taux ont disparu ; le fichier déjà écrit reste ;
- l'empreinte du MASTER est celle de ses octets, lus avant et après la lecture : un MASTER modifié
  pendant la lecture refuse l'export ;
- aucune coordonnée de l'émetteur (SIRET, IBAN, BIC de l'onglet `Coordonnées`) n'entre dans le document :
  un texte de `Tarifs` (notes, référence) qui en contient une est remplacé par `COORDONNEE_RETIREE`,
  avec un avertissement ; les adresses et les IBAN passent en plus par le masquage des sorties `--json` ;
- `Tarifs` n'a pas de colonne de dates : aucune période de validité n'est exportée.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from facturation import chemins, fichiers, heures, master
from facturation.sessions import code_ecole

if TYPE_CHECKING:
    from facturation.config import Profil

EXPORT_FORMAT = 1
EXPORT_FOLDER = "taux"
EXPORT_FILE = "taux.json"
UNIT = "heure"
BASIS = "HT"
COORDONNEE_RETIREE = "<coordonnée de l'émetteur retirée>"
_SECRET_NAMES = ("SIRET", "IBAN", "BIC")
_COL_NOTES = "Notes"


class RatesUnavailable(ValueError):
    """Les taux ne peuvent pas être exportés (onglet `Tarifs` absent ou ignoré, MASTER modifié pendant
    la lecture) : rien n'est écrit."""


@dataclass(frozen=True)
class Rate:
    """Un taux de l'onglet `Tarifs`, avec ce qui le qualifie."""

    ligne: int                    # ligne Excel de `Tarifs`
    ecole: str                    # code de l'école (ou le texte de la cellule s'il ne se traduit pas)
    ecole_libelle: str            # libellé de l'onglet `Écoles`, "" sinon
    module: str
    classe: str
    cle_tarif: str                # `ÉCOLE|Module|Classe`, comme dans `Correspondances`
    taux_ht: float | None         # None : taux vide ou illisible, jamais deviné
    taux_saisi: str               # la cellule telle qu'écrite (« 60 €/h »)
    reference_contrat: str | None
    notes: str | None
    erreur: str | None


@dataclass(frozen=True)
class RatesExport:
    entite: str
    master_file: str
    master_sha256: str
    master_modified: datetime
    tva_mention: str | None
    rates: tuple[Rate, ...]
    warnings: tuple[str, ...] = field(default=())

    @property
    def unreadable(self) -> int:
        return sum(1 for rate in self.rates if rate.taux_ht is None)


def export_path(profil: "Profil") -> Path:
    """`<racine>/<ENTITE>/_sorties/taux/taux.json`."""
    return chemins.dossier_sorties(profil) / EXPORT_FOLDER / EXPORT_FILE


def _text(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return unicodedata.normalize("NFC", str(valeur)).strip()


def _compact(texte: str) -> str:
    return re.sub(r"\s+", "", texte).upper()


def _emitter_secrets(lu: master.Master, entite: str) -> list[str]:
    """SIRET, IBAN et BIC de l'émetteur (onglet `Coordonnées`), en forme compacte."""
    secrets = []
    for ligne in lu.coordonnees:
        if (_text(ligne.get("Type")) == "Info" and _text(ligne.get("Code")) == entite
                and _text(ligne.get("Nom / Raison sociale")).upper() in _SECRET_NAMES):
            valeur = _compact(_text(ligne.get("Adresse L1")))
            if len(valeur) >= 6:
                secrets.append(valeur)
    return secrets


def _tva_mention(lu: master.Master, entite: str) -> str | None:
    for ligne in lu.coordonnees:
        if (_text(ligne.get("Type")) == "Info" and _text(ligne.get("Code")) == entite
                and _text(ligne.get("Nom / Raison sociale")).upper() == "TVA"):
            return _text(ligne.get("Adresse L1")) or None
    return None


def _without_secret(texte: str, secrets: Sequence[str]) -> tuple[str, bool]:
    """(texte, retiré ?) : un texte qui contient une coordonnée de l'émetteur est remplacé en entier."""
    if texte and any(secret in _compact(texte) for secret in secrets):
        return COORDONNEE_RETIREE, True
    return texte, False


def _school_label(code: str, ecoles: Sequence[Mapping[str, Any]]) -> str:
    for ligne in ecoles:
        if _text(ligne.get("Code facturation")).upper() == code.upper() and _text(ligne.get("École")):
            return _text(ligne.get("École"))
    return ""


def _rate_of_row(rang: int, ligne: Mapping[str, Any], lu: master.Master, secrets: Sequence[str],
                 warnings: list[str]) -> Rate:
    brut_ecole, module, classe = (_text(ligne.get(c)) for c in heures.COLONNES_CLE_TARIF)
    erreur = None
    try:
        ecole = code_ecole(brut_ecole, lu.ecoles) or brut_ecole
    except ValueError as exc:
        ecole, erreur = brut_ecole, str(exc)
    cle = heures.SEPARATEUR_CLE.join((ecole, module, classe))
    brut_taux = ligne.get(heures.COLONNE_TAUX)
    taux = None
    if erreur is None:
        try:
            taux = heures._taux_de_la_ligne(cle, ligne)  # noqa: SLF001 — même lecture que la préparation
        except ValueError as exc:
            erreur = str(exc)
    if erreur is None and not (brut_ecole and module and classe):
        erreur = (f"onglet Tarifs, ligne {rang} : école, module ou classe vide ; la ligne ne peut être "
                  "désignée par aucune clé tarif")
    textes = {}
    for nom, valeur in (("reference_contrat", ligne.get(heures.COLONNE_CONTRAT)), ("notes", ligne.get(_COL_NOTES)),
                        ("taux_saisi", brut_taux)):
        texte, retire = _without_secret(_text(valeur), secrets)
        if retire:
            warnings.append(f"onglet Tarifs, ligne {rang} : une coordonnée de l'émetteur (SIRET, IBAN ou BIC) "
                            f"figure dans « {nom} » ; elle n'est pas exportée.")
        textes[nom] = texte
    return Rate(
        ligne=rang, ecole=ecole, ecole_libelle=_school_label(ecole, lu.ecoles), module=module, classe=classe,
        cle_tarif=cle, taux_ht=taux if erreur is None else None, taux_saisi=textes["taux_saisi"],
        reference_contrat=textes["reference_contrat"] or None, notes=textes["notes"] or None, erreur=erreur,
    )


def read_rates(profil: "Profil") -> RatesExport:
    """Taux de l'onglet `Tarifs` du MASTER du profil, lus sans rien écrire.

    Raises:
        FileNotFoundError: MASTER introuvable.
        master.MasterVerrouille, master.MasterInvalide: comme `master.lire_master`.
        RatesUnavailable: onglet `Tarifs` absent ou ignoré, ou MASTER modifié pendant la lecture.
    """
    chemin = Path(profil.master)
    if not chemin.is_file():
        raise FileNotFoundError(f"MASTER introuvable : {chemin}")
    avant = fichiers.empreinte_fichier(chemin)
    modifie = datetime.fromtimestamp(chemin.stat().st_mtime).astimezone()
    lu = master.lire_master(chemin)
    if fichiers.empreinte_fichier(chemin) != avant:
        raise RatesUnavailable(f"le MASTER {chemin.name} a changé pendant la lecture : relancez quand il ne "
                               "change plus (enregistrement en cours dans Excel ou synchronisation Drive).")
    if "Tarifs" in lu.suivi_invalide:
        raise RatesUnavailable(f"onglet « Tarifs » ignoré : {lu.suivi_invalide['Tarifs']} Aucun taux n'est "
                               "exporté ; le fichier déjà écrit reste en place.")
    if not lu.tarifs:
        raise RatesUnavailable(f"onglet « Tarifs » absent ou vide dans le MASTER {chemin.name} : aucun taux "
                               "n'est exporté ; le fichier déjà écrit reste en place.")
    secrets = _emitter_secrets(lu, profil.entite)
    warnings: list[str] = []
    rangs = list(lu.rangs.get("tarifs") or range(2, len(lu.tarifs) + 2))
    rates = tuple(_rate_of_row(rang, ligne, lu, secrets, warnings) for rang, ligne in zip(rangs, lu.tarifs))
    warnings += [f"{rate.cle_tarif} (ligne {rate.ligne}) : {rate.erreur}" for rate in rates if rate.erreur]
    tva, retire = _without_secret(_tva_mention(lu, profil.entite) or "", secrets)
    return RatesExport(entite=profil.entite, master_file=chemin.name, master_sha256=avant, master_modified=modifie,
                       tva_mention=None if retire else (tva or None), rates=rates, warnings=tuple(warnings))


def exit_code(export: RatesExport) -> int:
    """0 si chaque taux se lit ; 3 si un taux est vide ou illisible (à corriger dans le MASTER)."""
    return 3 if export.unreadable else 0


def export_fields(export: RatesExport, *, exported_at: datetime, version: str,
                  fichier: Path | None) -> dict[str, Any]:
    """Champs propres du document (`facturation taux --json` et `taux.json`), après l'enveloppe."""
    return {
        "format": EXPORT_FORMAT,
        "exporte_le": exported_at,
        "version_outil": version,
        "source": "onglet Tarifs du MASTER (seule source des taux, ADR040)",
        "master": {"fichier": export.master_file, "empreinte_sha256": export.master_sha256,
                   "modifie_le": export.master_modified},
        "unite": UNIT,
        "base": BASIS,
        "mention_tva": export.tva_mention,
        "nb_taux": len(export.rates),
        "nb_illisibles": export.unreadable,
        "fichier": fichier,
        "taux": [{
            "ecole": r.ecole, "ecole_libelle": r.ecole_libelle, "module": r.module, "classe": r.classe,
            "cle_tarif": r.cle_tarif, "taux_ht": r.taux_ht, "unite": UNIT, "base": BASIS,
            "taux_saisi": r.taux_saisi, "reference_contrat": r.reference_contrat, "notes": r.notes,
            "ligne_master": r.ligne, "erreur": r.erreur,
        } for r in export.rates],
        "avertissements": list(export.warnings),
    }


def write_export(chemin: Path, document: Mapping[str, Any]) -> None:
    """Écrit le document JSON de façon atomique (l'ancien fichier reste intact sur erreur)."""
    fichiers.ecrire_texte_atomique(chemin, json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def refresh_export(profil: "Profil", *, now: datetime) -> tuple[Path, RatesExport]:
    """Lit les taux et écrit `taux.json` (tâche planifiée, `facturation taux --exporter`).

    Raises:
        comme `read_rates`, et `ValueError` si la racine est dans un dépôt git.
    """
    from facturation import __version__, sorties_json

    chemins.refuser_racine_dans_un_depot(profil.racine)
    export = read_rates(profil)
    chemin = export_path(profil)
    document = sorties_json.document("taux", profil.entite, exit_code(export), **export_fields(
        export, exported_at=now, version=__version__, fichier=chemin))
    write_export(chemin, document)
    return chemin, export


def text_lines(export: RatesExport, *, fichier: Path | None) -> list[str]:
    """Affichage lisible (sortie texte de `facturation taux`)."""
    lignes = [f"TAUX DU MASTER ({export.master_file}, onglet Tarifs) — {len(export.rates)} ligne(s), "
              f"taux {BASIS} par {UNIT}"]
    for r in export.rates:
        taux = "ILLISIBLE" if r.taux_ht is None else f"{r.taux_ht:g}".replace(".", ",") + f" €/h {BASIS}"
        contrat = f" — contrat {r.reference_contrat}" if r.reference_contrat else ""
        lignes.append(f"  {r.cle_tarif} : {taux}{contrat}")
    if export.tva_mention:
        lignes.append(f"Mention de TVA : {export.tva_mention}")
    if export.warnings:
        lignes.append(f"\nPOINTS D'ATTENTION : {len(export.warnings)}")
        lignes += [f"  - {w}" for w in export.warnings]
    if fichier is not None:
        lignes.append(f"\nExport écrit : {fichier} (le MASTER n'a pas été modifié)")
    return lignes
