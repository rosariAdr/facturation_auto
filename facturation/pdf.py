"""pdf.py — Export PDF d'un onglet de facture par LibreOffice (F-17, ADR021 ; contrats des vagues 3 à 5, § 8.3).

`exporter_onglet_pdf(classeur, onglet, destination)` rend le PDF d'un seul onglet, sans toucher au
classeur d'origine :

1. **Copie** du classeur dans un dossier temporaire du système (`tempfile`) ; la copie est chargée,
   ses autres onglets sont retirés (un onglet absent lève `PdfImpossible`, avant tout lancement de
   LibreOffice), puis elle est enregistrée. L'appelant qui vient de charger le classeur peut le passer
   (`charge`) : il est réduit et enregistré à la place de la copie, sans second chargement (F-29) ;
2. **Conversion** : `soffice --headless --norestore -env:UserInstallation=<profil temporaire>
   --convert-to pdf --outdir <dossier> <copie>`. Chaque conversion a son propre profil LibreOffice,
   rangé dans le dossier temporaire : une instance déjà ouverte sur le poste, ou une autre
   conversion lancée en même temps, ne la fait pas échouer (T-PDF-05). À l'échéance du délai, le
   processus et ses enfants sont arrêtés (`taskkill /T /F` sous Windows) ;
3. **Contrôle** de la sortie : plus de 1 Ko, début `%PDF-`, `%%EOF` présent ;
4. **Dépôt** : copie vers un fichier temporaire du dossier de destination, mise sur disque, puis
   `os.replace` (le dossier temporaire du système peut être sur un autre volume). Le dossier
   temporaire est nettoyé dans tous les cas.

Lectures retenues (validées par Adrian le 28/11/2026) : la copie s'appelle `facture.xlsx` dans un
sous-dossier `conversion/` du dossier temporaire, qui reçoit aussi le PDF (`--outdir`) ; le profil
est le sous-dossier `profil/` ; un code de sortie non nul de LibreOffice, ou l'absence de PDF,
lèvent `PdfImpossible` ; une sortie refusée laisse intacte une destination déjà présente ; le
nettoyage du dossier temporaire réessaie quelques secondes (un processus arrêté peut tenir ses
fichiers un instant sous Windows).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from openpyxl import Workbook, load_workbook

from facturation import verification

DELAI_PDF_S = 180
TAILLE_MIN_PDF = 1024
NOM_COPIE = "facture.xlsx"

MESSAGE_INTROUVABLE = (
    "LibreOffice introuvable : installez-le (ADR021), puis relancez `facturation emettre` ; seules les "
    "étapes restantes seront refaites"
)

_ESSAIS_NETTOYAGE = 50
_PAUSE_NETTOYAGE_S = 0.2


class PdfImpossible(RuntimeError):
    """Le PDF n'a pas pu être produit : LibreOffice absent, onglet absent, délai dépassé, sortie refusée."""


def _arreter_arbre(processus: subprocess.Popen) -> None:
    """Arrête le processus lancé et ses enfants (une conversion qui ne rend pas la main)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(processus.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.killpg(processus.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            processus.kill()
    try:
        processus.wait(timeout=30)
    except subprocess.TimeoutExpired:  # pragma: no cover - processus impossible à arrêter
        processus.kill()


def _nettoyer(dossier: Path) -> None:
    """Supprime le dossier temporaire ; réessaie un moment si un fichier y est encore tenu."""
    for _ in range(_ESSAIS_NETTOYAGE):
        try:
            shutil.rmtree(dossier)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(_PAUSE_NETTOYAGE_S)
    shutil.rmtree(dossier, ignore_errors=True)


def _copie_d_un_onglet(classeur: Path, onglet: str, copie: Path, charge: Workbook | None = None) -> None:
    """Copie le classeur et n'y garde que l'onglet demandé ; `charge`, s'il est donné, est ce classeur
    déjà chargé (jamais enregistré), réduit et enregistré sous le nom de la copie, puis fermé.

    Raises:
        PdfImpossible: classeur illisible, ou onglet absent (le message le nomme).
    """
    copie.parent.mkdir(parents=True, exist_ok=True)
    if charge is not None:
        wb = charge
    else:
        shutil.copyfile(classeur, copie)
        try:
            wb = load_workbook(copie)
        except Exception as exc:  # classeur abîmé : l'export ne peut pas se faire
            raise PdfImpossible(f"classeur {classeur.name} illisible ({type(exc).__name__} : {exc})") from exc
    try:
        if onglet not in wb.sheetnames:
            raise PdfImpossible(
                f"onglet « {onglet} » absent de {classeur.name} : rien à convertir (onglets : "
                f"{', '.join(wb.sheetnames)})"
            )
        for feuille in [*wb.worksheets, *wb.chartsheets]:
            if feuille.title != onglet:
                wb.remove(feuille)
        wb.active = 0
        wb[onglet].sheet_view.tabSelected = True
        wb.save(copie)
    finally:
        wb.close()


def _controler_sortie(contenu: bytes, nom: str) -> None:
    """Refuse une sortie qui n'a pas l'allure d'un PDF complet."""
    if len(contenu) <= TAILLE_MIN_PDF:
        raise PdfImpossible(f"PDF produit trop petit ({len(contenu)} octets, plus de {TAILLE_MIN_PDF} attendus) : {nom}")
    if not contenu.startswith(b"%PDF-"):
        raise PdfImpossible(f"le fichier produit n'est pas un PDF (début « %PDF- » absent) : {nom}")
    if b"%%EOF" not in contenu:
        raise PdfImpossible(f"PDF produit incomplet (« %%EOF » absent) : {nom}")


def _deposer(contenu: bytes, destination: Path) -> None:
    """Écrit le PDF dans un temporaire du dossier de destination, puis le substitue à la destination."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporaire = destination.with_name(f"{destination.name}.tmp-{os.getpid()}")
    try:
        with open(temporaire, "wb") as flux:
            flux.write(contenu)
            flux.flush()
            os.fsync(flux.fileno())
        os.replace(temporaire, destination)
    except BaseException:
        try:
            temporaire.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _convertir(executable: Path, copie: Path, profil: Path, delai_s: int) -> None:
    """Lance LibreOffice sur la copie ; arrête le processus et ses enfants à l'échéance du délai."""
    commande = [
        str(executable), "--headless", "--norestore", f"-env:UserInstallation={profil.as_uri()}",
        "--convert-to", "pdf", "--outdir", str(copie.parent), str(copie),
    ]
    options: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        options["start_new_session"] = True  # un groupe de processus, pour arrêter aussi les enfants
    try:
        processus = subprocess.Popen(commande, **options)
    except OSError as exc:
        raise PdfImpossible(f"LibreOffice ne se lance pas ({executable}) : {exc}") from exc
    try:
        code = processus.wait(timeout=delai_s)
    except subprocess.TimeoutExpired:
        _arreter_arbre(processus)
        raise PdfImpossible(
            f"délai de {delai_s} s dépassé pour la conversion en PDF : LibreOffice a été arrêté ; relancez "
            "`facturation emettre`, seules les étapes restantes seront refaites"
        ) from None
    if code != 0:
        raise PdfImpossible(f"LibreOffice a échoué (code {code}) pendant la conversion en PDF")


def exporter_onglet_pdf(classeur: Path, onglet: str, destination: Path, *, soffice: Path | None = None,
                        delai_s: int = DELAI_PDF_S, charge: Workbook | None = None) -> str:
    """Rend en PDF le seul onglet `onglet` du classeur, déposé à `destination`.

    Args:
        classeur: classeur de l'école (il n'est jamais modifié).
        onglet: titre de l'onglet de la facture.
        destination: chemin du PDF ; un fichier déjà présent n'est remplacé que par un PDF contrôlé.
        soffice: exécutable LibreOffice ; par défaut, celui que trouve `verification.trouver_libreoffice`.
        delai_s: délai de la conversion, en secondes.
        charge: le classeur `classeur` déjà chargé par l'appelant et jamais enregistré, ou None ; il
            est réduit à l'onglet pour la copie, puis fermé (F-29).

    Returns:
        Le sha256 du PDF déposé.

    Raises:
        PdfImpossible: LibreOffice introuvable, onglet absent, délai dépassé, échec de LibreOffice,
            ou sortie refusée (taille, en-tête, fin de fichier) ; rien n'est déposé.
    """
    classeur, destination = Path(classeur), Path(destination)
    executable = Path(soffice) if soffice is not None else verification.trouver_libreoffice()
    if executable is None or not classeur.is_file():
        if charge is not None:
            charge.close()
        if executable is None:
            raise PdfImpossible(MESSAGE_INTROUVABLE)
        raise PdfImpossible(f"classeur introuvable : {classeur}")
    dossier = Path(tempfile.mkdtemp(prefix="facturation_pdf_"))
    try:
        copie = dossier / "conversion" / NOM_COPIE
        _copie_d_un_onglet(classeur, onglet, copie, charge)
        _convertir(executable, copie, dossier / "profil", delai_s)
        sortie = copie.with_suffix(".pdf")
        if not sortie.is_file():
            raise PdfImpossible(f"LibreOffice n'a produit aucun PDF pour l'onglet « {onglet} » de {classeur.name}")
        contenu = sortie.read_bytes()
        _controler_sortie(contenu, f"onglet « {onglet} » de {classeur.name}")
        _deposer(contenu, destination)
        return hashlib.sha256(contenu).hexdigest()
    finally:
        _nettoyer(dossier)
