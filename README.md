# FountainPen Manager v1.4.0

Der FountainPen Manager verwaltet eine Füllfederhalter-Sammlung — nicht als
Inventarliste, sondern als etwas, das benutzt wird.

Wer mehr als eine Handvoll Füller besitzt, kennt die Fragen: In welchem Füller
steckt gerade welche Tinte, und seit wann? Welcher steht seit acht Wochen
ungespült im Schrank? Welche Kombination wäre als nächstes an der Reihe — und
nicht schon wieder dieselben drei? Was habe ich für die Sammlung ausgegeben,
und was ist sie heute wert?

Genau diese Fragen beantwortet das Programm.

## Was du damit tust

**Die Sammlung führen.** Füller mit Feder, Federformat und Füllsystem, Tinten
mit Farbe und Eigenschaften, Papier, Federn als eigene Bestandteile. Ein Füller
kann mehrere Federsetups haben; ein Wechsel ist ein Vorgang, keine Neuanlage.

**Wissen, was befüllt ist.** Jede Befüllung wird festgehalten: welcher Füller,
welche Tinte, seit wann. Daraus entsteht die Übersicht, welcher Füller in
Gebrauch ist, welcher leer läuft und in welchem eine Tinte länger steht, als ihr
guttut. Reinigungen werden protokolliert, Wartungsintervalle im Blick behalten.

**Die nächste Kombination vorgeschlagen bekommen.** Die Rotation schlägt vor,
welcher Füller mit welcher Tinte als nächstes an der Reihe ist. Sie
berücksichtigt, was zuletzt benutzt wurde, welche Farbfamilien gerade im Umlauf
sind, welche Tinten pflegeintensiv sind (Shimmer, Pigment) und für welches
Füllsystem sie sich eignen. Feste Paarungen und Pflichtfüller lassen sich
vorgeben, einzelne Vorschläge mit Begründung übergehen.

**Tinten beurteilen.** Schreibproben werden fotografiert oder eingescannt und
lassen sich nebeneinander vergleichen — dieselbe Tinte auf verschiedenem Papier,
verschiedene Tinten in derselben Feder. Farbfamilie, Sheen und Shimmer sind
Eigenschaften, mit denen sich suchen und filtern lässt.

**Den Wert im Blick behalten.** Kaufpreise, aktueller Marktwert, Ausgaben nach
Zeitraum, eine Wunschliste für das, was noch fehlt. Ausgaben lassen sich an den
BudgetManager weiterreichen; ein Wunschfüller kann dort zum Sparziel werden.

**Tiefer einsteigen, wenn du willst.** Das Enthusiasten-Lab ist optional und
bleibt aus dem Weg: Tintenreichweite, Sammlungsgesundheit, Auswertungen für
alle, die es genauer wissen wollen.

## Für wen

Für Menschen mit einer wachsenden Füllersammlung, denen eine Tabelle nicht mehr
reicht — und die nicht möchten, dass ihre Sammlungsdaten auf einem fremden
Server liegen.

Alles bleibt auf dem eigenen Rechner. Kein Konto, keine Cloud, keine Telemetrie.
Die einzige Verbindung nach außen ist die Update-Prüfung gegen GitHub — und der
Bildimport aus dem Netz, wenn du ihn benutzt.

Oberfläche auf Deutsch, Englisch und Französisch.

## Als eigenständiges Programm oder als Modul

FPM läuft für sich allein. Es läuft ebenso als Modul im
[LifePlanner](https://github.com/sloogy/Livemanager), zusammen mit BudgetManager
und FreizeitManager unter einem Dach — mit gemeinsamer Update-Verwaltung und
einer Brücke zum BudgetManager für Ausgaben und Sparziele.

## Installation

Fertige Pakete für Windows und Linux stehen unter
[Releases](https://github.com/sloogy/FPM/releases). Die Pakete sind bewusst
nicht signiert; die Prüfsummen aus `SHA256SUMS.txt` gehören vor dem Start
kontrolliert.

Aus dem Quellcode: Python 3.11 oder neuer, `pip install -r requirements.txt`,
dann `python main.py`.

## Handbücher

- [Deutsch](docs/BENUTZERHANDBUCH_DE.md)
- [English](docs/USER_MANUAL_EN.md)
- [Français](docs/MANUEL_UTILISATEUR_FR.md)

## Für Entwickler

- [Enterprise-Release-Runbook](docs/ENTERPRISE_RELEASE_RUNBOOK_DE.md) — Ablauf
  einer Veröffentlichung
- [Windows](docs/WINDOWS_RELEASE_DE.md) und [Linux](docs/LINUX_RELEASE.md) —
  plattformspezifischer Bau
- [Gemeinsames Design](docs/GEMEINSAMES_DESIGN.md) — das Erscheinungsbild der
  Suite
- [Archiv der Entwicklungsberichte](docs/history/README.md)

Prüfwerkzeuge und Gates stehen in `.github/workflows/push-checks.yml`; dort
findet sich die vollständige, immer aktuelle Liste. Formatierer und Linter bitte
über `python3 tools/gepinnte_werkzeuge.py` aufrufen — sonst urteilt die
Werkzeugversion des Rechners statt der des Projekts.

Offizielle Builds installieren ausschließlich `constraints-linux.lock`
beziehungsweise `constraints-windows.lock` mit
`--require-hashes --only-binary=:all:`.

Daten und Medien liegen außerhalb des Programmordners, im portablen Betrieb im
Ordner `data/` daneben.
