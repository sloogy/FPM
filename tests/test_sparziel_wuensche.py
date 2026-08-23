"""Ein Wunschfueller wird im BudgetManager zum Sparziel.

(Zielbild des Nutzers: "wenn ich ein Wunschfueller habe, kann ich ihn auch
zum Budgettool senden als Sparziel".)

Die Gegenrichtung gab es laengst - FPM spiegelt die Sparziele des
BudgetManagers auf seinem Dashboard. Der Weg hin fehlte: Wer auf einen
Fueller sparen wollte, musste das Ziel dort von Hand anlegen.

Wie beim Ausgabenexport ist es ein *Vorschlag*. FPM oeffnet die
BudgetManager-Datenbank nie und legt dort nichts an.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from logic.budget_export_service import (
    FPM_SAVINGS_WISHES_FILE,
    export_savings_wishes,
    wish_to_savings_goal_record,
)


@dataclass
class _Wunsch:
    id: int = 1
    item_type: str = "pen"
    title: str = "Wunsch"
    brand: str = "Pelikan"
    model: str = "M800"
    variant: str = ""
    status: str = "wish"
    desired_price: float = 400.0
    expected_price: float = 480.0
    shipping: float = 15.0
    customs: float = 25.0
    currency: str = "CHF"
    reason: str = "Seit Jahren"


def _zeilen(pfad) -> list[dict]:
    import json

    return [
        json.loads(z)
        for z in pfad.read_text(encoding="utf-8").splitlines()
        if z.strip()
    ]


def test_der_zielbetrag_ist_der_endpreis() -> None:
    """Erwarteter Preis plus Versand und Zoll - nicht der Wunschpreis.

    Wer auf einen Fueller spart, muss den Betrag zurueckgelegt haben, den er
    am Ende zahlt. Ein zu niedriges Ziel ist schlimmer als keines: Es meldet
    "erreicht", und das Geld reicht trotzdem nicht.
    """
    datensatz = wish_to_savings_goal_record(_Wunsch())
    assert datensatz["target_amount"] == pytest.approx(520.0)


def test_der_name_kommt_aus_marke_und_modell() -> None:
    datensatz = wish_to_savings_goal_record(_Wunsch())
    assert datensatz["name"] == "Pelikan M800"


def test_ohne_marke_und_modell_gilt_der_titel() -> None:
    datensatz = wish_to_savings_goal_record(_Wunsch(brand="", model="", title="Etwas"))
    assert datensatz["name"] == "Etwas"


def test_die_kennung_ist_stabil() -> None:
    """Ein zweiter Export darf kein zweites Sparziel erzeugen."""
    a = wish_to_savings_goal_record(_Wunsch(id=7))
    b = wish_to_savings_goal_record(_Wunsch(id=7, expected_price=500.0))
    assert a["external_id"] == b["external_id"] == "fpm:wish:7"


def test_gekaufte_wuensche_gehen_nicht_mit(tmp_path) -> None:
    """Ein gekaufter Fueller braucht kein Sparziel mehr."""
    ziel = tmp_path / FPM_SAVINGS_WISHES_FILE
    ergebnis = export_savings_wishes(
        [
            _Wunsch(id=1),
            _Wunsch(id=2, status="bought"),
            _Wunsch(id=3, status="rejected"),
        ],
        ziel,
    )
    assert ergebnis.count == 1


def test_wunsch_ohne_betrag_geht_nicht_mit(tmp_path) -> None:
    """Ohne Zielbetrag ist es kein Sparziel, sondern eine Notiz."""
    ziel = tmp_path / FPM_SAVINGS_WISHES_FILE
    ergebnis = export_savings_wishes(
        [_Wunsch(expected_price=0.0, shipping=0.0, customs=0.0)], ziel
    )
    assert ergebnis.count == 0


def test_schreiben_ersetzt_statt_anzuhaengen(tmp_path) -> None:
    """Die Datei ist der aktuelle Stand der offenen Wuensche."""
    ziel = tmp_path / FPM_SAVINGS_WISHES_FILE
    export_savings_wishes([_Wunsch(id=1), _Wunsch(id=2)], ziel)
    export_savings_wishes([_Wunsch(id=3)], ziel)
    kennungen = [z["external_id"] for z in _zeilen(ziel) if "external_id" in z]
    assert kennungen == ["fpm:wish:3"]


def test_die_kategorie_wird_mitgegeben(tmp_path) -> None:
    ziel = tmp_path / FPM_SAVINGS_WISHES_FILE
    export_savings_wishes([_Wunsch()], ziel, kategorie="Wunschliste")
    (datensatz,) = [z for z in _zeilen(ziel) if "external_id" in z]
    assert datensatz["category"] == "Wunschliste"


def test_die_datei_beginnt_mit_einem_manifest(tmp_path) -> None:
    """Wie die uebrigen Brueckendateien - der Empfaenger erkennt daran,
    was er vor sich hat, bevor er die erste Zeile deutet."""
    ziel = tmp_path / FPM_SAVINGS_WISHES_FILE
    export_savings_wishes([_Wunsch()], ziel)
    kopf = _zeilen(ziel)[0]
    assert kopf["schema"] == "budgetmanager.savings_goal_request.manifest.v1"
    assert kopf["mode"] == "reviewable_bridge_import"


def test_der_datensatz_traegt_die_erwarteten_felder(tmp_path) -> None:
    """Die Feldnamen sind der Vertrag - die Leseseite liegt in einem
    anderen Repository."""
    datensatz = wish_to_savings_goal_record(_Wunsch(), kategorie="Wunschliste")
    assert set(datensatz) == {
        "schema",
        "operation",
        "external_id",
        "source",
        "name",
        "target_amount",
        "currency",
        "category",
        "item_type",
        "notes",
    }
    assert datensatz["schema"] == "budgetmanager.savings_goal_request.v1"
    assert datensatz["operation"] == "upsert"
