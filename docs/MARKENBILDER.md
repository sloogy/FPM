# Markenbilder des FountainPen Managers

## Woher sie stammen

Im Repo liegen zwei unskalierte Quellbilder aus der Bildmappe der Suite:

```
assets/icons/fpm-source.png        1254 x 1254, RGBA
assets/icons/fpm-logo-source.png   2172 x  724, RGBA
```

Sie sind Teil des Programms, kein Build-Artefakt: nur so bleibt jede Ausgabe
reproduzierbar erzeugbar, ohne dass eine externe Datei zur Hand sein muss.
Ins Paket wandern sie nicht — sie wuerden es um rund 800 kB vergroessern,
ohne je gelesen zu werden.

**Ausgeliefert wird keines von beiden direkt.** Beide tragen ungleiche
unsichtbare Raender — beim Banner 81 Bildpunkte links und 54 rechts, 97 oben
und 81 unten. Ein solches Bild in einer Flaeche fester Breite wirkt zu klein
und rutscht sichtbar aus der Mitte, obwohl das Layout korrekt zentriert.
Zusaetzlich liegt ueber dem ganzen Blatt ein Schleier mit Alpha 1 bis 3:
unsichtbar, aber fuer jede Randmessung gegen Null deckend.
`tools/create_icons.py` misst deshalb gegen eine Alphaschwelle von 8 und

* schneidet beim **Banner** die unsichtbaren Raender weg — danach ist die
  Bildkante die Motivkante,
* setzt das **Icon-Motiv** mittig auf ein transparentes Quadrat mit 2 % Rand
  je Seite. Randlos darf ein Icon nicht sein (in 16 px klebt es sonst an der
  Kante), aber der Rand muss ringsum gleich sein, sonst haengt das Symbol
  neben anderen Symbolen sichtbar schief.

---

## Neu erzeugen

Voraussetzung ist Pillow (nur fuer dieses Werkzeug, keine
Laufzeit-Abhaengigkeit des Programms):

```bash
pip install Pillow
python tools/create_icons.py
```

Das Skript schreibt nach `assets/icons/`:

| Datei | Inhalt |
|---|---|
| `fpm-{16,32,48,64,128,256,512}.png` | Einzelgroessen fuer Qt und die Linux-Desktops |
| `fpm.png` | 1024 px, generisches Programmsymbol |
| `fountainpen.ico` | Mehrfachaufloesung 16/24/32/48/64/128/256 px, Windows |
| `fpm-logo.png` | Banner fuer helle Flaechen |
| `fpm-logo-hell.png` | Dieselbe Zeichnung fuer dunkle Flaechen |

Die `.ico` heisst bewusst weiter `fountainpen.ico`: `FPM.spec` und der
Windows-Installer verweisen seit jeher auf diesen Namen, und ein Umbenennen
brauchte drei Aenderungen fuer null Gewinn.

---

## Warum es das Banner zweimal gibt

Der Schriftzug ist zur Haelfte dunkelblau (`#0D1B3A`). Auf hellem Grund ist
das richtig; die Marken-Flaeche am Kopf der Seitenleiste ist eine
abgedunkelte Seitenleistenfarbe und in dunklen Profilen sehr dunkel — dort
waere das halbe Wort weg. Die zweite Fassung faerbt Dunkelblau nach Weiss und
hellt Petrol und Gruen auf; zugeordnet wird ueber den naechstliegenden der
vier Flaechenfarben der Bildmappe.

Welche Fassung erscheint, entscheidet `ui/branding.py` und nicht die
Aufrufstelle — sonst muesste jede Stelle dieselbe Fallunterscheidung noch
einmal treffen und eine wuerde sie vergessen. Gefragt wird die Farbe der
**konkreten Flaeche**, nicht das Hell/Dunkel-Kennzeichen des Profils. Die
Marken-Flaeche der Seitenleiste steht dabei in keinem Profil: Sie wird in
`ui/theme.sidebar_logo_flaeche()` aus der Seitenleistenfarbe berechnet — an
genau einer Stelle, damit Stylesheet und Bannerwahl nicht auseinanderlaufen.

---

## Wo sie eingebunden sind

| Ort | Verwendung |
|---|---|
| `main.py` | Fenster-/Taskleistensymbol, Startbildschirm vor dem Laden der Datenbank |
| `ui/navigation.py` | Banner am Kopf der Seitenleiste, statt der frueheren Textzeile |
| `ui/settings_widget.py` | Banner auf der Ueber-Seite |
| `FPM.spec` | `icon=` fuer Windows, und alle `.png`/`.ico` als Daten im Paket |
| `installer/FountainPenManager_Setup.iss` | `SetupIconFile` |

Der `.spec`-Eintrag ist der wichtigste: Die Bilder werden ueber den
Dateipfad geladen und nicht importiert. PyInstaller findet sie nur, weil die
`.spec` sie auffuehrt — faellt der Eintrag weg, startet das gebaute Programm
ohne Symbol und ohne Startbildschirm.

---

## Warum der Startbildschirm nicht einfach stehen bleibt

Zwischen Programmstart und Hauptfenster legt die Datenbank ihr Schema an,
migriert, laedt die Sprache und skaliert die Oberflaeche. Ein Splash, der
stumpf bis zum Hauptfenster stehen bliebe, wuerde ueber jedem Hinweis kleben,
den der Start zeigen will — das waere schlimmer als gar keiner. Der
Einstiegsassistent laeuft deshalb bewusst erst **nach** `finish()`.

`ui/startup_splash.py` beobachtet die Anwendung:
Sobald ein modales Fenster sichtbar wird, verschwindet der Splash; ist das
letzte wieder zu, kommt er zurueck. Zwei Notbremsen sichern ab, dass er nie
haengen bleibt — ein Watchdog nach 30 Sekunden und `close_active()`, das aus
jedem Fehlerpfad ohne Referenz aufrufbar ist.

---

## Troubleshooting

| Problem | Loesung |
|---|---|
| `ModuleNotFoundError: PIL` | `pip install Pillow` |
| `Quellbild fehlt: ...-source.png` | Aus der Versionsgeschichte zurueckholen |
| Banner sitzt schief oder wirkt zu klein | `python tools/create_icons.py` erneut laufen lassen; vermutlich liegt eine unbeschnittene Quelldatei als `fpm-logo.png` im Ordner |
| Halbes Wort auf dunklem Grund unsichtbar | `fpm-logo-hell.png` fehlt oder ist eine Kopie der dunklen Fassung |

---

## Warum die Eintraege der Seitenleiste rollen

Im Expertenbereich stehen vierzehn Eintraege in fuenf Gruppen. Ihre Summe
uebersteigt die Mindesthoehe des Fensters (rund 620 Punkte). Vorher verteilte
das Layout diesen Mangel auf alle Kinder der Leiste: Beschriftungen wurden
angeschnitten, die unteren Knoepfe unbrauchbar flach — und mit dem Banner am
Kopf faellt das erst richtig auf, weil ein gestauchtes Bild nicht kleiner
gezeichnet, sondern beschnitten wird.

`ui/navigation.py` legt die Eintraege deshalb in einen `QScrollArea`. Kopf und
Fuss der Leiste bleiben davon unberuehrt. Zusaetzlich rechnet `BannerLabel`
sein Bild bei jeder Groessenaenderung neu in die verfuegbare Flaeche — kleiner
darf es werden, angeschnitten nicht.
