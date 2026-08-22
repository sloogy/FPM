"""FPM meldet dem Host, was die Sammlungspruefung gefunden hat.

Die Hinweise gab es laengst - ``build_collection_health`` liefert sie seit
Langem fuers eigene Dashboard. Sichtbar waren sie nur dort. Seit LifePlanner
0.5.16 zeigt der Host die Meldungen aller Module auf seiner Uebersichtsseite;
Loop 48 haengt FPM daran.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from logic.lifeplanner_notices import (
    DRINGLICHKEITEN,
    HOECHSTZAHL,
    MANIFEST_SCHEMA,
    NOTICE_SCHEMA,
    NOTICES_FILE,
    STUFEN,
    Meldung,
    aus_health_insights,
    kennung,
    schreibe_meldungen,
)


@dataclass
class _Hinweis:
    """Nachbildung von HealthInsight - der Test soll keine Datenbank brauchen."""

    severity: str = "warning"
    area: str = "ink"
    code: str = "ink_low"
    entity: str = "Pelikan M205"
    detail: str = "3 ml"
    action: str = "clean_or_refill"
    sort_score: int = 50


def _lies(pfad) -> tuple[dict, list[dict]]:
    zeilen = [
        json.loads(z)
        for z in pfad.read_text(encoding="utf-8").splitlines()
        if z.strip()
    ]
    return zeilen[0], zeilen[1:]


def _meldung(nr: int = 1, dringlichkeit: str = "info") -> Meldung:
    return Meldung(
        kennung=kennung("probe", nr),
        dringlichkeit=dringlichkeit,
        ueberschrift=f"Probe {nr}",
        zusatz="Zusatz",
        bereich="test",
    )


def test_datei_beginnt_mit_einem_manifest(tmp_path) -> None:
    ziel = tmp_path / "fpm_notices.jsonl"
    schreibe_meldungen([_meldung()], ziel)
    kopf, eintraege = _lies(ziel)
    assert kopf["schema"] == MANIFEST_SCHEMA
    assert kopf["module"]
    assert eintraege[0]["schema"] == NOTICE_SCHEMA


def test_schreiben_ersetzt_statt_anzuhaengen(tmp_path) -> None:
    """Ein gereinigter Fueller soll von selbst aus dem Dashboard verschwinden."""
    ziel = tmp_path / "fpm_notices.jsonl"
    schreibe_meldungen([_meldung(1), _meldung(2)], ziel)
    schreibe_meldungen([_meldung(3)], ziel)
    _, eintraege = _lies(ziel)
    assert [e["headline"] for e in eintraege] == ["Probe 3"]


def test_dringlichstes_steht_oben(tmp_path) -> None:
    ziel = tmp_path / "fpm_notices.jsonl"
    schreibe_meldungen(
        [_meldung(1, "info"), _meldung(2, "kritisch"), _meldung(3, "warnung")], ziel
    )
    _, eintraege = _lies(ziel)
    assert [e["urgency"] for e in eintraege] == ["kritisch", "warnung", "info"]


def test_die_zahl_der_meldungen_ist_gedeckelt(tmp_path) -> None:
    ziel = tmp_path / "fpm_notices.jsonl"
    geschrieben = schreibe_meldungen(
        [_meldung(nr, "warnung") for nr in range(HOECHSTZAHL + 3)], ziel
    )
    _, eintraege = _lies(ziel)
    assert geschrieben == len(eintraege) == HOECHSTZAHL + 1
    assert eintraege[-1]["area"] == "sammel"


def test_kennung_ist_stabil_und_kein_klartext() -> None:
    a = kennung("health", "ink", "ink_low", "Pelikan M205")
    b = kennung("health", "ink", "ink_low", "Pelikan M205")
    c = kennung("health", "ink", "ink_low", "Lamy 2000")
    assert a == b != c
    assert "Pelikan" not in a


def test_meldung_ohne_ueberschrift_wird_abgelehnt() -> None:
    with pytest.raises(ValueError):
        Meldung(kennung="x", dringlichkeit="info", ueberschrift="  ")


def test_unbekannte_dringlichkeit_wird_abgelehnt() -> None:
    with pytest.raises(ValueError):
        Meldung(kennung="x", dringlichkeit="dringend", ueberschrift="Probe")


# ── Uebersetzung der Sammlungspruefung ────────────────────────────────────


def test_hinweis_wird_zu_einer_fertig_formulierten_meldung() -> None:
    """Der Host uebersetzt nichts - er kennt FPMs Sprachdateien nicht."""
    (meldung,) = aus_health_insights([_Hinweis()])
    assert meldung.dringlichkeit == "warnung"
    assert meldung.ueberschrift.startswith("Pelikan M205: ")
    # Der Code selbst darf nicht durchschlagen: "ink_low" saehe im
    # Dashboard aus wie ein Fehler.
    assert "ink_low" not in meldung.ueberschrift
    assert "3 ml" in meldung.ueberschrift
    assert meldung.bereich == "ink"


def test_alle_stufen_werden_zugeordnet() -> None:
    for englisch, deutsch in STUFEN.items():
        (meldung,) = aus_health_insights([_Hinweis(severity=englisch)])
        assert meldung.dringlichkeit == deutsch


def test_unbekannte_stufe_wird_zur_info_statt_verworfen() -> None:
    """Eine kaputte Stufe ist ein Fehler in der Quelle, kein Grund zu schweigen."""
    (meldung,) = aus_health_insights([_Hinweis(severity="dringend")])
    assert meldung.dringlichkeit == "info"


def test_hinweis_ohne_bezugsobjekt_bleibt_lesbar() -> None:
    (meldung,) = aus_health_insights([_Hinweis(entity="")])
    assert meldung.ueberschrift
    assert not meldung.ueberschrift.startswith(": ")


def test_unbekannter_code_verhindert_keine_meldung() -> None:
    """Eine fehlende Uebersetzung darf keine Meldung schlucken.

    Die Meldung ist wichtiger als ihre Formulierung - lieber der
    Schluessel im Dashboard als gar nichts.
    """
    (meldung,) = aus_health_insights([_Hinweis(code="gibt_es_nicht")])
    assert meldung.ueberschrift


# ── Kontrakt: was hier geschrieben wird, muss der Host lesen koennen ───────


def test_geschriebene_datei_passt_zum_host_schema(tmp_path) -> None:
    """Die Feldnamen sind der Vertrag, nicht die Bequemlichkeit.

    Schreib- und Leseseite liegen in verschiedenen Repositories. Wer hier
    ``ueberschrift`` statt ``headline`` schreibt, merkt es erst, wenn das
    Dashboard leer bleibt - und das sieht aus wie "es ist nichts los".
    """
    ziel = tmp_path / NOTICES_FILE
    schreibe_meldungen(aus_health_insights([_Hinweis(severity="critical")]), ziel)
    kopf, eintraege = _lies(ziel)

    assert kopf["schema"] == "lifeplanner.notice.manifest.v1"
    assert kopf["module_version"]

    (eintrag,) = eintraege
    assert set(eintrag) == {"schema", "id", "urgency", "headline", "detail", "area"}
    assert eintrag["schema"] == "lifeplanner.notice.v1"
    assert eintrag["urgency"] in DRINGLICHKEITEN


def test_der_dateiname_passt_zum_suchmuster_des_hosts() -> None:
    """Der Host sucht ``*_notices.jsonl`` im Brueckenordner."""
    assert NOTICES_FILE.endswith("_notices.jsonl")


def test_dringlichkeiten_stimmen_mit_dem_host_ueberein() -> None:
    """Weichen sie ab, sortiert der Host anders, als FPM gemeint hat."""
    assert DRINGLICHKEITEN == ("info", "warnung", "kritisch")


def test_meldungen_tragen_keine_preise(tmp_path) -> None:
    """Nur Ergebnisse - die Datei ist fuer jedes Modul lesbar."""
    ziel = tmp_path / NOTICES_FILE
    schreibe_meldungen(aus_health_insights([_Hinweis()]), ziel)
    inhalt = ziel.read_text(encoding="utf-8").lower()
    for verboten in ("price", "purchase_price", "market_value", "amount"):
        assert verboten not in inhalt
