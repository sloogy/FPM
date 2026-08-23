"""Das Seitenband entlastet die Seitenleiste.

(Zielbild des Nutzers: "FPM soll ein Menueband oben erhalten, um die
Seitenleiste zu entlasten - aehnlich dem Budgettool.")

Die Seitenleiste zeigt im Expertenmodus vierzehn Eintraege untereinander und
traegt damit die gesamte Navigation allein. Das Band nimmt ihr das ab: Wer es
benutzt, kann die Seitenleiste ausblenden und gewinnt die Breite fuer den
Inhalt.

Es ersetzt nichts. Beide zeigen dieselben Seiten in derselben Reihenfolge -
sonst fuehrt der dritte Eintrag hier woanders hin als dort.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from logic.app_mode import EXPERT_MODE, SIMPLE_MODE
from ui import navigation


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["test-page-band"])


@pytest.fixture
def fenster(app, tmp_path):
    from database.db import init_db
    from ui.main_window import MainWindow

    init_db(tmp_path / "band.db")
    w = MainWindow()
    yield w
    w.close()


def _seiten_im_band(fenster) -> list[int]:
    return list(fenster._page_band_actions)


def test_das_band_gibt_es(fenster) -> None:
    assert fenster.page_band is not None
    assert fenster.page_band.objectName() == "pageBand"


def test_das_band_ist_nicht_verschiebbar(fenster) -> None:
    """Eine Navigationsleiste, die man aus Versehen wegzieht, ist keine."""
    assert not fenster.page_band.isMovable()
    assert not fenster.page_band.isFloatable()


def test_band_und_seitenleiste_zeigen_dieselben_seiten(fenster) -> None:
    """Sonst fuehrt der dritte Eintrag hier woanders hin als dort."""
    fenster.set_navigation_mode(EXPERT_MODE)
    erwartet = [
        navigation.MODULES[mid]["page"]
        for _gruppe, mids in navigation.GROUPED_ORDER_EXPERT
        for mid in mids
    ]
    assert _seiten_im_band(fenster) == erwartet


def test_der_einfachmodus_zeigt_weniger(fenster) -> None:
    """Ein Band, das den Modus ignoriert, fuehrt auf versteckte Seiten."""
    fenster.set_navigation_mode(SIMPLE_MODE)
    einfach = _seiten_im_band(fenster)
    fenster.set_navigation_mode(EXPERT_MODE)
    experte = _seiten_im_band(fenster)
    assert set(einfach) < set(experte)


def test_ein_klick_wechselt_die_seite(fenster) -> None:
    fenster.set_navigation_mode(EXPERT_MODE)
    ziel = navigation.MODULES["inks"]["page"]
    fenster._page_band_actions[ziel].trigger()
    assert fenster._stack.currentIndex() == ziel


def test_genau_eine_seite_ist_markiert(fenster) -> None:
    """Ohne Aktionsgruppe blieben beim Wechseln zwei Knoepfe gedrueckt."""
    fenster.set_navigation_mode(EXPERT_MODE)
    fenster._navigate(navigation.MODULES["pens"]["page"])
    fenster._navigate(navigation.MODULES["inks"]["page"])
    markiert = [a for a in fenster._page_band_actions.values() if a.isChecked()]
    assert len(markiert) == 1


def test_navigation_von_woanders_markiert_im_band_mit(fenster) -> None:
    """Wer ueber die Seitenleiste oder das Menue wechselt, soll es hier sehen."""
    fenster.set_navigation_mode(EXPERT_MODE)
    ziel = navigation.MODULES["rotation"]["page"]
    fenster._navigate(ziel)
    assert fenster._page_band_actions[ziel].isChecked()


# ── Ein- und Ausblenden ───────────────────────────────────────────────────


def test_die_seitenleiste_laesst_sich_ausblenden(fenster) -> None:
    """Erst damit entlastet das Band sie wirklich."""
    fenster.set_leiste_sichtbar("sidebar", False)
    assert fenster.sidebar.isHidden()
    assert not fenster.page_band.isHidden()


def test_das_band_laesst_sich_ausblenden(fenster) -> None:
    """Wer die Seitenleiste behalten will, blendet stattdessen das Band aus."""
    fenster.set_leiste_sichtbar("page_band", False)
    assert fenster.page_band.isHidden()
    assert not fenster.sidebar.isHidden()


def test_die_letzte_leiste_bleibt_stehen(fenster) -> None:
    """Beide auszublenden waere eine Sackgasse.

    Es bliebe nur noch das Menue, um die Seite zu wechseln - und wer die
    Leisten ausgeblendet hat, sucht dort zuletzt.
    """
    fenster.set_leiste_sichtbar("sidebar", False)
    fenster.set_leiste_sichtbar("page_band", False)
    assert not fenster.page_band.isHidden()


def test_das_menue_zeigt_den_tatsaechlichen_zustand(fenster) -> None:
    fenster.set_leiste_sichtbar("sidebar", False)
    assert not fenster._menu_leisten_actions["sidebar"].isChecked()
    fenster.set_leiste_sichtbar("sidebar", True)
    assert fenster._menu_leisten_actions["sidebar"].isChecked()


def test_beide_leisten_sind_anfangs_sichtbar(fenster) -> None:
    """Eine neue Funktion soll nichts wegnehmen, was vorher da war.

    Geprueft wird ``isHidden()``: ``isVisible()`` waere hier immer False,
    weil das Fenster im Test nicht gezeigt wird - der Test saehe dann eine
    ausgeblendete Leiste, wo keine ist. Derselbe Fallstrick sass im
    Produktivcode und haette die erste Umschaltung wirkungslos gemacht.
    """
    assert not fenster.sidebar.isHidden()
    assert not fenster.page_band.isHidden()
