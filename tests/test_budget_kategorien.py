"""Die Kategorien fuer den BudgetManager kommen aus dem BudgetManager.

Bis Loop 49 schickte FPM feste Namen mit: "Hobby/Fueller", "Hobby/Tinte".
Im BudgetManager des Nutzers gibt es die meist nicht - der Import legte sie
an oder jede Zahlung musste von Hand zugeordnet werden. Der Katalog wird
jetzt von dort veroeffentlicht und in FPMs Einstellungen zugeordnet.

FPM oeffnet dessen Datenbank dabei nie; es liest die Liste aus dem
Brueckenordner, wie schon bei den Sparzielen.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from logic.budget_export_service import (
    BUDGETMANAGER_CATEGORIES_FILE,
    DEFAULT_CATEGORY_MAP,
    TYP_AUSGABEN,
    TYP_ERSPARNISSE,
    budget_category_for,
    expense_to_budgetmanager_record,
    load_budgetmanager_categories,
)


def _katalog(tmp_path, eintraege: list[tuple[str, str]]):
    pfad = tmp_path / BUDGETMANAGER_CATEGORIES_FILE
    zeilen = [
        json.dumps(
            {
                "schema": "budgetmanager.categories.manifest.v1",
                "source": "BudgetManager",
            }
        )
    ]
    zeilen += [
        json.dumps(
            {"schema": "budgetmanager.category.v1", "typ": typ, "name": name},
            ensure_ascii=False,
        )
        for typ, name in eintraege
    ]
    pfad.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return pfad


@dataclass
class _Ausgabe:
    id: int = 1
    item_type: str = "pen"
    total: float = 120.0
    currency: str = "CHF"
    purchase_date = None
    vendor: str = "Papeterie"
    notes: str = ""
    amount: float = 120.0
    shipping: float = 0.0
    customs: float = 0.0


# ── Katalog lesen ─────────────────────────────────────────────────────────


def test_katalog_wird_gelesen(tmp_path) -> None:
    pfad = _katalog(
        tmp_path, [(TYP_AUSGABEN, "Freizeit"), (TYP_ERSPARNISSE, "Wunschliste")]
    )
    assert load_budgetmanager_categories(pfad) == ["Freizeit", "Wunschliste"]


def test_nach_typ_gefiltert(tmp_path) -> None:
    """Eine Ausgabe gehoert in eine Ausgabenkategorie, nicht in eine Ersparnis."""
    pfad = _katalog(
        tmp_path, [(TYP_AUSGABEN, "Freizeit"), (TYP_ERSPARNISSE, "Wunschliste")]
    )
    assert load_budgetmanager_categories(pfad, typ=TYP_AUSGABEN) == ["Freizeit"]
    assert load_budgetmanager_categories(pfad, typ=TYP_ERSPARNISSE) == ["Wunschliste"]


def test_fehlender_katalog_ist_kein_fehler(tmp_path) -> None:
    """Wer den BudgetManager nicht nutzt, soll keine Meldung sehen."""
    assert load_budgetmanager_categories(tmp_path / "gibtsnicht.jsonl") == []


def test_kaputte_zeile_stoppt_den_katalog_nicht(tmp_path) -> None:
    pfad = tmp_path / BUDGETMANAGER_CATEGORIES_FILE
    pfad.write_text(
        json.dumps(
            {"schema": "budgetmanager.category.v1", "typ": "Ausgaben", "name": "A"}
        )
        + "\n{kaputt\n"
        + json.dumps(
            {"schema": "budgetmanager.category.v1", "typ": "Ausgaben", "name": "B"}
        )
        + "\n",
        encoding="utf-8",
    )
    assert load_budgetmanager_categories(pfad) == ["A", "B"]


def test_fremdes_schema_wird_uebergangen(tmp_path) -> None:
    """Im Brueckenordner liegen mehrere Dateien nebeneinander."""
    pfad = tmp_path / BUDGETMANAGER_CATEGORIES_FILE
    pfad.write_text(
        json.dumps({"schema": "fpm.import.v1", "name": "Nicht ich"}) + "\n",
        encoding="utf-8",
    )
    assert load_budgetmanager_categories(pfad) == []


def test_doppelte_namen_erscheinen_einmal(tmp_path) -> None:
    pfad = _katalog(tmp_path, [(TYP_AUSGABEN, "Freizeit"), (TYP_AUSGABEN, "Freizeit")])
    assert load_budgetmanager_categories(pfad) == ["Freizeit"]


# ── Zuordnung anwenden ────────────────────────────────────────────────────


def test_ohne_zuordnung_gilt_die_vorgabe() -> None:
    assert budget_category_for("pen", None) == DEFAULT_CATEGORY_MAP["pen"]
    assert budget_category_for("pen", {}) == DEFAULT_CATEGORY_MAP["pen"]


def test_die_zuordnung_gewinnt_ueber_die_vorgabe() -> None:
    assert budget_category_for("pen", {"pen": "Freizeit"}) == "Freizeit"


def test_leerer_eintrag_faellt_auf_die_vorgabe_zurueck() -> None:
    """Ein geleertes Auswahlfeld heisst "Vorgabe", nicht "leere Kategorie"."""
    assert budget_category_for("pen", {"pen": "   "}) == DEFAULT_CATEGORY_MAP["pen"]


def test_unbekannte_artikelart_landet_in_sonstiges() -> None:
    assert budget_category_for("teekessel", {}) == DEFAULT_CATEGORY_MAP["other"]


def test_der_export_nutzt_die_zuordnung() -> None:
    datensatz = expense_to_budgetmanager_record(
        _Ausgabe(), category_map={"pen": "Freizeit"}
    )
    assert datensatz["category_path"] == "Freizeit"


def test_der_export_ohne_zuordnung_bleibt_wie_bisher() -> None:
    """Bestehende Installationen sollen sich nicht anders verhalten."""
    datensatz = expense_to_budgetmanager_record(_Ausgabe())
    assert datensatz["category_path"] == DEFAULT_CATEGORY_MAP["pen"]


def test_alle_vorgabe_arten_sind_zuordenbar() -> None:
    """Die Oberflaeche bietet genau die Arten an, die die Vorgabe kennt.

    Waere eine Art nur in der Vorgabe, liesse sie sich nie zuordnen; waere
    eine nur in der Oberflaeche, ginge die Zuordnung ins Leere.
    """
    from ui.settings_widget import SettingsWidget

    assert set(SettingsWidget.ITEM_TYPES) == set(DEFAULT_CATEGORY_MAP)


# ── Gespeicherte Zuordnung ────────────────────────────────────────────────


class _Settings:
    """Kleinster Ersatz fuer AppSettings."""

    def __init__(self, wert: str = "") -> None:
        self.wert = wert

    def get(self, _session, _key, default=""):
        return self.wert or default

    def set(self, _session, _key, wert):
        self.wert = wert


def test_kaputte_einstellung_gilt_als_keine(monkeypatch) -> None:
    """Eine unlesbare Zuordnung darf den Export nicht anhalten.

    Dann greift die Vorgabe, und in den Einstellungen steht eine leere
    Zuordnung - besser als ein Absturz beim Speichern der Ausgaben.
    """
    import database.models as models
    from logic.budget_export_service import load_category_map

    monkeypatch.setattr(models, "AppSettings", _Settings("{kaputt"))
    assert load_category_map(object()) == {}


def test_gespeicherte_zuordnung_wird_gelesen(monkeypatch) -> None:
    import database.models as models
    from logic.budget_export_service import load_category_map

    monkeypatch.setattr(models, "AppSettings", _Settings('{"pen": "Freizeit"}'))
    assert load_category_map(object()) == {"pen": "Freizeit"}


def test_leere_eintraege_werden_nicht_gespeichert(monkeypatch) -> None:
    """ "Vorgabe verwenden" soll nichts speichern, nicht einen leeren Namen."""
    import database.models as models
    from logic.budget_export_service import load_category_map, save_category_map

    ablage = _Settings()
    monkeypatch.setattr(models, "AppSettings", ablage)
    save_category_map(object(), {"pen": "Freizeit", "ink": "", "nib": "   "})
    assert load_category_map(object()) == {"pen": "Freizeit"}


# ── Eine kaputte Zeile darf keine Anzeige leeren ──────────────────────────


def test_sparziele_ueberleben_eine_kaputte_zeile(tmp_path) -> None:
    """Der Fund dieses Loops, und der schwerere von beiden.

    ``load_budgetmanager_savings_goals`` brach bei einer einzigen unlesbaren
    Zeile ganz ab - das Dashboard zeigte dann *keine* Sparziele, obwohl
    zwanzig gültige daneben standen. Eine abgeschnittene letzte Zeile
    (der Schreiber wurde unterbrochen) reichte dafür.

    Das sieht aus wie Datenverlust und ist keiner. Der BudgetManager hatte
    denselben Fall auf seiner Leseseite in Loop 2 behoben.
    """
    from logic.budget_export_service import (
        BUDGETMANAGER_SAVINGS_GOALS_FILE,
        load_budgetmanager_savings_goals,
    )

    pfad = tmp_path / BUDGETMANAGER_SAVINGS_GOALS_FILE
    ziel = {
        "schema": "fpm.savings-goal.v1",
        "external_id": "bm:goal:1",
        "label": "Wunschfüller",
        "target_amount": 500.0,
        "saved_amount": 200.0,
        "status": "sparend",
    }
    pfad.write_text(
        json.dumps(ziel, ensure_ascii=False) + "\n" + '{"abgeschnitten": ',
        encoding="utf-8",
    )
    ziele = load_budgetmanager_savings_goals(pfad)
    assert len(ziele) == 1
    assert ziele[0].label == "Wunschfüller"


def test_der_import_bleibt_streng(tmp_path) -> None:
    """Beim Übernehmen von Buchungen ist ein harter Fehler richtig.

    Wer Vorschläge in seine Buchhaltung übernimmt, soll nicht
    stillschweigend die Hälfte bekommen. Die Nachsicht oben gilt nur für
    Anzeigen.
    """
    import pytest

    from logic.budget_export_service import load_budgetmanager_expense_proposals

    pfad = tmp_path / "eingang.jsonl"
    pfad.write_text('{"schema": "fpm.import.v1"}\n{kaputt\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_budgetmanager_expense_proposals(pfad)
