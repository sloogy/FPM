"""
FountainPen Manager – Einstiegspunkt
Starte mit:  python main.py
"""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from logic.log_utils import (
    configure_logging,
    install_global_exception_hooks,
    install_qt_message_handler,
    log_unexpected,
)

configure_logging()
install_global_exception_hooks()


def _dispatch_update_cli() -> None:
    """Updater-Einstieg fuer PyInstaller/frozen Builds.

    Der Update-Dialog startet die gleiche EXE mit diesen Flags. In der
    Source-Variante wird stattdessen ``python -m updater...`` genutzt.
    """
    if "--check-update" in sys.argv:
        from updater.check_update import main as check_update_main

        raise SystemExit(check_update_main())
    if "--apply-update" in sys.argv:
        from updater.apply_update import main as apply_update_main

        raise SystemExit(apply_update_main())


_dispatch_update_cli()


def _missing_package_message(package: str) -> str:
    return (
        f"Fehlendes Python-Paket: {package}\n\n"
        "Bitte im Projektordner ausführen:\n"
        "  python -m venv .venv\n"
        "  source .venv/bin/activate\n"
        "  python -m pip install -U pip\n"
        "  python -m pip install -r requirements.txt\n\n"
        "Falls nur dieses Paket fehlt:\n"
        f"  python -m pip install {package}\n"
    )


try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtWidgets import QApplication, QMessageBox
except ModuleNotFoundError as exc:
    print(_missing_package_message(exc.name or "PySide6"), file=sys.stderr)
    raise SystemExit(1) from exc

try:
    import sqlalchemy  # noqa: F401 - expliziter Dependency-Check für klare Fehlermeldung
except ModuleNotFoundError as exc:
    print(_missing_package_message(exc.name or "SQLAlchemy"), file=sys.stderr)
    raise SystemExit(1) from exc

try:
    from app_info import APP_NAME, APP_VERSION, ORG_NAME
    from database.db import close_db, get_db_path, init_db
    from i18n.qt_i18n import install_qt_i18n_hooks
    from i18n.translator import load_language_from_settings
    from ui.main_window import MainWindow
    from ui.ui_scale import apply_ui_scaling
except Exception as exc:
    error_id = log_unexpected("Import der App-Module", exc)
    print(
        "Startfehler in den App-Modulen. Das ist wahrscheinlich ein Code-/Importfehler, "
        f"nicht ein fehlendes pip-Paket. Fehler-ID: {error_id}\n",
        file=sys.stderr,
    )
    traceback.print_exc()
    raise SystemExit(1) from exc


def main() -> None:
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except (AttributeError, RuntimeError) as fehler:
        # Aeltere Qt-Fassungen kennen die Richtlinie nicht. Kein Grund, den
        # Start abzubrechen - aber wer eine unscharfe Oberflaeche meldet,
        # soll den Grund im Log finden.
        logging.getLogger(__name__).warning(
            "HighDPI-Rundungsrichtlinie nicht gesetzt: %s", fehler
        )
    install_qt_message_handler()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORG_NAME)

    app.setFont(QFont("Segoe UI", 10))

    from ui.branding import app_icon

    app.setWindowIcon(app_icon())

    # Nur eine Instanz je Datenordner. Zwei Instanzen lesen den Stand beim
    # Start und schreiben unabhaengig weiter - wer zuletzt speichert gewinnt,
    # und der Nutzer merkt es erst, wenn Eintraege verschwunden sind.
    from logic.single_instance import SingleInstanceGuard

    guard = SingleInstanceGuard(
        get_db_path().parent / "fpm.instance.lock", app_id="FPM"
    )
    frei, grund = guard.acquire()
    if not frei:
        QMessageBox.information(None, APP_NAME, grund)
        return
    app.aboutToQuit.connect(guard.release)

    # Startbildschirm: ueberbrueckt Datenbank, Migration, Sprache und den
    # Aufbau des Hauptfensters. Bis hierhin stand nichts auf dem Bildschirm -
    # wer doppelt klickte, sah nichts und klickte noch einmal. Er blendet
    # sich selbst aus, sobald ein modaler Dialog erscheint, und das finally
    # unten raeumt ihn auch dann weg, wenn der Start davor abbricht.
    from ui.startup_splash import StartupSplash

    splash = StartupSplash.start(app)
    try:
        # Datenbank initialisieren (nutzt konfigurierbaren Pfad aus ~/.fpm_data/config.json)
        init_db()
        app.aboutToQuit.connect(close_db)
        # Sprache erst nach init_db laden, damit AppSettings verfügbar ist.
        load_language_from_settings()
        install_qt_i18n_hooks()
        apply_ui_scaling(app)

        window = MainWindow()
        window.show()
        splash.finish(window)
    finally:
        # finish() hat den Splash im Regelfall schon geschlossen. Dieser
        # Aufruf faengt den Abbruch davor ab - eine fehlgeschlagene Migration
        # etwa. Bliebe der Splash stehen, saehe der Nutzer ein Bild ohne
        # Programm dahinter, und bis der Watchdog zuschlaegt vergehen
        # dreissig Sekunden. close_active ist genau dafuer mehrfach
        # aufrufbar und braucht keine Referenz.
        StartupSplash.close_active()

    # Erst nach dem Startbildschirm: Der Assistent ist ein modaler Dialog und
    # gehoert nicht in die Zeit, die der Splash ueberbrueckt.
    # App-Tour/Onboarding beim ersten Start (leere DB)
    window.show_onboarding_if_needed()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
