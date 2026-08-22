"""Meldungen des FountainPen Managers an das LifePlanner-Dashboard.

Der Host zeigt seit LifePlanner 0.5.16 auf seiner Uebersichtsseite, was die
Module melden. FPM hat dafuer bereits alles: ``build_collection_health``
liefert priorisierte Hinweise zur Sammlung - eine Befuellung ueber dem
Safety-Limit, ein gesperrter Fueller, eine Tinte, die zur Neige geht. Sie
standen bisher nur auf FPMs eigenem Dashboard.

Geschrieben wird nach ``lifeplanner.notice.v1``. Das Format steht in
``Liveplanner/docs/MELDUNGEN_DASHBOARD.md``; die Schreibseite ist wortgleich
zur Fassung im BudgetManager.

Zwei Punkte, die aus dem Modul-Host-Vertrag folgen:

* **Der Text ist hier schon fertig.** Der Host uebersetzt nichts - er kennt
  FPMs Sprachdateien nicht. Uebersetzt wird darum vor dem Schreiben, in der
  Sprache, die im Modul eingestellt ist.
* **Nur Ergebnisse.** Eine Meldung traegt eine Zeile Text und eine
  Dringlichkeit. Keine Preise, keine Marktwerte, keine Tintenbestaende als
  Zahl fuer sich.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from app_info import APP_NAME, APP_VERSION
from logic.atomic_write import atomar_offen
from logic.budget_export_service import default_bridge_dir

NOTICES_FILE = "fpm_notices.jsonl"
MANIFEST_SCHEMA = "lifeplanner.notice.manifest.v1"
NOTICE_SCHEMA = "lifeplanner.notice.v1"

# Aufsteigend nach Dringlichkeit - der Host sortiert danach.
DRINGLICHKEITEN = ("info", "warnung", "kritisch")

# HealthInsight kennt englische Stufen. Die Zuordnung steht hier an einer
# Stelle, damit sie nicht in jeder Schleife neu erfunden wird.
STUFEN = {"critical": "kritisch", "warning": "warnung", "info": "info"}

# Ohne Deckel flutet ein Modul das Dashboard. Wer 50 ungereinigte Fueller
# hat, hat ein Pflegeproblem und kein Anzeigeproblem.
HOECHSTZAHL = 20


@dataclass(frozen=True)
class Meldung:
    """Eine Zeile fuers Host-Dashboard."""

    kennung: str
    dringlichkeit: str
    ueberschrift: str
    zusatz: str = ""
    bereich: str = ""

    def __post_init__(self) -> None:
        if self.dringlichkeit not in DRINGLICHKEITEN:
            raise ValueError(
                f"unbekannte Dringlichkeit {self.dringlichkeit!r}; "
                f"erlaubt sind {DRINGLICHKEITEN}"
            )
        if not self.ueberschrift.strip():
            raise ValueError("eine Meldung ohne Ueberschrift sagt nichts")

    def als_zeile(self) -> dict:
        return {
            "schema": NOTICE_SCHEMA,
            "id": self.kennung,
            "urgency": self.dringlichkeit,
            "headline": self.ueberschrift,
            "detail": self.zusatz,
            "area": self.bereich,
        }


def kennung(*teile: object) -> str:
    """Stabile Kennung aus den Bestandteilen einer Meldung.

    Gekuerzter Hash statt Klartext: Die Datei liegt im Brueckenordner und ist
    fuer jedes Modul lesbar. Ein Fuellername ist nichts, was dort in
    Rohform stehen muss.
    """
    roh = "\x1f".join(str(teil) for teil in teile)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:16]


def notices_path(bridge_dir: Path | None = None) -> Path:
    return (bridge_dir or default_bridge_dir()) / NOTICES_FILE


def schreibe_meldungen(meldungen: list[Meldung], path: str | Path | None = None) -> int:
    """Schreibt die Meldungen als vollstaendigen Stand.

    Kein Anhaengen: Die Datei ist eine Momentaufnahme dessen, was gerade
    gilt. Ein gereinigter Fueller verschwindet damit von selbst aus dem
    Dashboard, statt bis zum naechsten Aufraeumlauf darin zu stehen.
    """
    ziel = Path(path) if path is not None else notices_path()
    ziel.parent.mkdir(parents=True, exist_ok=True)

    geordnet = sorted(
        meldungen,
        key=lambda m: (-DRINGLICHKEITEN.index(m.dringlichkeit), m.ueberschrift),
    )
    sichtbar = geordnet[:HOECHSTZAHL]
    rest = len(geordnet) - len(sichtbar)
    if rest > 0:
        sichtbar.append(
            Meldung(
                kennung=kennung("weitere", rest),
                dringlichkeit="info",
                ueberschrift=_t("lifeplanner_notices.weitere", anzahl=rest),
                bereich="sammel",
            )
        )

    with atomar_offen(ziel) as handle:
        handle.write(
            json.dumps(
                {
                    "schema": MANIFEST_SCHEMA,
                    "module": APP_NAME,
                    "module_version": APP_VERSION,
                    "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "profile": os.environ.get("LIFEPLANNER_PROFILE_ID", ""),
                    "count": len(sichtbar),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
        for meldung in sichtbar:
            handle.write(
                json.dumps(meldung.als_zeile(), ensure_ascii=False, sort_keys=True)
                + "\n"
            )
    return len(sichtbar)


def _t(schluessel: str, **werte: object) -> str:
    """Uebersetzt, faellt aber nie auf die Nase.

    Eine fehlende Uebersetzung darf keine Meldung verhindern - die Meldung
    ist wichtiger als ihre Formulierung.
    """
    from i18n.translator import t

    try:
        return t(schluessel, **werte)
    except (KeyError, IndexError, ValueError):
        return schluessel


def aus_health_insights(insights, heute: date | None = None) -> list[Meldung]:
    """Uebersetzt die Sammlungspruefung in Host-Meldungen.

    ``build_collection_health`` liefert bereits Stufe, Bereich, Code und
    Bezugsobjekt - hier wird daraus nur fertiger Text. Die Bewertung bleibt
    dort, wo die Daten sind.
    """
    del heute  # Der Stichtag steckt bereits in den Insights.
    meldungen: list[Meldung] = []
    for hinweis in insights:
        stufe = STUFEN.get(str(hinweis.severity).lower())
        if stufe is None:
            # Eine unbekannte Stufe ist ein Fehler in der Quelle, keine
            # Meldung zum Wegwerfen: lieber als Hinweis zeigen.
            stufe = "info"
        text = _t(
            f"collector_health.issue.{hinweis.code}",
            detail=hinweis.detail,
        )
        ueberschrift = f"{hinweis.entity}: {text}" if hinweis.entity else text
        meldungen.append(
            Meldung(
                kennung=kennung("health", hinweis.area, hinweis.code, hinweis.entity),
                dringlichkeit=stufe,
                ueberschrift=ueberschrift,
                zusatz=(
                    _t(f"collector_health.action.{hinweis.action}")
                    if hinweis.action
                    else ""
                ),
                bereich=str(hinweis.area or ""),
            )
        )
    return meldungen
