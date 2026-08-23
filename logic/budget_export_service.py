"""FPM ↔ BudgetManager bridge service.

The bridge is deliberately file based (JSONL) and reviewable.  The FPM database
is the source of truth for collection details; BudgetManager is the source of
truth for budgets and bookings.  No tool writes directly into the other tool's
SQLite database.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from logic.defensive_log import uebersprungen

_log = logging.getLogger(__name__)


DEFAULT_CATEGORY_MAP = {
    "pen": "Hobby/Füller",
    "ink": "Hobby/Tinte",
    "nib": "Hobby/Federn",
    "paper": "Hobby/Papier",
    "accessory": "Hobby/Zubehör",
    "service": "Hobby/Service",
    "shipping": "Hobby/Versand/Zoll",
    "customs": "Hobby/Versand/Zoll",
    "other": "Hobby/Sonstiges",
}

BRIDGE_DIR_NAME = "fpm_budgetmanager_bridge"
FPM_TO_BUDGETMANAGER_FILE = "fpm_to_budgetmanager.jsonl"
BUDGETMANAGER_TO_FPM_FILE = "budgetmanager_to_fpm.jsonl"
BUDGETMANAGER_SAVINGS_GOALS_FILE = "budgetmanager_savings_goals.jsonl"
BUDGETMANAGER_CATEGORIES_FILE = "budgetmanager_categories.jsonl"
FPM_SAVINGS_WISHES_FILE = "fpm_savings_wishes.jsonl"
# Nur noch Legacy-/Downgrade-Kompatibilität. Die technische Identität neuer
# Importe liegt in logic.bridge_import_state.bridge_import_state.
FPM_IMPORT_MARKER = "#bridge_id="

# BudgetManager schreibt Sparziele als "fpm.savings-goal.v1" mit Bindestrich.
# FPM las lange nur die Unterstrich-Form - die Spiegelung kam nie an, ohne dass
# irgendwo ein Fehler auftauchte. Beide Schreibweisen gelten jetzt, damit eine
# aeltere Bridge-Datei nicht wertlos wird, wenn nur eines der beiden Programme
# aktualisiert ist.
SAVINGS_GOAL_SCHEMAS = frozenset({"fpm.savings-goal.v1", "fpm.savings_goal.v1"})


@dataclass(frozen=True)
class BudgetExportResult:
    path: Path
    count: int
    total: float
    currencies: tuple[str, ...]


@dataclass(frozen=True)
class FpmImportProposal:
    external_id: str
    source: str
    item_type: str
    purchase_date: date
    amount: float
    currency: str
    description: str
    vendor: str
    notes: str
    duplicate: bool = False


@dataclass(frozen=True)
class BudgetManagerSavingsGoal:
    external_id: str
    source: str
    item_type: str
    label: str
    goal_name: str
    status: str
    target_amount: float
    current_amount: float
    remaining_amount: float
    progress_percent: float
    currency: str
    deadline: str
    category: str
    notes: str


def default_bridge_dir() -> Path:
    """Gemeinsamer Bridge-Ordner mit sicherem Standalone-Fallback.

    Im LifePlanner gibt der Host den Ordner vor; er liegt dann im bereits
    geschützten Profil. Eigenständig landet er im Benutzerverzeichnis - dort
    wird er beim Anlegen auf 0700 gesetzt, denn was darin liegt, sind
    Buchungen.
    """
    from logic.bridge_registry import eintragen

    override = os.environ.get("LIFEPLANNER_BRIDGE_DIR", "").strip()
    if override:
        ordner = Path(override).expanduser().resolve()
    else:
        ordner = Path.home() / BRIDGE_DIR_NAME
        if not ordner.exists():
            ordner.mkdir(parents=True, exist_ok=True)
            from logic.file_permissions import secure_dir

            secure_dir(ordner)
    eintragen(ordner)
    return ordner


def alle_bridge_ordner() -> tuple[Path, ...]:
    """Alle Brueckenordner, aus denen gelesen wird - der aktive zuletzt.

    Wer FPM mal eigenstaendig und mal im LifePlanner startet, hat mehrere
    Bruecken. Geschrieben wird nur in den aktiven, gelesen aus allen: Sonst
    liegt der Stand aus der anderen Startart da und kommt nie an.
    """
    from logic.bridge_registry import bekannte_ordner

    return bekannte_ordner(default_bridge_dir())


def default_fpm_to_budgetmanager_path() -> Path:
    return default_bridge_dir() / FPM_TO_BUDGETMANAGER_FILE


def default_budgetmanager_to_fpm_path() -> Path:
    return default_bridge_dir() / BUDGETMANAGER_TO_FPM_FILE


def default_budgetmanager_savings_goals_path() -> Path:
    return default_bridge_dir() / BUDGETMANAGER_SAVINGS_GOALS_FILE


def _iso_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value:
        try:
            return datetime.fromisoformat(str(value)).date().isoformat()
        except (ValueError, TypeError):
            pass
    return date.today().isoformat()


def _parse_date(value: Any) -> date:
    try:
        return date.fromisoformat(_iso_date(value))
    except (ValueError, TypeError):
        return date.today()


def _label(exp: Any) -> str:
    linked = getattr(exp, "linked_label", None)
    if linked:
        return str(linked)
    desc = getattr(exp, "description", None)
    if desc:
        return str(desc)
    return str(getattr(exp, "item_type", None) or "FPM-Ausgabe")


# BudgetManager nimmt in externen IDs nur diese Zeichen an und weist eine Zeile
# mit Leerzeichen oder Umlaut nicht etwa einzeln ab - der ganze Importlauf
# bricht ab. Ein Label wie "Pilot Custom 823" darf also nicht roh in die ID.
_ID_SAFE = re.compile(r"[^A-Za-z0-9:._/@+-]+")


def _id_fragment(text: str) -> str:
    """Aus einem Freitext ein ID-Stueck, das die Gegenseite annimmt.

    Der Kurzhash haengt dran, weil das Saeubern verschiedene Labels
    zusammenfallen lassen kann - "Pilot 823" und "Pilot #823" ergaeben sonst
    dieselbe ID und damit ein stilles Upsert auf den falschen Datensatz.
    """
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    lesbar = _ID_SAFE.sub("-", text).strip("-")[:64]
    return f"{lesbar}-{digest}" if lesbar else digest


def expense_to_budgetmanager_record(
    exp: Any,
    *,
    source: str = "FPM",
    category_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Konvertiert eine Ausgabe in einen stabilen BudgetManager-Vorschlag.

    ``category_map`` ordnet die Artikelart einer Kategorie des Nutzers zu.
    Ohne sie gilt die Vorgabe - sie ist nicht falsch, passt aber selten zu
    einem gewachsenen Kategorienbaum.
    """
    item_type = (getattr(exp, "item_type", None) or "other").lower()
    currency = getattr(exp, "currency", None) or "CHF"
    total = float(getattr(exp, "total", 0.0) or 0.0)
    exp_id = getattr(exp, "id", None)
    if exp_id is not None:
        external_id = f"{source.lower()}:expense:{exp_id}"
    else:
        external_id = (
            f"{source.lower()}:expense:"
            f"{_iso_date(getattr(exp, 'purchase_date', None))}:{_id_fragment(_label(exp))}"
        )
    return {
        "schema": "budgetmanager.import.v1",
        "operation": "upsert",
        "external_id": external_id,
        "source": source,
        "date": _iso_date(getattr(exp, "purchase_date", None)),
        "amount": round(total, 2),
        "currency": currency,
        "category_path": budget_category_for(item_type, category_map),
        "description": _label(exp),
        "counterparty": getattr(exp, "vendor", None) or "",
        "notes": getattr(exp, "notes", None) or "",
        "metadata": {
            "item_type": item_type,
            "amount": float(getattr(exp, "amount", 0.0) or 0.0),
            "shipping": float(getattr(exp, "shipping", 0.0) or 0.0),
            "customs": float(getattr(exp, "customs", 0.0) or 0.0),
            "order_number": getattr(exp, "order_number", None) or "",
            "payment_method": getattr(exp, "payment_method", None) or "",
            "pen_id": getattr(exp, "pen_id", None),
            "ink_id": getattr(exp, "ink_id", None),
            "nib_id": getattr(exp, "nib_id", None),
            "paper_id": getattr(exp, "paper_id", None),
        },
    }


def export_expenses_jsonl(
    expenses: Iterable[Any],
    path: str | Path,
    *,
    source: str = "FPM",
    category_map: dict[str, str] | None = None,
) -> BudgetExportResult:
    """Schreibt BudgetManager-Importzeilen und liefert eine kurze Summary."""
    out = Path(path)
    count = 0
    total = 0.0
    currencies: set[str] = set()
    zeilen = [
        json.dumps(
            {
                "schema": "budgetmanager.import.manifest.v1",
                "source": source,
                "created_at": datetime.now(UTC).isoformat(),
                "mode": "reviewable_bridge_import",
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    ]
    for exp in expenses:
        record = expense_to_budgetmanager_record(
            exp, source=source, category_map=category_map
        )
        zeilen.append(json.dumps(record, ensure_ascii=False, sort_keys=True))
        count += 1
        total += float(record["amount"] or 0.0)
        currencies.add(str(record["currency"] or "CHF"))

    from logic.atomic_write import atomar_schreiben

    atomar_schreiben(out, "\n".join(zeilen) + "\n")
    return BudgetExportResult(
        path=out,
        count=count,
        total=round(total, 2),
        currencies=tuple(sorted(currencies)),
    )


def sync_default_outbox(
    expenses: Iterable[Any], *, category_map: dict[str, str] | None = None
) -> BudgetExportResult:
    """Aktualisiert die automatische FPM→BudgetManager-Bridge-Datei."""
    return export_expenses_jsonl(
        expenses, default_fpm_to_budgetmanager_path(), category_map=category_map
    )


def sync_default_outbox_from_session(session: Any) -> BudgetExportResult:
    """Liest alle FPM-Ausgaben aus einer SQLAlchemy-Session und schreibt die Outbox."""
    from database.models import Expense

    expenses = (
        session.query(Expense)
        .order_by(Expense.purchase_date.asc().nullslast(), Expense.id.asc())
        .all()
    )
    # Die Zuordnung kommt aus derselben Session wie die Ausgaben - so ist
    # ausgeschlossen, dass ein Export mit einem alten Stand hinausgeht.
    return sync_default_outbox(expenses, category_map=load_category_map(session))


def sync_default_outbox_from_session_safely(session: Any) -> BudgetExportResult | None:
    """Outbox-Sync nach einem Commit; ein Fehler bleibt folgenlos."""
    try:
        return sync_default_outbox_from_session(session)
    except Exception:
        _log.warning("Bridge-Outbox konnte nicht geschrieben werden", exc_info=True)
        return None


def sync_default_outbox_safely() -> None:
    """Wie oben, aber mit eigener Session - für Aufrufer ohne offene Session."""
    try:
        from database.db import get_session

        session = get_session()
    except Exception:
        _log.warning("Bridge-Outbox: keine Datenbanksitzung", exc_info=True)
        return
    try:
        sync_default_outbox_from_session_safely(session)
    finally:
        session.close()


def _iter_jsonl_records(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    p = Path(path)
    if not p.exists():
        return records
    with p.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Ungültige JSONL-Zeile {line_no}: {exc}") from exc
            if isinstance(rec, dict):
                records.append(rec)
    return records


def _iter_jsonl_records_tolerant(path: str | Path) -> list[dict[str, Any]]:
    """Wie ``_iter_jsonl_records``, aber eine kaputte Zeile stoppt nichts.

    Der Unterschied ist Absicht und folgt der Frage, was schlimmer ist:

    * Beim **Import** von Vorschlaegen ist ein harter Fehler richtig. Wer
      Buchungen uebernimmt, soll nicht stillschweigend die Haelfte bekommen.
    * Bei einer **Anzeige** ist er falsch. Eine abgeschnittene letzte Zeile -
      der Schreiber wurde unterbrochen - liesse sonst das ganze Dashboard
      ohne Sparziele dastehen, obwohl zwanzig gueltige daneben stehen. Das
      sieht aus wie Datenverlust und ist keiner.

    Denselben Weg ging der BudgetManager in Loop 2 auf seiner Leseseite.
    """
    records: list[dict[str, Any]] = []
    p = Path(path)
    if not p.exists():
        return records
    kaputt = 0
    try:
        zeilen = p.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as fehler:
        uebersprungen(f"Brueckendatei lesen: {p.name}", fehler)
        return records
    for raw in zeilen:
        line = raw.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            kaputt += 1
            continue
        if isinstance(rec, dict):
            records.append(rec)
    if kaputt:
        # Gedrosselt gemeldet, nicht verschwiegen: Dass eine Zeile fehlt,
        # ist der Unterschied zwischen "nichts los" und "etwas kam nicht an".
        _log.warning("%s: %d unlesbare Zeilen uebersprungen", p.name, kaputt)
    return records


def _normalize_item_type(value: Any, description: str = "", category: str = "") -> str:
    raw = f"{value or ''} {description or ''} {category or ''}".lower()
    checks = [
        (
            "pen",
            (
                "füller",
                "fueller",
                "fountain pen",
                " fountain",
                "pen",
                "pilot",
                "asvine",
                "gravitas",
                "majohn",
            ),
        ),
        ("ink", ("tinte", "ink", "iroshizuku", "diamine", "edelstein")),
        ("nib", ("feder", "nib", "stub", "ef", "extra fine")),
        ("paper", ("papier", "paper", "notiz", "journal", "tomoe", "midori", "rhodia")),
        ("service", ("service", "reparatur", "repair", "clean", "reinigung")),
        ("accessory", ("zubehör", "zubehoer", "accessory", "case", "etui")),
    ]
    for item_type, keywords in checks:
        if any(k in raw for k in keywords):
            return item_type
    raw_type = str(value or "").strip().lower()
    return raw_type if raw_type in set(DEFAULT_CATEGORY_MAP) else "other"


def load_budgetmanager_expense_proposals(
    path: str | Path, *, existing_external_ids: set[str] | None = None
) -> list[FpmImportProposal]:
    """Lädt BudgetManager→FPM-Vorschläge aus JSONL, ohne etwas zu speichern."""
    existing = existing_external_ids or set()
    proposals: list[FpmImportProposal] = []
    for rec in _iter_jsonl_records(path):
        if rec.get("schema") not in {"fpm.import.v1", "fpm.expense.v1"}:
            continue
        external_id = str(rec.get("external_id") or "").strip()
        if not external_id:
            continue
        description = str(
            rec.get("description") or rec.get("details") or "BudgetManager-Ausgabe"
        ).strip()
        category = str(rec.get("category") or rec.get("category_path") or "").strip()
        item_type = _normalize_item_type(rec.get("item_type"), description, category)
        amount = float(rec.get("amount") or 0.0)
        if amount <= 0:
            continue
        proposals.append(
            FpmImportProposal(
                external_id=external_id,
                source=str(rec.get("source") or "BudgetManager"),
                item_type=item_type,
                purchase_date=_parse_date(rec.get("date")),
                amount=round(amount, 2),
                currency=str(rec.get("currency") or "CHF"),
                description=description,
                vendor=str(rec.get("counterparty") or rec.get("vendor") or ""),
                notes=str(rec.get("notes") or ""),
                duplicate=external_id in existing,
            )
        )
    return proposals


def existing_fpm_bridge_ids(session: Any) -> set[str]:
    """Liest technische Import-IDs; Notes dienen nur noch als Legacy-Migration."""
    from database.models import Expense
    from logic.bridge_import_state import imported_ids, migrate_legacy_ids

    rows = (
        session.query(Expense.id, Expense.notes)
        .filter(Expense.notes.like(f"%{FPM_IMPORT_MARKER}%"))
        .all()
    )
    legacy = migrate_legacy_ids(
        session,
        ((row[0], str(row[1] or "")) for row in rows),
        marker=FPM_IMPORT_MARKER,
    )
    return imported_ids(session) | legacy


def import_budgetmanager_proposals(
    session: Any, proposals: Iterable[FpmImportProposal]
) -> int:
    """Übernimmt neue Vorschläge und protokolliert ihre Identität separat."""
    from database.models import Expense
    from logic.bridge_import_state import proposal_hash, remember_import

    count = 0
    for p in proposals:
        if p.duplicate:
            continue
        # Marker bleibt redundant erhalten, damit ein bewusster Downgrade auf
        # eine ältere FPM-Version den Datensatz weiterhin als Import erkennt.
        marker = f"{FPM_IMPORT_MARKER}{p.external_id}"
        notes = "\n".join(x for x in [p.notes, f"Import aus {p.source}; {marker}"] if x)
        expense = Expense(
            item_type=p.item_type,
            amount=float(p.amount),
            shipping=0.0,
            customs=0.0,
            currency=p.currency or "CHF",
            purchase_date=datetime.combine(p.purchase_date, datetime.min.time()),
            description=p.description,
            vendor=p.vendor or None,
            notes=notes,
        )
        session.add(expense)
        # Die Statuszeile und der Expense-Datensatz bleiben in derselben
        # Transaktion. Flush vergibt nur die lokale ID; commit bleibt beim
        # aufrufenden Dialog/Service.
        session.flush()
        remember_import(
            session,
            p.external_id,
            payload_hash=proposal_hash(p),
            local_object_id=int(expense.id) if expense.id is not None else None,
        )
        count += 1
    return count


@dataclass(frozen=True)
class BridgeDateiBefund:
    """Was in einer der drei Brückendateien steht."""

    name: str
    pfad: Path
    vorhanden: bool
    eintraege: int


def bridge_zustand() -> tuple[Path, tuple[BridgeDateiBefund, ...]]:
    """Der aktive Brückenordner und was darin liegt.

    Warum das sichtbar sein muss: Der Ordner hängt davon ab, wie FPM gestartet
    wurde. Im LifePlanner gibt der Host ihn über LIFEPLANNER_BRIDGE_DIR vor,
    eigenständig liegt er im Benutzerverzeichnis. Wer beides gemischt nutzt,
    hat zwei getrennte Brücken - ``bridge_zustand_alle`` zeigt auch die
    andere, gelesen wird seit Loop 31 aus beiden.

    Unterschieden wird zwischen "Datei fehlt" (das andere Programm hat noch
    nichts geschrieben) und "leer": Fehlt sie, liegt es dort und nicht hier.
    """
    ordner = default_bridge_dir()
    return ordner, _befunde_in(ordner)


def _befunde_in(ordner: Path) -> tuple[BridgeDateiBefund, ...]:
    """Was in den drei Brueckendateien eines Ordners steht."""
    befunde = []
    for name, dateiname, schemas in (
        ("FPM → BudgetManager", FPM_TO_BUDGETMANAGER_FILE, {"budgetmanager.import.v1"}),
        (
            "BudgetManager → FPM",
            BUDGETMANAGER_TO_FPM_FILE,
            {"fpm.import.v1", "fpm.expense.v1"},
        ),
        (
            "Sparziele → FPM",
            BUDGETMANAGER_SAVINGS_GOALS_FILE,
            set(SAVINGS_GOAL_SCHEMAS),
        ),
    ):
        pfad = ordner / dateiname
        if not pfad.is_file():
            befunde.append(BridgeDateiBefund(name, pfad, False, 0))
            continue
        try:
            anzahl = sum(
                1 for rec in _iter_jsonl_records(pfad) if rec.get("schema") in schemas
            )
        except ValueError:
            anzahl = 0
        befunde.append(BridgeDateiBefund(name, pfad, True, anzahl))
    return tuple(befunde)


def bridge_zustand_alle() -> tuple[tuple[Path, tuple[BridgeDateiBefund, ...]], ...]:
    """Derselbe Befund fuer jede bekannte Bruecke, die aktive zuletzt.

    ``bridge_zustand`` zeigt nur den Ordner, der gerade gilt. Das ist die
    Antwort auf "wo schreibe ich hin". Die andere Frage - "wo liegt der Stand
    aus der anderen Startart" - beantwortet erst diese Liste. Sie ist der
    Grund, warum ein gemischter Betrieb nicht mehr wie Datenverlust aussieht.
    """
    aktiv = default_bridge_dir()
    ergebnis = []
    for ordner in alle_bridge_ordner():
        if ordner == aktiv:
            continue
        ergebnis.append((ordner, _befunde_in(ordner)))
    ergebnis.append((aktiv, _befunde_in(aktiv)))
    return tuple(ergebnis)


def _sparziel_aus_datensatz(rec: dict[str, Any]) -> BudgetManagerSavingsGoal | None:
    """Ein Sparziel aus einer Brueckenzeile - oder None, wenn sie keines ist."""
    external_id = str(rec.get("external_id") or "").strip()
    if not external_id:
        return None
    item_type = _normalize_item_type(
        rec.get("item_type"),
        str(rec.get("goal_name") or rec.get("label") or ""),
        str(rec.get("category") or ""),
    )
    target = float(rec.get("target_amount") or 0.0)
    current = float(rec.get("current_amount") or 0.0)
    remaining = float(
        rec.get("remaining_amount")
        if rec.get("remaining_amount") is not None
        else max(0.0, target - current)
    )
    progress = float(
        rec.get("progress_percent")
        if rec.get("progress_percent") is not None
        else (0.0 if target <= 0 else current / target * 100.0)
    )
    return BudgetManagerSavingsGoal(
        external_id=external_id,
        source=str(rec.get("source") or "BudgetManager"),
        item_type=item_type,
        label=str(rec.get("label") or rec.get("goal_name") or "Sparziel"),
        goal_name=str(rec.get("goal_name") or rec.get("label") or "Sparziel"),
        status=str(rec.get("status") or "sparend"),
        target_amount=round(target, 2),
        current_amount=round(current, 2),
        remaining_amount=round(max(0.0, remaining), 2),
        progress_percent=round(max(0.0, min(100.0, progress)), 1),
        currency=str(rec.get("currency") or "CHF"),
        deadline=str(rec.get("deadline") or ""),
        category=str(rec.get("category") or ""),
        notes=str(rec.get("notes") or ""),
    )


# Einstellungsschluessel fuer die Zuordnung Artikelart -> BudgetManager-Kategorie.
CATEGORY_MAP_SETTING = "bridge.budget_category_map"

# Fuer Ersparnisse: Ein Wunschfueller wird im BudgetManager zum Sparziel, und
# das gehoert in eine Kategorie vom Typ "Ersparnisse".
SAVINGS_CATEGORY_SETTING = "bridge.budget_savings_category"

TYP_AUSGABEN = "Ausgaben"
TYP_ERSPARNISSE = "Ersparnisse"


def load_budgetmanager_categories(
    path: str | Path | None = None, *, typ: str | None = None
) -> list[str]:
    """Liest die Kategorienamen, die der BudgetManager veroeffentlicht.

    Ohne diesen Katalog muss FPM raten, wie die Kategorien des Nutzers
    heissen - und schickte darum bis Loop 49 fest verdrahtete Namen
    ("Hobby/Fueller"), die es dort meist gar nicht gibt.

    Wie bei den Sparzielen wird aus jeder bekannten Bruecke gelesen, die
    aktive zuletzt: Wer FPM mal eigenstaendig und mal im LifePlanner startet,
    saehe sonst je nach Startart einen anderen Katalog.
    """
    quellen = (
        [Path(path)]
        if path
        else [o / BUDGETMANAGER_CATEGORIES_FILE for o in alle_bridge_ordner()]
    )
    namen: dict[str, str] = {}
    for src in quellen:
        for rec in _iter_jsonl_records_tolerant(src):
            if rec.get("schema") != "budgetmanager.category.v1":
                continue
            name = str(rec.get("name") or "").strip()
            eintrag_typ = str(rec.get("typ") or "").strip()
            if not name or (typ is not None and eintrag_typ != typ):
                continue
            namen[name] = eintrag_typ
    return sorted(namen, key=str.lower)


def budget_category_for(item_type: str, zuordnung: dict[str, str] | None) -> str:
    """Die Kategorie, unter der eine Ausgabe im BudgetManager landen soll.

    Ohne eigene Zuordnung gilt weiter die Vorgabe. Sie ist nicht falsch - sie
    passt nur selten zu einem gewachsenen Kategorienbaum, und genau darum
    laesst sie sich jetzt ueberschreiben.
    """
    if zuordnung:
        gewaehlt = str(zuordnung.get(item_type) or "").strip()
        if gewaehlt:
            return gewaehlt
    return DEFAULT_CATEGORY_MAP.get(item_type, DEFAULT_CATEGORY_MAP["other"])


def load_category_map(session: Any) -> dict[str, str]:
    """Die gespeicherte Zuordnung; ein kaputter Eintrag gilt als keiner.

    Eine unlesbare Einstellung darf den Export nicht anhalten - dann greift
    die Vorgabe, und der Nutzer sieht in den Einstellungen eine leere
    Zuordnung statt eines Absturzes.
    """
    from database.models import AppSettings

    roh = AppSettings.get(session, CATEGORY_MAP_SETTING, "") or ""
    if not roh.strip():
        return {}
    try:
        daten = json.loads(roh)
    except json.JSONDecodeError:
        _log.warning("Kategorie-Zuordnung ist unlesbar; Vorgabe gilt")
        return {}
    if not isinstance(daten, dict):
        return {}
    return {
        str(art): str(name) for art, name in daten.items() if str(name or "").strip()
    }


def save_category_map(session: Any, zuordnung: dict[str, str]) -> None:
    from database.models import AppSettings

    sauber = {
        str(art): str(name).strip()
        for art, name in zuordnung.items()
        if str(name or "").strip()
    }
    AppSettings.set(
        session, CATEGORY_MAP_SETTING, json.dumps(sauber, ensure_ascii=False)
    )


def default_savings_wishes_path() -> Path:
    return default_bridge_dir() / FPM_SAVINGS_WISHES_FILE


def wish_to_savings_goal_record(
    eintrag: Any, *, kategorie: str = "", source: str = "FPM"
) -> dict[str, Any]:
    """Macht aus einem Wunschlisten-Eintrag einen Sparzielwunsch.

    Der BudgetManager legt daraus - nach Bestaetigung - ein Sparziel an. Wie
    beim Ausgabenexport ist das ein *Vorschlag*: FPM oeffnet dessen Datenbank
    nie und legt dort nichts an.

    Der Zielbetrag ist der erwartete Preis samt Versand und Zoll, nicht der
    Wunschpreis. Wer auf einen Fueller spart, muss den Betrag zurueckgelegt
    haben, den er am Ende zahlt - ein zu niedriges Ziel ist schlimmer als
    keines.
    """
    erwartet = float(getattr(eintrag, "expected_price", 0.0) or 0.0)
    versand = float(getattr(eintrag, "shipping", 0.0) or 0.0)
    zoll = float(getattr(eintrag, "customs", 0.0) or 0.0)
    gesamt = round(erwartet + versand + zoll, 2)

    teile = [
        str(getattr(eintrag, "brand", "") or ""),
        str(getattr(eintrag, "model", "") or ""),
        str(getattr(eintrag, "variant", "") or ""),
    ]
    bezeichnung = " ".join(t for t in teile if t).strip() or str(
        getattr(eintrag, "title", "") or ""
    )

    return {
        "schema": "budgetmanager.savings_goal_request.v1",
        "operation": "upsert",
        "external_id": f"{source.lower()}:wish:{getattr(eintrag, 'id', '')}",
        "source": source,
        "name": bezeichnung,
        "target_amount": gesamt,
        "currency": getattr(eintrag, "currency", None) or "CHF",
        "category": kategorie,
        "item_type": (getattr(eintrag, "item_type", None) or "pen").lower(),
        "notes": str(getattr(eintrag, "reason", "") or ""),
    }


def export_savings_wishes(
    eintraege: Iterable[Any],
    path: str | Path | None = None,
    *,
    kategorie: str = "",
    source: str = "FPM",
) -> BudgetExportResult:
    """Schreibt die Sparzielwuensche als vollstaendigen Stand.

    Genommen wird nur, was noch offen ist: Ein gekaufter oder abgelehnter
    Wunsch braucht kein Sparziel mehr. Ein bereits angelegtes Ziel im
    BudgetManager bleibt davon unberuehrt - es haengt an seiner
    ``external_id`` und wird dort geschlossen, nicht hier geloescht.
    """
    ziel = Path(path) if path is not None else default_savings_wishes_path()
    ziel.parent.mkdir(parents=True, exist_ok=True)

    zeilen = [
        json.dumps(
            {
                "schema": "budgetmanager.savings_goal_request.manifest.v1",
                "source": source,
                "created_at": datetime.now(UTC).isoformat(),
                "mode": "reviewable_bridge_import",
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    ]
    anzahl = 0
    summe = 0.0
    waehrungen: set[str] = set()
    for eintrag in eintraege:
        status = str(getattr(eintrag, "status", "wish") or "wish").lower()
        if status in {"bought", "rejected"}:
            continue
        datensatz = wish_to_savings_goal_record(
            eintrag, kategorie=kategorie, source=source
        )
        if datensatz["target_amount"] <= 0:
            # Ohne Zielbetrag ist es kein Sparziel, sondern eine Notiz.
            continue
        zeilen.append(json.dumps(datensatz, ensure_ascii=False, sort_keys=True))
        anzahl += 1
        summe += datensatz["target_amount"]
        waehrungen.add(str(datensatz["currency"]))

    from logic.atomic_write import atomar_schreiben

    atomar_schreiben(ziel, "\n".join(zeilen) + "\n")
    return BudgetExportResult(
        path=ziel,
        count=anzahl,
        total=round(summe, 2),
        currencies=tuple(sorted(waehrungen)),
    )


def load_savings_category(session: Any) -> str:
    """Die eingestellte Kategorie fuer Sparziele; leer heisst "keine"."""
    from database.models import AppSettings

    return str(AppSettings.get(session, SAVINGS_CATEGORY_SETTING, "") or "").strip()


def save_savings_category(session: Any, name: str) -> None:
    from database.models import AppSettings

    AppSettings.set(session, SAVINGS_CATEGORY_SETTING, str(name or "").strip())


def sync_savings_wishes_from_session(session: Any) -> BudgetExportResult:
    """Schreibt die Wuensche aus einer offenen Session."""
    from database.models import WishlistItem

    eintraege = session.query(WishlistItem).order_by(WishlistItem.id.asc()).all()
    return export_savings_wishes(eintraege, kategorie=load_savings_category(session))


def load_budgetmanager_savings_goals(
    path: str | Path | None = None, *, visible_only: bool = True
) -> list[BudgetManagerSavingsGoal]:
    """Lädt die read-only Sparziel-Spiegelung aus BudgetManager.

    FPM speichert diese Daten nicht dauerhaft; sie dienen nur zur Anzeige auf
    dem Dashboard bzw. bei verknüpften Wunsch-/Füller-Projekten.

    Ohne ausdrücklichen Pfad wird aus jeder bekannten Brücke gelesen: Wer FPM
    mal eigenständig und mal im LifePlanner startet, hätte sonst je nach
    Startart andere Sparziele auf dem Dashboard.
    """
    quellen = (
        [Path(path)]
        if path
        else [o / BUDGETMANAGER_SAVINGS_GOALS_FILE for o in alle_bridge_ordner()]
    )
    # Nach Kennung statt als Liste: Steht dasselbe Ziel in zwei Brücken, soll
    # es einmal erscheinen - und zwar so, wie es im aktiven Ordner steht. Der
    # kommt zuletzt und überschreibt damit die älteren Stände.
    nach_kennung: dict[str, BudgetManagerSavingsGoal] = {}
    for src in quellen:
        for rec in _iter_jsonl_records_tolerant(src):
            if rec.get("schema") not in SAVINGS_GOAL_SCHEMAS:
                continue
            if visible_only and rec.get("visible") is False:
                continue
            goal = _sparziel_aus_datensatz(rec)
            if goal is not None:
                nach_kennung[goal.external_id] = goal
    goals = list(nach_kennung.values())
    goals.sort(
        key=lambda g: (
            g.status != "sparend",
            g.deadline or "9999-12-31",
            g.label.lower(),
        )
    )
    return goals
