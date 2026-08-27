"""Verhaltenstests fuer Markenbilder, Icons und den Startbildschirm.

Geprueft wird das Ergebnis, nicht das Werkzeug: dass die ausgelieferten
Dateien die richtigen Kantenlaengen haben, dass das Banner randlos ist, dass
das Icon mittig sitzt, dass es eine lesbare Fassung fuer dunkle Flaechen gibt
und dass der Startbildschirm sich in jedem Fall wieder schliesst.

Die Kopfdaten der PNG- und ICO-Dateien liest die Standardbibliothek. Pillow
steht nur in requirements-build.txt, nicht in requirements.txt - die Bilder sind
ausgeliefertes Programm und muessen auch dort pruefbar sein, wo das
Erzeugungswerkzeug fehlt.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

import branding

ICON_DIR = Path(branding.__file__).resolve().parent / "assets" / "icons"
PNG_GROESSEN = branding.APP_ICON_GROESSEN
ERWARTETE_ICO_GROESSEN = {16, 32, 48, 64, 128, 256}

# Dieselbe Schwelle wie in tools/create_icons.py: Die gelieferten Marken-PNGs
# tragen einen unsichtbaren Alphaschleier, der jede Randmessung gegen Null
# wertlos macht.
ALPHA_SCHWELLE = 8


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


# ── Dateikopf-Leser ──────────────────────────────────────────────


def _png_groesse(pfad: Path) -> tuple[int, int]:
    """Breite und Hoehe aus dem IHDR-Block eines PNG."""
    daten = pfad.read_bytes()
    assert daten[:8] == b"\x89PNG\r\n\x1a\n", f"{pfad.name} ist kein PNG"
    assert daten[12:16] == b"IHDR", f"{pfad.name} hat keinen IHDR-Block"
    breite, hoehe = struct.unpack(">II", daten[16:24])
    return breite, hoehe


def _png_hat_alpha(pfad: Path) -> bool:
    """True, wenn der PNG-Farbtyp einen Alphakanal traegt (4 oder 6)."""
    return pfad.read_bytes()[25] in (4, 6)


def _ico_groessen(pfad: Path) -> set[tuple[int, int]]:
    """Alle im ICONDIR gemeldeten Aufloesungen (0 bedeutet 256)."""
    daten = pfad.read_bytes()
    reserviert, art, anzahl = struct.unpack("<HHH", daten[:6])
    assert reserviert == 0 and art == 1, f"{pfad.name} ist keine .ico"
    groessen: set[tuple[int, int]] = set()
    for nummer in range(anzahl):
        versatz = 6 + nummer * 16
        groessen.add((daten[versatz] or 256, daten[versatz + 1] or 256))
    return groessen


def _motiv_rahmen(pfad: Path) -> tuple[int, int, int, int]:
    """Rahmen um alles Sichtbare: links, oben, rechts, unten (exklusiv)."""
    bild = QImage(str(pfad))
    assert not bild.isNull(), f"{pfad.name} laesst sich nicht laden"
    links, oben = bild.width(), bild.height()
    rechts = unten = 0
    for y in range(bild.height()):
        for x in range(bild.width()):
            if bild.pixelColor(x, y).alpha() > ALPHA_SCHWELLE:
                links = min(links, x)
                oben = min(oben, y)
                rechts = max(rechts, x + 1)
                unten = max(unten, y + 1)
    assert rechts > links and unten > oben, f"{pfad.name} ist vollstaendig unsichtbar"
    return links, oben, rechts, unten


def _mittlere_helligkeit(pfad: Path) -> float:
    """Durchschnittliche Helligkeit aller sichtbaren Bildpunkte, 0.0 bis 1.0."""
    bild = QImage(str(pfad))
    assert not bild.isNull(), f"{pfad.name} laesst sich nicht laden"
    summe = 0.0
    gezaehlt = 0
    for y in range(bild.height()):
        for x in range(bild.width()):
            farbe = bild.pixelColor(x, y)
            if farbe.alpha() > ALPHA_SCHWELLE:
                summe += farbe.lightnessF()
                gezaehlt += 1
    assert gezaehlt, f"{pfad.name} ist vollstaendig unsichtbar"
    return summe / gezaehlt


# ── Quellbilder ──────────────────────────────────────────────────


def test_quellbilder_liegen_im_repo():
    """Ohne Quellbilder waeren die Ausgaben nicht reproduzierbar erzeugbar."""
    motiv = ICON_DIR / "fpm-source.png"
    banner = ICON_DIR / "fpm-logo-source.png"

    assert motiv.is_file()
    assert banner.is_file()

    breite, hoehe = _png_groesse(motiv)
    assert breite == hoehe, "Das Icon-Quellbild muss quadratisch sein"
    assert breite >= max(PNG_GROESSEN), "Kleiner als die groesste Ausgabe"
    assert _png_hat_alpha(motiv)

    banner_breite, banner_hoehe = _png_groesse(banner)
    assert banner_breite > banner_hoehe, "Das Banner ist ein breites Bild"
    assert _png_hat_alpha(banner)


# ── Erzeugte Icons ───────────────────────────────────────────────


@pytest.mark.parametrize("groesse", PNG_GROESSEN)
def test_jede_icongroesse_liegt_vor(groesse: int):
    pfad = ICON_DIR / f"fpm-{groesse}.png"
    assert pfad.is_file()
    assert _png_groesse(pfad) == (groesse, groesse)
    assert _png_hat_alpha(pfad), "Icons muessen transparent bleiben"


def test_alle_groessen_sind_ueber_branding_erreichbar():
    """Die Oberflaeche findet die Bilder ohne Pfadwissen an der Aufrufstelle."""
    gefunden = branding.app_icon_pfade()
    assert set(gefunden) == set(PNG_GROESSEN)
    assert branding.app_icon_pfad() is not None
    assert branding.app_ico_pfad() is not None


def test_ico_traegt_alle_ueblichen_aufloesungen():
    pfad = branding.app_ico_pfad()
    assert pfad is not None
    groessen = _ico_groessen(pfad)
    for kante in ERWARTETE_ICO_GROESSEN:
        assert (kante, kante) in groessen, f"{kante}px fehlt in der .ico"


@pytest.mark.parametrize("groesse", (128, 256, 512))
def test_icon_motiv_sitzt_mittig(qapp, groesse: int):
    """Gleicher Rand links wie rechts und oben wie unten.

    Das Quellbild ist unsymmetrisch beschnitten (oben 35, unten 33
    Bildpunkte, waagerecht randlos). Unkorrigiert haengt das Symbol in Taskleiste und
    Titelleiste schief - sichtbar erst neben anderen Symbolen.
    """
    links, oben, rechts, unten = _motiv_rahmen(ICON_DIR / f"fpm-{groesse}.png")
    # Eine ungerade Restbreite laesst sich nicht gleichmaessig verteilen,
    # deshalb ein Bildpunkt Spielraum.
    assert abs(links - (groesse - rechts)) <= 1, f"{groesse}px sitzt waagerecht schief"
    assert abs(oben - (groesse - unten)) <= 1, f"{groesse}px sitzt senkrecht schief"


@pytest.mark.parametrize("groesse", (128, 256, 512))
def test_icon_motiv_fuellt_die_flaeche(qapp, groesse: int):
    """Das Motiv soll die Kachel fuellen, nicht darin schwimmen.

    Ohne diese Schranke faellt es nicht auf, wenn jemand ein Quellbild mit
    breitem Rand einsetzt: Das Icon waere korrekt erzeugt und trotzdem in
    jeder Groesse zu klein.
    """
    links, oben, rechts, unten = _motiv_rahmen(ICON_DIR / f"fpm-{groesse}.png")
    laengste = max(rechts - links, unten - oben)
    assert (
        laengste >= 0.9 * groesse
    ), f"{groesse}px: Motiv belegt nur {laengste} von {groesse} Bildpunkten"


# ── Banner ───────────────────────────────────────────────────────


def test_banner_hat_keinen_unsichtbaren_rand(qapp):
    """Randlos, sonst passt es in keine Flaeche.

    Die Quelldatei traegt links 81 und rechts 54 unsichtbare Bildpunkte. Wer
    ein solches Bild in eine Flaeche fester Breite legt, bekommt ein Logo,
    das zu klein wirkt und sichtbar aus der Mitte rutscht - obwohl das
    Layout korrekt zentriert.
    """
    banner = branding.logo_pfad()
    assert banner is not None
    assert _png_hat_alpha(banner)

    breite, hoehe = _png_groesse(banner)
    assert _motiv_rahmen(banner) == (0, 0, breite, hoehe)


def test_es_gibt_eine_fassung_fuer_dunkle_flaechen(qapp):
    """Auf dunklen Profilen muss das ganze Wort lesbar bleiben.

    Der Schriftzug ist zur Haelfte dunkelblau (#0D1B3A); die Seitenleisten
    der dunklen Profile gehen bis #050505. Der Test vergleicht die mittlere
    Helligkeit beider Fassungen - die helle muss deutlich heller sein, sonst
    ist sie nur eine Kopie.
    """
    hell = branding.logo_pfad(fuer_dunklen_untergrund=True)
    dunkel = branding.logo_pfad(fuer_dunklen_untergrund=False)
    assert hell is not None and dunkel is not None
    assert hell != dunkel, "Ohne eigene Fassung ist das Logo dort halb weg"

    assert _png_groesse(hell) == _png_groesse(dunkel), "Dieselbe Zeichnung"
    assert _mittlere_helligkeit(hell) > _mittlere_helligkeit(dunkel) + 0.15


def test_die_bannerfassung_folgt_der_flaechenfarbe(qapp):
    """Nicht die Aufrufstelle waehlt die Fassung, sondern die Flaeche."""
    from ui.branding import farbe_ist_dunkel

    assert farbe_ist_dunkel("#12181e") is True
    assert farbe_ist_dunkel("#f6f7f9") is False
    # Eine unlesbare Angabe darf nicht in die helle Fassung kippen: Die
    # dunkle ist die, die es immer gibt.
    assert farbe_ist_dunkel("") is False
    assert farbe_ist_dunkel("kein Farbwert") is False


def test_die_markenflaeche_der_seitenleiste_wird_einmal_berechnet(qapp):
    """Stylesheet und Bannerwahl muessen dieselbe Farbe meinen.

    Der Kopf der Seitenleiste ist eine abgedunkelte Seitenleistenfarbe und
    steht in keinem Profil. Zwei gleichlautende Rechnungen - eine im
    Stylesheet, eine in der Navigation - liefen frueher oder spaeter
    auseinander, und dann laege ein dunkles Banner auf dunklem Grund.
    """
    from ui import theme

    assert theme.sidebar_logo_flaeche() == theme.shade(
        theme.color("hintergrund_seitenleiste"), 0.8
    )


def test_seitenleisten_banner_passt_in_die_leiste(qapp):
    """Die Bannerbreite muss zur Breite der Leiste passen."""
    from ui.styles import (
        SEITENLEISTE_BREITE,
        SEITENLEISTE_INNENABSTAND,
        sidebar_logo_breite,
    )
    from ui.ui_scale import scale_px

    grenze = scale_px(SEITENLEISTE_BREITE - 2 * SEITENLEISTE_INNENABSTAND)
    assert 0 < sidebar_logo_breite() <= grenze


def test_seitenleiste_zeigt_das_banner_statt_einer_textzeile(qapp):
    from PySide6.QtWidgets import QLabel

    from ui.navigation import CalibreSidebar

    leiste = CalibreSidebar()
    try:
        marke = leiste.findChild(QLabel, "sidebarLogo")
        assert marke is not None, "Die Seitenleiste hat keine Marken-Flaeche"
        assert not marke.pixmap().isNull(), "Dort steht immer noch nur Text"
    finally:
        leiste.deleteLater()


def test_das_banner_wird_kleiner_statt_beschnitten(qapp):
    """In einer engen Flaeche muss das ganze Wort lesbar bleiben.

    Ein gewoehnliches QLabel zeichnet sein Bild in voller Groesse und
    schneidet ab, was nicht hineinpasst. In einer vollen Seitenleiste blieb
    davon ein Streifen. BannerLabel rechnet stattdessen neu.
    """
    from ui.branding import logo_label

    label = logo_label(None, 200)
    assert label is not None
    label.show()
    qapp.processEvents()
    voll = label.pixmap().height()
    assert voll > 0

    # show() vor resize(): Ein verstecktes Widget merkt sich die neue
    # Groesse und stellt das Ereignis bis zum Anzeigen zurueck - der Test
    # pruefte sonst den Zustand vor der Aenderung.
    label.resize(200, max(4, voll // 3))
    qapp.processEvents()
    schmal = label.pixmap()
    assert schmal.height() <= label.height(), "Das Bild ragt aus seiner Flaeche"
    assert schmal.width() < 200, "Es wurde nicht schmaler, also beschnitten"
    # Das Seitenverhaeltnis darf dabei nicht kippen.
    assert abs(schmal.width() / schmal.height() - 200 / voll) < 0.2
    label.close()
    label.deleteLater()


def test_die_eintraege_der_seitenleiste_rollen(qapp):
    """Der Mangel an Hoehe gehoert in die Liste, nicht in Kopf und Fuss.

    Im Expertenbereich stehen vierzehn Eintraege in fuenf Gruppen; ihre
    Summe uebersteigt die Mindesthoehe des Fensters. Ohne Rollbereich
    verteilte das Layout den Mangel auf alle Kinder - bis hinauf zur
    Marken-Flaeche.
    """
    from PySide6.QtWidgets import QScrollArea

    from ui.navigation import CalibreSidebar

    leiste = CalibreSidebar()
    try:
        rollbereich = leiste.findChild(QScrollArea, "sidebarScroll")
        assert rollbereich is not None, "Die Eintraege haengen ungefedert im Layout"
        assert rollbereich.widgetResizable()
    finally:
        leiste.deleteLater()


# ── Startbildschirm ──────────────────────────────────────────────


def test_splash_erscheint_und_verschwindet_mit_dem_hauptfenster(qapp):
    from PySide6.QtWidgets import QWidget

    from ui.startup_splash import StartupSplash

    splash = StartupSplash.start(qapp)
    try:
        assert splash.is_visible(), "Der Startbildschirm muss beim Start sichtbar sein"

        fenster = QWidget()
        fenster.show()
        splash.finish(fenster)

        assert not splash.is_visible()
        assert splash.widget() is None
        assert StartupSplash._active is None
        fenster.close()
    finally:
        StartupSplash.close_active()


def test_splash_weicht_einem_modalen_dialog(qapp):
    """Sonst klebt er ueber jedem Hinweis, den der Start zeigen will."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog

    from ui.startup_splash import StartupSplash

    splash = StartupSplash.start(qapp)
    try:
        assert splash.is_visible()

        sichtbar_waehrend_dialog: list[bool] = []
        dialog = QDialog()
        QTimer.singleShot(
            0,
            lambda: (
                sichtbar_waehrend_dialog.append(splash.is_visible()),
                dialog.accept(),
            ),
        )
        dialog.exec()
        qapp.processEvents()

        assert sichtbar_waehrend_dialog == [False]
        assert splash.is_visible(), "Danach soll er das Laden weiter ueberbruecken"
    finally:
        StartupSplash.close_active()


def test_splash_laesst_sich_ohne_referenz_und_mehrfach_schliessen(qapp):
    """Der Notausgang aus main.py haelt keine Referenz auf den Splash."""
    from ui.startup_splash import StartupSplash

    splash = StartupSplash.start(qapp)
    StartupSplash.close_active()
    assert not splash.is_visible()

    # Idempotent: ein zweiter Aufruf darf nicht scheitern.
    StartupSplash.close_active()
    splash.close()
    splash.finish(None)
    assert StartupSplash._active is None
