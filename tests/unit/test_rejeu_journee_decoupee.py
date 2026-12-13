"""F-64 — Journée découpée autrement : une ligne « journée » sur la facture émise face à deux créneaux dans
l'agenda (ou l'inverse), même total d'heures au même taux : une info, pas d'écarts créneau par créneau.

Garde cassée une fois (CONTRIBUTING § 7) : avec la comparaison des totaux retirée (tout jour de nombre de
créneaux différent regroupé), `test_total_different_stays_slot_by_slot` est rouge.
"""

from __future__ import annotations

from datetime import date, time
from types import SimpleNamespace

from facturation import rejeu


def _line(day: date, start: time, end: time, hours: float, rate: float = 50.0):
    return SimpleNamespace(date=day, debut=start, fin=end, heures=hours, taux=rate)


def _expected(day: str, start: str, hours: float, rate: float = 50.0) -> dict:
    return {"date": day, "debut": start, "heures": hours, "taux": rate}


def _run(seances, lignes):
    notes = []

    def ajouter(nature, detail, **kw):
        notes.append((nature, kw.get("gravite", rejeu.ECART), detail))

    restantes, libres = rejeu._days_split_differently(seances, lignes, ajouter)
    return restantes, libres, notes


def test_one_invoice_line_two_calendar_slots_same_total():
    day = date(2026, 3, 9)
    restantes, libres, notes = _run(
        [_expected("2026-03-09", "09:00", 7.0)],
        [_line(day, time(9), time(13), 4.0), _line(day, time(14), time(17), 3.0)])
    assert restantes == [] and libres == []
    assert [(n, g) for n, g, _ in notes] == [(rejeu.DECOUPAGE, rejeu.INFO)]


def test_total_different_stays_slot_by_slot():
    day = date(2026, 3, 9)
    restantes, libres, notes = _run(
        [_expected("2026-03-09", "09:00", 7.0)],
        [_line(day, time(9), time(13), 4.0), _line(day, time(14), time(18), 4.0)])
    assert len(restantes) == 1 and len(libres) == 2 and notes == []


def test_different_rates_stay_slot_by_slot():
    day = date(2026, 3, 9)
    restantes, libres, notes = _run(
        [_expected("2026-03-09", "09:00", 7.0, 50.0)],
        [_line(day, time(9), time(13), 4.0, 50.0), _line(day, time(14), time(17), 3.0, 60.0)])
    assert len(restantes) == 1 and len(libres) == 2 and notes == []


def test_same_number_of_slots_is_left_to_slot_comparison():
    day = date(2026, 3, 9)
    restantes, libres, notes = _run([_expected("2026-03-09", "09:00", 3.0)], [_line(day, time(10), time(13), 3.0)])
    assert len(restantes) == 1 and len(libres) == 1 and notes == []
