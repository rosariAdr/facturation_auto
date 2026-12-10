"""Export PDF d'un onglet par LibreOffice (F-17 ; banque de tests : T-PDF-01 à T-PDF-04 et T-PDF-06
(constantes et signature) ; T-PDF-05 est dans `tests/regression/test_gabarit.py`).

Tests d'acceptation écrits avant l'implémentation : chaque test importe `facturation.pdf` lui-même
(`aide_emission.pdf()`), pour que l'absence du module fasse échouer les tests sans bloquer la
collecte des autres. Données fictives (`tests.conftest`).

Deux sortes de tests :
- **sans LibreOffice** : un faux `soffice` (petit script Python lancé par un `.cmd` sous Windows, un
  script `sh` ailleurs) note la commande reçue et le classeur qu'on lui donne, puis écrit un PDF,
  un PDF abîmé, rien, ou s'endort ; ils tournent partout, en CI comprise ;
- **avec LibreOffice** (T-PDF-01, T-PDF-04) : sautés quand `verification.trouver_libreoffice()` ne
  trouve rien.

Contrat (contrats des vagues 3 à 5, § 8.3) :
- `PdfImpossible(RuntimeError)` ; `DELAI_PDF_S = 180` ;
  `exporter_onglet_pdf(classeur, onglet, destination, *, soffice=None, delai_s=DELAI_PDF_S) -> str`
  (sha256 du PDF) ;
- copie du classeur dans un dossier temporaire du système, retrait des autres onglets (un onglet absent
  lève `PdfImpossible`), enregistrement ;
- commande `[soffice, "--headless", "--norestore", "-env:UserInstallation=<profil temporaire>",
  "--convert-to", "pdf", "--outdir", tmp, copie]` : un profil LibreOffice isolé ;
- à l'échéance du délai, le processus et ses enfants sont arrêtés (`taskkill /T /F` sous Windows) ;
- contrôle de la sortie : plus de 1 Ko, début `%PDF-`, `%%EOF` présent ;
- dépôt : copie vers un fichier temporaire du dossier de destination, puis `os.replace` ; le dossier
  temporaire est nettoyé dans tous les cas ;
- LibreOffice introuvable : `PdfImpossible("LibreOffice introuvable : installez-le (ADR021), puis relancez
  `facturation emettre` ; seules les étapes restantes seront refaites")`.

Lectures retenues (validées par Adrian le 28/11/2026) :
- le dossier temporaire « du système » est celui de `tempfile` : les tests le déplacent dans `tmp_path`
  (`tempfile.tempdir`) pour vérifier qu'il est vidé ;
- chaque conversion a son propre profil LibreOffice temporaire, rangé dans ce dossier temporaire
  (deux conversions en parallèle doivent réussir, T-PDF-05) ;
- une sortie refusée laisse intacte une destination déjà présente ;
- T-PDF-04 compare le total relu par LibreOffice, arrondi au centime comme l'affiche le gabarit, au
  total de la facture (arrondi une seule fois, § 1.2).
"""

from __future__ import annotations

import csv
import hashlib
import inspect
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from facturation import facture, master
from facturation import pcf_format as fmt
from facturation.heures import arrondi_centime
from facturation.heures import montant as montant_exact
from facturation.verification import trouver_libreoffice
from tests.aide_emission import pdf, sans_libreoffice, sha256

pytestmark = pytest.mark.unit

SANS_LIBREOFFICE = pytest.mark.skipif(trouver_libreoffice() is None, reason="LibreOffice absent")
ENTITE = "ROSARI"

# ──────────────────────────────────────────────────────────────────────
# Faux soffice
# ──────────────────────────────────────────────────────────────────────

_SCRIPT = r'''
import os, sys
from pathlib import Path

ici = Path(__file__).resolve().parent
with open(ici / "pids.txt", "a", encoding="utf-8") as f:  # dès le démarrage, avant tout travail
    f.write("%d\n" % os.getpid())

import json, time, urllib.parse, urllib.request

mode = json.loads((ici / "reglage.json").read_text(encoding="utf-8"))["mode"]
args = sys.argv[1:]
outdir = Path(args[args.index("--outdir") + 1])
fichier = Path(args[-1])
for a in args:  # comme LibreOffice : le profil demandé est créé au lancement
    if a.startswith("-env:UserInstallation="):
        profil = Path(urllib.request.url2pathname(urllib.parse.urlparse(a.split("=", 1)[1]).path))
        (profil / "user").mkdir(parents=True, exist_ok=True)
        (profil / "user" / "registrymodifications.xcu").write_text("<profil fictif/>", encoding="utf-8")
try:
    from openpyxl import load_workbook
    wb = load_workbook(fichier, read_only=True)
    feuilles = list(wb.sheetnames)
    wb.close()
except Exception as exc:
    feuilles = "illisible : %s" % exc
with open(ici / "appels.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": args, "pid": os.getpid(), "feuilles": feuilles, "fichier": str(fichier)}) + "\n")
if mode == "dormir":
    time.sleep(45)
    sys.exit(0)
if mode == "rien":
    sys.exit(0)
corps = b"% contenu fictif\n" * 120
contenu = {
    "ok": b"%PDF-1.4\n" + corps + b"%%EOF\n",
    "petit": b"%PDF-1.4\n%%EOF\n",
    "sans_entete": b"PDX-1.4\n" + corps + b"%%EOF\n",
    "sans_eof": b"%PDF-1.4\n" + corps,
}[mode]
(outdir / (fichier.stem + ".pdf")).write_bytes(contenu)
'''

PDF_DU_FAUX = b"%PDF-1.4\n" + b"% contenu fictif\n" * 120 + b"%%EOF\n"


class FauxSoffice:
    """Exécutable `soffice` fictif dans un dossier du test ; `mode` règle ce qu'il produit."""

    def __init__(self, dossier: Path, mode: str = "ok"):
        self.dossier = dossier
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / "faux_soffice.py").write_text(_SCRIPT, encoding="utf-8")
        self.regler(mode)
        if sys.platform == "win32":
            self.chemin = dossier / "faux_soffice.cmd"
            self.chemin.write_text(
                f'@echo off\r\n"{sys.executable}" "{dossier / "faux_soffice.py"}" %*\r\n', encoding="utf-8")
        else:
            self.chemin = dossier / "faux_soffice.sh"
            self.chemin.write_text(f'#!/bin/sh\n"{sys.executable}" "{dossier / "faux_soffice.py"}" "$@"\n',
                                   encoding="utf-8")
            self.chemin.chmod(0o755)

    def regler(self, mode: str) -> None:
        (self.dossier / "reglage.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")

    def appels(self) -> list[dict]:
        journal_appels = self.dossier / "appels.jsonl"
        if not journal_appels.exists():
            return []
        return [json.loads(ligne) for ligne in journal_appels.read_text(encoding="utf-8").splitlines() if ligne]

    def pids(self) -> list[int]:
        """Processus Python lancés par le faux soffice, notés dès leur démarrage."""
        fichier = self.dossier / "pids.txt"
        return [int(x) for x in fichier.read_text(encoding="utf-8").split()] if fichier.exists() else []


@pytest.fixture
def temporaire_systeme(tmp_path, monkeypatch) -> Path:
    """Dossier temporaire « du système » déplacé dans le test, pour vérifier qu'il est vidé."""
    dossier = tmp_path / "tmp_systeme"
    dossier.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(dossier))
    return dossier


def _classeur_deux_onglets(dossier: Path) -> Path:
    """Classeur fictif de deux onglets de facture simples (sans MASTER)."""
    wb = Workbook()
    wb.active.title = "R_ECO001 Nov 2026"
    wb.active["D17"] = "R_ECO001"
    autre = wb.create_sheet("R_ECO002 Nov 2026")
    autre["D17"] = "R_ECO002"
    chemin = dossier / "ROSARI_ECO.xlsx"
    wb.save(chemin)
    return chemin


def _chemin_du_profil(argv: list[str]) -> Path:
    options = [a for a in argv if a.startswith("-env:UserInstallation=")]
    assert len(options) == 1, argv
    uri = options[0].split("=", 1)[1]
    analyse = urllib.parse.urlparse(uri)
    assert analyse.scheme == "file", uri
    return Path(urllib.request.url2pathname(analyse.path))


def _contenu(dossier: Path) -> list[str]:
    return sorted(p.relative_to(dossier).as_posix() for p in dossier.rglob("*"))


# ──────────────────────────────────────────────────────────────────────
# Constantes et signature
# ──────────────────────────────────────────────────────────────────────


def test_t_pdf_06_constantes_et_signature():
    """T-PDF-06 — `PdfImpossible` est une `RuntimeError`, `DELAI_PDF_S` vaut 180 s, et
    `exporter_onglet_pdf(classeur, onglet, destination, *, soffice=None, delai_s=DELAI_PDF_S, charge=None)`."""
    module = pdf()
    assert issubclass(module.PdfImpossible, RuntimeError)
    assert module.DELAI_PDF_S == 180
    parametres = inspect.signature(module.exporter_onglet_pdf).parameters
    assert list(parametres) == ["classeur", "onglet", "destination", "soffice", "delai_s", "charge"]
    assert [parametres[n].kind for n in ("soffice", "delai_s")] == [inspect.Parameter.KEYWORD_ONLY] * 2
    assert parametres["soffice"].default is None
    assert parametres["delai_s"].default == module.DELAI_PDF_S


# ──────────────────────────────────────────────────────────────────────
# T-PDF-01 (faux soffice) — copie d'un seul onglet, profil isolé, dépôt
# ──────────────────────────────────────────────────────────────────────


def test_t_pdf_01_copie_d_un_seul_onglet_et_profil_isole(tmp_path, temporaire_systeme):
    """T-PDF-01 (sans LibreOffice) — le faux soffice reçoit une copie, rangée dans le dossier temporaire,
    qui ne garde que l'onglet demandé ; la commande porte `--headless`, `--norestore`, un profil
    `-env:UserInstallation` temporaire, `--convert-to pdf` et `--outdir` ; le classeur d'origine est
    intact ; le PDF est déposé à la destination (qui remplace l'ancien fichier), son sha256 est rendu,
    aucun fichier temporaire ne reste, ni à côté de la destination ni dans le dossier temporaire."""
    faux = FauxSoffice(tmp_path / "faux")
    classeur = _classeur_deux_onglets(tmp_path)
    octets = classeur.read_bytes()
    destination = tmp_path / "sortie" / "R_ECO002 Nov 2026.pdf"
    destination.parent.mkdir()
    destination.write_bytes(b"ancien fichier")

    rendu = pdf().exporter_onglet_pdf(classeur, "R_ECO002 Nov 2026", destination, soffice=faux.chemin)

    (appel,) = faux.appels()
    argv = appel["argv"]
    assert argv[:2] == ["--headless", "--norestore"]
    assert argv[3:6] == ["--convert-to", "pdf", "--outdir"]
    profil = _chemin_du_profil(argv)
    assert temporaire_systeme in profil.parents, f"profil LibreOffice hors du dossier temporaire : {profil}"
    copie = Path(appel["fichier"])
    assert copie != classeur and temporaire_systeme in copie.parents
    assert Path(argv[6]) == copie.parent
    assert appel["feuilles"] == ["R_ECO002 Nov 2026"], "la copie ne garde que l'onglet demandé"
    assert classeur.read_bytes() == octets
    assert destination.read_bytes() == PDF_DU_FAUX
    assert rendu == hashlib.sha256(PDF_DU_FAUX).hexdigest() == sha256(destination)
    assert _contenu(destination.parent) == [destination.name]
    assert _contenu(temporaire_systeme) == [], "le dossier temporaire est nettoyé"


def test_t_pdf_01_un_profil_temporaire_par_conversion(tmp_path, temporaire_systeme):
    """T-PDF-01 / T-PDF-05 (sans LibreOffice) — deux conversions successives ont chacune leur profil
    LibreOffice temporaire, retiré ensuite."""
    faux = FauxSoffice(tmp_path / "faux")
    classeur = _classeur_deux_onglets(tmp_path)
    for onglet in ("R_ECO001 Nov 2026", "R_ECO002 Nov 2026"):
        pdf().exporter_onglet_pdf(classeur, onglet, tmp_path / f"{onglet}.pdf", soffice=faux.chemin)
    profils = [_chemin_du_profil(a["argv"]) for a in faux.appels()]
    assert len(profils) == 2 and profils[0] != profils[1]
    assert not any(p.exists() for p in profils)


# ──────────────────────────────────────────────────────────────────────
# T-PDF-02 — LibreOffice introuvable ; onglet absent ; sortie refusée
# ──────────────────────────────────────────────────────────────────────


def test_t_pdf_02_libreoffice_introuvable(tmp_path, temporaire_systeme, monkeypatch):
    """T-PDF-02 — sans `soffice` et sans LibreOffice trouvé : `PdfImpossible` qui dit de l'installer
    (ADR021) et de relancer `facturation emettre` ; rien n'est déposé, le dossier temporaire est vide."""
    sans_libreoffice(monkeypatch)
    classeur = _classeur_deux_onglets(tmp_path)
    destination = tmp_path / "R_ECO001 Nov 2026.pdf"

    with pytest.raises(pdf().PdfImpossible) as refus:
        pdf().exporter_onglet_pdf(classeur, "R_ECO001 Nov 2026", destination)

    message = str(refus.value)
    assert "LibreOffice introuvable" in message and "ADR021" in message and "facturation emettre" in message
    assert not destination.exists()
    assert _contenu(temporaire_systeme) == []


def test_t_pdf_02_onglet_absent(tmp_path, temporaire_systeme):
    """T-PDF-02 (cas limite) — onglet absent du classeur : `PdfImpossible` qui le nomme, avant tout
    lancement de LibreOffice ; classeur intact, rien de déposé, dossier temporaire vide."""
    faux = FauxSoffice(tmp_path / "faux")
    classeur = _classeur_deux_onglets(tmp_path)
    octets = classeur.read_bytes()
    destination = tmp_path / "R_ECO009 Nov 2026.pdf"

    with pytest.raises(pdf().PdfImpossible) as refus:
        pdf().exporter_onglet_pdf(classeur, "R_ECO009 Nov 2026", destination, soffice=faux.chemin)

    assert "R_ECO009 Nov 2026" in str(refus.value)
    assert faux.appels() == []
    assert classeur.read_bytes() == octets and not destination.exists()
    assert _contenu(temporaire_systeme) == []


@pytest.mark.parametrize("mode", ["petit", "sans_entete", "sans_eof", "rien"])
def test_t_pdf_02_sortie_refusee(tmp_path, temporaire_systeme, mode):
    """T-PDF-02 (contrôle de la sortie) — PDF de moins de 1 Ko, sans `%PDF-`, sans `%%EOF`, ou aucun
    fichier produit : `PdfImpossible` ; une destination déjà présente reste intacte ; dossier temporaire
    vide (garde cassée : le mode « ok » passe, T-PDF-01)."""
    faux = FauxSoffice(tmp_path / "faux", mode)
    classeur = _classeur_deux_onglets(tmp_path)
    destination = tmp_path / "R_ECO001 Nov 2026.pdf"
    destination.write_bytes(b"ancien fichier")

    with pytest.raises(pdf().PdfImpossible):
        pdf().exporter_onglet_pdf(classeur, "R_ECO001 Nov 2026", destination, soffice=faux.chemin)

    assert len(faux.appels()) == 1  # la conversion a bien été lancée
    assert destination.read_bytes() == b"ancien fichier"
    assert sorted(f.name for f in tmp_path.iterdir() if f.is_file()) == sorted(["ROSARI_ECO.xlsx", destination.name])
    assert _contenu(temporaire_systeme) == []


# ──────────────────────────────────────────────────────────────────────
# T-PDF-03 — délai dépassé
# ──────────────────────────────────────────────────────────────────────


def test_t_pdf_03_delai_depasse_processus_et_enfants_arretes(tmp_path, temporaire_systeme):
    """T-PDF-03 — le faux soffice s'endort (45 s) ; avec un délai de 5 s : `PdfImpossible` qui parle du
    délai, rendue bien avant la fin du sommeil ; le processus Python lancé par le faux soffice (un
    enfant du processus lancé) est arrêté ; rien n'est déposé ; dossier temporaire vide."""
    faux = FauxSoffice(tmp_path / "faux", "dormir")
    classeur = _classeur_deux_onglets(tmp_path)
    destination = tmp_path / "R_ECO001 Nov 2026.pdf"

    debut = time.monotonic()
    with pytest.raises(pdf().PdfImpossible) as refus:
        pdf().exporter_onglet_pdf(classeur, "R_ECO001 Nov 2026", destination, soffice=faux.chemin, delai_s=5)
    duree = time.monotonic() - debut

    assert duree < 30, f"{duree:.0f} s : le délai n'a pas arrêté la conversion"
    assert re.search(r"(?i)délai", str(refus.value)), str(refus.value)
    (pid,) = faux.pids()  # l'enfant a bien démarré : la garde ne passe pas à vide
    limite = time.monotonic() + 10
    while master._processus_vivant(pid) and time.monotonic() < limite:
        time.sleep(0.2)
    assert not master._processus_vivant(pid), "l'enfant du processus lancé tourne encore"
    assert not destination.exists()
    assert _contenu(temporaire_systeme) == []


# ──────────────────────────────────────────────────────────────────────
# Avec LibreOffice
# ──────────────────────────────────────────────────────────────────────


def _seance(jour: str, heures: float, taux: float) -> dict:
    return {"date": jour, "heures": heures, "taux": taux}


def _spec(n: int, seances: list[dict]) -> dict:
    return {
        "entite": ENTITE, "ecole": "ECO", "ecole_label": "ÉCOLE FICTIVE B",
        "fichier_sortie": "ROSARI/ECO/ROSARI_ECO.xlsx", "onglet": f"R_ECO00{n} Nov 2026",
        "n_facture": f"R_ECO00{n}", "date_emission": "2026-12-01", "echeance": "2026-12-31",
        "lignes": [{"promotion": "L3", "libelle": "Économie", "seances": seances}],
    }


SEANCES_1 = [_seance("2026-11-03", 3.5, 12.34), _seance("2026-11-10", 3.5, 12.34)]
SEANCES_2 = [_seance("2026-11-04", 1.5, 33.33), _seance("2026-11-12", 3.5, 12.34), _seance("2026-11-19", 3.5, 12.34)]


def _classeur_de_factures(dossier: Path, *specs: dict) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    dest = fmt.get_destinataire("ECO", entite=ENTITE)
    for spec in specs:
        facture.ecrire_onglet(wb, spec, dest, entite=ENTITE)
    chemin = dossier / "ROSARI_ECO.xlsx"
    wb.save(chemin)
    return chemin


@SANS_LIBREOFFICE
def test_t_pdf_01_pdf_d_un_seul_onglet_par_libreoffice(racine_fictive, tmp_path):
    """T-PDF-01 (avec LibreOffice) — classeur de deux factures d'une page : le PDF du second onglet a
    une seule page (une seule facture), commence par `%PDF-`, son sha256 est rendu ; le classeur
    d'origine garde ses deux onglets, intact."""
    classeur = _classeur_de_factures(tmp_path, _spec(1, SEANCES_1), _spec(2, SEANCES_2))
    octets = classeur.read_bytes()
    destination = tmp_path / "pdf" / "R_ECO002 Nov 2026.pdf"
    destination.parent.mkdir()

    rendu = pdf().exporter_onglet_pdf(classeur, "R_ECO002 Nov 2026", destination)

    contenu = destination.read_bytes()
    assert contenu.startswith(b"%PDF-") and b"%%EOF" in contenu and len(contenu) > 1024
    assert rendu == sha256(destination)
    assert len(re.findall(rb"/Type\s*/Page(?!s)", contenu)) == 1, "le PDF ne doit contenir qu'une facture"
    assert classeur.read_bytes() == octets
    assert load_workbook(classeur, read_only=True).sheetnames == ["R_ECO001 Nov 2026", "R_ECO002 Nov 2026"]


def _total_du_csv(texte: str) -> Decimal:
    """Valeur qui suit « Total HT » dans l'export CSV de l'onglet (« 136.375 », « 136,38 € »…)."""
    for ligne in csv.reader(io.StringIO(texte)):
        cellules = [c.strip() for c in ligne]
        if "Total HT" in cellules:
            valeurs = [c for c in cellules[cellules.index("Total HT") + 1:] if c]
            assert valeurs, ligne
            return Decimal(re.sub(r"[^\d,.\-]", "", valeurs[0]).replace(",", "."))
    raise AssertionError("ligne « Total HT » absente de l'export CSV")


@SANS_LIBREOFFICE
def test_t_pdf_04_libreoffice_recalcule_le_total(racine_fictive, tmp_path):
    """T-PDF-04 (avec LibreOffice) — l'onglet écrit par openpyxl laisse la formule du total sans valeur
    en cache ; converti en CSV par LibreOffice (profil isolé), son total, arrondi au centime comme à
    l'affichage, égale le total de la facture : LibreOffice recalcule les formules, sans nouvelle
    dépendance (Q-E6)."""
    classeur = _classeur_de_factures(tmp_path, _spec(2, SEANCES_2))
    assert load_workbook(classeur, data_only=True).active["Q80"].value is None  # aucune valeur en cache
    profil = tmp_path / "profil_libreoffice"
    sortie = tmp_path / "csv"
    subprocess.run(
        [str(trouver_libreoffice()), "--headless", "--norestore", f"-env:UserInstallation={profil.as_uri()}",
         "--convert-to", "csv", "--outdir", str(sortie), str(classeur)],
        check=True, capture_output=True, timeout=240,
    )
    attendu = arrondi_centime(sum((montant_exact(s["heures"], s["taux"]) for s in SEANCES_2), Decimal(0)))
    assert attendu == Decimal("136.38")  # 1,5 × 33,33 + 2 × 3,5 × 12,34 = 136,375 → 136,38
    total = _total_du_csv((sortie / "ROSARI_ECO.csv").read_text(encoding="utf-8", errors="replace"))
    assert arrondi_centime(total) == attendu, total
