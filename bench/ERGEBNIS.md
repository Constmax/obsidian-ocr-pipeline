# Benchmark-Ergebnis: PaddleOCR-VL lokal auf M1 (8 GB)

Stand 2026-07-30. Grundlage: 6 Seiten aus `raw/`, 300 dpi, plus 2 Kachel-Tests.
Rohdaten in `ergebnisse.csv`, Ausgaben in `out-A/` und `out-B/`.

Das Gate-1-Setupskript der Explorationsphase lag bis zur Installationswege-
Konsolidierung (Issue #7, PR #29) unter `pdf2md/setup.sh` (danach entfernt —
Einrichtung nur noch über `./setup.sh` im Repo-Root; Historie in git).

## Entscheidung

**PaddleOCR-VL via MLX, mit Spaltenkachelung** („Pfad C"). Modell:
`mlx-community/PaddleOCR-VL-1.5-4bit`, ~700 MB, mlx-vlm 0.6.8, Python 3.12.

Pfad A (PaddlePaddle CPU) und Pfad B (MLX ohne Kachelung) sind ausgeschieden.

## Messwerte

| | Pfad A | Pfad B | **Pfad C** |
|---|---|---|---|
| Sek./Seite, dichte Zweispalter | 9.226 | 111 (kollabiert) | **54–61** |
| Sek./Seite, duenne Seiten | — | 15–20 | **15–20** |
| Peak-RSS | 5.679 MB | 1.138 MB | **1.138 MB** |
| Modell-Ladezeit | 127 s | 1,6 s | **1,6 s** |
| Hochrechnung 2.922 Seiten | ~312 Tage | unbrauchbar | **~30 Stunden** |

Pfad A war auf 8 GB durchgehend im Swap — ein erheblicher Teil der 9.226 s ist
Plattenzugriff, nicht Rechenzeit. Praktikabel wird es dadurch nicht.

## Warum Pfad B allein scheitert

Der Kollaps folgt der **Textdichte, nicht dem Layout**:

| Seite | Baseline-Zeichen | Ergebnis |
|---|---|---|
| 03 Durchschlag | 754 | sauber |
| 06 Diagramm | 987 | sauber |
| 05 Diagramm | 910 | sauber |
| 04 einspaltig | 2.707 | sauber |
| 02 Zweispalter | 7.040 | **Wiederholungsschleife** |
| 01 Zweispalter | 8.590 | **Fragmentierung** |

Median der Scanseiten im Bestand: **3.662 Zeichen** — in der Grauzone. Etwa die
Haelfte des Bestands waere ohne Kachelung betroffen.

Gekachelt (Mittelschnitt + 2 % Ueberlappung) verschwindet der Effekt:
Seite 02 → 25,2 s + 28,5 s, Seite 01 → 32,0 s + 28,7 s, beide ohne Schleife.

## Was gut funktioniert

- **Geistertext-Unterdrueckung.** Seite 03 (Rueckseiten-Durchschlag) kommt
  komplett ohne eingemischten Spiegeltext durch. Das war das K.o.-Kriterium.
- **Handschrift.** Die Marginalie „→ nicht menschliche Angriffe" wird korrekt
  gelesen.
- **Fussnotenblöcke.** Fussnoten 39–42 auf Seite 01 vollstaendig, alle
  Aktenzeichen korrekt (`6 B 19/81`, `1 K 365/09.TR`, `Kopp/Schenke, § 58 VwGO,
  Rn. 12`).
- **Normzitate.** Auf Seite 02 fehlerfrei: `§ 37 II`, `§ 3a I VwVfG`,
  `§ 74 III 1 HBO`, `§ 49a I VwVfG`, `§ 3a II VwVfG`.
- **Koordinaten.** Jede Zeile kommt mit `<|LOC|>`-Bounding-Box — als Viereck,
  also inklusive Schraeglage. Damit sind Spaltenzuordnung, Leseordnung,
  Trennstrich-Zusammenfuehrung und Deskew nachtraeglich rekonstruierbar.
- **Pfeile auf Diagrammseiten** werden als `↓` mit Position erfasst.

## Bekannte Fehlerklassen

| Klasse | Beispiel | Korrigierbar |
|---|---|---|
| `§` als `$` | `($ 228 BGB)` | ja, mechanisch |
| LaTeX-Artefakte | `$\rightarrow$`, `\underline{...}` | ja, mechanisch |
| Wortfehler | `Verhaltungsakte`, `füßend`, `Rechtsbehelsfebehrung` | **nein** |
| Wortauslassung | `für den Betracht kommenden` (ohne „in") | **nein** |
| Sperrschrift | `S c h u 1 d v e r h ä 1 t n 1 s` | teilweise, ueber Koordinaten |
| Vollbreiten-Elemente | Fusszeile am Kachelschnitt abgeschnitten | ja, ueber Layout-Vorstufe |

Fehlerdichte korreliert mit Scanqualitaet: Seite 02 (sauber) nahezu fehlerfrei,
Seite 01 (schraeg, Kleindruck) mehrere Wortfehler pro Spalte.

**Konsequenz:** Die Original-PDFs duerfen nicht geloescht werden. Cloud-Ablage
mit Ruecksprung-Link im Frontmatter jeder `.md` ist Voraussetzung, nicht
Vorsichtsmassnahme.

## Diagrammseiten

48 von 2.922 Seiten (1,6 %) in 15 von 258 PDFs — Untergrenze, weil die
Heuristik in `pages.json` nur vektorielle PDFs erfasst, nicht die 51 %
Rasterscans. Text kommt durch, die **Box-zu-Box-Zuordnung nicht**: `§ 311a I`
(x=120) und `vorvertraglich,` (x=698) stehen in der Ausgabe verschraenkt. Ueber
die x-Cluster rekonstruierbar, aber nicht ohne Nachbearbeitung.

Empfehlung: Diagrammseiten zusaetzlich als PNG neben der `.md` ablegen.

## Offene Arbeit

1. **Zusammenbau-Schicht** — Koordinaten → Markdown: Spalten-Clustering,
   Leseordnung, Trennstriche, Ueberschriftenebenen, `$`→`§`. Deterministisch,
   keine Inferenzkosten. Validierbar gegen `out-A/04-einspaltig-sauber.md`.
2. **Layout-Vorstufe statt fester Mittelschnitt** — Vollbreiten-Zeilen erkennen,
   damit sie nicht am Kachelrand zerfallen. `column_tools.py` unterscheidet
   spaltengebundene von vollbreiten Zeilen bereits.
3. **Migration** — eigener Plan: 701 `[[raw/...pdf]]`-Wikilinks umschreiben,
   Cloud-Ablage vorher stehen, `raw/` erst nach verifiziertem Durchlauf
   anfassen, Normzitat-Diff als Gate.

## Nachtrag 2026-07-30: zwei echte Dateien durchlaufen

`pdf2md.py` (Pfad C Ende-zu-Ende) an `fall12-begleitskript.pdf` und
`BGB AT Fall 3.pdf`. Vier Laeufe, drei Bugs — alle drei nur an echten Dateien
sichtbar, keiner am 6-Seiten-Benchmark:

1. **Kachelung war eine Dichte- statt Layout-Entscheidung.** `fall12` S. 2 ist
   einspaltig und wurde laengs mittig zerschnitten, quer durch jede Zeile →
   Inhaltsverlust und halluzinierte Halbwoerter. Jetzt: Laengsschnitt nur bei
   erkannten Zweispaltern, dichte einspaltige Seiten waagerecht.
2. **Tintenprofil auf `max()` normiert.** Das Maximum ist bei gescannten
   Skripten der Ringbindungs-Schatten am Blattrand, nicht Text — dadurch galten
   alle 5 Seiten von Fall 3 als einspaltig. Jetzt Median als Referenz, plus
   zweites Signal: Anteil der Zeilen, deren rechte Kante am Steg endet
   (42–49 % bei Zweispaltern, 15–22 % einspaltig; Schwelle 30 %).
3. **Spaltentrennung lief erneut innerhalb der Kachel.** Die Kachel ist bereits
   eine Spalte; der Algorithmus deutete die Gliederungs-Einrueckung als zweite
   Spalte und zog Absatz-Schlusszeilen nach vorne. Jetzt nur bei ungekachelten
   Seiten.

**Messwerte `BGB AT Fall 3.pdf`** (5 S., Zweispalter, schraeg, Ringbindung,
Rueckseiten-Durchschlag): 164,9 s = **33,0 s/Seite**. Zeichenausbeute 0,98–1,04
zur Baseline, keine Degeneration. Gliederung `3. → a) → b) → aa) → bb) →
(1)(2)(3) → II. → B.` vollstaendig erhalten.

**Normzitat-Diff gegen den bestehenden Tesseract-Layer:** 3:1 fuer Pfad C.
Tesseract verschmilzt `§ 119 I` → `§ 119l` (ebenso 142, 812); Pfad C liest diese
korrekt, macht aber aus `§ 130 I` ein `§ 1301`. Dominante Restfehlerklasse
beider Systeme: **roemisches I in Normzitaten** (`1` / `l` / `|`). Teilweise
mechanisch korrigierbar, im Zweifel als unsicher markieren statt raten.

**Architektur-Korrektur:** `fall12` ist born-digital mit perfektem Textlayer —
OCR darauf ist sinnlos und riskant. Rund 49 % der Seiten im Bestand sind
vektoriell. Richtige Aufteilung:

1. born-digital → Text direkt extrahieren, verlustfrei, kein Modell
2. Rasterscan → Layout erkennen → kacheln wenn mehrspaltig → OCR → Zusammenbau

Das halbiert die 23 h und nimmt fuer die Haelfte des Bestands jedes
Fehlerrisiko heraus.

**Noch offen:** vollbreite Kopfzeilen zerfallen am Kachelrand
(`Juristisches Repetitorium Erlangen - F Hamburg - Ha hemmer`); umrandete
Kaesten ohne Schlagwort (`Uebergabesurrogat nach § 931 BGB…`) verschmelzen mit
dem Vorabsatz — braucht Rahmenerkennung, nicht Schlagwortliste.

**Werkzeug:** `detect_test.py` klassifiziert Spaltigkeit ohne Inferenz —
54 Seiten in unter einer Sekunde. Damit laesst sich der Bestand vorab pruefen,
statt Layoutfehler nach 23 h Rechenzeit zu finden.

## Nebenbefund (Geklärt in Nachtrag 16)

140 Scanseiten hatten unter 50 Zeichen im damaligen Erfassungsstand von `pages.json`.
Die vollständige Analyse und Aufschlüsselung findet sich in **Nachtrag 16**: Es handelte
sich um archivierte Rohscans in `_archive`/`repair-stage`, ein inzwischen nach Markdown
überführtes Skript und eine handschriftliche Skizze — im aktiven Bestand fehlt kein Text.

## Nachtrag 2026-07-30 (2): Wie schnell geht Pfad C überhaupt?

Gemessen, nicht geschätzt: `speed_test.py` und `tune_test.py` zerlegen die
33 s/Seite in Prefill (Bildverarbeitung) und Decode (Texterzeugung) und prüfen
jede Stellschraube gegen die Genauigkeit.

### Wo die Zeit hingeht

Eine Spaltenkachel kostet **~10 s Prefill + 10–23 s Decode**. Der Prefill ist
fast konstant, weil der Bildvorverarbeiter bei `max_pixels = 1.003.520` (~1 MP)
deckelt: jede Kachel landet bei **1257 Bildtoken**, egal ob aus 150, 200 oder
300 dpi gerendert. Der Decode skaliert mit der Textmenge.

| Render-dpi | Kachel | Bildtoken | Prefill | Decode | gesamt |
|---|---|---|---|---|---|
| 300 | 4,52 MP | 1257 | 9,9 s | 10,1 s | 20,0 s |
| 200 | 2,01 MP | 1257 | 9,9 s | 10,7 s | 20,6 s |
| **150** | 1,13 MP | 1257 | 9,9 s | 10,1 s | 20,0 s |
| 110 | 0,61 MP | 800 | 5,1 s | 9,1 s | 14,3 s |
| 90 | 0,35 MP | 550 | 3,2 s | 8,5 s | 11,7 s |

**150 dpi ist die richtige Voreinstellung** (vorher 300): identische Modelleingabe,
identische Laufzeit, ein Viertel der Renderarbeit.

### Warum nicht einfach 110 dpi

Weil unter ~141 dpi die Kachel den Deckel unterschreitet und echte Auflösung
verloren geht. Auf der sauberen Seite ist 110 dpi ein Tausch (repariert
`§ 854 I`, bricht Umlaute). Auf dem harten Rasterscan
(`Verwaltungsprozessrecht.pdf` S. 10, native 204 dpi) ist es ein Bruch:

- `Rechtsbehelfs` → `Rechtsbehels` durchgehend, `VwVfG` → `VwVFG`/`VwVG`/`VwFG`
- Aktenzeichen verfälscht: `11 K 4808/10.F` → `4888/10.F`, `9 L 251.16` → `9 L 25.15`
- vierfache Wiederholungsschleife im Fußnotenblock, Fußnoten 40 und 42 verloren
- Wortdeckung 46,2 % → 41,5 %

Bei 90 dpi kollabiert die Seite vollständig (98 s, Ziffernschleife). Die
Auflösungsgrenze ist eine **Kante, kein Gefälle** — deshalb keine dpi-Sparoption.

### Verworfene Stellschrauben (alle gemessen)

| Ansatz | Ergebnis |
|---|---|
| `prefill_step_size` 1024 / 2048 | keine Wirkung |
| `kv_bits` 8 / 4 | 5 % **langsamer** |
| 2 Prozesse parallel (8 Kacheln) | 113,5 s → 102,3 s = nur −10 %, dafür doppelter RAM. GPU ist schon ausgelastet |
| Beschnitt auf den Tintenkasten | Tintenkasten ist **100 %** der Seite — Ringbindungs-Schatten setzt an jedem Rand Tinte |
| Prompt ohne Grounding (`"…no coordinates"`) | −18 %, aber ohne Koordinaten keine Spaltentrennung, keine Absatzlogik, kein Fett |
| Prompt `"OCR:"` / `"Text Recognition:"` | degeneriert bis `max_tokens`, 104 s |

### Der eine große Hebel: nicht rechnen, was man ablesen kann

**48,8 % des Bestands (1.426 von 2.922 Seiten) sind vektoriell** und brauchen
überhaupt kein Modell. `seiten_analysieren()` entscheidet je Seite über den
Bildflächenanteil; vektorielle Seiten gehen durch `textlayer_zeilen()`.

Das ist nicht nur schneller, sondern **besser**: Text exakt statt erkannt,
Koordinaten aus dem Satz statt geschätzt, und **`**fett**` aus dem Font-Flag** —
damit sind fette Wörter *mitten im Satz* erreichbar, was über das Modell
grundsätzlich nicht geht (es liefert Zeilen-, keine Wortboxen).

| | vorher | jetzt |
|---|---|---|
| `fall12-begleitskript.pdf` (2 S., vektoriell) | ~70 s | **0,2 s** |
| `BGB AT Fall 3.pdf` (5 S., Rasterscan) | 165,4 s | 167,6 s |
| Hochrechnung 2.922 Seiten | ~24–27 h | **~13 h** |

### Nebenbefund: ein Fehler, den die Fetterkennung eingebaut hatte

`AUFZAEHLUNG` und `SCHLAGWORT` prüfen `^`-verankert — bekamen aber
`**I. Der Ausgangspunkt…**`. Die Fett-Sternchen haben **jeden Gliederungsmarker
unsichtbar gemacht**, auf beiden Pfaden. Absätze je Seite nach dem Fix:
S. 2 30 → 42, S. 3 15 → 18. Marker werden jetzt vor der Prüfung abgestreift;
eine kurze vollständig fette Zeile gilt als Überschrift und beginnt einen
eigenen Absatz.

### Offen

- 18 vektorielle Seiten mit unter 100 Zeichen gehen vorsorglich ins OCR. Echte
  Leerseiten ließen sich über den Tintenanteil vorher aussortieren (~11 s je Seite).
- Tabellen: Zellen werden in Leserichtung aneinandergehängt, die Zuordnung
  Zeile/Spalte geht verloren. Betrifft beide Pfade.

## Nachtrag 2026-07-30 (3): Tabellen als Markdown-Tabellen

### Wo Tabellen überhaupt sitzen

Zuerst gemessen, dann gebaut. Das Ergebnis hat die Bauentscheidung umgedreht:

- **Das Modell gibt kein Tabellen-Markup aus.** Auf einer Seite mit bekannter
  Tabelle liefert es 0 `|`, 0 `<table>` — nur Zelle für Zelle als eigene Zeile
  mit Koordinaten, in Leserichtung.
- **Echte Tabellen gibt es nur im vektoriellen Bestand:** 40 Kandidaten (≥ 2×2)
  in 21 von 258 Dateien, nach Inhaltsfilter **21 echte Tabellen**.
- **In den Rasterscans gibt es praktisch keine.** Ein Liniendetektor über 120
  Scanseiten findet auf 11,7 % ein Gitter — aber die Sichtprüfung von drei
  Treffern zeigt durchweg **umrandete Kästen** (Rechtsprechung, Prüfungsschema,
  `ÜBERSICHT FALL 12`), keine Tabellen.

Deshalb läuft die Tabellenausgabe über `page.find_tables(strategy="lines_strict")`
im Textlayer-Pfad — exakt, ohne Inferenz — und **nicht** über eine Rekonstruktion
aus OCR-Koordinaten, die auf diesem Material fast nur Fehlalarme produzieren
könnte.

### Zwei Fallen, beide gemessen statt geraten

**`strategy="text"` ist unbrauchbar.** Die Variante, die Spalten aus
Wortabständen ableitet, hat auf einer Hemmer-Seite eine **74×6-Tabelle aus
reinem Fließtext** erfunden. `lines_strict` verlangt echte Trennlinien und liefert
auf derselben Seite korrekt 6×3.

**Gitterform genügt nicht als Kriterium.** Ein einzelner Kasten in einer
Übersicht kommt als 3×2 mit einer gefüllten Zelle heraus:

```
| § 280 I, II, nur wenn Verzug nach § 286 ! |  |
| --- | --- |
|  |  |
```

Als Tabelle formatiert wäre das eine Erfindung. Der Filter streicht darum leere
Zeilen und Spalten und verlangt danach echte Zweidimensionalität — mindestens
zwei Zeilen mit je mindestens zwei gefüllten Zellen. Wirkung: 40 → 21 Tabellen,
`schuldrecht-at-teil-2` von 6 auf 1, `2-BGB_AT_Teil__2` von 5 auf 3. Verworfene
Kästen fließen unverändert durch den normalen Textweg; gegengeprüft, dass die
Ausgabe mit und ohne Tabellenerkennung dort **byte-identisch** ist.

### Was die Tabelle im Durchlauf schützen muss

`saeubern()` verwandelt `|` nach einem Normzitat in ein römisches I — aus
`| § 275 BGB | ja |` würde `§ 275 BGB I ja`. Tabellen laufen darum als **ein
unantastbarer Block** durch die Absatzlogik: keine Säuberung, kein
Boilerplate-Test, keine Fußnoten-Markierung, kein Verschmelzen mit Nachbarn.

**Fett je Zelle** kommt aus den Span-Flags, aber der Zelltext bleibt aus
`extract()`. Den Text aus dem Zell-Clip neu zusammenzusetzen wäre riskanter:
Spans der Nachbarzelle ragen in den Clip und würden Inhalt verfälschen. Fett ist
darum ein Ja/Nein je Zelle — nicht wortweise, aber ohne jedes Risiko für den Text.

### Ergebnis

| | vorher | jetzt |
|---|---|---|
| `fall12` Tabelle | Zellen verschränkt: `**§ 281 BGB** ja – aber nur gegen den BGH V ZR 89/15; … bösgläubigen oder verklagten Besitzer` | korrekte 6×3-Markdown-Tabelle |
| Regressionslauf | — | 256 vektorielle Seiten, 21 Tabellen, **0 Ausnahmen, 0 strukturell kaputte Tabellen** |

Das war kein Formatierungs-, sondern ein **Inhaltsfehler**: die Zellinhalte waren
ineinander verschränkt, das Aktenzeichen stand in der falschen Spalte.

### Offen

- **Flussdiagramme aus Kästen** (`schuldrecht-at-teil-2` S. 4) verschränken sich
  weiter im Fließtext. Das ist das bekannte Box-zu-Box-Problem, keine Tabelle —
  es braucht Kastenerkennung, die den Kasten als eigenen Absatz ausgibt. Der
  Liniendetektor in `gitter_test.py` liefert dafür die Grundlage.
- Tabellen in **Rasterscans** werden nicht erkannt. Nach der Bestandsmessung ist
  dort kaum Material; falls doch eines auftaucht, bleibt es Fließtext.

## Nachtrag 2026-07-30 (4): Kästen als Absätze, Diagramme als Bild

### Zwei Sorten Rechteck, zwei Behandlungen

| | Erkennung | Behandlung |
|---|---|---|
| **gestapelter Kasten** (Rechtsprechung, Prüfungsschema) | Breiten praktisch gleich | Kasten = eigener Absatz |
| **Diagramm** (Flussdiagramm, Pfeilbaum) | Breiten streuen **oder** ≥ 2 Schräglinien | Seitenbild + Text im eingeklappten Callout |

Bestand: **80 Diagrammseiten (2,7 %)** in 23 Dateien, **1.036 Seiten mit
gestapelten Kästen**.

### Das entscheidende Merkmal war nicht das erwartete

Zuerst gebaut: „zwei Kästen auf gleicher Höhe nebeneinander → Diagramm", mit
Spaltenbezug über `layout_erkennen()`. Das lag in **beide** Richtungen falsch —
es hielt einen Hemmer-Zweispalter mit gestapelten Kästen für ein Diagramm und ein
einspaltiges Diagramm für einen Zweispalter. `layout_erkennen()` ist auf Prosa
abgestimmt; auf Diagrammseiten ist es unbrauchbar.

Die Messung zeigte ein viel schärferes Merkmal: **die Streuung der
Kastenbreiten.**

| | Breiten-Cluster | Streuung |
|---|---|---|
| Diagramme (4 Seiten) | 4–5 | 0,15–0,22 |
| gestapelte Kästen (7 Seiten) | 1–2 | 0,000–0,028 |

Der Grund ist strukturell und darum belastbar: **ein umrandeter Kasten füllt die
Textspalte, ein Diagrammkasten ist auf seinen Inhalt zugeschnitten.** Steg- und
Nachbarschaftsprüfung sind ersatzlos entfallen.

### Zweites Merkmal für rahmenlose Diagramme

Das Breiten-Kriterium sieht `schuldrecht-at-teil-2` S. 2 nicht — ein Pfeilbaum
ohne Kästen, nur Text und Pfeile. Ergänzung: **Zeichenbefehle mit echter
Schräglinie.** Gemessen: Prosa 0, Tabellen 0, Diagramme 1–6.

Kurven müssen dabei **draußen bleiben**. Zählt man sie mit, kommt die 36×5-Tabelle
`Kursplan_KLK_H_2026.pdf` auf 58 Treffer und würde durch ein Bild ersetzt statt
tabelliert. Zusätzlich sind Tabellenflächen von der Kastensuche ausgenommen —
sonst gelten 47 Tabellenzellen als 47 Kästen. Gegengeprüft: der Kursplan
enthält weiter 36 Tabellenzeilen und 0 Bilder.

Für Rasterscans trägt nur das erste Merkmal — Zeichenbefehle gibt es dort nicht.

### Bild UND Text, nicht Bild statt Text

`semantic_search.py` indiziert Text, keine Bilder. Eine Diagrammseite nur als
Bild abzulegen macht sie unfindbar — genau das, was die Umstellung auf `.md`
vermeiden soll. Darum: Bild zuerst, darunter der Text in einem eingeklappten
Callout mit dem Hinweis, dass die Reihenfolge nicht verlässlich ist. `--diagramm-nur-bild`
schaltet den Text ab (und spart bei Scans die Inferenz).

Bildkosten: ~215 kB je Seite bei 150 dpi, also **~17 MB für den ganzen Bestand**.
Die Bilder müssen im Vault liegen, nicht in der Cloud — sie sind auf
Diagrammseiten der eigentliche Inhalt.

### Kasten-Absätze

Der Fehler aus Nachtrag 2 ist behoben: `Übergabesurrogat nach § 931 BGB durch`
hing an `**als von Anfang an nichtig anzusehen**`, weil der Kasten weder
Schlagwort noch Gliederungsmarker mitbringt. Jetzt erzwingt jeder Kastenwechsel
einen Absatz.

Bei Rasterscans wird die Zuordnung **nur über die Höhe** gemacht: die
Modellkoordinaten sind kachelrelativ in x, aber der senkrechte Kachelschnitt
lässt die volle Blatthöhe stehen — y ist direkt vergleichbar, x nicht. Bei
waagerechter Kachelung (dichte einspaltige Seiten) verschiebt sich y, dort
bleibt die Zuordnung darum aus.

Gegenprobe `BGB AT Fall 3.pdf`: 33,3 s/Seite unverändert, 0 falsche Fußnoten,
8 Fußnotendefinitionen, 3 Literaturangaben, 0 verschmolzene Normzitate.

### Was ich mir dabei selbst widerlegt habe

Dreimal habe ich eine Seite von Hand als „Prosa" oder „Kästen" gelabelt und der
Detektor hat widersprochen — dreimal hatte der Detektor recht:
`teil-5` S. 6 (Dreiecksdiagramm über Fließtext), `teil-2` S. 1 (Pfeilbaum unter
Aufzählung), `teil-2` S. 2 (rahmenloser Baum). Alle drei sind **Mischseiten**.
Das ist auch das Argument für Bild + Text statt Bild allein: auf einer
Mischseite ist die Hälfte des Blattes ganz normal lesbarer Text.

### Offen

- **Diagramme in Rasterscans**: die Bestandsmessung findet dort keine. Ob das
  stimmt oder am fehlenden zweiten Merkmal liegt, ist offen — Pfeile im Bild zu
  erkennen bräuchte Linienverfolgung, nicht nur Projektionen.
- Die OCR-Ausbeute schwankt zwischen Läufen leicht (S. 3: 3.496 / 3.556 / 3.830
  Zeichen bei `temperature=0`). Ursache nicht untersucht; vermutlich
  Reduktionsreihenfolge in den MLX-Kernen.

## Nachtrag 2026-07-30 (5): Vier Fehler am Seitenübergang

In Obsidian sichtbar geworden, nicht in den Kennzahlen. Alle vier durch die
Änderungen aus Nachtrag 4 verursacht oder freigelegt.

### 1. Ein Rechteck pro Textzeile — mein Fehler

PDFs hinterlegen eine schattierte Passage häufig **zeilenweise**: der Kasten
„Zwei Fallen im Fall 12" besteht aus vier gleich breiten Streifen von je ~17 pt.
`min_h=14` ließ jeden davon als Kasten durchgehen, und weil ein Kastenwechsel
einen Absatz erzwingt, zerfiel der Kasten in **eine Zeile pro Absatz**.

Zwei Gegenmaßnahmen:

- `_verschmelzen()` fasst senkrecht anschließende Rechtecke gleicher Breite
  zusammen.
- Für die **Absatztrennung** zählen nur Kästen mit ≥ 2 Textzeilen. Für die
  **Diagrammentscheidung** zählen einzeilige weiter mit — dort tragen ihre
  Breiten das Kriterium.

Absätze `fall12`: S. 1 17 → 11, S. 2 34 → 20.

### 2. Spaltentrennung erfand eine zweite Spalte

`fall12` S. 2 ist einspaltig, hat aber x-Startpositionen 119/128/142 **und**
380/496/655 — drei zentrierte Zeilen. Die Lücke von 238 überschritt die Schwelle
von 25 % der Textbreite, die Seite galt als Zweispalter, und die Umsortierung zog
Zeilenreste an den Anfang:

```
Verurteilung anerkannt.[^3]     ← Rest eines Absatzes von weiter unten
Rechtshängigkeit.
**ZR 67/22**                    ← Rest einer Überschrift
Schlagworten fassen:
```

**Eine Lücke allein beweist keine Spalte.** Jetzt muss auch jede Seite des Stegs
mindestens 25 % der Zeilen halten. Echte Zweispalter liegen bei ~50 % und sind
nicht betroffen — `BGB AT Fall 3.pdf` erkennt weiter alle vier Seiten
zweispaltig (@50–53 %).

### 3. Laufende Kopfzeile — jetzt ohne Wortliste

`Schuldrecht AT – Fall 12 | Begleitskript` stand in keiner Hemmer-Stichwortliste
und klebte am Ende an einer Fußnotendefinition. Statt die Liste zu verlängern:
`laufende_zeilen()` sammelt Texte, die auf **mehreren Seiten in der Kopf- oder
Fußzone gleich lauten**. Eine laufende Kopfzeile beweist sich durch Wiederholung,
nicht durch Vokabular.

Wirkung über die eine Datei hinaus: bei `teil-5` fliegen jetzt auch
`SchR AT Teil 5: Schadensrecht, §§ 249 ff. BGB` und die Fußzeile
`RA Clobes/RA Dr. Issa/Ass. jur. Motel` heraus.

Beim Bauen selbst reingefallen: beim Sammeln normiere ich Leerraum, beim
Vergleichen zunächst nicht — die Kopfzeile enthält `Fall 12  |  Begleitskript`
mit **doppelten** Leerzeichen und traf darum nie.

### 4. Seitenmarke war sichtbar

`<!-- S. 2 -->` zeigt Obsidian in der Live-Vorschau an. Jetzt `%% S. 2 %%` —
Obsidians eigene Kommentarsyntax, in Live-Vorschau und Leseansicht unsichtbar.

### Regression geprüft

| | |
|---|---|
| Diagrammseiten `teil-5` | unverändert 5 (S. 2, 4, 5, 6, 7) |
| gestapelte Kästen `BGB-AT_10` | unverändert 6 / 4 / 3, kein Diagramm |
| `BGB AT Fall 3.pdf` | 33,1 s/Seite, 0 falsche Fußnoten, 8 Definitionen, 3 Literaturangaben, 0 verschmolzene Normzitate, `aa)/bb)/cc)` erhalten, Kasten weiter eigener Absatz |

### Lehre

Die Kennzahlen sahen bei allen vier Fehlern gut aus — Zeichenausbeute, falsche
Fußnoten, Normzitate, alles im Rahmen. Sichtbar wurden sie erst **im Zielprogramm
an der Seitengrenze**. Absatzzahlen wären das Warnsignal gewesen: S. 2 sprang von
25 auf 34, und ich habe das als Wirkung des Kasten-Features gelesen statt als
Symptom.

## Nachtrag 2026-07-30 (6): Gescannte Diagramme — gescheitert, mit Notausgang

`Strafrecht AT VI - Fahrlaessigkeit.pdf` S. 5 ist ein Baumdiagramm
(Unterlassungsdelikte → Echte / Unechte) und wird **nicht** erkannt. Vier Signale
geprüft, alle vier versagen auf diesem Material:

| Signal | Ergebnis auf S. 5 |
|---|---|
| Streuung der Kastenbreiten | alle drei Kästen ~30 % breit → keine Streuung |
| Schräglinien (Pfeile) | nur vektoriell verfügbar; das hier ist ein Scan |
| Rahmenprüfung im Bild | siehe unten — **keine Schwelle trennt** |
| Pfeilzeichen in der OCR-Ausgabe | 0 auf S. 5, dafür 4 auf S. 8 (kein Diagramm) |

### Warum die Rahmenprüfung nicht geht

Erst war die Schwelle falsch: mit `mindest=0.12` muss eine Längslinie 12 % der
Seitenhöhe überspannen, ein Diagrammkasten ist aber nur **2,5 %** hoch. Seine
senkrechten Kanten waren unauffindbar, also entstand gar kein Rechteck.

Nach Absenken auf 2 % entstanden Phantomkästen — der Code paart bloß benachbarte
Linienpositionen, und auf dichten Seiten enthält fast jedes Rechteck Text. Deren
gestreute Breiten machten reihenweise Prosaseiten zu Diagrammen (`BGB-AT_10`
S. 3–5, `Verwaltungsrecht Fall 7` S. 3–5, `BGB AT Fall 3` S. 3–4).

Also alle vier Kanten im Bild nachgeprüft. Gemessene beste Kantendeckung:

| Seite | Band ±25 px |
|---|---|
| Fahrlässigkeit S. 5 — 3 echte Kästen | **0,17** |
| BGB-AT_10 S. 3 — 6 echte Kästen | 0,98 |
| BGB AT Fall 3 S. 4 — dichte Prosa, 0 Kästen | 0,95 |

Prosa und echte Kästen liegen beide bei 0,95 — **nicht trennbar**. Und die Kästen
der Zielseite bleiben bei 0,17, weil dieser Scan sehr hell ist (Median-Helligkeit
253) und die Linien blassgrau bei ~200 liegen, oberhalb der Schwelle von 170.
Dazu die Schräglage: eine Kante wandert über Dutzende Pixelzeilen, ein schmales
Band erfasst sie nie, ein breites nimmt Prosa mit.

Drei Ursachen zugleich — schwankende Linienhelligkeit, Schräglage, linienartige
Strukturen in Prosa. Deshalb **zurückgenommen** auf den geprüften Stand, statt eine
vierte Heuristik zu versuchen.

### Was der Fehler konkret kostet

Die zwei nebeneinanderstehenden Kästen verschmelzen zu einer Zeile:

```
**Echte Unterlassungsdelikte Unechte Unterlassungsdelikte z.B.: § 323 c §13**
```

Der Text ist vollständig, die **Zuordnung zerstört**: dass `§ 323 c` zu *Echte* und
`§ 13` zu *Unechte* gehört, steht nicht mehr drin. Das ist der ganze Inhalt der
Grafik.

### Notausgang

`--diagramm-seiten 5` (auch `5,7-9`) erklärt Seiten von Hand zum Diagramm. Für
~80 automatisch erkannte Seiten plus einzelne Nachträge ist das der verlässliche
Weg; der Nutzer sieht die Seite, der Detektor nicht.

### Nebenbefund: Bildgröße über dpi zu steuern war falsch

Dieselben 150 dpi ergaben bei einem Vektorskript 200 kB und bei dieser Seite
**6,6 MB** — Seitenrechtecke schwanken stark. Jetzt begrenzt `--bild-max-kante`
(Standard 1800 px) die Pixelkante: 1,13 MB für den Scan, 200–280 kB für
Vektorseiten.

## Nachtrag 2026-07-30 (7): Drittes Diagramm-Merkmal — Kästen nebeneinander

`schuldrecht-at-zusatzuebersichten.pdf` S. 7 („Übersicht zur Verspätung der
Leistung": drei Spalten mit Kästen) und S. 8 („Übersicht zum Schadensersatzrecht":
Norm links, Bedeutung rechts) wurden **nicht** erkannt. Beide sind
**gleich breite Kästen im Raster** — S. 7 hat drei Spalten à 0,20 Breite, also
Streuung null. Merkmal 1 kann sie prinzipiell nicht sehen, Merkmal 2 (Schräglinien)
greift nur bei Pfeilbäumen.

Drittes Merkmal, **nur für vektorielle Seiten**: zwei Kästen auf gleicher Höhe
ohne x-Überschneidung. Auf Rasterscans bleibt es draußen — dort müssten die
Kästen erst aus Linien rekonstruiert werden, und das liefert (Nachtrag 6) zu
viele Fehlalarme.

Damit sind es drei Merkmale, mit ODER verknüpft:

| | fasst | gilt für |
|---|---|---|
| Streuung der Kastenbreiten | gerahmte Diagramme mit ungleichen Kästen | alle |
| Schräglinien | rahmenlose Pfeilbäume | vektoriell |
| Kästen nebeneinander | Raster gleich breiter Kästen | vektoriell |

### Der Fehlalarm, der dabei entstand

80 → 107 Seiten, aber unter den 27 neuen waren **Doppelseiten-Layouts**: zwei
logische Seiten nebeneinander auf einem Querblatt (`2131_Zusatzmaterial`,
`2135_Zusatzmaterial`). Deren zwei Seitenrahmen liegen nebeneinander — und das
ist dichte Prosa, die als Bild ein klarer Rückschritt wäre.

Unterscheidungsmerkmal aus der Messung:

| | Breite × Höhe |
|---|---|
| Seitenrahmen einer Doppelseite | 0,50 × **0,99** |
| echte Diagrammkästen (Maximum über alle geprüften) | ≤ 0,47 hoch |

Der bestehende Flächenfilter (75 %) lässt 0,50 × 0,99 = 0,495 durch. Ergänzt um:
Höhe ≥ 0,85 der Seite oder Breite ≥ 0,92 → Umrandung, kein Inhaltskasten.

**Bestand: 96 Diagrammseiten (3,3 %) in 26 Dateien.** 14 Kontrollfälle
(Diagramm wie Prosa) alle korrekt.

### Lehre, dritte Runde

Zum dritten Mal war meine Annahme über das Material falsch — erst „Diagrammkästen
haben ungleiche Breiten", dann „vektorielle Seiten sind einspaltig". Beide Male
hat erst eine Seite aus dem echten Bestand es widerlegt, nicht ein Testfall. Die
Merkmale selbst waren jeweils richtig, die **Reichweite** war zu großzügig
angenommen.

---

## Nachtrag 2026-07-30 (8): Vier Fehler im Textlayer-Pfad

Vier Screenshots aus Obsidian, alle aus `schuldrecht-at-zusatzuebersichten`.
Gemeinsame Ursache bei dreien, und es ist keine Heuristik, sondern eine
Fehlannahme über den Textlayer: **eine gesetzte Zeile ist nicht eine `line`.**

Word setzt Gliederungsmarker an einen Tabulator. PyMuPDF bricht dort und liefert
zwei `line`-Einträge auf derselben Grundlinie:

```
x0= 70.9 x1= 82.3 y=145.5 | '1. '
x0=106.9 x1=246.3 y=145.7 | 'Die Abtretung als Verfügung '
```

### Was daraus wurde

| Screenshot | Ausgabe | Ursache |
|---|---|---|
| 4 (§§ 398ff) | „1." als eigener Absatz, Überschrift als nächster | Marker und Titel getrennt |
| 2 (§ 275 II) | „II." allein, dann Überschrift | dito |
| 1 (Annahmeverzug) | Punkte 1–4 zu **einem** Absatz verschmolzen | s.u. |
| 2 (§ 275 II) | Tofu-Kästchen statt „⇨" | Wingdings-PUA |
| 3 (Fahrlässigkeit) | „keine überzogenen **o** Anforderungen" | Courier-Bullet |

Der Listen-Fall ist der lehrreiche: `AUFZAEHLUNG` verlangte `\s` **nach** dem
Marker. Das getrennte Fragment ist aber `"2."` und wird beim Einlesen getrimmt —
kein Folgezeichen, kein Treffer, kein Absatzumbruch. Der Marker war da, die
Regel hat ihn nur nicht gesehen. `(?=\s|$)` statt `\s`.

### Die Reparatur

`fragmente_verschmelzen()` zieht Marker und Folgetext derselben Grundlinie
zusammen — **nur alleinstehende Marker**, nicht beliebige Fragmente. Eine
allgemeine Regel „gleiche Höhe → eine Zeile" würde auf zweispaltigen Seiten
links und rechts verkleben, und `spalten_trennen()` käme nie mehr zum Zug. Ein
Prosaabsatz kann nie ein alleinstehender Marker sein; damit ist die Regel von
der Spaltenfrage unabhängig.

Drei Dinge, die die Messung erzwungen hat:

1. **Reihenbildung nach Überlappung, nicht nach Oberkante.** Der Courier-Punkt
   sitzt 0,8 pt tiefer als der Times-Text daneben. Nach `y` sortiert steht er
   *hinter* seiner eigenen Zeile — und wanderte beim Verschmelzen an den Anfang
   der nächsten. Genau das zeigt Screenshot 3.
2. **Buchstabenmarker nur mit Klammer.** `[a-z]{1,3}[.)]` fängt im Blocksatz
   auch `aus.`, `bzw.`, `vgl.`, `gem.` — 1683 → 1450 Merges, und die 233
   entfallenen waren durchweg Blocksatz-Fragmente.
3. **Gedrehter Satz bleibt roh.** Auf `Klausur_2131_Zusatzmaterial` S. 6 läuft
   der Text senkrecht; alle Zeilen teilen sich ein `y`, die Reihenbildung warf
   die Seite in *eine* Reihe und klebte „II." an „I.". Zeilen mit
   `dir != (1,0)` gehen unverschmolzen durch. Zusätzlich Lücke ≤ 60 pt absolut.

### Sonderzeichen

441 Zeichen im Bestand zeigen in den Private-Use-Bereich (U+F000 + Fontcode) —
Obsidian rendert dort ein leeres Kästchen. Geschlossene Menge, Tabelle genügt:

| | | |
|---|---|---|
| Wingdings 0xF0 / 0xE0 | 270 / 14 | ⇨ |
| Wingdings 0xD8 | 111 | ➢ |
| Wingdings 0xFC | 30 | ✔ |
| Symbol 0xB7 | 9 | • |

Dazu der Courier-`o` der zweiten Word-Aufzählungsebene → `-`. Als Buchstabe
gelesen landete er mitten im Fließtext.

**Kontrolle:** 1450 Merges auf 1426 vektoriellen Seiten, 31 auffällig — alle
geprüft und korrekt (`a) Angebot`, `c) h.M.`, `29. April`).

---

## Nachtrag 2026-07-30 (9): `WuV_Verwaltungsrecht 2026` — gedrehter Doppelbogen

Vier Seiten, vollständig vektoriell, 0,0 s. Die erste Ausgabe war unbrauchbar:
Marker ohne Text, Fragen ohne Antworten. Drei Ursachen, alle im Layout.

### 1. `/Rotate 270`

Die Seite hat `rotation = 270`. `page.rect` zeigt die **gedrehte** Ansicht
(842 × 595), `get_text()` und `get_drawings()` liefern aber **ungedrehte**
Koordinaten (595 × 842) mit `dir = (0,1)` — der Text läuft senkrecht.

Damit bricht jede Annahme dieser Pipeline auf einmal: Zeilenreihenfolge,
Spaltensteg, Absatzabstand, Kastenerkennung. Und `page.rect` (gedreht) und die
Textboxen (ungedreht) stehen in **verschiedenen Systemen** — die Normierung auf
0–1000 war dadurch schon falsch, bevor irgendeine Heuristik lief.

`page.remove_rotation()` einmal beim Öffnen zieht alles in ein System. Betrifft
nur das Objekt im Speicher; `raw/` bleibt unberührt. Trifft auch die
Doppelseiten in `2131_`/`2135_Zusatzmaterial`, wo bisher `dir=(0,1)` galt.

### 2. Die Seitenzahl im Bund

Der Bogen ist eine Doppelseite: zwei logische Seiten nebeneinander. Der Steg
zwischen ihnen ist breit und eindeutig — trotzdem fand die Spaltenlogik ihn
nicht. Grund: die **Seitenzahl der linken Hälfte** steht mittig im Blatt und
erzeugt im x-Start-Histogramm einen eigenen Eintrag genau dort, wo der Steg
liegt. Die größte Lücke lag danach nicht mehr am Steg.

Kopf- und Fußzeilen zählen jetzt bei der Stegsuche nicht mit — sie gehören zu
keiner Spalte und fliegen ohnehin raus.

Dabei fiel auf: eine **blanke Seitenzahl war bisher gar keine Boilerplate**.
Die Hemmer-Skripte setzen sie auf 93 % Seitenhöhe, oberhalb der Fußzone (95 %),
in der die Textsignale greifen. Sie stand als eigener Absatz in jeder Ausgabe —
im Zusatzübersichten-`.md` zwölfmal. Eigene Zone (≤ 8 % / ≥ 92 %) nur für
reine Ziffernzeilen: **1069 Seitenzahlen im Bestand**, davon 222 vierstellig
und auch die korrekt (`2026` aus der Fußzeile, `2132` aus dem Kopf).

### 3. Vier Spalten, ein Schnitt

`spalten_trennen()` schnitt genau einmal. Der Bogen hat aber **vier** Spalten:
zwei logische Seiten à Frage- und Antwortspalte. Jetzt rekursiv, Tiefe 2.
Korpusweit ändert das die Reihenfolge auf **6 Seiten** — alles echte
Mehrspalter.

### Was bleibt

Die Ausgabe ist vollständig und in korrekter Lesereihenfolge, aber
**Frage und Antwort stehen getrennt**: erst alle Fragen einer logischen Seite,
dann alle Antworten. Das ist die richtige Spaltenreihenfolge und für Prosa das
Richtige — für einen Frage-Antwort-Bogen liest man aber quer, nicht runter.

Sauber wäre eine Tabelle `Frage | Antwort`. Dafür fehlt ein Rasterkriterium,
das den Bogen von zweispaltiger Prosa trennt, und die naheliegenden tragen
nicht:

| Kriterium | gemessen |
|---|---|
| waagerechte Leerstreifen über beide Spalten | WuV S. 1: 4 Streifen ≥ 8 pt bei 20 Zeilen — die Antwortblöcke überlappen die nächste Frage |
| Antwortzeile auf Höhe des Fragemarkers | WuV ~100 %, aber in Prosa-Zweispaltern zufällig ~35 % |

Offen und bewusst nicht geraten.

### Nachzug: Merkmal 3 war zu weit gefasst

S. 4 des Bogens wurde als Diagramm erkannt und durch ein Bild ersetzt — falsch.
Ursache: die hinterlegten **Kopfstreifen** der Abschnitte stehen paarweise
nebeneinander (Frage-/Antwortspalte) und erfüllten damit Merkmal 3. Sie tragen
aber je *eine* Zeile Überschrift, keinen Aufbau.

Merkmal 3 zählt jetzt nur noch Kästen mit **mindestens zwei Textzeilen** —
dieselbe Schwelle, die für die Absatztrennung ohnehin schon galt. Die
Übersichtsseiten, für die das Merkmal gebaut wurde, tragen mehrzeilige Kästen
und bleiben erkannt. 11 Kontrollfälle korrekt.

**Prüfung der Ausgabe:** 22 509 von 22 525 Zeichen des Textlayers stehen im
`.md` (99,9 %). Die Differenz sind die 8 laufenden Fußzeilen.

### Nebenbefund: zwei Läufe gleichzeitig zerstören sich die Kacheln

`BGB AT Fall 12` brach mit `FileNotFoundError: _seite003_L.png` ab, während in
einem zweiten Terminal ein anderer Lauf fertig wurde. Ursache: die
Zwischenbilder gingen für **alle** Läufe nach `.ocr-bench/out-C/`, und das
Aufräumen am Ende greift per Glob `_seite*.png` auf das ganze Verzeichnis zu —
der schnellere Lauf löscht dem langsameren die Kacheln unter den Händen weg.

Jetzt bekommt jeder Lauf `out-C/_tmp-<pdfname>/` und räumt nur dort auf.

### Rest, bewusst offen

Auf reinen Scan-Dokumenten (`Strafrecht AT VI`, 13 von 13 Seiten OCR) bleiben
**4 Seitenzahlen** stehen. Dort kommen die Koordinaten aus dem Grounding des
Modells, nicht aus dem Satz. Die Zonenschwelle darauf abzustimmen, ohne die
tatsächlichen y-Werte gemessen zu haben, hieße raten — und die Kosten eines
Fehlers sind hier asymmetrisch: eine überstehende Seitenzahl ist Kosmetik,
verschluckter Inhalt ist ohne das Original unauffindbar.

---

## Nachtrag 2026-07-30 (10): Frage-Antwort-Raster als Tabelle

Der WuV-Bogen wird jetzt als Markdown-Tabelle gerendert. Die offene Frage aus
Nachtrag 9 war nicht *ob*, sondern **woran** man ein Raster von zweispaltiger
Prosa unterscheidet — beide sind zwei volle Spalten mit demselben Zeilenraster.

### Das Merkmal

Nicht Leerstreifen (zu wenige, gemessen in Nachtrag 9), nicht die reine
y-Koinzidenz von Zeilen (in Prosa identisch, weil beide Spalten denselben
Durchschuss haben), sondern:

> **Fängt jeder Absatz der rechten Spalte auf derselben Höhe an wie ein
> Zeilenanfang der linken?**

„Zeilenanfang" heißt Gliederungsmarker oder fette Zeile — dieselbe Prüfung, die
`zusammenfuegen()` für Absätze benutzt. Die Absätze der rechten Spalte kommen
aus Leerraum-Gruppierung.

| | passende Absätze |
|---|---|
| WuV S. 1–4, beide Hälften | 13/13 · 10/11 · 7/7 · 12/12 · 10/10 · 4/5 · 13/14 · 3/3 |
| `2138-loesung` S. 10 | 0/5 |
| `bereicherungsrecht-zusatzfall` S. 12 | 0/3 |
| `2135_Lösung` S. 5 | 1/8 |

≥ 80 % gegen ≤ 13 %. Schwelle: mindestens 3 Treffer **und** ≥ 75 %.

Wichtig ist der Zeitpunkt: geprüft wird erst, wenn **keine** der beiden Spalten
sich weiter teilt. Vorher wäre „links" beim Doppelbogen noch eine ganze logische
Seite, und der Test liefe auf dem falschen Paar.

### Warum die Blockbildung links nicht taugt

Erster Versuch: Blöcke aus Leerraum auf **beiden** Seiten. Ergebnis 6/13 — zu
schwach. Grund: aufeinanderfolgende Fragen haben keinen Leerraum zwischen sich,
ein „Block" verschluckte bis zu vier Fragen. Links müssen die **Marker** die
Zeilen schneiden, nicht der Leerraum. Rechts umgekehrt: dort gibt es keine
Marker, nur Absätze.

### Ausgabe

- Zeilen = Markerzeilen der linken Spalte; die rechte Spalte wird über
  y-Intervalle zugeordnet
- Abschnittsüberschriften ohne Antwort („Fall 1", „Prozessuales") schließen die
  Tabelle, stehen als Absatz und eröffnen die nächste — Markdown kann keine
  Zelle über beide Spalten ziehen
- Trennstriche werden in der Zelle aufgelöst („Behördenei- genschaft" →
  „Behördeneigenschaft"); die Absatzlogik läuft dort nicht mehr
- Spaltentitel `Frage | Antwort` nur, wenn ≥ 50 % der linken Zellen mit „?"
  enden. `schuldrecht-at-zusatzuebersichten` S. 8 trägt dasselbe Raster mit
  Begriff/Erläuterung — dort bleibt die Kopfzeile leer

### Kontrolle

Korpusweit greift das Raster auf **9 von 1426** vektoriellen Seiten: die 8
Hälften des WuV-Bogens und die eine Übersichtsseite. Die WuV-Ausgabe enthält
**33 Tabellen mit 136 Zeilen**, und keine Zeile des Textlayers über 40 Zeichen
fehlt.

---

## Nachtrag 2026-07-30 (11): Gliederungsebenen im Gutachten

Rückmeldung an `BGB AT Fall 12` (Scan, Hemmer-Lösung): Überschriften kleben am
Fließtext (`3. Anspruch aus § 816 I S. 2 BGB Grundsätzlich ergibt sich …`), und
die Ebenen `a)` / `aa)` treten nicht hervor. Beides trifft die Mehrzahl der
Scans, weil das fast alles Gutachten sind.

### Was der Satz hergibt

Hemmer setzt die Gliederung im **hängenden Einzug**: der Marker steht links
außerhalb, der Text des Punktes ist eingerückt (gemessen `BGB AT Fall 12` S. 4:
Marker x = 20, Fließtext x = 98). Der Fließtext läuft im **Blocksatz**.

Damit ist die kurze Zeile der Beweis für das Ende einer Einheit — und das
einzige Signal, das die Überschrift von ihrem eigenen Fließtext trennt, denn
Abstand steht zwischen beiden nicht.

### Warum die kurze Zeile allein nicht reicht

Über alle Blocksatzseiten des Bestandes, Fehlschnitt-Proxy „Folgezeile beginnt
klein":

| Füllgrad der Zeile | Folgezeile klein |
|---|---|
| 0,00–0,95 (jede Stufe) | 10–17 % |
| 1,00 (volle Zeile) | 53 % |

Der Sprung ist eindeutig, 10–17 % Fehlschnitte sind für eine allgemeine
Absatzregel aber zu viel. Die Regel gilt deshalb **nur für Absätze, die mit
einem Gliederungsmarker beginnen und noch als Überschrift durchgehen** (≤ 90
Zeichen). Dort ist der Schaden begrenzt und das Signal eindeutig.

Zusätzlich: eine klein beginnende Folgezeile hebt den Schnitt auf.

### Rechter Rand aus der Nachbarschaft

Der Satzspiegel wird aus ±15 Zeilen bestimmt, nicht aus der Seite. Spalten und
OCR-Kacheln haben je eigene Ränder — auf `BGB AT Fall 12` S. 3 stehen 876 und
957 nebeneinander. Ein gemeinsamer Rand erklärt die schmalere Spalte
vollständig zu Kurzzeilen.

### Ohne Koordinaten

Das Modell liefert das Grounding nicht immer: 1 von 13 Kacheln kam ohne
`<|LOC|>` zurück (S. 5, rechte Spalte). Ersatzmaß ist die Zeichenzahl. Gemessen
auf genau dieser Spalte: Absatzenden ≤ 0,93 der Medianlänge, Fließtext ≥ 0,98 —
Schwelle 0,95. Nur als Notbehelf: das Maß steuert allein die Gliederungsregel,
nicht die Absatzlogik insgesamt.

### Ausgabe

| Fall | Ausgabe |
|---|---|
| kurzer Markerabsatz ohne Satzschlusszeichen | echte Überschrift `##`…`######` |
| dito mit Punkt, aber fett gesetzt | ebenfalls Überschrift |
| Marker + Fließtext, Buchstabe/Klammer | `**a)** …` |
| Marker + Fließtext, Zahl | unverändert (Markdown rendert `1.` schon als Liste) |

Grade nach der üblichen Ordnung A. → `##`, I. → `###`, 1. → `####`, a) →
`#####`, aa)/(1) → `######`. `#` bleibt frei.

Der Punkt am Ende trennt Überschrift von Prosa: `cc) Diese Ansicht ist mit der
h.M. abzulehnen.` bleibt Absatz, `3. Anspruch aus § 816 I S. 2 BGB` wird
Überschrift. Fettschrift sticht den Punkt aus, weil Hemmer auch Überschriften
mit Punkt fett setzt.

### Drei Fallen, die die Messung gezeigt hat

1. **`ff.` ist keine Ebene, sondern „folgende".** 15 solcher Stellen im Bestand
   gegen 8 echte `f)`/`ff)`. Die Punktform von `f`/`ff` entfällt, die
   Klammerform bleibt. Ebenso `h. L.`, `d. h.`, `a. A.`: steht hinter dem
   Marker gleich die nächste Abkürzung, war es keine Gliederung.
2. **Fett heißt nicht Überschrift.** `5. Wertersatz, § 818 II BGB (Geld ist
   nicht` / `**mehr identifizierbar vorhanden)**` — die fette Zeile ist die
   Fortsetzung. Drei Vetos: volle Vorzeile im Blocksatz, Fortsetzungseinzug,
   Komma oder Trennstrich am Ende.
3. **Rückwärtssprung in y.** Beim Spalten- und Kachelwechsel springt der Text
   an den Kopf zurück. Ein negativer Abstand ist nie größer als `normal * 1.6`,
   der Wechsel blieb also unbemerkt — der Fußnotenblock der einen Spalte
   verschmolz mit dem Fließtext der nächsten.

### Fußnotennummer am Seitenfuß

Der Satz rückt die Nummer der Definition nach links aus; als eigene Zeile ist
sie danach eine bloße Zahl, die die Boilerplate-Regel als Seitenzahl wegwirft.
Der Definition fehlte anschließend die Nummer, und die Verweise blieben als
nackte Ziffer am Wort kleben (`abzulehnen.9`). Nummer und Text werden jetzt
verbunden, wenn die Zahl links unten steht und der Text auf derselben Höhe
beginnt. Die hochgestellten Verweiszeichen im Fließtext sind nicht betroffen:
die stehen am **rechten** Rand (gemessen x = 977 gegen x = 8…53).

Dazu: gleiche Fußnotennummer zweimal auf einer Seite hängt jetzt an, statt zu
überschreiben. Auf Doppelseiten stehen zwei Fußnotenblöcke nebeneinander — das
Überschreiben löschte den ersten Text ersatzlos.

### Kontrolle

1426 vektorielle Seiten, alt gegen neu:

- **3641 Überschriften** (H2: 254, H3: 1038, H4: 1288, H5: 705, H6: 356) und
  872 fett ausgezeichnete Marker
- Absätze 20041 → 19618 (−2,1 %); 432 neu getrennt, der Rest netto verschmolzen
- Zeichenfolge identisch bis auf **176 Seiten**, davon 172 mit **mehr** Text
  (die geretteten Fußnotennummern). Vier Seiten verlieren 1 Zeichen: zwei
  Klausurlösungen, deren Fußnotenblöcke schon vorher spaltenweise ineinander
  liefen
- Stichprobe von 30 Überschriften geprüft; die drei abgeschnittenen darin sind
  **Altbestand** — dieselben Absätze brachen vorher an derselben Stelle, sie
  fielen als Fließtext nur nicht auf

`BGB AT Fall 12` hat danach 25 Überschriften, 11 fett ausgezeichnete Marker und
7 Fußnotendefinitionen mit 10 Verweisen im Text. Die Ziffern 14–17
bleiben nackt: auf S. 6 und S. 7 steht im Original kein Fußnotenblock (im
Textlayer der PDF ebenfalls nicht) — ohne Definition wird aus einer Ziffer
kein `[^n]`.

### Werkzeug

`--zeilen-dump <datei.json>` schreibt die Zeilen samt Boxen je Seite. Ohne das
kostet jede Änderung an der Absatzlogik einen vollen OCR-Lauf (236 s für
`BGB AT Fall 12`).

---

## Nachtrag 2026-07-30 (12): falscher Längsschnitt auf Scanseiten

Rückmeldung an `Strafrecht AT VI` S. 3: der Text ist zerhackt, Zeilenhälften
stehen als eigene Absätze („Neben den aus dem Vorsatzdelikten bekannten hier-
wie beim unechten Unterlassungsdelikte Verhaltens zu denken."). Die Seite ist
einspaltig und wurde trotzdem senkrecht in der Mitte zerschnitten.

### Der Fehler in der Entscheidung

`layout_erkennen` fragte den Kantenanteil an einer **angenommenen** Stegposition
von 0,5 ab, wenn das Tintenprofil gar keinen Steg fand. Der Kantenanteil darf
eine Stegposition aber nur bestätigen, nie erfinden: einspaltige Seiten mit
breitem rechtem Rand erreichen dort 0,31–0,77, weil ihre Zeilen genau in dem
Band enden, das der Test abfragt. 125 Seiten des Bestandes wurden so an einer
Stelle zerschnitten, die im Bild nichts markiert.

### Warum das Profil den echten Steg verfehlte

Drei Ursachen, alle im Profil sichtbar:

1. **Referenz war der Median.** Bei `Verwaltungsprozessrecht` S. 54 steht der
   Satz in zwei Dritteln der Blattbreite; der Median beschreibt dann den leeren
   Rand, der Satzspiegel ragt als 6-faches heraus, und jedes Rauschen im Rand
   fällt unter die Schwelle. Jetzt das 60-%-Quantil.
2. **Kein Flankentest.** Ein Steg ist ein Tal *mit Tinte auf beiden Seiten*.
   Ohne diese Bedingung zählt der rechte Rand als Steg — ein Tal, das nie
   wiederkommt.
3. **Ein Pixel Rauschen zerteilte das Tal.** Auf `strafrecht-fall-02` S. 19
   (echter Zweispalter) lagen zwei Hälften 0,467–0,501 und 0,504–0,529
   nebeneinander, und jede sah die andere als schlechte Flanke. Nahe Täler
   werden jetzt verschmolzen (≤ 1 % der Blattbreite).

Dazu eine Mindestbreite von 1,5 %: auf schmutzigen Scans sinkt das Profil
vereinzelt für ein einziges Pixel ab — `Strafrecht AT VI` S. 3 hat drei solcher
Dips bei 0,60, 0,65 und 0,70.

### Schwellen aus 14 per Auge belegten Seiten

Rasterlauf über Quantil × Talschwelle × Flanke × Mindestbreite, geprüft gegen
7 sichere Zweispalter und 7 sichere Einspalter:

| | |
|---|---|
| Quantil | 60 |
| Tal | < 0,35 × Referenz |
| Flanke | ≥ 0,35 × Referenz auf **beiden** Seiten |
| Mindestbreite | 1,5 % der Blattbreite |
| Lückenschluss | 1 % der Blattbreite |

13 von 14 richtig. Der eine Fehler ist `Verwaltungsrecht AT Fall 8` S. 10 —
echter Zweispalter mit flachem Steg (Tal 0,40, linke Flanke 0,72), der jetzt
als einspaltig durchgeht.

### Warum die Schieflage gewollt ist

Die Kosten sind asymmetrisch. Ein **falscher** Schnitt zerlegt jede Zeile der
Seite in zwei Hälften — unlesbar, und ohne das Original nicht zu rekonstruieren.
Ein **versäumter** Schnitt schickt die Seite ganz durch das Modell, das
Spaltenlayout selbst versteht; die Reihenfolge kann leiden, der Text bleibt.

### Kontrolle

1496 Scanseiten: **132 wechseln von zweispaltig auf einspaltig**, keine in die
Gegenrichtung (vorher 1137 zweispaltig, jetzt 1005). Stichprobe von 6 zufällig
gezogenen Wechseln im Bild geprüft: 5 eindeutig einspaltig, 1 gemischtes Layout
(Textspalte oben, Anzeige unten) — dort ist der ganze Durchlauf ebenfalls
richtig.

---

## Nachtrag 2026-07-31 (13): Fehlerbericht abgearbeitet

Sieben gemeldete Befunde, davon zwei bereits durch Nachtrag 11/12 erledigt
(Lesereihenfolge `Strafrecht AT VI` S. 3; Trennstriche in den WuV-Zellen).
Die übrigen fünf, jeweils mit der Ursache:

### Kopf- und Fusszeile in Tabellenzellen (WuV)

`frage_antwort_raster` baute die Zellen aus den Rohzeilen — der Boilerplate-Test
läuft aber in `zusammenfuegen`, und das sieht die fertige Tabelle nur noch als
einen Block. `RA Dr. Michael Hein, M.A., LL.M. - 04/2026` stand damit mitten in
den Antworten. Jetzt wird vor der Rasterprüfung gefiltert: **0 statt 5** solcher
Zellen, die 33 Tabellen bleiben unverändert.

### Städteliste des Briefkopfs (BGB AT Fall 3)

Der Briefkopf trägt die Standorte fünfzeilig am rechten Blattrand. Die oberen
drei Zeilen liegen in der Kopfzone und flogen raus, die unteren beiden nicht
(gemessen y = 79 und 91 gegen `kopf` = 70). Einzeln greift auch die
Städte-Regel nicht, die zwei Ortsnamen in einer Zeile verlangt — nach dem
Kachelschnitt steht dort nur noch `Mainz - Man`.

Neue, streng verankerte Regel: Ortsname am **Zeilenanfang**, dahinter höchstens
ein angeschnittenes Wort. Trifft `Mainz - Man`, `Passau - Reg`, `Hamburg - H`;
trifft **nicht** `OLG München - Urteil vom …` oder `München - 5 U 123/20`.
Im gesamten vektoriellen Bestand **null** Treffer — die Regel wirkt nur dort,
wo das Problem sitzt.

### Fussnoten-Mapping

Drei unabhängige Ursachen:

1. **Feste x-Grenze.** `fussnotennummern_anbinden` verlangte x < 500. Auf
   zweispaltigen Seiten beginnt der rechte Fussnotenblock aber bei 523 — 151
   Nummern blieben unverbunden. Jetzt zählt der hängende Einzug: die Nummer
   beginnt links von ihrem Text. Das trennt sie weiterhin von den
   hochgestellten Verweiszeichen (x = 977 vor Text bei x = 98).
2. **Definition beginnt mit Klammer.** `4 (= Wiederbeschaffungswert abzüglich
   Restwert)` erfüllte das Anfangsmuster nicht und blieb im Text der
   vorangehenden Fussnote stecken; der Verweis fand keine Definition.
3. **Ziffer am Fettmarker.** `**Wiederbeschaffungsaufwand****4**` — die
   Zusammenführung benachbarter Fettläufe verlangte Leerraum dazwischen.

Ergebnis auf `BGB AT Fall 12`: 8 Definitionen, Verweise `[^1]`–`[^9]`, `[^12]`,
`[^13]`. Nackt bleiben **2 Ziffern** (11, 15) — zu ihnen steht im Original kein
Definitionstext.

### Seitenzahlen auf Scanseiten — die nachgeholte Messung

Gemessen an `Strafrecht AT VI`: die Seitenzahl liegt bei **y = 911…938**, die
Regel griff ab 920. Vier von zwölf blieben deshalb stehen. Schwelle jetzt 905.

Der Preis war zu prüfen, denn zwischen 905 und 920 stehen auch
Fussnotennummern. Nach der Reparatur von `fussnotennummern_anbinden` bleiben
dort im ganzen Bestand **54 nackte Zahlen — ausnahmslos Seitenzahlen**
(fortlaufend eine je Seite, konstante x-Position). In der Ausgabe von
`Strafrecht AT VI`: **0 statt 4**.

### Markdown nach Zeilenumbruch

- **Trennstrich vor fetter Fortsetzung.** `Berei-` / `**cherungsrecht, Rn.
  395)**` — der Trennstrich-Test verlangte einen Kleinbuchstaben als erstes
  Zeichen und sah stattdessen `*`. Die Fetterkennung arbeitet zeilenweise und
  setzt die Auszeichnung mitten ins Wort.
- **Ungerade Zahl von `**`.** Neuer Ausgleich am Absatzende — sonst färbt
  Obsidian den Rest des Absatzes, und der Fehler ist erst im Rendern sichtbar.
  Im Bestand jetzt **null** unbalancierte Absätze.
- **Überschrift über zwei Zeilen.** `**IV. Exkurs: … – V**` / `**ZR 67/22**`
  wurde getrennt, weil die 90-Zeichen-Grenze für Überschriften griff (die
  vollständige hat 94). Die Grenze auf 110 zu heben brächte 133 weitere
  Überschriften, darunter Inhaltsverzeichniszeilen mit Füllpunkten — verworfen.
  Stattdessen die Ausnahme „Absatz besteht ausschliesslich aus fetten Läufen":
  **57 lange Überschriften** kommen dazu, in der Stichprobe 10 von 12 echt.
- **Pfeile als LaTeX.** Ein Muster je Befehl statt einer Liste je Schreibweise;
  `$\Leftrightarrow$` war der letzte Rest im Bestand.

### Kontrolle

1426 vektorielle Seiten gegen den Stand vor dieser Sitzung: 254 Seiten mit
abweichender Zeichenfolge, davon **251 mit mehr Text**. Drei verlieren 1–2
Zeichen, alle in denselben spaltenweise verschränkten Fussnotenblöcken zweier
Klausurlösungen, die schon vorher ineinanderliefen.

### Offen

`Strafrecht AT VI` S. 8 (Garanten-Diagramm) wird **nicht** als Diagrammseite
erkannt — es ist kein Bild eingebettet, und der linearisierte Text verliert die
räumliche Zuordnung. Behelf bis auf Weiteres: `--diagramm-seiten 8`.

---

## Nachtrag 2026-08-05 (14): Benchmark des OCR-Pfades

`bench_ocr.py`. Vektorielle Seiten tragen ihren Text exakt im PDF — dieselbe
Seite läuft zweimal durch dieselbe Pipeline: einmal über den Textlayer
(= Wahrheit), einmal mit `--nur-ocr` erzwungen durchs Modell. Gemessen wird
damit der **ganze** OCR-Pfad einschließlich Kachelung, Spaltenerkennung und
Zusammenbau; ein Vergleich gegen rohen PDF-Text hätte genau das ausgeblendet.

40 Seiten aus 40 verschiedenen Dateien, 1500–6000 Zeichen, keine Diagramme,
in einem Sammel-PDF (beide Läufe sehen damit dieselben laufenden Kopfzeilen).
17 401 Wörter, 225 Normzitate, 21 min auf dem M1 Air.

### Drei Maße, weil sie verschiedene Entscheidungen tragen

| | |
|---|---|
| Wortgenauigkeit | Multimengen-Vergleich, reihenfolgeunabhängig — der Anteil, den ein Reparaturlauf angehen könnte |
| Reihenfolge | Sequenzähnlichkeit derselben Wörter — fällt sie ab, ist es Layout, und dagegen hilft kein Sprachmodell |
| Zitattreue | Anteil der Normzitate, die unverändert wiederkommen — Messlatte für jeden späteren Eingriff |

Das Zitatmuster verlangt beim Gesetzesnamen **zwei Großbuchstaben** (BGB, StGB,
SPolG). Ohne das zog es das nächste beliebige Wort mit hinein (`§ 12 Eser`), und
jede Abweichung dort zählte fälschlich als verlorenes Zitat.

### Ergebnis

| | alle 40 | ohne die 6 defekten |
|---|---|---|
| Wortgenauigkeit | 93,3 % | **98,5 %** |
| Zitattreue | 87,6 % | **93,3 %** |
| Reihenfolge (Median) | 97,4 % | 97,8 % |

Median-Seite: 99,1 % Wortgenauigkeit, 100 % Zitattreue. 35 von 40 Seiten liegen
über 95 %.

### Der eigentliche Befund: entgleiste Generierung

Die Aggregatzahlen werden von **6 Seiten (15 %)** getragen, deren Ausgabelänge
grob falsch ist — und zwar nicht durch Lesefehler, sondern durch **Schleifen und
Abbrüche des Modells**:

| Seite | Länge zur Wahrheit | häufigstes 5-Gramm |
|---|---|---|
| `2131_Lösung` S. 4 | 347 % | `V. V. V. V. V.` — **1920×** |
| `Unirep_FK_SR_LH_18_02` S. 14 | 658 % | `Haft, BT1, S. 58; Jescheck/Weigend,` — 106× |
| `Klausur_2140_Lösung` S. 6 | 406 % | `Vgl. die Nachweise in BGHZ` — 64× |
| `UNIREP_KK_ZR_LH_07_11` S. 8 | 352 % | aufsteigender Zähler `(1982) (1983) …` |
| `Klausur_2136` S. 2 | 24 % | Abbruch |
| `2143_SV` S. 2 | 74 % | Abbruch |

Auf den 34 übrigen Seiten verliert der Pfad **12 von 179 Zitaten**, davon 8 auf
einer einzigen Seite mit gestörter Lesereihenfolge (`Klausur_2137` S. 7,
Reihenfolge 47,5 %). Ohne die bleiben **4 verlorene Zitate**.

### Was daraus für den LLM-Reparaturlauf folgt

Er zielt am Problem vorbei.

- Auf den 85 % funktionierenden Seiten steht der Pfad bei **99 % Wortgenauigkeit**.
  Was ein Sprachmodell dort noch holt, ist Politur — gegen das Risiko, ein
  korrektes Normzitat zu „verbessern".
- Auf den 15 % defekten Seiten **kann** es nicht helfen: der Inhalt ist nicht
  da (Abbruch) oder durch eine Schleife ersetzt. Es müsste erfinden.

Der Hebel liegt lokal und ist billig: **Entgleisungen erkennen und die Seite neu
rechnen.** Zwei Signale, beide ohne Modell:

1. Ausgabelänge gegen die Zeichenzahl des vorhandenen Textlayers — die Pipeline
   kennt sie bereits und druckt sie je Seite.
2. Wiederholte n-Gramme in der Ausgabe — bei allen vier Schleifen eindeutig
   (1920×, 106×, 64×).

Erst danach lohnt die Frage nach einem Reparaturlauf, und dann gegen diese
Basiswerte gemessen.

---

## Nachtrag 2026-08-05 (15): Entgleisungen abgefangen, Spaltensteg repariert

Umsetzung der drei Punkte aus Nachtrag 14. Alle Zahlen unten sind gemessen,
nicht geschätzt; die Testskripte liegen als `regress_steg.py`,
`regress_randlabel.py` und `bench_defekt.py` daneben.

### 1. Entgleiste Generierung: erkennen, neu rechnen, kürzen

Drei Bausteine in `pdf2md.py`, alle ohne zweites Modell:

**`entgleist(text, erwartet, geeicht)`** — zwei Signale. `schleifenlaenge()`
zählt das häufigste Wort-5-Gramm, **ziffernblind** (`\d+` → `#`). Ohne die
Ziffernblindheit entgeht die häufigste Bauform überhaupt: `ZR_LH_07_11` S. 8
lieferte `(1982) (1983) (1984) …` über 2000 Zeichen, wörtlich gezählt ist dort
jedes 5-Gramm einmalig — der Zähler ist eine Schleife, die sich als Fortschritt
tarnt. Ziffernblind kommt dasselbe 5-Gramm 275-mal. Gegenprobe über alle 40
Seiten: **keine zweite Seite kommt über 6**, die entgleisten auf 64, 106, 275
und 1920. Die Schwelle 8 liegt mitten in einer sehr breiten Lücke. Das zweite
Signal ist die Ausgabelänge gegen eine Erwartung.

Die Erwartung stammt aus der **Tintenmenge der Kachel**, nicht aus einer
Aufteilung der Seitenerwartung — Kacheln tragen unterschiedlich viel Text. Der
Umrechnungsfaktor kommt aus dem Textlayer derselben Seite, wenn es einen gibt
(dann ist er exakt), sonst aus dem Korpusmittel von 18,8 Zeichen je 1000
Tintenpixel bei 150 dpi. Weil diese beiden Fälle sehr verschieden genau sind,
gibt es zwei Korridore: `(0,80 – 2,2)` geeicht, `(0,45 – 2,6)` grob. Der grobe
muss die eigene Streuung des Korpusmittels (0,56–1,58) enthalten, sonst schlägt
er auf jeder zweiten Scanseite an.

Am Bestand geprüft, Seitenebene, gegen die 40 Benchmarkseiten:
**6 von 6 entgleisten Seiten erkannt, 0 Fehlalarme auf den 34 gesunden.**

**`kachel_zeilen()`** — bei Verdacht wird die Kachel waagerecht halbiert und
neu gerechnet, die Teilkoordinaten werden zurück ins Elternbild gerechnet.
Welche Fassung gewinnt, entscheidet `_guete()`: Schleife ist ein harter Malus,
sonst zählt der Abstand zur Erwartung. Damit kann der Neuversuch nichts
verschlimmern — liefert er weniger, wird er verworfen. Genau das ist bei
`Klausur_2136` S. 2 passiert (Neuversuch 26649 Z., verworfen).

**`schleife_kuerzen()`** — bleibt eine Schleife nach dem Neuversuch stehen, ist
die Seite nicht zu retten, aber sie muss lesbar bleiben. Wiederholungen werden
auf zwei Vorkommen gekürzt, innerhalb der Zeile und über Zeilen hinweg.
Absichtlich zwei und nicht eins: die Stelle soll im Text sichtbar bleiben.
Stilles Glätten wäre derselbe Fehler wie stilles Löschen.

Der Zähler braucht auch hier einen eigenen, ziffernblinden Durchgang — und der
läuft mit einer **viel** höheren Schwelle (`ZAEHLER_AB = 20` statt 3), weil
ziffernblind auch `§§ 823, 826, 831, 840` wie eine Wiederholung aussieht. Eine
Normenkette von vier Paragrafen soll keine werden; ein Zähler läuft in die
Hunderte, eine Normenkette nicht über ein Dutzend. Stehen bleiben dabei die
ersten zwei **echten** Vorkommen (`(1982) (1983)`), nicht zwei Kopien des
ersten — die erfundene Spur wäre schlechter als gar keine.

Beide Wege haben Gegenproben in `test_schleife.py`: Fließtext, Fußnotenblock
und Normenkette müssen unverändert durchlaufen.

### 2. Token-Budget aus der Tintenmenge

Beim Messen fiel auf, dass die entgleisten Seiten auch die teuersten sind: eine
Schleife hört von selbst nicht auf, sie läuft bis zum festen Deckel von 8192
Token — gemessen ~8 min für **eine** Kachel auf dem M1. Eine volle A4-Seite
Gutachten braucht aber nur rund 1700 Token.

`_tokenbudget()` leitet den Deckel jetzt aus derselben Tintenschätzung ab
(Zeichen ÷ 2,2 × 1,8 Reserve, gedeckelt auf 1024–8192). Ist er doch zu knapp,
sieht `entgleist` einen Abbruch und die Kachel wird feiner geschnitten neu
gerechnet — der Fehler heilt sich also selbst, während ein zu hohes Budget nur
Zeit verbrennt.

**Ein Nebeneffekt, der Arbeit gemacht hat:** das Budget schneidet eine Schleife
mitten im Lauf ab, und damit verschwindet auch das Längensignal. `ZR_LH_07_11`
S. 8 lief vorher bis 8249 Zeichen (341 % der Erwartung → sicher erkannt), mit
Budget endet derselbe Zähler bei 2033 Zeichen — 84 % der Erwartung, also mitten
im Normalbereich. Das Budget spart Zeit und macht den Längendetektor an genau
der Stelle blind, an der er vorher zog. Deshalb ist die ziffernblinde
5-Gramm-Zählung nicht Kür, sondern die Bedingung dafür, dass das Budget
überhaupt gefahrlos gesetzt werden darf.

### 3. Die sechs kaputten Seiten, vorher/nachher

`bench_defekt.py`, Wahrheit aus dem Textlayer wie im großen Benchmark:

| Seite | Wort | Zitate | Zeichen |
|---|---|---|---|
| `2131_Lösung` S. 4 | 62,1 % → **88,3 %** | 43 % → 64 % | 11362 → 13151 |
| `2143_SV` S. 2 (Abbruch) | 72,2 % → **98,9 %** | 67 % → 67 % | 2159 → 3065 |
| `ZR_LH_07_11` S. 8 (Zähler) | 0,9 % → **90,3 %** | 0 % → **100 %** | 8249 → 2276 |
| `FK_SR` S. 14 | 99,0 % → 100 % | 100 % → 100 % | 12608 → **2151** |
| `Klausur_2136` S. 2 | 23,2 % → 23,2 % | — | unverändert |
| `2140_Lösung` S. 6 | 92,3 % → 92,4 % | 100 % → 100 % | 14395 → **4438** |

**63,1 % → 85,0 % Wortgenauigkeit, 65,2 % → 87,0 % Zitattreue.** Fünf von sechs
repariert. `Klausur_2136` S. 2 bleibt offen — dort liefert auch der Neuversuch
keinen brauchbaren Lauf.

### 4. Spaltensteg: jede Lücke prüfen, nicht nur die größte

Der Befund aus Nachtrag 14, dass `Klausur_2137` S. 7 die Lesereihenfolge
verliert (47,5 %, acht der zwölf verlorenen Zitate auf dieser einen Seite),
hatte eine Ursache im **Textlayer-Pfad**, nicht im OCR. `_steg()` nahm die
größte Lücke im x-Start-Histogramm als Kandidaten. Gemessen auf dieser Seite:

| Position | Lücke | Anteil | Kreuzer |
|---|---|---|---|
| 505 (echter Steg) | 103 | 0,49 | **1** |
| 817 (gewählt) | 122 | 0,01 | **49** |

Ein halbes Dutzend eingerückter Einzelzeilen zwischen den Spalten zerlegt den
echten Steg in kleine Sprünge, während am rechten Rand eine breitere Lücke ohne
jede Bedeutung stehenbleibt. `_steg()` bewertet jetzt **alle** Lücken und
rangiert nach wenigen Kreuzern zuerst, Breite danach — der Kreuzer ist das
stärkere Signal, denn eine breite Lücke, durch die Zeilen laufen, ist kein Steg.

Regression über alle 1426 vektoriellen Seiten (`regress_steg.py`):

| | |
|---|---|
| unverändert | 1361 |
| nur umsortiert | 11 |
| **Spalten korrekt, Trennstriche aufgelöst** | **50** |
| Zeichenverlust | 4 Seiten (−2, −2, −1, −1) |

Die vier Verluste sind einzelne Ziffern in Fußnotenblöcken, die vorher ohnehin
verschränkt waren; auf `2131_Lösung` S. 7 gewinnt die neue Fassung dafür die
Fußnoten 30–32 zurück, die vorher komplett im Fließtext verschwanden.

> **Zur Messmethode:** der Wortvergleich täuscht hier. Sind die Spalten richtig
> getrennt, werden die Trennstriche aufgelöst — „Allge" + „meininteresses"
> verschwinden zugunsten von „Allgemeininteresses". Wortweise sieht das nach
> zwei verlorenen und einem gewonnenen Wort aus, obwohl kein Buchstabe fehlt.
> Gemessen wird deshalb auf **Zeichenebene**, und dort muss auch die
> Markdown-Auszeichnung heraus: ein geänderter Überschriftgrad sah im ersten
> Lauf nach „6 Zeichen verloren" aus, es waren `#`.

### 5. Randmarken vor ihren Block

Hemmer setzt „Beispiel:", „Anmerkung:" & Co. in den linken Rand, senkrecht
**mittig** zu dem Block, den sie beschriften. Nach y sortiert landet die Marke
damit mitten im Satz — im Bestand: „stieß dabei aus Unachtsamkeit einen
**Beispiel:** Blumentopf herunter".

`randlabel_vorziehen()` erkennt sie am hängenden Einzug gegen die **lokale**
Nachbarschaft (Spalten haben je eigene Einzüge) und läuft rückwärts bis zum
Blockanfang; an einer Absatzlücke, einem Gliederungsmarker oder einer weiteren
Randzeile ist Schluss.

Regression: 2 Seiten geändert, **0 Zeichenverlust**. Beide Änderungen sind
Verbesserungen — `**Beachte:**` stand vorher hinter dem Absatz, den es
beschriftet.

> **Zum Testrahmen:** der erste Anlauf baute alle 1426 Seiten zweimal komplett
> neu auf und brauchte 25 min — für eine Regel, die im ganzen Bestand
> 39 Zeilen anfasst. Der Aufwand steckte in PyMuPDFs Tabellensuche
> (~0,5 s je Seite und Aufbau), die mit der Frage nichts zu tun hat. Mit
> Vorfilter direkt auf `get_text("text")`: **3:25 min.**

#### Der zweite Fall derselben Marke: sie ist keine Überschrift

Die Gegenprobe auf einer echten Scanseite hat einen zweiten Weg gezeigt, auf dem
dieselbe Marke Schaden anrichtet. Auf `Strafrecht AT VI` S. 3 steht „Beispiel:"
**nicht** im Rand (gemessen: x0 = 166 wie der Rumpf), sondern als Vorspann
derselben Zeile — das Modell gibt es trotzdem als eigene Zeile aus.
`randlabel_vorziehen` schweigt dazu zu Recht. Dafür griff die
Überschriften-Heuristik: kurz, vollständig fett, also Überschrift, also beginnt
danach zwingend ein neuer Absatz. Ergebnis war ein Absatz `**Beispiel:**` und
ein zweiter, der mitten im Satz anfängt — der Satz war zerrissen, nur anders als
vorher.

`ist_ueberschrift()` nimmt die reine Randmarke jetzt aus. Eine echte Überschrift
(`**A. Grundsätzliches zum Unterlassen**`) trennt unverändert.

Regression über alle 1426 vektoriellen Seiten (`regress_randmarke.py`):

| | |
|---|---|
| unverändert | 1403 |
| Absätze zusammengezogen | **23** |
| Zeichen verloren | **0** |

Alle 23 sind Verbesserungen desselben Musters — `**Ergebnis:**` / `**Anmerkung:**`
/ `**Hinweis:**` läuft jetzt in seinen Satz ein statt darüber zu stehen. Auf die
40 Benchmarkseiten wirkt sich die Regel nicht aus: dort kommt keine
alleinstehende Marke vor (in keiner der beiden Darstellungen geprüft), die
Messwerte unten sind davon also unberührt.

### 6. Kachelüberlappung — und der Fehler, den sie zuerst verursacht hat

Kacheln überlappen um `OVERLAP`, damit der Schnitt keine Zeile zerreißt; der
Preis ist ein doppelt erkanntes Überlappungsband. Bei zwei Kacheln ist das eine
Zeile, bei vier sind es drei — die Sache wird also genau dann wichtig, wenn eine
entgleiste Seite feiner gekachelt neu gerechnet wird.

Die erste Fassung verglich **zeilenweise** und war falsch. `parse_zeilen` fasst
zu Absätzen zusammen; der erste Absatz der unteren Kachel *beginnt* zwar mit dem
Überlappungsband, *trägt* aber den ganzen Rest der Seite mit sich. Er galt als
Dublette und flog vollständig heraus. Auf `UNIREP_KK_ZR_LH_30_01` S. 9 hat das
ein Drittel der Seite entfernt — **98,6 % → 58,0 % Wortgenauigkeit**, ohne jede
Meldung. Zwei weitere gesunde Seiten verloren 6 Punkte auf demselben Weg.

Aufgefallen ist es nur, weil der 40-Seiten-Lauf die gesunden Seiten getrennt
ausweist. Auf die Gesamtzahl geschlagen wäre es unsichtbar geblieben: die
reparierten Seiten haben mehr gewonnen als diese drei verloren.

`ueberlappung_kuerzen()` schneidet jetzt **wortweise**: gesucht wird das längste
Wortstück, das zugleich Ende des Vorhandenen und Anfang des Neuen ist, entfernt
wird nur dieses Stück. Findet sich keins — die beiden Kacheln lesen dieselbe
Zeile selten wortgleich —, bleibt alles stehen. Das ist die bewusste Richtung
des Fehlers: **eine sichtbare Dopplung ist besser als ein unsichtbarer
Verlust.** Ein Mindestmaß von 6 Wörtern und 30 Zeichen hält kurze
Gliederungsmarker heraus, „aa)" steht auf einer Seite zu Recht mehrfach.

Gegenprobe einzeln nachgemessen, nachdem die Nahtlogik korrigiert war:

| Seite | vorher | erste Fassung | korrigiert |
|---|---|---|---|
| `ZR_LH_30_01` S. 9 | 98,6 % | 58,0 % | **98,6 %** |
| `klausur-erbe` S. 5 | 97,7 % | 91,6 % | **97,3 %** |
| `OER_LH_05_12` S. 9 | 98,8 % | 92,8 % | **98,8 %** |

Dazu `test_naht.py` mit dem Fall, der die Seite gekostet hat, und der
Gegenprobe, dass eine im Band abweichend gelesene Zeile lieber doppelt stehen
bleibt als halb zu verschwinden.

### 7. Gesamtergebnis: derselbe Benchmark, vorher und nachher

Dieselben 40 Seiten, dieselbe Wahrheit aus dem Textlayer, einmal mit dem Stand
von Nachtrag 14 und einmal mit dem hier beschriebenen. Gewichtet nach Wörtern
bzw. Zitaten — eine 30-Wort-Seite soll nicht so schwer wiegen wie eine mit 800.

| | Wortgenauigkeit | Zitattreue | Reihenfolge |
|---|---|---|---|
| **alle 40 Seiten** | 93,3 % → **98,5 %** | 87,6 % → **92,4 %** | 84,7 % → **93,7 %** |
| davon vorher entgleist (6) | 64,8 % → **96,5 %** | 65,2 % → **87,0 %** | 32,7 % → **78,5 %** |
| davon vorher gesund (34) | 98,5 % → **98,8 %** | 93,3 % → **93,9 %** | 94,2 % → **96,5 %** |

Nicht wiedergegebene Normzitate: **32 → 17**. Keine einzige Seite ist
zurückgegangen. Die sechs entgleisten im Einzelnen:

| Seite | Wort | Zitate |
|---|---|---|
| `ZR_LH_07_11` S. 8 (Zähler) | 0,9 % → **100 %** | 0 % → **100 %** |
| `Klausur_2136` S. 2 | 23,2 % → **99,3 %** | — |
| `2143_SV` S. 2 (Abbruch) | 72,2 % → **98,9 %** | 67 % → 67 % |
| `2131_Lösung` S. 4 | 62,1 % → **88,3 %** | 43 % → 64 % |
| `FK_SR` S. 14 | 99,0 % → **100 %** | 100 % → 100 % |
| `2140_Lösung` S. 6 | 92,3 % → 92,4 % | 100 % → 100 % |

Dazu die Lesereihenfolge auf `Klausur_2137` S. 7 (Punkt 4): 88,3 % → **96,1 %**.

> **Die getrennte Ausweisung ist nicht Kosmetik.** Der erste Lauf mit dem neuen
> Stand kam auf 95,0 % gesamt und sah damit nach einem Erfolg aus. Getrennt
> gerechnet zeigte dieselbe Messung, dass die gesunden Seiten von 98,5 % auf
> 96,9 % **gefallen** waren — die Naht-Regression aus Punkt 6. Über alles
> gemittelt war der Verlust unsichtbar, weil die reparierten Seiten mehr
> gewonnen hatten. Eine Kennzahl, die Reparatur und Regression zu einer Zahl
> verrechnet, verbirgt genau den Fehler, den man sucht.

Die sechs Seiten sind damit nicht mehr die schwächsten. Was jetzt oben steht,
ist gewöhnliche OCR-Ungenauigkeit: `2131_Lösung` S. 4 mit 88,3 % (und einer
Reihenfolge von 49,7 % — eine mehrspaltige Seite, die noch nicht sauber
getrennt wird), danach beginnt das Feld bei 95,7 %.

### Was 8 GB RAM bedeuten

Der erste Versuch, den vollen Benchmark neben einer Bestandsregression laufen zu
lassen, endete mit SIGKILL für beide Prozesse. Das 4-bit-Modell belegt ~4 GB,
PyMuPDF über 1426 Seiten den Rest. **OCR-Läufe auf dieser Maschine laufen
allein.**

### Was offen bleibt

**Diagrammseiten ohne Bild-Fallback** — Punkt 3 aus Nachtrag 14 ist *nicht*
umgesetzt. `ist_diagramm()` ist unverändert. Das war eine Entscheidung, keine
Auslassung: die Erkennung ist auf handgeprüften Seiten kalibriert, und ein
Eingriff ohne eigene Messreihe hätte nur Wahrscheinlichkeiten verschoben —
gewonnene Diagrammseiten gegen verlorene Textseiten, ohne zu wissen, wie das
Verhältnis steht. Der Ausweg bleibt `--diagramm-seiten 8` für
`Strafrecht AT VI` S. 8.

**`Klausur_2136` S. 2 im Einzellauf** — im vollen Lauf jetzt bei 99,3 %, im
Sechs-Seiten-Lauf von `bench_defekt.py` blieb dieselbe Seite bei 23,2 %, weil
`_guete` den Neuversuch (26649 Z. Schleife) verwarf. Der Unterschied liegt am
Codestand zwischen beiden Läufen; die Zahlen in Abschnitt 3 stammen aus dem
älteren und werden von der Tabelle oben abgelöst.

## Nachtrag 2026-08-17 (16): Klärung der 140 Scanseiten mit unter 50 Zeichen

Im frühen Nebenbefund (Abschnitt oben) standen **140 Scanseiten mit unter 50 Zeichen**
im Textlayer als ungeklärte Zahl im Raum — mit dem Verdacht, dass Stufe 1 Seiten
übergangen haben könnte oder Inhalt verloren ging.

Die systematische Untersuchung aller 140 Seiten (aus dem damaligen `pages.json`-Stand
von 2.922 Seiten Gesamtbestand, 1.496 Scanseiten) zeigt: **alle 140 Seiten hatten exakt
0 Zeichen**, und keine einzige davon ist ein unerkannter Verlust im aktiven Studienbestand.

### Aufschlüsselung der 140 Seiten

| Kategorie / Pfad | Seiten | Dateien | Ursache & Status |
|---|---|---|---|
| `raw/assets/_archive/` | **68** | 5 | Unbearbeitete Original-Scans im Archivordner (`schuldrecht-at-fall-13-14-original-scan.pdf` (9 S.), `schuldrecht-at-fall-19-20-original-scan.pdf` (15 S.), `schuldrecht-at-fall-22-original-scan.pdf` (9 S.), `schuldrecht-at-fall-6-7-original-scan.pdf` (12 S.), `strafrecht-at-v-irrtuemer-ii-original-scan.pdf` (23 S.)). Alle 5 Dateien liegen im aktiven Vault vollständig mit OCR-Textlayer (28.000–58.000 Zeichen pro Datei) vor. |
| `raw/assets/repair-stage/` | **47** | 3 | Rohe Eingangs-PDFs im Reparatur-Zwischenordner (`fall-19-20.pdf` (15 S.), `fall-22.pdf` (9 S.), `strafrecht-at-v.pdf` (23 S.)). Die fertig gerechneten `-ocr.pdf`-Fassungen liegen direkt daneben mit vollständigem Textlayer. |
| `raw/StR/Strafrecht-BT/` | **24** | 1 | `strafrecht-bt-diebstahl-skript-1.pdf`: War zum Zeitpunkt der Ersterfassung ein Rohscan ohne Textlayer. Wurde am 2026-08-09 per Mistral-OCR (Stufe 2) vollständig nach Markdown (`strafrecht-bt-diebstahl-skript-1.md`, 56 KB Text, 1.028 Zeilen) überführt und das PDF nach `Pdfs_Alt/` archiviert. |
| `raw/ZR/Schuldrecht-AT/` | **1** | 1 | `Skizze-2134.pdf`: Eine 1-seitige handschriftliche Prüfungsskizze/Diagramm. Tesseract lieferte 0 Zeichen (reine Handschrift); Apple OCR (Vision) erkennt darauf 38 Textzeilen. |
| **Summe** | **140** | **10** | **Vollständig aufgeklärt** |

### Befund für den aktiven Bestand

Im aktiven Studienbestand (außerhalb von `raw/assets/` Archiv und Reparatur-Staging) gibt es **keine unvollständig oder fehlerhaft ausgelassenen Textseiten**.

Die einzigen verbleibenden Seiten mit unter 50 Zeichen im aktiven Bestand sind:
1. **Titel-, Trenn- und Schlussfolien** in Vorlesungs- und Klausurfolien (z. B. `VERTIEFUNGSTEIL 🤓`, `KLVK Zivilrecht RA Dr. Issa`, `Schlaft gut und schönes Wochenende!`, `IHR HABT ES GESCHAFFT`).
2. Die handschriftliche Prüfungsskizze `Skizze-2134.pdf`.

Damit ist vor dem Stapellauf (#21) gesichert: Die Zahl von 140 Seiten war ein Erfassungsartefakt unbereinigter Rohdateien in `_archive` und `repair-stage`, kein Pipeline-Ausfall.

---

## Nachtrag 2026-08-17 (17): Benchmark-Neumessung gegen den gemergten `main` (`ddf69e9`)

Neumessung aller 40 Seiten gegen den Textlayer (`bench/bench_ocr.py`, PaddleOCR-VL-1.5-4bit) nach Abschluss der Refactorings (Modulaufteilung Issue #8, Preflight-Check #24, geordneter Abbruch #25, Marker-Herkunft #10 und Übersetzung nach Englisch #41). Gemessen gegen Commit `ddf69e9`.

### 1. Gesamtergebnis: Vergleich gegen Stand `038689b`

40 Seiten aus 40 Dateien, 17 234 Wörter, 224 Normzitate:

| | 038689b (pdf2md/entgleisungsschutz) | **ddf69e9 (main)** |
|---|---|---|
| **Wortgenauigkeit gesamt** | 98,5 % | **98,2 %** |
| **Zitattreue gesamt** | 92,4 % | **92,0 %** |
| **Reihenfolge (Median)** | 93,7 % | **98,1 %** |

Nicht wiedergegebene Normzitate: **18 in 12 Formen** (Stand 038689b: 17 in 12 Formen).

### 2. Abweichungen im Detail

Der minimale Unterschied in Wortgenauigkeit (−0,3 %) und Zitattreue (−0,4 %) geht im Wesentlichen auf eine annotierte Scanseite zurück:

- **`Klausur_2143_korrigiert.pdf` S. 9**: 99,4 % → **83,3 %** Wortgenauigkeit, Reihenfolge 74,0 % → **31,6 %**, Zitattreue 100 % → **60,0 %** (3 von 5 Zitaten). Die Seite enthält handschriftliche Korrekturanmerkungen des Korrektors am Rand und im Fließtext. Das Vision-Modell transkribiert diese handschriftlichen Randbemerkungen („*Sie müssen an dieser Stelle strukturierter als auch dogmatischer vorgehen...*"), die im maschinengeschriebenen PDF-Textlayer nicht vorkommen. Zudem fehlen im PDF-Textlayer die Wortzwischenräume („*DieIdentitätsfeststellungmüssteverhältnismäßigsein*").
- **`UNIREP_KK_SR_SV_12_12_2025.pdf` S. 3**: 98,6 % → **95,6 %** (keine Normzitate auf der Seite).
- **`klausur-erbe-auf-umwegen.pdf` S. 5**: 97,3 % → **97,0 %** Wortgenauigkeit, Zitattreue **85,7 % → 100,0 %** (alle Zitate wiedergefunden).
- **37 der 40 Seiten** sind identisch oder liegen innerhalb von ±0,2 % des Vorstands.

### 3. Schwächste zehn Seiten auf `ddf69e9`

| Datei | S. | Wort | Reihe | Zitat |
|---|---|---|---|---|
| `Klausur_2143_korrigiert.pdf` | 9 | 83,3 % | 31,6 % | 60 % |
| `2131_Lösung_OeffentlichesRecht_Hessen.pdf` | 4 | 88,2 % | 49,8 % | 64 % |
| `UNIREP_KK_SR_SV_12_12_2025.pdf` | 3 | 95,6 % | 90,7 % | — |
| `2147_SV_OeffentlichesRecht_Hessen.pdf` | 2 | 95,7 % | 97,5 % | 100 % |
| `Klausur_2137_Strafrecht_Loesung.pdf` | 7 | 96,1 % | 96,8 % | 61 % |
| `grundrechtstraegerschaft-juristische-personen.pdf` | 4 | 96,2 % | 95,4 % | 100 % |
| `klausur-erbe-auf-umwegen.pdf` | 5 | 97,0 % | 76,9 % | 100 % |
| `UNIREP_KK_OER_SV_05_12_2025.pdf` | 3 | 97,7 % | 95,5 % | — |
| `Klausur_2146_Zivilrecht.pdf` | 2 | 98,1 % | 98,2 % | 100 % |
| `Klausur_2130_Zivilrecht_Loesung.pdf` | 8 | 98,5 % | 98,2 % | 100 % |

Normzitate, die der OCR-Pfad auf `ddf69e9` nicht wiedergibt: 18 in 12 Formen (`§ 244 I Nr. 3 StGB` 3×, `Art. 3` 2×, `§ 123 I StGB` 2×, `§ 243 I S. 2 Nr. 1 StGB` 2×, `§ 11 II SPolG` 2×, `Art. 20` 1×, `§ 13 I` 1×, `§ 39 I` 1×, `§ 48 HVwVfG` 1×, `§ 48 I HVwVfG` 1×, `§ 370 AO` 1×, `Art. 21 I` 1×).

## Nachtrag 2026-09-15 (18): PP-OCRv5 über ONNX Runtime (RapidOCR) — Laufzeit-Spike für #62

Schritt 1 aus `docs/paddle-textlayer.md`: Kann PaddleOCR auf dem Zielrechner (Apple M1, 8 GB, macOS 26.2) als Stage-1-Engine laufen? Gemessen gegen Repo-Stand `e18691c`.

### Warum nicht PaddlePaddle

PaddleOCR 3.x mit `paddlepaddle` auf der CPU hat die PP-OCRv5-Modelle geladen (`PP-OCRv5_server_det`, `latin_PP-OCRv5_mobile_rec`, dazu `UVDoc` und zwei `PP-LCNet`-Orientierungsmodelle) und ist danach mit **SIGSEGV in `libpaddle.so`** abgestürzt (Absturzbericht: Paddles Thread-Pool, `ThreadPoolTempl::WorkerLoop`; Python 3.12.4). Schon Pfad A des ersten Benchmarks war mit PaddlePaddle auf der CPU unbrauchbar (9.226 s pro Seite, durchgehend im Swap). Das Abbruchkriterium „no usable package“ gilt für `paddlepaddle` damit als erfüllt.

Der Spike läuft deshalb auf **denselben PP-OCRv5-Modellen im ONNX-Format über ONNX Runtime** (RapidOCR). `paddlepaddle` und `paddleocr` werden nicht installiert.

### Aufbau

```bash
python3.12 -m venv <tmp>/venv
<tmp>/venv/bin/pip install "rapidocr==3.9.2" "onnxruntime==1.26.0"
```

31 s Installation, 303 MB venv. RapidOCR zieht `opencv-python 5.0.0.93`, `numpy 2.5.3`, `shapely 2.1.2`, `pyclipper 1.4.0`, `omegaconf 2.3.1` u. a. nach. ONNX Runtime bietet `CoreMLExecutionProvider` und `CPUExecutionProvider`; gemessen wurde nur die CPU.

Modelle (von RapidOCR beim ersten Start aus seinem ModelScope-Repo `RapidAI/RapidOCR`, Tag `v3.9.2`, geladen; Download und Initialisierung zusammen 14,1 s):

| Datei | Größe | SHA-256 |
|---|---:|---|
| `ch_PP-OCRv5_det_mobile.onnx` | 4,8 MB | `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae` |
| `ch_PP-OCRv5_det_server.onnx` | 88,1 MB | `0f8846b1d4bba223a2a2f9d9b44022fbc22cc019051a602b41a7fda9667e4cad` |
| `latin_PP-OCRv5_rec_mobile.onnx` | 7,9 MB | `b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a` |
| `ch_ppocr_mobile_v2.0_cls_mobile.onnx` | 0,6 MB | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` |

Das Detektionsmodell heißt bei RapidOCR `ch_…`, ist aber das eine mehrsprachige PP-OCRv5-Detektionsmodell. Deutsch erkennt das lateinische Erkennungsmodell; einen eigenen `de`-Schalter gibt es nicht. Cache-Pfad: `Global.model_root_dir` (im Spike ein eigenes `models/`).

Messskript: `bench/archive/spike_rapidocr.py` (ein Prozess je Konfiguration, damit Peak-RSS eindeutig zuordenbar ist).

### Testseiten

Alle als PNG in A4-Breite 2480 px (300 dpi):

| Seite | Quelle | Was sie prüft |
|---|---|---|
| 01-zweispalter-handschrift | Benchmark-Set | Zweispalter, Kleindruck, Fußnoten, Marginalie, leichte Schräglage |
| 02-zweispalter-dicht | Benchmark-Set | Zweispalter dicht, Gliederung, Zitatblöcke |
| 07-zweispalter-vpr-s11 | `raw/OeR/Verwaltungsrecht-AT/Verwaltungsprozessrecht.pdf` S. 11 | Zweispalter-Scan, Handschrift am Rand, §§ |
| 08-zweispalter-avr-s16 | `raw/OeR/Verwaltungsrecht-AT/Allgemeines-Verwaltungsrecht-Skript.pdf` S. 16 | Zweispalter-Scan, schief, Fundstellen |
| 04-einspaltig-sauber | Benchmark-Set | einspaltig, Blocksatz, Urteilszitate |
| 09-einspaltig-gedreht-4grad | Seite 04 um 4° gedreht | Schräglage |

Referenzen sind **keine Ground Truth**: für 01/02/04 die Tesseract-Baseline des Benchmark-Sets, für 07/08 der vorhandene Textlayer der PDF. Sie taugen nur als Plausibilitätsprüfung (Zeichenzahl, Umlaute, ß, §). Die Genauigkeit misst Schritt 5.

### Messwerte

Je Konfiguration ein Prozess: sechs Seiten nacheinander (die erste inklusive ONNX-Aufwärmen), danach Seite 02 fünfmal. „volle Auflösung“ heißt `Global.max_side_len 4000`, also keine Verkleinerung; RapidOCRs Standard 2000 verkleinert A4 auf etwa 170 dpi. Ohne Textzeilen-Orientierungsklassifikator (`use_cls` aus; Drehung macht OCRmyPDF). Nur CPU.

| Konfiguration | Kaltstart bis bereit | 1. Seite | warm Median | warm Max | Zweispalter Median | Peak-RSS | Swap-outs | 5× gleich |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `v5-mobile-2000-t1` | 0,57 s | 12,1 s | 11,9 s | 15,2 s | 12,0 s | 1230 MB | 0 MB | ja |
| `v5-mobile-full-t1` | 0,85 s | 15,1 s | 14,4 s | 16,2 s | 14,7 s | 1918 MB | 0 MB | ja |
| `v5-mobile-full-t4` | 1,00 s | 7,9 s | 8,5 s | 10,5 s | 8,8 s | 2458 MB | 0 MB | ja |
| `v5-server-2000-t1` | 0,87 s | 32,3 s | 30,8 s | 33,4 s | 31,0 s | 1664 MB | 425 MB | ja |
| `v5-server-2000-t4` | 0,66 s | 14,7 s | 15,7 s | 17,5 s | 15,9 s | 2246 MB | 0 MB | ja |
| `v6-small-full-t1` | 0,80 s | 18,9 s | 18,5 s | 21,1 s | 18,5 s | 1692 MB | 0 MB | ja |

Weitere Einzelmessung: PP-OCRv5 **Server**-Detektion in voller Auflösung, 1 Thread, Seite 04: **69,9 s**, 2.198 MB, und die Seite zerfällt in 134 Bruchstücke statt 41 Zeilen.

Der Rechner hatte vor jedem Lauf schon 2,6–3,5 GB Swap belegt (Obsidian und andere Programme offen). „Swap-outs“ ist der Zuwachs während des Laufs.

### Erkennung: Plausibilität gegen die Referenzen

Zeichen / ä-ö-ü / ß / § je Seite, in Klammern die Sekunden:

| Seite | Referenz Zeichen / ä-ö-ü / ß / § | `v5-mobile-2000-t1` | `v5-mobile-full-t1` | `v5-mobile-full-t4` | `v5-server-2000-t1` | `v5-server-2000-t4` | `v6-small-full-t1` |
|---|---|---|---|---|---|---|---|
| 01-zweispalter-handschrift | 8591 / 86 / 6 / 27 | 8432 / 86 / 6 / 27 (13,8 s) | 8427 / 86 / 6 / 27 (16,2 s) | 8427 / 86 / 6 / 27 (9,0 s) | 8424 / 86 / 6 / 27 (33,4 s) | 8424 / 86 / 6 / 27 (15,9 s) | 8417 / 86 / 6 / 27 (21,1 s) |
| 02-zweispalter-dicht | 7041 / 121 / 12 / 24 | 6934 / 123 / 12 / 25 (12,1 s) | 6940 / 123 / 12 / 25 (15,1 s) | 6940 / 123 / 12 / 25 (7,9 s) | 6936 / 123 / 13 / 25 (32,3 s) | 6936 / 123 / 13 / 25 (14,7 s) | 6916 / 123 / 13 / 25 (18,9 s) |
| 04-einspaltig-sauber | 2709 / 38 / 5 / 1 | 2605 / 38 / 5 / 1 (5,9 s) | 2604 / 38 / 5 / 1 (7,2 s) | 2604 / 38 / 5 / 1 (4,3 s) | 2602 / 38 / 5 / 1 (24,0 s) | 2602 / 38 / 5 / 1 (11,3 s) | 2605 / 38 / 5 / 1 (9,7 s) |
| 07-zweispalter-vpr-s11 | 5687 / 76 / 4 / 0 | 5908 / 78 / 4 / 45 (10,6 s) | 5906 / 78 / 4 / 45 (13,3 s) | 5906 / 78 / 4 / 45 (7,0 s) | 5908 / 78 / 4 / 45 (31,1 s) | 5908 / 78 / 4 / 45 (17,5 s) | 5886 / 78 / 4 / 45 (16,7 s) |
| 08-zweispalter-avr-s16 | 7324 / 100 / 21 / 0 | 7147 / 98 / 22 / 9 (15,2 s) | 7149 / 98 / 22 / 9 (15,0 s) | 7149 / 98 / 22 / 9 (8,5 s) | 7140 / 98 / 22 / 9 (32,4 s) | 7140 / 98 / 22 / 9 (15,9 s) | 7120 / 98 / 22 / 9 (18,6 s) |
| 09-einspaltig-gedreht-4grad | 2709 / 38 / 5 / 1 | 2603 / 38 / 5 / 1 (6,0 s) | 2606 / 38 / 5 / 1 (7,8 s) | 2606 / 38 / 5 / 1 (4,5 s) | 2604 / 38 / 5 / 1 (24,7 s) | 2604 / 38 / 5 / 1 (11,0 s) | 2603 / 38 / 5 / 1 (10,4 s) |

- Alle PP-OCRv5-Varianten treffen Umlaute, ß und § praktisch wie die Referenz. Auf 07 und 08 findet RapidOCR 45 bzw. 9 Paragraphenzeichen, die im alten Textlayer ganz fehlen.
- Die um 4° gedrehte Seite 09 liefert dasselbe wie die gerade Seite 04.
- Server- und Mobile-Detektion unterscheiden sich im Text kaum; Server ist mit 1 Thread etwa zweieinhalbmal langsamer und liegt auch mit 4 Threads über 15 s. PP-OCRv6 `small` (in RapidOCR mitgeliefert) bringt nichts Messbares und ist langsamer.
- Die Boxen sind Vierecke je Zeile und folgen auf dem schiefen Scan 08 sichtbar den gekippten Zeilen (Overlay geprüft). Wortboxen gibt es mit `Global.return_word_box` ohne messbaren Zeitaufschlag (Seite 04: 7,4 s statt 7,2 s).
- RapidOCR liefert die Zeilen nach y sortiert; bei Zweispaltern wechseln sich linke und rechte Spalte ab. Die Lesereihenfolge bleibt Aufgabe von `order_lines()` (#69).

### Wiederholbarkeit, Offline, Speicher

- **Deterministisch:** In jeder Konfiguration ergeben die fünf Läufe von Seite 02 denselben Hash für Text und für Text plus Boxen. Mobile mit 1 und mit 4 Threads liefert sogar byte-gleiche Ergebnisse auf allen sechs Seiten.
- **Offline:** Ein warmer Lauf mit auf einen toten Port gesetztem `HTTP(S)_PROXY` läuft durch. RapidOCR lädt nur, wenn eine Modelldatei fehlt oder ihr SHA-256 nicht zu seiner Modellliste passt.
- **Kaltstart:** Import plus Initialisierung unter 1 s. Die erste Seite ist höchstens eine halbe Sekunde langsamer als ein warmer Lauf derselben Seite.
- **Speicher:** Peak-RSS 1,2–2,5 GB, also unter der Hälfte von 8 GB. Nur die Server-Detektion hat im Lauf Swap nach sich gezogen.

### Geteilte Umgebung

Klon der gepinnten OCRmyPDF-Umgebung (`pip freeze` von `ocrmypdf==17.8.0` + `ocrmypdf-appleocr==0.3.4` in ein frisches venv), danach `rapidocr==3.9.2` und `onnxruntime==1.26.0` dazu:

- `pip check` vorher und nachher: „No broken requirements found.“
- Keine vorhandene Version wurde geändert; RapidOCR fügt nur 17 Pakete hinzu.
- `import ocrmypdf, ocrmypdf_appleocr, rapidocr, onnxruntime` gemeinsam: ok.
- Smoke-Test Seite 04 mit `-l deu --output-type pdf --rasterizer pypdfium`: Tesseract 5 s, 2725 Zeichen, 38 Umlaute; Apple (`--plugin ocrmypdf_appleocr`) 3 s, 2699 Zeichen, 38 Umlaute.

### Nebenprobe: PaddleOCR-VL „Spotting:“ über MLX

Frage: Kann das Modell, das Stage 2 schon nutzt, Zeilen samt Position liefern und damit Paddle-Qualität ohne CPU-Laufzeit bringen? `mlx-vlm 0.6.10`, Prompt `Spotting:`, `max_pixels` auf 1.605.632 angehoben (Standard in `mlx_vlm`: 1.003.520), `max_tokens` 8192. Keine Gate-Messung.

| Lauf | Seite | Zeit | Ergebnis |
|---|---|---:|---|
| `PaddleOCR-VL-1.6-4bit`, Spotting | 04 | 42 s | Boxen sitzen genau auf den Zeilen (Overlay geprüft), aber 3 statt 38 Umlaute, ß → `B`, § → `$` |
| `PaddleOCR-VL-1.6-4bit`, `OCR:` | 04 | 129 s | Wiederholungsschleife („-Vorstrafen“), Token-Budget erschöpft |
| `PaddleOCR-VL-1.5-4bit`, Spotting | 04 | 36 s | 38 Zeilen, 37 von 38 Umlauten, 5 ß, 1 §, Boxen passend |
| `PaddleOCR-VL-1.5-4bit`, Spotting | 02 (dicht) | 123 s | Token-Budget nach 90 Zeilen erschöpft, erst bei etwa 62 % der Seitenhöhe |

Das 4-Bit-Modell 1.6 ist in `mlx_vlm` für deutschen Text nicht brauchbar. 1.5 liefert auf einer lockeren Seite Text und Boxen in guter Qualität, braucht auf einer dichten Seite aber mehr als 8192 Tokens und hochgerechnet über 200 s. Kacheln gibt es für Spotting nicht. Als Stage-1-Engine scheidet Spotting damit aus; RapidOCR ist auf derselben dichten Seite etwa 15-mal schneller.

### Entscheidung

**Go** für PP-OCRv5 über RapidOCR mit dieser Konfiguration:

- Detektion `ch_PP-OCRv5_det_mobile`, Erkennung `latin_PP-OCRv5_rec_mobile`;
- volle Auflösung (`Global.max_side_len` nicht unter der Seitenlänge in Pixeln);
- 4 ONNX-Runtime-Threads (intra- und inter-op), OCRmyPDF mit einem Job.

| Abbruchkriterium | Befund |
|---|---|
| kein nutzbares Paket für Python 3.12 arm64 | `rapidocr 3.9.2` und `onnxruntime 1.26.0` installieren sauber |
| warm über 15 s pro Seite | höchstens 10,5 s, Median 8,5 s |
| mehr als die Hälfte des RAM oder Swap-Druck | Peak-RSS 2.458 MB von 8 GB, keine Swap-outs |
| wesentlich nichtdeterministisch | fünf identische Hashes; 1 und 4 Threads byte-gleich |
| Konflikt in der geteilten Umgebung | `pip check` sauber, Apple und Tesseract laufen |

Verworfen: 1 Thread (dichte Zweispalter bis 16,2 s), Server-Detektion (auch mit 4 Threads bis 17,5 s; in voller Auflösung 69,9 s und zerstückelte Zeilen), PP-OCRv6 `small` (langsamer, kein Gewinn).

### Durchgang durch OCRmyPDF (Prototyp)

Zur Ansicht lief ein Wegwerf-Plugin (nicht #68) mit dieser Konfiguration durch OCRmyPDF 17.8.0 in der geklonten Umgebung: fünf Zweispalter-Scanseiten aus `Verwaltungsprozessrecht.pdf` (S. 10–14, als 300-dpi-JPEG), `-l deu -j 1 --output-type pdf --rasterizer pypdfium`. Gesamt 49 s, davon Erkennung 6,7–9,8 s je Seite. Suche und Markieren funktionieren; „§ 55a VwGO“ steht korrekt im Textlayer, Tesseract macht auf derselben Seite `$ 55a` daraus.

Befunde für #68 und #71:

- **Wortboxen verwenden.** Werden Wörter nur proportional in der Zeilenbox verteilt, klebt `pdftotext -raw` auf schrägen Zeilen ganze Zeilen zusammen. Mit den Wortboxen aus `Global.return_word_box` wird es deutlich besser, aber einzelne Wörter auf schrägen Zeilen klebt `pdftotext -raw` weiterhin zusammen („Geschiehtdies dennoch“), während PyMuPDF denselben Textlayer sauber mit Leerzeichen liefert. Die Wortgenauigkeit in Schritt 5 darf deshalb nicht allein an `pdftotext -raw` hängen.
- **Auflösung selbst begrenzen.** Mit `--redo-ocr` hat OCRmyPDF die Originalseiten (2.906 × 4.109 pt, Bild mit 72 dpi) auf 16.144 × 22.828 px gerastert, 368 MP; RapidOCR hat das auf 4.000 px verkleinert. Das Plugin muss die Bildgröße explizit prüfen und begrenzen.
- **Reihenfolge.** RapidOCR sortiert Zeilen nach y; die Spalten wechseln sich ab. Das bleibt #69.

## Nachtrag 2026-09-15 (19): Lesereihenfolge — Wahrheitsset und Split-Entscheidung für #69

**Ergebnis: keep split mode.** `--engine paddle --split-columns` bleibt der unterstützte Befehl.

Ungeteiltes PaddleOCR mit `order_lines()` hat im Median eine höhere Präzedenzgenauigkeit als beide Split-Baselines (99,7 % gegen 96,5 %). Es verletzt aber zwei Gate-Kriterien:
- 18 Vollbreite-Zeilen stehen falsch.
- Auf einer Seite sind die Fußnoten beider Spalten verschränkt.

Plan: `docs/paddle-textlayer.md`, Schritt 3.

### Aufbau

**Wahrheitsset:** `bench/reading_order_truth.json` mit 16 Vault-Seiten.
- **Zweispalter (10):** Repetitoriums-Skripte und -Fälle, Verwaltungsrecht, ein 150-dpi-Scan, ein schief fotografierter Scan.
- **Einspalter (6):** Handschrift am Rand, Schräglage, Kopf- und Fußzeilen.

**Seiten:** `prepare` rastert mit `pdftoppm -gray -scale-to 3508` und baut mit `img2pdf` 300-dpi-PDFs.

**Wahrheit:**
- Die Wahrheitszeilen sind die PP-OCRv5-Zeilen des Seitenbilds (`recognize`).
- Die Rollenregionen (Kopf, Überschrift, Text, Fußnote, Randnotiz, Fuß) sind auf Rasterbildern gezeichnet, bevor eine Ordnungsausgabe dieser Seiten angesehen wurde.
- Jede Zeile gehört zur kleinsten Region, die ihren Mittelpunkt enthält, und wird darin zeilenweise gelesen.
- Die Overlays (`overlay`) sind von Hand geprüft. Keine erkannte Zeile liegt außerhalb aller Regionen.

**Konvention:**
- Kopf zuerst.
- Je Abschnitt die linke Spalte (Text, Fußnoten, Randnotizen), dann die rechte.
- Vollbreite-Überschriften an ihrem Platz, Fußzeile zuletzt.
- Handschrift im Textbereich wird in ihrer Zeile gelesen.

**Metrik (`score`):**
- **Zuordnung:** Jede Wahrheitszeile ab 10 normalisierten Zeichen (NFKC, klein, nur Buchstaben, Ziffern und §) wird per 4-Gramm-Abstimmung in `pdftotext -raw` gesucht. Längere Zeilen belegen ihre Textstelle zuerst.
- **Wert:** paarweise Präzedenzgenauigkeit über die gefundenen Zeilen.
- **Getrennt ausgewiesen:**
  - nicht gefundene und doppelte Zeilen;
  - Vollbreite-Zeilen, die mit einer Spaltenzeile vertauscht sind;
  - Abschnitte mit verschränkten Textspalten;
  - Seitenzahl 1 und B5 (`column_tools.py verify-pages --min-chars 50`);
  - Ausgabegröße.
- **Größe:** In den Stage-1-Scripts gibt es keine Größenschwelle. Die Größe wird deshalb nur berichtet.

### Workflows und Befehle

| Workflow | Lauf |
|---|---|
| `split-apple`, `split-tesseract` | `bin/pdf-auto.sh --engine apple` bzw. `tesseract` mit `--split-columns`, Qualitätsgate an |
| `unsplit-apple`, `unsplit-tesseract` | `bin/pdf-auto.sh --engine apple` bzw. `tesseract` mit `--no-quality-gate` |
| `split-paddle` | `column_tools.py split --auto`, dann `ocrmypdf --plugin ocrmypdf_paddle -l deu --skip-text --optimize 3 --jobs 1 --max-image-mpixels 400`, dann `column_tools.py merge` |
| `unsplit-paddle` | derselbe OCRmyPDF-Aufruf ohne Split, mit `--rotate-pages --deskew` |
| `rapidocr-order`, `order_lines` | kein PDF: die Wahrheitszeilen in RapidOCRs Reihenfolge bzw. von `order_lines()` geordnet; misst die Ordnung ohne Erkennungs- und PDF-Einfluss |

```text
python bench/reading_order.py prepare
python bench/reading_order.py recognize
python bench/reading_order.py overlay
python bench/reading_order.py run --optimize 3
python bench/reading_order.py --python <OCRmyPDF-Python> score
```

**Umgebung:**
- **Stand und Variablen:** Repo-Stand `8b957ab` plus diese Änderung, `VAULT_ROOT` auf den Vault, `OCRMYPDF_PADDLE_MODEL_DIR` auf die Modelle aus Nachtrag 18.
- **Shell-Workflows:** laufen in `~/.venvs/ocrmypdf`; `pdf-auto.sh` meldet `--optimize 3` und `--jobs 1`.
- **Paddle-Workflows und `recognize`:** laufen in der geklonten OCRmyPDF-Umgebung mit RapidOCR, das Netz ist über einen toten Proxy-Port gesperrt.
- **Versionen:**

| Paket bzw. Werkzeug | Version |
|---|---|
| ocrmypdf | 17.8.0 |
| ocrmypdf-appleocr | 0.3.4 |
| Tesseract | 5.5.2 |
| Ghostscript | 10.07.1 |
| Poppler `pdftotext` | 26.08.0 |
| pikepdf | 10.9.1 |
| img2pdf | 0.6.3 |
| rapidocr | 3.9.2 |
| onnxruntime | 1.26.0 |

- **Fallbacks und Paddle-Laufzeit:** Kein Lauf zeigt einen Engine-Fallback. Die Paddle-Laufzeit beträgt 382 s (Split) bzw. 315 s (ungeteilt) für 16 Seiten; das ist nur ein Richtwert, gemessen wird in Schritt 5.

### Messwerte

| Workflow | Seiten | Median | Mittel | Min | Median (gemeinsame Zeilen) | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 77) | nicht gefunden (von 1348) | doppelt | Seitenprüfung fehlgeschlagen | Größe |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `split-apple` | 16 | 96,0 % | 96,9 % | 91,4 % | 96,4 % | 1 | 53 / 0 / 8 | 28 | 9 | 0 | 10,6 MB |
| `split-tesseract` | 16 | 96,5 % | 97,0 % | 92,5 % | 96,7 % | 0 | 52 / 0 / 12 | 50 | 7 | 0 | 10,6 MB |
| `unsplit-apple` | 16 | 99,5 % | 98,2 % | 93,0 % | 100,0 % | 5 | 17 / 0 / 5 | 21 | 9 | 0 | 8,9 MB |
| `unsplit-tesseract` | 16 | 99,8 % | 93,0 % | 74,6 % | 99,8 % | 6 | 8 / 0 / 7 | 79 | 7 | 0 | 9,0 MB |
| `split-paddle` | 16 | 96,1 % | 96,9 % | 91,1 % | 96,7 % | 0 | 55 / 0 / 6 | 12 | 7 | 0 | 10,6 MB |
| `unsplit-paddle` | 16 | 99,7 % | 99,0 % | 94,9 % | 99,7 % | 1 | 18 / 0 / 0 | 5 | 7 | 0 | 10,2 MB |
| `rapidocr-order` | 16 | 82,6 % | 86,9 % | 75,5 % | 80,5 % | 10 | 0 / 0 / 0 | 0 | 5 | – | – |
| `order_lines` | 16 | 99,7 % | 99,4 % | 97,3 % | 99,7 % | 1 | 10 / 0 / 0 | 0 | 8 | – | – |

Je Seite (`*` = Textspalten verschränkt):

| Seite | Layout | `split-apple` | `split-tesseract` | `unsplit-apple` | `unsplit-tesseract` | `split-paddle` | `unsplit-paddle` | `rapidocr-order` | `order_lines` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| t01 | Zweispalter, Kopf, Fußnoten, Fuß | 95,8 % | 95,9 % | 94,2 %* | 92,8 % | 95,8 % | 95,9 % | 79,2 %* | 99,3 % |
| t02 | Zweispalter, Handschrift an beiden Rändern, Fußnoten | 96,2 % | 96,2 % | 100,0 % | 100,0 % | 96,2 % | 99,4 % | 77,9 %* | 99,4 % |
| t03 | Zweispalter, hinterlegte Überschrift, Randnotiz, Fußnoten | 99,2 % | 99,2 % | 100,0 % | 99,7 % | 99,2 % | 99,2 % | 75,5 %* | 99,2 % |
| t04 | Zweispalter, hinterlegte Überschriften, Fußnoten | 95,2 % | 95,2 % | 93,3 %* | 99,9 % | 95,2 % | 99,2 % | 82,7 %* | 99,2 % |
| t05 | Zweispalter, schief fotografiert, Kästen, Fußnoten | 95,8 %* | 96,8 % | 96,0 %* | 95,8 %* | 96,1 % | 99,2 % | 78,8 %* | 99,2 % |
| t06 | Zweispalter, Kästen | 94,9 % | 94,9 % | 99,2 % | 85,0 %* | 94,9 % | 94,9 % | 78,3 %* | 97,5 % |
| t07 | Kopf, Vollbreite-Titel über zwei Spalten, Übersichtskästen | 91,4 % | 92,5 % | 97,8 %* | 74,6 %* | 91,1 % | 100,0 % | 82,4 %* | 100,0 % |
| t08 | Zweispalter, Kästen, Fußnoten | 94,3 % | 94,3 % | 99,0 % | 77,5 %* | 94,3 % | 99,0 % | 75,9 %* | 99,0 % |
| t09 | Zweispalter, Kästen, Fußnoten | 94,6 % | 94,2 % | 93,0 %* | 77,9 %* | 94,5 % | 97,2 %* | 76,7 %* | 97,3 %* |
| t10 | Zweispalter aus 150-dpi-Scan, Kopf, Vollbreite-Titel | 93,6 % | 93,2 % | 98,9 % | 85,0 %* | 93,6 % | 100,0 % | 83,4 %* | 100,0 % |
| t11 | einspaltig, Kopf, Titel, Fuß | 100,0 % | 100,0 % | 100,0 % | 99,9 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % |
| t12 | einspaltig, Handschrift neben Überschriften, Seitenzahl | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % |
| t13 | einspaltig, Handschrift über dem Titel und am linken Rand | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % |
| t14 | einspaltig, Seitenzahl | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % |
| t15 | einspaltig, schief fotografiert | 99,9 % | 100,0 % | 99,9 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % | 100,0 % |
| t16 | einspaltig, Kopf, Fuß, Ordnerringe im Bild | 99,9 % | 100,0 % | 99,9 % | 100,0 % | 100,0 % | 100,0 % | 99,9 % | 100,0 % |

### Befunde

**Gate für `unsplit-paddle`:**
- **Median:** 99,7 % gegen die beste Split-Baseline 96,5 % (`split-tesseract`). Das Kriterium ist erfüllt.
- **Seitenprüfungen:** Seitenzahl und B5 bestehen auf allen 16 Seiten.
- **Vollbreite-Zeilen:** Das Kriterium ist verfehlt, 18 Zeilen stehen in einer Spalte.
  - **Seitentitel:** 8-mal die rechte Seitentitel-Zeile des Kopfes („…, Seite N“), auf t01–t06, t08 und t09.
  - **Ortsliste:** auf t01 und t06 zusätzlich die fünfzeilige Ortsliste desselben Kopfes.
  - **Ursache:** Auf diesen Seiten steht die letzte Kopfzeile weniger als eine Zeilenhöhe über dem Text. `order_lines()` schneidet deshalb kein Kopfband ab, und der rechte Teil des Kopfes wird als Anfang der rechten Spalte gelesen.
  - **Real gegen Wahrheitsgeometrie:** Auf der Geometrie der Wahrheitszeilen (`order_lines`) sind es 10 statt 18 Zeilen. Im echten Lauf erkennt PaddleOCR die mit `--rotate-pages --deskew` aufbereitete Seite neu. Dabei wird auf t01 und t06 zusätzlich die ganze Ortsliste der rechten Spalte zugeschlagen.
- **Keine Verschränkung:** Das Kriterium ist verfehlt, t09 verschränkt die Fußnoten. Dort beginnen die Fußnoten beider Spalten auf gleicher Höhe, die Lücke darüber läuft über die ganze Seite. Die Fußnoten landen im Fußband und werden zeilenweise über beide Spalten gelesen.

**Split-Baselines:**
- Sie verletzen das Vollbreite-Kriterium stärker (52–55 Zeilen). Der Split schneidet den Kopf; seine rechte Hälfte folgt erst nach der ganzen linken Spalte.
- Deshalb liegen die Split-Workflows auf den Zweispaltern meist nur bei 91–96 %.

**Native ungeteilte OCR:** Sie ist keine Alternative. Apple verschränkt die Spalten auf 5 Seiten, Tesseract auf 6 (Minimum 74,6 %).

**Ohne `order_lines()`:** Der Textlayer wäre unbrauchbar. RapidOCRs Reihenfolge (`rapidocr-order`) verschränkt jede der 10 Zweispalterseiten (Median 82,6 %).

**Erkennung und Größe:**
- **Nicht gefunden:** `unsplit-paddle` findet bis auf 5 von 1348 Zeilen alles (je 1–2 Zeilen auf t07, t12, t13 und t15). `split-tesseract` verfehlt 50 Zeilen.
- **Größe:** 16 Seiten ergeben 8,9–10,6 MB. Die Paddle-Läufe gehen nicht durch `pdf-auto.sh`, weil Paddle dort erst mit Schritt 4 eine Engine wird. Die Größen sind daher nur grob vergleichbar.

### Einschränkungen

- **Segmentierung:** Die Wahrheitszeilen stammen aus PaddleOCRs Zeilensegmentierung. Eine Zeile, die eine andere Engine anders schneidet, wird trotzdem gefunden, solange mindestens die Hälfte ihrer 4-Gramme übereinstimmt. Paddle-Workflows haben hier höchstens einen leichten Heimvorteil.
- **Fehlende Seitenart:** Eine echte Seite mit Vollbreite-Überschrift *zwischen* zwei Spaltenbereichen ist nicht im Set. Dieser Fall ist nur synthetisch getestet.
- **Messfehler in der ersten Auswertung, behoben:**
  - **Fehler:** Kurze Zeilen, etwa eine Fundstelle in der Fußnote, trafen dieselbe Textstelle in einer längeren Zeile der anderen Spalte. Das ergab falsche Verschränkungen und Doppelte, bei `split-apple` z. B. 5 statt 1 verschränkte Seiten und 59 statt 9 doppelte Zeilen.
  - **Korrektur:** Längere Zeilen belegen ihre Textstelle jetzt zuerst, mit Test in `bench/test_reading_order.py`. Alle Workflows wurden neu bewertet; `order_lines()` blieb dabei unverändert.
- **Keine Nachjustierung:** `order_lines()` wurde an diesen 16 Seiten nicht nachjustiert. Eine Korrektur für den dichten Kopf und für seitenbreite Fußnotenlücken muss auf Seiten außerhalb dieses Sets gemessen werden. Sonst zeigt ein bestandenes Gate nur Anpassung an das Set.

## Nachtrag 2026-09-16 (20): Lesereihenfolge — dichter Kopf, Fußnoten beider Spalten und neue Prüfseiten für #87

**Ergebnis: keep split mode.** Auf 13 neuen Prüfseiten steht keine Vollbreite-Zeile mehr falsch, aber drei Gate-Kriterien bleiben verletzt: 3 Kopfzeilen werden nicht gefunden, und auf 3 Seiten gelten die Spalten als verschränkt. `--engine paddle --split-columns` bleibt der unterstützte Befehl; #71 vergleicht ungeteiltes PaddleOCR nicht.

Auf den alten 16 Seiten besteht das Gate jetzt. Diese Seiten haben die beiden Fehler aber erst gezeigt, ihr Ergebnis belegt nur, dass die Korrektur dort wirkt. Entschieden wird auf den neuen Seiten.

Plan: `docs/paddle-textlayer.md`, Schritt 3. Vorgänger: Nachtrag 19.

### Korrektur (`aad8774`)

**Befund auf den alten Seiten:** Die erkannten Zeilenboxen der dichten Scans überlappen sich senkrecht (Boxhöhe 50–75 px bei rund 38 px Zeilenabstand). `_leading()` ergibt deshalb 0, und zwischen Kopf und Text liegen nur 1–27 px. Keine Lückenschwelle trennt dort Kopf und Text.

**Signal:** Auf allen Repetitoriums-Seiten endet der Kopf mit der Zeile „Rubrik | …, Seite N“. Deren rechter Teil ist rechtsbündig und beginnt 3,6–9,4 Zeilenhöhen rechts von dem Rand, an dem die vollen Zeilen der rechten Spalte beginnen. In Textzeilen beginnt die rechte Zeile höchstens 1,6 Zeilenhöhen neben diesem Rand (hängende Gliederungsziffern, Einzüge).

**`order_lines()` auf Zweispalterseiten (`_column_bands()`):**
- **Spaltenpaar:** eine linke und eine rechte Zeile nebeneinander; die rechte beginnt höchstens `ALIGN` = 2,5 Zeilenhöhen rechts vom Rand der rechten Spalte.
- **Kopf:** reicht bis zur untersten Lücke zwischen Zeilenkernen (halbe Zeilenhöhe um die Zeilenmitte) oberhalb des ersten Spaltenpaars, weiterhin in den oberen 22 % der Seite und mit höchstens einem Viertel der Zeilen.
- **Fuß:** Zeilen des Fußbands gehen von oben her zeilenweise an die Spalten zurück, solange eine Zeile nur Zeilen einer Spalte oder ein Spaltenpaar enthält und mindestens eine davon ein Spaltenpaar enthält. Die erste Zeile, die den Steg kreuzt oder ohne Spaltenpaar beide Seiten belegt, beginnt den Fuß.
- **Tests:** synthetische Tests in `ocrmypdf_paddle/test/test_paddle_ordering.py` für den dichten Kopf, für Fußnoten auf gleicher Höhe in beiden Spalten und für eine zweiteilige Fußzeile mit rechtsbündigem Teil. Die ersten beiden schlagen mit dem Stand von `main` fehl. Alle 123 Paddle- und Bench-Tests bestehen.

Die Korrektur wurde committet, bevor die neuen Seiten ausgesucht wurden, und danach nicht mehr geändert.

### Neue Prüfseiten (`dfcbdfc`)

**Set:** `bench/reading_order_holdout.json`, 13 Seiten aus 9 Dokumenten, die im alten Set nicht vorkommen.
- **Zweispalter (12):** alle mit Repetitoriums-Kopf. Auf n04, n06 und n07 beginnen die Fußnoten beider Spalten auf gleicher Höhe, auf n05 und n10 fast gleich hoch.
- **Einspalter (1):** n13 als Kontrolle.
- **Fehlende Seitenart:** Eine echte Vollbreite-Überschrift *zwischen* zwei Spaltenbereichen fand sich in den durchgesehenen Dokumenten nicht; n11 hat nur einen Falltitel über den Spalten.

**Ablauf:**
1. Seiten auf Übersichtsbildern ausgewählt, ohne Ordnungsausgabe.
2. `prepare` und `recognize`, dann Regionen auf den Rasterbildern gezeichnet.
3. Overlays von Hand geprüft; keine erkannte Zeile liegt außerhalb aller Regionen. Zeilen nahe einer Regionsgrenze wurden zusätzlich als Text geprüft; danach liegt die Kopfgrenze auf n04 höher, weil die erste Zeile der rechten Spalte auf dem schiefen Scan in den Kopfbereich ragte.
4. Wahrheit committet, erst danach `score`.

**Befehle:** wie in Nachtrag 19, mit eigener Wahrheit und eigenem Laufverzeichnis:

```text
python bench/reading_order.py --truth bench/reading_order_holdout.json --run-dir <neu> prepare
python bench/reading_order.py --truth bench/reading_order_holdout.json --run-dir <neu> recognize
python bench/reading_order.py --truth bench/reading_order_holdout.json --run-dir <neu> overlay
python bench/reading_order.py --truth bench/reading_order_holdout.json --run-dir <neu> run --optimize 3
python bench/reading_order.py --truth bench/reading_order_holdout.json --run-dir <neu> --python <OCRmyPDF-Python> score
```

**Umgebung:** unverändert gegenüber Nachtrag 19 (dieselben Umgebungen, Modelle und Versionen). Kein Lauf zeigt einen Engine-Fallback.

### Messwerte auf den neuen Seiten

| Workflow | Seiten | Median | Mittel | Min | Median (gemeinsame Zeilen) | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 86) | nicht gefunden (von 1360) | doppelt | Seitenprüfung fehlgeschlagen | Größe |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `split-apple` | 13 | 94,8 % | 95,1 % | 89,9 % | 94,7 % | 2 | 61 / 0 / 8 | 30 | 24 | 0 | 9,2 MB |
| `split-tesseract` | 13 | 94,8 % | 95,0 % | 87,7 % | 94,6 % | 2 | 61 / 0 / 14 | 26 | 21 | 0 | 9,2 MB |
| `unsplit-apple` | 13 | 97,0 % | 96,0 % | 83,1 % | 96,9 % | 5 | 32 / 0 / 7 | 20 | 32 | 0 | 7,6 MB |
| `unsplit-tesseract` | 13 | 91,4 % | 90,5 % | 77,1 % | 91,4 % | 8 | 14 / 0 / 10 | 58 | 22 | 0 | 7,8 MB |
| `split-paddle` | 13 | 94,9 % | 94,8 % | 85,8 % | 94,7 % | 2 | 64 / 0 / 7 | 11 | 29 | 0 | 9,3 MB |
| `unsplit-paddle` | 13 | 100,0 % | 99,1 % | 91,9 % | 100,0 % | 3 | 0 / 0 / 3 | 8 | 33 | 0 | 8,6 MB |
| `rapidocr-order` | 13 | 77,9 % | 80,1 % | 76,1 % | 77,3 % | 12 | 0 / 0 / 0 | 0 | 20 | – | – |
| `order_lines` | 13 | 100,0 % | 96,3 % | 76,0 % | 100,0 % | 3 | 0 / 0 / 0 | 0 | 25 | – | – |

Je Seite (`*` = Textspalten verschränkt):

| Seite | Layout | `split-apple` | `split-tesseract` | `unsplit-apple` | `unsplit-tesseract` | `split-paddle` | `unsplit-paddle` | `rapidocr-order` | `order_lines` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| n01 | Zweispalter, dichter Kopf, Zitatkästen, Fußnoten, Fuß | 99,3 % | 99,2 % | 99,2 %* | 97,5 % | 99,3 % | 100,0 % | 77,0 %* | 100,0 % |
| n02 | Zweispalter, dichter Kopf, Kästen, Fuß | 94,2 % | 94,1 % | 94,0 % | 82,7 %* | 94,2 % | 100,0 % | 77,9 %* | 100,0 % |
| n03 | Zweispalter, dichter Kopf, Kästen, Fußnote rechts, Ordnerring | 94,9 % | 94,8 % | 94,9 % | 85,1 %* | 94,9 % | 100,0 % | 79,3 %* | 100,0 % |
| n04 | Zweispalter, dichter Kopf, Fußnoten gleich hoch, schiefer Hochkontrast-Scan | 94,8 %* | 94,7 %* | 94,8 %* | 90,0 %* | 94,8 %* | 98,5 %* | 77,5 %* | 78,0 %* |
| n05 | Zweispalter, dichter Kopf, Kasten, Fußnoten fast gleich hoch | 95,0 % | 95,0 % | 99,2 % | 78,4 %* | 95,0 % | 100,0 % | 79,2 %* | 100,0 % |
| n06 | Zweispalter, dichter Kopf, Fußnoten gleich hoch, dunkler Scanrand | 94,8 % | 94,8 % | 94,8 % | 91,4 % | 94,8 % | 100,0 % | 76,3 %* | 100,0 % |
| n07 | Zweispalter, Kopf, Kasten, Fußnoten gleich hoch, Ordnerring | 94,8 % | 94,8 % | 97,0 %* | 100,0 % | 94,9 % | 97,7 %* | 78,4 %* | 97,7 %* |
| n08 | Zweispalter, angeschnittener Kopf, Kästen, lange Fußnoten auf verschiedener Höhe | 96,7 % | 98,3 % | 93,3 %* | 97,6 %* | 96,7 % | 100,0 % | 78,0 %* | 100,0 % |
| n09 | zwei Spalten mit Fragekästen, Handschrift in einer Fragezeile, durchscheinender Text am linken Rand | 89,9 %* | 87,7 %* | 83,1 %* | 77,1 %* | 85,8 %* | 91,9 %* | 76,1 %* | 76,0 %* |
| n10 | Zweispalter, dichter Kopf, Kästen, Fußnoten fast gleich hoch, Ordnerring | 95,3 % | 95,0 % | 99,2 % | 78,3 %* | 95,2 % | 100,0 % | 77,3 %* | 100,0 % |
| n11 | Kopf, Vollbreite-Falltitel über zwei Gliederungsspalten | 93,5 % | 93,3 % | 100,0 % | 98,9 %* | 93,5 % | 100,0 % | 77,4 %* | 100,0 % |
| n12 | dichter Kopf, zwei ungleich lange Kastenspalten, Fußnote rechts | 93,8 % | 93,9 % | 98,9 % | 100,0 % | 93,9 % | 100,0 % | 86,7 %* | 100,0 % |
| n13 | einspaltig, Kopf, Fuß, Ordnerring | 100,0 % | 99,9 % | 100,0 % | 99,9 % | 100,0 % | 100,0 % | 99,9 % | 100,0 % |

### Befunde auf den neuen Seiten

**Gate für `unsplit-paddle`:**
- **Median:** 100,0 % gegen die beste Split-Baseline 94,8 % (`split-apple`, `split-tesseract`). Das Kriterium ist erfüllt.
- **Seitenprüfungen:** Seitenzahl und B5 bestehen auf allen 13 Seiten.
- **Vollbreite-Zeilen falsch oder doppelt:** keine. Die Kopfkorrektur trägt auf den neuen Seiten. Mit `order_lines()` von `main` stünden auf denselben Zeilen des echten Laufs 18 Vollbreite-Zeilen falsch und 4 Seiten wären verschränkt.
- **Vollbreite-Zeilen nicht gefunden:** Das Kriterium ist verfehlt, 3 Kopfzeilen fehlen. Es sind Erkennungs-, keine Ordnungsfehler: Der echte Lauf erkennt die mit `--rotate-pages --deskew` aufbereitete Seite neu und liest die angeschnittene erste Kopfzeile auf n08, ein Ortslisten-Bruchstück auf n11 und „Juristisches Repetitorium“ auf n10 anders als das Seitenbild der Wahrheit.
- **Keine Verschränkung:** Das Kriterium ist verfehlt, n04, n07 und n09 gelten als verschränkt.
  - **n07, echter Fehler:** Die Fußnoten beider Spalten beginnen auf gleicher Höhe, ihre Zeilen sind aber um eine halbe Zeile gegeneinander versetzt. `_row_groups()` legt deshalb nie eine linke und eine rechte Fußnote in dieselbe Zeile. Die Fußregel sucht das Spaltenpaar innerhalb einer Zeile, findet keins und gibt keine Fußnote an die Spalten zurück; die Fußnoten werden über beide Spalten zeilenweise gelesen. Auf n10 (Fußnoten fast gleich hoch) greift die Regel; mit `main` war n10 verschränkt.
  - **n04 und n09 im echten Lauf, Messartefakt:** Die Reihenfolge der Debug-Ausgabe ist regionsweise richtig (Kopf, linke Spalte, linke Fußnoten, rechte Spalte, rechte Fußnoten, Fuß). n04 ist in Einzelwörter zerlegt („Fixgeschäft“ steht mehrfach als eigene Zeile), n09 wiederholt Fundstellen („Hemmer/Wüst, Basics Zivilrecht, Band 1“). `score` vergibt gleiche Schlüssel der Reihe nach und erzeugt so scheinbare Spaltenwechsel.
  - **n04 und n09 in `order_lines` auf der Wahrheitsgeometrie:** 78 % bzw. 76 %. Auf dem nicht entzerrten Seitenbild findet `_gutter()` keinen Steg, die Seite wird zeilenweise gelesen. `main` verhält sich dort gleich. Der echte Workflow entzerrt vorher und liest beide Seiten spaltenweise.

**Split-Baselines:** 61–64 Vollbreite-Zeilen falsch, Median 94,8–94,9 %; derselbe Kopfschnitt wie in Nachtrag 19.

**Native ungeteilte OCR:** keine Alternative. Apple verschränkt 5 Seiten, Tesseract 8.

### Alte 16 Seiten mit der Korrektur

`unsplit-paddle` neu gelaufen; die übrigen Workflows sind die Läufe aus Nachtrag 19.

| Workflow | Median | Mittel | Min | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 77) | nicht gefunden (von 1348) | Seitenprüfung fehlgeschlagen |
|---|---:|---:|---:|---:|---|---:|---:|
| `unsplit-paddle` (Nachtrag 19) | 99,7 % | 99,0 % | 94,9 % | 1 | 18 / 0 / 0 | 5 | 0 |
| `unsplit-paddle` (Korrektur) | 100,0 % | 100,0 % | 99,9 % | 0 | 0 / 0 / 0 | 5 | 0 |
| `order_lines` (Nachtrag 19) | 99,7 % | 99,4 % | 97,3 % | 1 | 10 / 0 / 0 | 0 | – |
| `order_lines` (Korrektur) | 100,0 % | 100,0 % | 99,9 % | 0 | 0 / 0 / 0 | 0 | – |

Das Gate meldet hier „unsplit is supported“. Weil die Korrektur an diesen Seiten entstand, belegt das keine Verallgemeinerung.

### Einschränkungen und nächster Schritt

- **Keine Nachjustierung auf den neuen Seiten:** Die Ursache auf n07 ist bekannt (Spaltenpaar im ganzen oberen Fußband statt je Zeile suchen), aber nicht behoben. Eine Korrektur entstünde an n07 und bräuchte wieder eigene, ungesehene Seiten.
- **Metrik:** Kurze, im Text wiederholte Zeilen (Einzelwörter, gleiche Fundstellen) können Verschränkungen vortäuschen. Das Gate zählt sie trotzdem; die Gate-Kriterien bleiben unverändert.
- **Fehlende Seitenart:** Eine Vollbreite-Überschrift zwischen zwei Spaltenbereichen ist weiterhin nur synthetisch getestet.
- **Laufzeit:** `unsplit-paddle` brauchte 146 s für die 13 neuen und 182 s für die 16 alten Seiten, `split-paddle` 140 s für die neuen; nur ein Richtwert, gemessen wird in Schritt 5.

## Nachtrag 2026-09-24 (21): Lesereihenfolge — zweite Prüfseiten für #94

**Ergebnis: keep split mode.** Die #94-Korrektur (PR #97) trägt auf den neuen Seiten: Die um eine halbe Zeile versetzten Fußnoten auf m01, m04 und m07 werden spaltenweise gelesen, keine Vollbreite-Zeile steht falsch. Zwei Gate-Kriterien bleiben aber verletzt: 3 Vollbreite-Zeilen werden nicht gefunden, und 4 Seiten gelten als verschränkt. Nur eine davon (m06) ist ein echter Ordnungsfehler, mit einer neuen Ursache. `--engine paddle --split-columns` bleibt der unterstützte Befehl.

Plan: `docs/paddle-textlayer.md`, Schritt 3. Vorgänger: Nachtrag 20.

### Neue Prüfseiten (`10a9f47`)

**Set:** `bench/reading_order_holdout2.json`, 13 Zweispalterseiten aus 8 Dokumenten, die weder im alten Set noch in den Prüfseiten aus Nachtrag 20 vorkommen.
- **Fußnoten:** auf m01, m04 und m07 um eine halbe Zeile versetzt (die n07-Lage), auf m03 gleich hoch, sonst auf verschiedener Höhe; m02 hat nur rechts Fußnoten.
- **Sonstiges:** handschriftliche Randnotizen links und im Steg (m03), graue spaltenbreite Balkenüberschriften (m09), Falltitel am Kopf der rechten Spalte (m04), links angeschnittener Kopf (m11).
- **Fehlende Seitenart:** Eine echte Vollbreite-Überschrift zwischen zwei Spaltenbereichen fand sich auch in diesen Dokumenten nicht.

**Ablauf:** wie in Nachtrag 20. Die Seiten wurden erst nach dem Merge der Korrektur auf Übersichtsbildern ausgewählt. Die Regionen wurden auf den Rasterbildern gezeichnet und die Overlays von Hand geprüft; keine erkannte Zeile liegt außerhalb aller Regionen. Zeilen nahe einer Regionsgrenze wurden als Text geprüft. Die Wahrheit wurde committet, erst danach liefen `run` und `score`.

**Umgebung:** Repo-Stand `c5171da`. Shell-Workflows in `~/.venvs/ocrmypdf`, Paddle-Workflows, `recognize` und `score` in `~/.venvs/docling` (ocrmypdf 17.8.0 mit RapidOCR), Netz über einen toten Proxy-Port gesperrt. Modelle und übrige Versionen wie in Nachtrag 19. Kein Lauf zeigt einen Engine-Fallback.

### Messwerte

| Workflow | Seiten | Median | Mittel | Min | Median (gemeinsame Zeilen) | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 93) | nicht gefunden (von 1575) | doppelt | Seitenprüfung fehlgeschlagen | Größe |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `split-apple` | 13 | 95,3 % | 95,5 % | 93,2 % | 95,8 % | 2 | 65 / 0 / 3 | 15 | 27 | 0 | 9,7 MB |
| `split-tesseract` | 13 | 95,8 % | 95,6 % | 93,4 % | 95,8 % | 3 | 60 / 0 / 15 | 40 | 26 | 0 | 9,7 MB |
| `unsplit-apple` | 13 | 94,5 % | 95,3 % | 90,9 % | 95,9 % | 10 | 32 / 0 / 0 | 14 | 25 | 0 | 8,2 MB |
| `unsplit-tesseract` | 13 | 96,1 % | 90,0 % | 77,6 % | 96,1 % | 9 | 2 / 0 / 12 | 108 | 19 | 0 | 8,3 MB |
| `split-paddle` | 13 | 95,0 % | 95,4 % | 93,2 % | 95,4 % | 2 | 66 / 0 / 4 | 10 | 29 | 0 | 9,7 MB |
| `unsplit-paddle` | 13 | 99,8 % | 97,7 % | 76,3 % | 99,7 % | 4 | 0 / 0 / 3 | 9 | 27 | 0 | 9,3 MB |
| `rapidocr-order` | 13 | 78,1 % | 78,2 % | 75,8 % | 77,0 % | 13 | 0 / 0 / 0 | 0 | 18 | – | – |
| `order_lines` | 13 | 99,8 % | 96,1 % | 76,3 % | 99,7 % | 4 | 0 / 0 / 0 | 0 | 26 | – | – |

Je Seite (`*` = Textspalten verschränkt):

| Seite | `split-apple` | `split-tesseract` | `unsplit-apple` | `unsplit-tesseract` | `split-paddle` | `unsplit-paddle` | `rapidocr-order` | `order_lines` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| m01 | 95,9 % | 95,8 % | 92,6 %* | 99,7 % | 95,9 % | 99,8 % | 77,0 %* | 99,8 % |
| m02 | 96,0 % | 95,9 % | 96,0 % | 99,4 % | 96,0 % | 100,0 % | 79,6 %* | 100,0 % |
| m03 | 94,4 % | 95,1 % | 93,2 %* | 99,1 % | 93,2 % | 98,5 % | 76,2 %* | 76,4 %* |
| m04 | 94,4 % | 94,4 % | 93,7 %* | 83,2 %* | 94,4 % | 100,0 % | 82,1 %* | 100,0 % |
| m05 | 96,9 % | 98,1 % | 94,5 %* | 100,0 % | 97,2 % | 100,0 % | 78,1 %* | 100,0 % |
| m06 | 94,2 % | 94,1 % | 94,8 %* | 96,1 %* | 94,2 % | 76,3 %* | 75,8 %* | 76,3 %* |
| m07 | 93,2 %* | 93,4 %* | 97,9 %* | 83,1 %* | 93,6 %* | 98,8 %* | 78,5 %* | 98,8 %* |
| m08 | 98,5 % | 98,2 % | 94,3 %* | 78,4 %* | 98,5 % | 100,0 % | 76,9 %* | 100,0 % |
| m09 | 99,0 % | 98,2 % | 100,0 % | 98,7 %* | 98,3 % | 100,0 % | 78,7 %* | 100,0 % |
| m10 | 95,3 %* | 95,8 %* | 98,8 %* | 77,6 %* | 95,3 %* | 99,5 %* | 79,3 %* | 99,5 %* |
| m11 | 95,4 % | 96,3 %* | 93,4 %* | 98,2 %* | 95,0 % | 98,1 %* | 77,4 %* | 99,4 % |
| m12 | 93,6 % | 93,6 % | 90,9 %* | 77,6 %* | 93,6 % | 98,9 % | 77,5 %* | 98,9 % |
| m13 | 94,5 % | 94,5 % | 99,1 % | 79,1 %* | 94,5 % | 100,0 % | 78,8 %* | 100,0 % |

### Befunde

**Gate für `unsplit-paddle`:**
- **Median:** 99,8 % gegen die beste Split-Baseline 95,8 % (`split-tesseract`). Das Kriterium ist erfüllt.
- **Seitenprüfungen:** Seitenzahl und B5 bestehen auf allen 13 Seiten.
- **Vollbreite-Zeilen falsch oder doppelt:** keine.
- **Vollbreite-Zeilen nicht gefunden:** Das Kriterium ist verfehlt, 3 fehlen. `order_lines` findet auf den Wahrheitszeilen alle 93; die Lücken entstehen wie in Nachtrag 20 dadurch, dass der echte Lauf die mit `--rotate-pages --deskew` aufbereitete Seite neu erkennt.
- **Keine Verschränkung:** Das Kriterium ist verfehlt, m06, m07, m10 und m11 gelten als verschränkt. Geprüft an der Debug-Reihenfolge des echten Laufs, Region für Region:
  - **m06, echter Fehler, neue Ursache:** `_bands()` trennt auf dieser Seite weder Kopf noch Fuß ab (0 / 119 / 0 Zeilen). Die fünf Zeilen der Städteliste und die Fußzeile liegen deshalb im Rumpf, den `_gutter()` untersucht, und kreuzen den Steg. Die Seite ist in großer Kursivschrift gesetzt und hat nur 119 Zeilen; die Toleranz von 5 % der schmalen Zeilen liegt bei 5,95, und 6 kreuzende Zeilen reichen, dass kein Steg gefunden wird. Die ganze Seite wird zeilenweise über beide Spalten gelesen. `main` verhält sich gleich; die Wahrheitsgeometrie zeigt dasselbe (76,3 %).
  - **m07, m10 und m11 im echten Lauf, Messartefakt:** Die Reihenfolge ist regionsweise richtig (Kopf, linke Spalte, linke Fußnoten, rechte Spalte, rechte Fußnoten, Fuß). Die Zeilen zerfallen in Einzelwörter (m10: 158 statt 114 Zeilen in der linken Spalte, m11: 155 statt 110), und `score` vergibt gleiche Schlüssel der Reihe nach, wie auf n04 und n09.
  - **m03 in `order_lines` auf der Wahrheitsgeometrie:** 76,4 %, auf dem nicht entzerrten Seitenbild findet `_gutter()` keinen Steg. Der echte Lauf entzerrt vorher und liest die Seite spaltenweise (98,5 %, nicht verschränkt).
- **#94 selbst:** Die versetzten Fußnoten auf m01, m04 und m07 werden in allen drei Fällen spaltenweise gelesen. Die Fußregel aus PR #97 trägt damit auf ungesehenen Seiten.

**Split-Baselines:** 60–66 Vollbreite-Zeilen falsch, Median 95,0–95,8 %; derselbe Kopfschnitt wie in Nachtrag 19 und 20.

**Native ungeteilte OCR:** keine Alternative. Apple verschränkt 10 Seiten, Tesseract 9.

### Einschränkungen und nächster Schritt

- **Keine Nachjustierung auf diesen Seiten:** Die Ursache auf m06 ist bekannt (Kopf und Fuß vor der Stegsuche nicht abgetrennt, feste 5-%-Toleranz bei wenigen Zeilen), aber nicht behoben. Eine Korrektur entstünde an m06 und bräuchte wieder eigene, ungesehene Seiten.
- **Metrik:** Das Artefakt der wiederholten Kurzzeilen macht diesmal 3 der 4 verschränkten Seiten aus. Die Gate-Kriterien bleiben unverändert, aber solange das Artefakt besteht, ist „keine Verschränkung“ auf zerfallenden Scans kaum erreichbar.
- **Fehlende Seitenart:** Eine Vollbreite-Überschrift zwischen zwei Spaltenbereichen ist weiterhin nur synthetisch getestet.
- **Laufzeit:** `unsplit-paddle` brauchte 458 s für die 13 Seiten, `split-paddle` 330 s; nur ein Richtwert, gemessen wird in Schritt 5.

## Nachtrag 2026-09-27 (22): Apple Vision direkt — Geschwindigkeit, Wörter und Lesereihenfolge

**Ergebnis:**
- **Tempo:** Apple Vision ist auf dem M1 3- bis 7-mal schneller als Tesseract und RapidOCR.
- **Wörter:** Apple erkennt die Wörter etwa so gut wie Tesseract und etwas schlechter als RapidOCR.
- **Normzitate:** Hier liegt Apple deutlich hinter RapidOCR, erreicht aber das Zwanzigfache von Tesseract.
- **Lesereihenfolge:** Die neue Dokument-API `RecognizeDocumentsRequest` (macOS 26) ordnet Zweispalter nicht besser als die Zeilen-API. Keine Apple-Variante ersetzt `order_lines()`.
- **Folge:** Apple allein ersetzt PaddleOCR mit `order_lines()` nicht. Kombiniert ergibt es aber einen schnellen Modus: Apples Zeilen, geordnet mit `order_lines()`, Zitatzeilen von PP-OCRv5 neu gelesen (Abschnitt „schneller Modus im Plugin“ unten).

Anlass war die Frage, warum der iPhone-Scanner schneller und genauer liest als die Engines der Pipeline. Er nutzt dieselben Vision-Modelle auf der Neural Engine. Gemessen werden sie hier direkt, ohne `ocrmypdf-appleocr`.

### Aufbau

`bench/apple_vision.swift` liest jedes Seitenbild mit zwei Vision-APIs:
- **`RecognizeTextRequest`:** `accurate`, `de-DE`, mit Sprachkorrektur, Zeilen in Visions Reihenfolge. So arbeitet auch `ocrmypdf-appleocr`.
- **`RecognizeDocumentsRequest`:** Visions eigene Dokumentstruktur mit Absätzen, Listen und Tabellen.

`bench/apple_vision.py` vergleicht beide mit Tesseract (`tesseract PAGE stdout -l deu`) und RapidOCR (PP-OCRv5 über `ocrmypdf_paddle`, geordnet mit `order_lines()`). Alle Engines lesen dasselbe 300-dpi-Graustufenbild. Jede Engine liest vorher eine Aufwärmseite, gemessen wird die Wandzeit pro Seite ohne Modellladen.

Bewertet wird mit den vorhandenen Funktionen:
- **`words`:** die 40 Vektorseiten aus `bench/bench-lauf/` mit `vergleiche()` aus `bench_ocr.py`. Wahrheit ist der Textlayer der Seiten, gerendert werden sie mit 300 dpi.
- **`order`:** die drei handgeprüften Lesereihenfolge-Sets (t: Nachtrag 19, n: Nachtrag 20, m: Nachtrag 21) mit `score_page()` aus `reading_order.py`.

```text
python bench/apple_vision.py words --rapid-python ~/.venvs/docling/bin/python
~/.venvs/ocrmypdf/bin/python bench/apple_vision.py order --truth bench/reading_order_truth.json --run-dir <Laufverzeichnis>
```

**Umgebung:** M1, 8 GB, macOS 26.2, Swift 6.3, Tesseract 5.5.2, rapidocr 3.9.2, onnxruntime 1.26.0, Repo-Stand `df4ea21`.

### Wörter und Zitate (40 Vektorseiten)

| Engine | Wortgenauigkeit | Reihenfolge (Median) | Zitattreue | Sek./Seite (Median) | Sek. gesamt |
|---|---:|---:|---:|---:|---:|
| `apple-text` | 96,2 % | 98,2 % | 64,7 % | 0,70 | 30 |
| `apple-documents` | 96,9 % | 98,5 % | 65,2 % | 0,61 | 27 |
| `tesseract` | 95,5 % | 96,8 % | 3,6 % | 2,00 | 90 |
| `rapidocr` | 97,8 % | 98,5 % | 84,4 % | 4,14 | 183 |
| `pdf2md` (Stufe 2, Lauf vom 2026-08-17) | 98,2 % | 98,0 % | 92,0 % | – | – |

**Tesseract:** liest „§“ auf allen 40 Seiten als „8“ (z. B. „8 48 V“). Die Ausgabe enthält kein einziges „§“, deshalb findet die Zitatmessung fast nichts.

**Apple:** Die Fehler sind systematisch:
- „$“ statt „§“,
- „|“ oder „l“ statt „I“, z. B. „§ 568 | BGB“, „Il“,
- zusammengezogene Ziffer und Gesetz, z. B. „IBGB“.

Eine Korrektur mit vier regulären Ausdrücken (nur zur Abschätzung, nicht im Code) ergibt:

| Engine | Zitattreue ohne Korrektur | Zitattreue mit Korrektur |
|---|---:|---:|
| `apple-text` | 64,7 % | 72,8 % |
| `apple-documents` | 65,2 % | 74,1 % |
| `rapidocr` | 84,4 % | 91,1 % |

### Lesereihenfolge (42 Scanseiten)

| Set | Workflow | Median | Min | verschränkte Seiten | Vollbreite falsch | nicht gefunden | Sek./Seite (Median) |
|---|---|---:|---:|---:|---:|---:|---:|
| t (16) | `apple-text` | 99,5 % | 86,4 % | 6 | 21 von 80 | 68 von 1351 | 0,98 |
| t (16) | `apple-documents` | 98,9 % | 86,4 % | 7 | 27 von 80 | 69 von 1351 | 0,85 |
| t (16) | `tesseract` | 99,0 % | 75,1 % | 6 | 11 von 80 | 51 von 1351 | 3,24 |
| t (16) | `order_lines` | 100,0 % | 99,1 % | 0 | 1 von 80 | 0 von 1351 | – |
| n (13) | `apple-text` | 97,8 % | 77,5 % | 4 | 28 von 79 | 118 von 1259 | 1,02 |
| n (13) | `apple-documents` | 96,5 % | 81,9 % | 5 | 29 von 79 | 121 von 1259 | 0,93 |
| n (13) | `tesseract` | 98,5 % | 78,9 % | 6 | 13 von 79 | 54 von 1259 | 3,51 |
| n (13) | `order_lines` | 100,0 % | 76,0 % | 2 | 0 von 79 | 0 von 1259 | – |
| m (13) | `apple-text` | 95,8 % | 89,6 % | 10 | 33 von 93 | 34 von 1575 | 1,12 |
| m (13) | `apple-documents` | 95,6 % | 86,3 % | 10 | 27 von 93 | 35 von 1575 | 1,01 |
| m (13) | `tesseract` | 96,8 % | 75,1 % | 10 | 5 von 93 | 103 von 1575 | 3,91 |
| m (13) | `unsplit-paddle` | 99,8 % | 76,3 % | 4 | 0 von 93 | 9 von 1575 | – |

**Plausibilitätsprüfung:** Im m-Set entspricht `apple-text` dem Lauf `unsplit-apple` über `ocrmypdf-appleocr` aus Nachtrag 21: Median 95,8 gegen 94,5 %, beide mit 10 verschränkten Seiten. Das Plugin verliert also nichts gegenüber dem direkten Aufruf.

**Dokument-API:**
- Sie liest zwar Absätze. Auf Zweispaltern mit Kopf, Kästen und Fußnoten wechselt sie aber genauso oft zwischen den Spalten wie die Zeilen-API.
- Ordnet man den Text nach ihrer Absatzliste statt nach dem Gesamttext, ergibt sich derselbe Wert (t: Median 98,9 %, 7 verschränkte Seiten; m: 95,6 %, 10).
- Tabellen und Listen hat sie auf keiner Seite erkannt.

### Einschränkungen

- **Heimvorteil:** Die Wahrheitszeilen der Lesereihenfolge sind RapidOCR-Zeilen. „Nicht gefunden“ bevorzugt RapidOCR und ist für die anderen Engines nur ein grobes Maß für die Erkennung.
- **Saubere Vorlagen:** Die Vektorseiten sind digital gerendert und ohne Scanrauschen. Auf echten Scans kann der Abstand zwischen den Engines anders ausfallen.
- **Nicht nachgebaut:** der iPhone-Scanner selbst mit mehreren Aufnahmen, Entzerrung und Bildverbesserung vor der OCR. Gemessen sind nur die Vision-Modelle auf fertigen Seitenbildern.
- **Tesseract-Parallelität:** Tesseract lief mit seinen Standard-Threads. ocrmypdf verteilt Seiten auf Jobs, der Durchsatz ganzer Dokumente ist also ein anderes Maß als die Zeit pro Seite.

### Nachtrag: schneller Modus im Plugin (`--paddle-mode fast`)

**Ergebnis:**
- **Umsetzung:** `ocrmypdf_paddle` hat zwei Modi. `accurate` (Standard) lässt RapidOCR die ganze Seite lesen. `fast` nimmt die Zeilen von Apple Vision, ordnet sie mit `order_lines()` und lässt nur Zitatzeilen von RapidOCR neu lesen.
- **Lesereihenfolge:** Der schnelle Modus ordnet so gut wie der genaue.
- **Tempo über den ganzen OCRmyPDF-Lauf:** 1,2- bis 1,7-mal schneller auf Scanseiten, 3,2-mal auf Vektorseiten.
- **Neuer Befund:** Der Textlayer des genauen Modus klebt Wörter zusammen, auch mit dem Code von `main`. Er ist dadurch im fertigen PDF deutlich schlechter als der schnelle Modus.

**Vorversuch ohne Plugin** (Apples Zeilen aus `apple-raw/`, 40 Vektorseiten, Rohtext):

| Variante | Wortgenauigkeit | Zitattreue | Sek./Seite | neu gelesene Zeilen |
|---|---:|---:|---:|---:|
| Apple + `order_lines()` | 96,2 % | 64,7 % | 0,70 | 0 % |
| Apple + `order_lines()`, Zitatzeilen neu gelesen | 96,4 % | 76,8 % | 0,84 | 8 % |
| Apple + `order_lines()`, alle Zeilen neu gelesen | 96,4 % | 80,4 % | 2,46 | 100 % |

Auf den Scanseiten ordnet `order_lines()` Apples Zeilen fast so gut wie RapidOCRs:

| Set | Median | verschränkte Seiten | Vollbreite falsch |
|---|---|---|---|
| t | 99,5 → 100,0 % | 6 → 2 | 21 → 2 |
| n | 97,8 → 100,0 % | 4 → 2 | 28 → 3 |
| m | 95,8 → 99,1 % | 10 → 5 | 33 → 2 |

**Wortboxen:** Visions Wortboxen reichen jeweils bis in die halbe Lücke zum Nachbarwort. Unverändert gerendert kamen auf t01, t05, t11 und n04 nur 0,3–2 % der Wörter getrennt aus `pdftotext -raw`. Jede Box wird deshalb an beiden Enden gekürzt, um 0,25 Zeilenhöhen und höchstens 30 % ihrer Breite. Damit waren es auf acht Prüfseiten 100 %.

**Lesereihenfolge im echten Lauf:** `reading_order.py run unsplit-paddle unsplit-paddle-fast --optimize 3`, Python-3.12-venv mit ocrmypdf 17.8.0, rapidocr 3.9.2, onnxruntime 1.26.0 und pyobjc-framework-Vision 12.2.1.

| Set | Workflow | Median | Mittel | Min | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt | nicht gefunden | Seitenprüfung fehlgeschlagen | Sek. gesamt |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| t (16) | `unsplit-paddle` | 100,0 % | 99,9 % | 99,1 % | 0 | 1 / 0 / 0 von 80 | 5 von 1351 | 0 | 171 |
| t (16) | `unsplit-paddle-fast` | 100,0 % | 99,8 % | 99,1 % | 2 | 2 / 0 / 6 von 80 | 30 von 1351 | 0 | 103 |
| n (13) | `unsplit-paddle` | 100,0 % | 99,3 % | 91,9 % | 2 | 0 / 0 / 2 von 79 | 8 von 1259 | 0 | 127 |
| n (13) | `unsplit-paddle-fast` | 100,0 % | 98,1 % | 76,7 % | 2 | 0 / 0 / 1 von 79 | 27 von 1259 | 0 | 104 |
| m (13) | `unsplit-paddle` | 99,8 % | 97,7 % | 76,3 % | 4 | 0 / 0 / 3 von 93 | 9 von 1575 | 0 | 145 |
| m (13) | `unsplit-paddle-fast` | 99,6 % | 99,6 % | 98,7 % | 3 | 0 / 0 / 0 von 93 | 24 von 1575 | 0 | 87 |

- **Besser im schnellen Modus:** m06 (100,0 statt 76,3 %).
- **Schlechter im schnellen Modus:** n09 (76,7 statt 91,9 %), die Seite mit Fragekästen und durchscheinendem Text am Rand.
- **Leichte Verschränkung:** t01 und t07 (99,5 und 99,3 %).
- **„Nicht gefunden“:** Der höhere Wert im schnellen Modus ist wieder teils Heimvorteil, denn die Wahrheitszeilen sind RapidOCR-Zeilen.
- **Tempo:** Der Gewinn ist auf den Scans kleiner als bei der reinen Erkennung. Mit `--optimize 3` und PDF/A kostet OCRmyPDF selbst einen festen Anteil pro Seite.

**Textlayer auf den 40 Vektorseiten:** `apple_vision.py textlayer`, OCRmyPDF mit `--force-ocr --optimize 0 --output-type pdf`, bewertet wird `pdftotext -raw` je Seite.

| Modus | Wortgenauigkeit | Reihenfolge (Median) | Zitattreue | Sek. gesamt | Sek./Seite |
|---|---:|---:|---:|---:|---:|
| `accurate` | 72,9 % | 74,7 % | 40,6 % | 225 | 5,63 |
| `fast` | 97,0 % | 98,4 % | 81,7 % | 70 | 1,74 |

**Befund zum genauen Modus:**
- **Symptom:** Im genauen Modus fallen 51–91 % der Wörter je Seite korrekt aus, obwohl RapidOCRs Rohtext derselben Seiten 93–100 % erreicht. `pdftotext` klebt Wörter zusammen, etwa „Dabeiistder Verein“ statt „Dabei ist der Verein“.
- **Nicht durch diese Änderung:** Mit dem unveränderten Plugin-Code von `origin/main` (`df4ea21`) ergibt dieselbe Seite denselben Text.
- **Warum es bisher nicht auffiel:** Die Lesereihenfolge-Messung vergleicht 4-Gramme ohne Leerzeichen und sieht den Fehler deshalb nicht.
- **Folge:** Der Fehler muss vor #71 behoben sein. Sonst misst der Benchmark den Textlayer des genauen Modus zu schlecht.

Der Vergleich der Zitattreue im fertigen PDF (fast 81,7 % gegen accurate 40,6 %) sagt deshalb vorerst nichts über die Erkennung. Auf dem Rohtext liegt RapidOCR allein bei 84,4 % (siehe oben).

**Folgeänderungen aus dem Review (noch nicht nachgemessen):**
- **Wortboxen in beiden Modi:** Das Kürzen der Wortboxen ist aus `apple.py` nach `hocr.render_page()` gewandert und gilt jetzt auch für RapidOCRs Wortboxen im genauen Modus. Ein Rendertest mit aneinanderstoßenden Wortboxen durch OCRmyPDFs fpdf2-Renderer reproduziert das Kleben („Dabeiistder Verein“) und trennt die Wörter mit dem Kürzen. Die Tabelle oben ist vor dieser Änderung gemessen.
- **Neu lesen:** Der Ausschnitt folgt jetzt der Zeile statt ihrer achsenparallelen Box. RapidOCRs Lesung ersetzt Visions Text nur ab Score 0,8 und Ähnlichkeit 0,6. Beides kann die Zitattreue des schnellen Modus leicht verschieben.

## Nachtrag 2026-09-27 (23): Lesereihenfolge — Verschränkung auf eindeutig platzierten Zeilen (#115)

**Ergebnis: keep split mode.** Die neue Verschränkungsprüfung beseitigt das Artefakt der wiederholten Schlüssel auf n04, m07, m10 und m11. m06 bleibt verschränkt. n09 bleibt ebenfalls verschränkt, dort aber als bekannter Fehlalarm: Die rechte Spalte besteht zu mehr als der Hälfte aus wiederholten Fundstellen, und die Prüfung fällt für diese Seite auf die alte Regel zurück. Das Gate scheitert damit auf den Prüfseiten aus Nachtrag 20 an 2 nicht gefundenen Vollbreite-Zeilen und an n09, auf denen aus Nachtrag 21 an 3 nicht gefundenen Vollbreite-Zeilen und an m06. Die Gate-Kriterien in `decide()` sind unverändert.

Vorgänger: Nachtrag 20 und 21 (Befund), Issue #115.

### Änderung der Metrik

**Befund:** `score_page()` vergibt gleiche oder mehrfach vorkommende Schlüssel der Reihe nach. Ein Schlüssel, der im Text zweimal steht, landet dabei oft in der anderen Spalte. Eine einzige solche Zeile ergibt zwei scheinbare Spaltenwechsel. Drei Wege dahin:
- **Wiederholte Fundstellen:** „Hemmer/Wüst, Basics Zivilrecht, Band 1“ auf n09, „§ 313 BGB, vgl. auch BGH …“ auf m11, „§ 644 I S. 1 BGB?“ auf t07.
- **Phrase über eine Zeilengrenze:** Auf m10 beginnt eine rechte Zeile mit „Lebensgemeinschaft und damit auch“, links steht dieselbe Folge über zwei Zeilen verteilt. Die Normalisierung entfernt Zeilenumbrüche. Der längere rechte Schlüssel greift zuerst und nimmt die linke Stelle. Deshalb waren m07 und m10 auch in `order_lines` auf der Wahrheitsgeometrie und in allen Split-Workflows verschränkt, obwohl dort keine Zeile zerfällt.
- **Falsch gelesene oder zerfallene Zeilen:** Wird eine lange Zeile nicht gefunden, beansprucht sie ihre Stelle nicht. Kürzere Schlüssel mit denselben Wörtern greifen dann dorthin („Fixgeschäft“ auf n04). Auf t01 im schnellen Modus passt eine linke Fußnote nur zu 64 % auf ein ähnliches Zitat der rechten Spalte.

**Neue Regel:** Über Verschränkung entscheiden die Zeilen, deren Platz eindeutig ist:
- der Schlüssel kommt in der Wahrheit einmal vor,
- der Text enthält genau eine fast vollständige Kopie davon (mindestens 80 % der 4-Gramme, dieselbe Schwelle wie für „doppelt“),
- die Zeile wurde dieser Kopie zugeordnet.

**Rückfall:** Behält eine Spalte eines Abschnitts weniger als die Hälfte ihrer gefundenen Zeilen als eindeutig, wird der Abschnitt wie bisher auf allen gefundenen Zeilen geprüft (`fallback_sections` in `score.json`).
- **Anlass:** Das Review von PR #122 zeigte die Lücke ohne Rückfall. Eine Spalte mit etwa zwei Lesefehlern je 40 Zeichen fällt ganz unter die 80-%-Schwelle. Ohne Rückfall entschieden dann nur die Zeilen der sauberen Spalte, und eine zeilenweise gelesene Seite galt als nicht verschränkt. Dasselbe gilt für eine doppelt ausgegebene Spalte, deren Zeilen alle zwei vollständige Kopien haben.
- **Folge:** Mit dem Rückfall ist ein Fehlalarm möglich, eine übersehene Verschränkung nicht.
- **Warum nicht „nicht prüfbar“:** Die Alternative wäre, solche Seiten als „nicht prüfbar“ zu markieren und in `decide()` als Fehlschlag zu werten. Das hätte `decide()` geändert. Der Rückfall lässt `decide()` unberührt und wirkt im Gate gleich streng.
- **Grenze der Hälfte:** Die Hälfte wurde vor dem Neubewerten festgelegt und nicht nachjustiert.

**Beibehalten:** Alle Zeilen zählen weiter für die Ordnungsgenauigkeit, „nicht gefunden“ und „doppelt“. Median, Mittel, Min und alle Vollbreite-Werte bleiben auf jeder Seite unverändert, geändert hat sich nur „verschränkte Seiten“.

**Warum diese Regel:** Sie braucht nur, was `score` ohnehin hat, den Text und die Wahrheit. Eine Prüfung der Regionsreihenfolge bräuchte die Zeilengeometrie des echten Laufs, die im Ausgabe-PDF nicht als Regionen vorliegt. Zwei einfachere Varianten scheitern:
- **Jeder Treffer ab 50 % als Mehrdeutigkeit:** Diese Variante schloss auch Zeilen mit gemeinsamer Formulierung aus („erste Zeile links oben“ / „zweite Zeile links unten“) und übersah echte Verschränkungen in den synthetischen Tests.
- **Laut Review jede Zeile mit höchstens einer vollständigen Kopie zulassen:** Damit kommen Artefakte zurück, `unsplit-paddle` im m-Set auf 2 Seiten und `split-tesseract` auf 1 Seite.

**Tests:** `bench/test_reading_order.py` prüft:
- **Richtige Spaltenfolge:** eine über zwei Zeilen verteilte Phrase und eine falsch gelesene Zeile, beide nicht verschränkt. Beide Tests scheitern mit der alten Metrik.
- **Echte Verschränkung:** dieselbe Phrase, zeilenweise gelesen oder mit der rechten Spalte zuerst.
- **Verrauschte rechte Spalte:** zeilenweise gelesen verschränkt (Rückfall), in Spaltenfolge nicht verschränkt.
- **Doppelt ausgegebene rechte Spalte:** zeilenweise gelesen verschränkt.

### Neu bewertete Läufe

Keine Seite ist neu gelaufen. `score` bewertete die vorhandenen Ausgabe-PDFs und Wahrheitszeilen mit alter und neuer Metrik, Repo-Stand `2003574` plus diese Änderung, `score` in `~/.venvs/docling`:
- **t (16 Seiten) und n (13 Seiten):** die Läufe `unsplit-paddle` und `unsplit-paddle-fast` aus Nachtrag 22.
- **m (13 Seiten):** alle Workflows aus Nachtrag 21, dazu `unsplit-paddle-fast` aus Nachtrag 22.

Die Split-Läufe zu t und n lagen nicht mehr vor. Ihre Mediane stammen aus Nachtrag 19 und 20; die Metrikänderung berührt sie nicht.

Verschränkte Seiten, alte → neue Metrik:

| Set | Workflow | alt | neu | nicht mehr verschränkt | weiter verschränkt |
|---|---|---:|---:|---|---|
| t | `unsplit-paddle` | 0 | 0 | – | – |
| t | `unsplit-paddle-fast` | 2 | 0 | t01, t07 | – |
| t | `rapidocr-order` | 10 | 10 | – | t01–t10 |
| t | `order_lines` | 0 | 0 | – | – |
| n | `unsplit-paddle` | 2 | 1 | n04 | n09 (Rückfall) |
| n | `unsplit-paddle-fast` | 2 | 1 | n04 | n09 (Rückfall) |
| n | `rapidocr-order` | 10 | 10 | – | wie bisher |
| n | `order_lines` | 2 | 2 | – | n04, n09 |
| m | `split-apple` | 2 | 0 | m07, m10 | – |
| m | `split-tesseract` | 3 | 0 | m07, m10, m11 | – |
| m | `unsplit-apple` | 10 | 8 | m07, m10 | m01, m03, m04, m05, m06, m08, m11, m12 |
| m | `unsplit-tesseract` | 9 | 7 | m09, m11 | m04, m06, m07, m08, m10, m12, m13 |
| m | `split-paddle` | 2 | 0 | m07, m10 | – |
| m | `unsplit-paddle` | 4 | 1 | m07, m10, m11 | m06 |
| m | `unsplit-paddle` (Lauf aus Nachtrag 22) | 4 | 1 | m07, m10, m11 | m06 |
| m | `unsplit-paddle-fast` | 3 | 0 | m07, m09, m10 | – |
| m | `rapidocr-order` | 13 | 13 | – | alle |
| m | `order_lines` | 4 | 2 | m07, m10 | m03, m06 |

**Rückfall:** Er greift nur auf n09, in jedem Workflow, auch in `order_lines` auf der Wahrheitsgeometrie. Die rechte Spalte hat dort 17 gefundene Zeilen, davon 8 eindeutig. Die übrigen sind Fundstellen, die in der Spalte mehrfach vollständig stehen. Auf n09 bleibt es also beim Fehlalarm aus Nachtrag 20: Die Debug-Reihenfolge des echten Laufs ist dort regionsweise richtig. Im m- und im t-Set greift der Rückfall auf keiner Seite.

**Was weiter als verschränkt gilt:**
- **m06 (`unsplit-paddle`, `order_lines`):** echt, die ganze Seite wird zeilenweise über beide Spalten gelesen (Ursache in Nachtrag 21, #114).
- **n07 vor der #94-Korrektur:** echt. `order_lines` von `23bb560^1` auf der Wahrheitsgeometrie ergibt 97,7 % und bleibt mit neuer Metrik verschränkt. Die PDFs des echten Laufs aus Nachtrag 20 lagen nicht mehr vor. Der Lauf aus Nachtrag 22 enthält die Korrektur, dort ist n07 mit beiden Metriken nicht verschränkt.
- **n09:** Fehlalarm über den Rückfall (siehe oben). Im schnellen Modus stehen dort zusätzlich Fragezeilen der rechten Spalte eindeutig zugeordnet zwischen Zeilen der linken (76,7 %, Nachtrag 22). Das ist dort ein echter Fehler.
- **n04, n09 und m03 in `order_lines` auf der Wahrheitsgeometrie:** echt, kein Steg auf dem nicht entzerrten Bild (Nachtrag 20 und 21).

**Neu erkannte Artefakte:** t01 und t07 im schnellen Modus, in Nachtrag 22 noch als „leichte Verschränkung“ geführt, gehen auf dieselben Muster zurück:
- **t01:** Eine linke Fußnote passt nur zu 64 % auf ein ähnliches Zitat der rechten Spalte und wurde dort platziert.
- **t07:** „§ 644 I S. 1 BGB?“ steht zweimal vollständig im Text.

### Gate für `unsplit-paddle` mit neuer Metrik

| Set | Median | beste Split-Baseline | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt | Seitenprüfung | Entscheidung |
|---|---:|---:|---:|---|---:|---|
| n (13) | 100,0 % | 94,8 % | 1 (n09) | 0 / 0 / 2 von 79 | 0 | keep split mode (2 nicht gefunden, n09 verschränkt) |
| m (13) | 99,8 % | 95,8 % | 1 (m06) | 0 / 0 / 3 von 93 | 0 | keep split mode (3 nicht gefunden, m06 verschränkt) |

Das t-Set ist die Entwicklungsmenge und entscheidet nicht. Dort bleibt 1 Vollbreite-Zeile falsch (Lauf aus Nachtrag 22).

### Einschränkungen

- **Einzelne mehrdeutige Zeilen:** Eine einzelne mehrdeutige Zeile, die wirklich in der falschen Spalte steht, fällt nicht mehr als Verschränkung auf, nur noch in der Genauigkeit. Das gilt, solange ihre Spalte mindestens zur Hälfte aus eindeutigen Zeilen besteht. Verrauschte oder doppelt ausgegebene Spalten fallen auf die alte Regel zurück und werden weiter erkannt.
- **Kurze Zeilen in längeren:** Eine kurze Zeile, deren Text auch in einer längeren Zeile steht, entscheidet nie mit. Ihre zweite Kopie zählt, auch wenn die längere Zeile sie beansprucht.
- **Doppelte Ausgabe:** Eine doppelt ausgegebene Spalte zählt weiter unter „doppelt“. Als verschränkt gilt sie nur, wenn die Prüfung auf allen Zeilen einen Spaltenwechsel findet. `decide()` wertet „doppelt“ nur für Vollbreite-Zeilen.
- **Fehlalarm auf n09:** Seiten, deren Spalte überwiegend aus wiederholten Fundstellen besteht, sind mit dieser Metrik nicht entscheidbar und fallen auf den alten Fehlalarm zurück.
- **Nicht gefunden bleibt:** Die fehlenden Vollbreite-Zeilen sind Erkennungsunterschiede des echten Laufs (Nachtrag 20 und 21) und von dieser Änderung nicht berührt.

## Nachtrag 2026-09-28 (24): Lesereihenfolge — Kopf und Fuß bei der Stegsuche (#114) und dritte Prüfseiten

**Ergebnis: keep split mode.** Die #114-Korrektur trägt: m06 wird spaltenweise gelesen, und auf den neuen Seiten tritt dieselbe Ursache auf q11 auf und ist dort behoben. Auf den 13 neuen Seiten bleiben aber zwei Gate-Kriterien verletzt: 2 Vollbreite-Zeilen stehen falsch (q06, q07), und q03 gilt als verschränkt. Beides sind echte Ordnungsfehler mit neuen Ursachen (#124, #125). `--engine paddle --split-columns` bleibt der unterstützte Befehl.

Plan: `docs/paddle-textlayer.md`, Schritt 3. Vorgänger: Nachtrag 21 (Befund m06) und 23 (Metrik).

### Korrektur (`f33edd7`)

**Befund auf m06:** Bestätigt wie in #114 beschrieben. Die Zeilenboxen der großen Kursivschrift berühren sich (`_leading()` = 0), die Schwelle für eine Bandlücke liegt bei einer Zeilenhöhe (60 px). Weder über der Rubrikzeile noch über der Fußzeile liegt eine solche Lücke, `_bands()` ergibt auf der Wahrheitsgeometrie 0 / 118 / 0 Zeilen. Die fünf Zeilen der Städteliste und die Fußzeile kreuzen den Steg: 6 kreuzende Zeilen gegen eine Toleranz von 5,9 (5 % von 118 schmalen Zeilen). `_gutter()` findet keinen Steg. Die Zahlen in #114 (0 / 119 / 0, Toleranz 5,95) stammen aus dem echten `unsplit-paddle`-Lauf aus Nachtrag 21, der die entzerrte Seite neu erkennt und eine Zeile mehr liefert; beide Angaben stimmen für ihre Geometrie, die Ursache ist dieselbe.

**Änderung:** `_gutter()` zählt kreuzende Zeilen nur noch auf schmalen Zeilen, deren Mitte zwischen den oberen 22 % (`HEADER_SHARE`) und den unteren 12 % (`FOOTER_SHARE`) der Seite liegt. Die Toleranz bleibt 5 % aller schmalen Zeilen. Seiten mit weniger als 8 schmalen Zeilen zwischen diesen Anteilen zählen Kreuzungen wie bisher auf allen schmalen Zeilen. Alles andere bleibt: Nach der Stegsuche nehmen `_column_bands()` die Städteliste in den Kopf und `_sections()` die Fußzeile als Vollbreite-Zeile ans Ende.

**Tests:** ein synthetischer Test in `ocrmypdf_paddle/test/test_paddle_ordering.py` in der Form von m06 (große Zeilen, sich berührende Boxen, Städteliste und Fußzeile über dem Steg); er scheitert mit dem Stand von `main`. 144 Paddle-Tests und `make test-fast` bestehen.

**Nachtrag aus dem Review von PR #126:** Die erste Fassung (`f33edd7`) nahm auch die Toleranz nur auf den Zeilen zwischen den Anteilen, also 5 % von weniger Zeilen. Das verschärfte die Toleranz auf jeder gewöhnlichen Zweispalterseite um 20–35 %. Ein synthetischer Fall mit vier zentrierten Überschriften zwischen fünf Spaltenbereichen (84 schmale Zeilen, 4 Kreuzungen) wurde damit zeilenweise gelesen; `main` erlaubt 4,2 Kreuzungen und liest ihn spaltenweise. Die Toleranz bezieht sich wieder auf alle schmalen Zeilen, der Fall ist als Regressionstest aufgenommen (er scheitert mit `f33edd7`). Die Änderung folgt aus einem synthetischen Fall, nicht aus einer Prüfseite. Sie ändert kein Ergebnis: `order_lines` auf der Wahrheitsgeometrie ist auf allen 55 Seiten (t, n, m, q) gleich wie mit `f33edd7`, und `order_lines` auf den Zeilen des echten `unsplit-paddle`-Laufs ergibt auf allen 13 q-Seiten dieselbe Reihenfolge. Alle Zahlen unten gelten deshalb unverändert auch für die endgültige Fassung; die Prüfseiten bleiben ungesehen im Sinne der Regel.

**42 gesehene Seiten, `order_lines` auf der Wahrheitsgeometrie, alt → neu:** Keine Seite wird schlechter, keine Vollbreite-Zeile kommt falsch hinzu.
- **m06:** 76,3 %* → 100,0 %.
- **n04:** 78,0 %* → 98,9 %. **n09:** 76,0 %* → 94,0 %*, bleibt über den Rückfall aus Nachtrag 23 verschränkt. Auf beiden Seiten verhinderte bisher die Kopfzeile den Steg auf dem nicht entzerrten Bild (Nachtrag 20).
- **m03:** unverändert 76,4 %*. Dort kreuzen Zeilen den Steg in der Seitenmitte, die Korrektur berührt das nicht.
- **Übrige 38 Seiten:** unverändert.

Diese Seiten haben den Fehler gezeigt oder waren schon bekannt; entschieden wird auf den neuen Seiten.

### Neue Prüfseiten (`fae0222`)

**Set:** `bench/reading_order_holdout3.json`, 13 Zweispalterseiten aus 13 Dokumenten, die in keinem der drei bisherigen Sets vorkommen; auch die Original-Scans dieser Dokumente in `raw/assets/` sind ausgeschlossen.
- **Auswahl:** nach dem Commit der Korrektur, auf Übersichtsbildern. Zwei Seiten mit der „juris by hemmer“-Anzeige (Logo links, Text rechts) wurden vor dem Zeichnen der Regionen durch gewöhnliche Zweispalterseiten ersetzt, weil die Reihenfolge innerhalb der Anzeige nicht eindeutig ist.
- **Seitenarten:** Fußnoten nur rechts (q01, q02, q05) oder nur links (q03, q06), auf gleicher (q12, q13) oder fast gleicher Höhe (q11), weit auseinander (q07); rechte Spalte endet in der Seitenmitte (q04, q10); Zeilen in Einzelwörter zerlegt (q03, q06); spaltenbreite Überschriften in einer Spalte (q06, q09, q10, q13); schiefe rechte Spalte (q10); ein Klausurenkurs-Kopf (q13).
- **Vollbreite-Überschrift zwischen zwei Spaltenbereichen (#120):** nicht gefunden. Gesucht wurde auf Übersichtsbildern und maschinell in den Textschichten aller unbenutzten Dokumente (Zeile über die Seitenmitte, darüber und darunter Zeilen beider Spalten). Alle Treffer waren Sachverhaltsseiten in einer Spalte. Die Seitenart bleibt nur synthetisch getestet; #120 bleibt offen.
- **Große Schrift wie m06:** keine Seite in großer Kursivschrift gefunden. q11 hat aber dieselbe Lage wie m06: `_bands()` trennt nichts ab (0 / 132 / 0), Städteliste, Rubrikzeile und Fußzeile kreuzen den Steg (7 gegen 6,6).

**Ablauf:** wie in Nachtrag 20 und 21. Regionen auf den Rasterbildern gezeichnet, Zeilen nahe einer Regionsgrenze als Text geprüft, Overlays von Hand geprüft; keine erkannte Zeile liegt außerhalb aller Regionen. Die Wahrheit wurde committet, erst danach liefen `run` und `score`.

**Umgebung:** Repo-Stand `fae0222`. Shell-Workflows mit `ocrmypdf` aus `~/.venvs/ocrmypdf`, Paddle-Workflows, `recognize` und `score` in `~/.venvs/docling`, `run --optimize 3`, Netz über einen toten Proxy-Port gesperrt. Modelle und übrige Versionen wie in Nachtrag 19. Kein Lauf zeigt einen Engine-Fallback. Bewertet mit der Metrik aus Nachtrag 23.

### Messwerte

| Workflow | Seiten | Median | Mittel | Min | Median (gemeinsame Zeilen) | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 96) | nicht gefunden (von 1407) | doppelt | Seitenprüfung fehlgeschlagen | Größe |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `split-apple` | 13 | 94,9 % | 94,7 % | 91,0 % | 94,8 % | 0 | 70 / 0 / 2 | 8 | 43 | 0 | 8,5 MB |
| `split-tesseract` | 13 | 94,7 % | 94,5 % | 91,5 % | 94,7 % | 0 | 73 / 0 / 5 | 21 | 40 | 0 | 8,5 MB |
| `unsplit-apple` | 13 | 97,6 % | 95,4 % | 73,6 % | 97,5 % | 6 | 14 / 0 / 1 | 10 | 42 | 0 | 7,8 MB |
| `unsplit-tesseract` | 13 | 84,3 % | 86,3 % | 71,2 % | 84,5 % | 10 | 0 / 0 / 5 | 40 | 26 | 0 | 7,8 MB |
| `split-paddle` | 13 | 94,9 % | 94,8 % | 91,7 % | 94,8 % | 0 | 69 / 0 / 3 | 4 | 42 | 0 | 8,5 MB |
| `unsplit-paddle` | 13 | 100,0 % | 99,6 % | 97,9 % | 100,0 % | 1 | 2 / 0 / 0 | 0 | 43 | 0 | 8,8 MB |
| `rapidocr-order` | 13 | 77,4 % | 77,5 % | 73,9 % | 77,6 % | 13 | 0 / 0 / 0 | 0 | 30 | – | – |
| `order_lines` | 13 | 100,0 % | 99,6 % | 97,9 % | 100,0 % | 1 | 1 / 0 / 0 | 0 | 43 | – | – |

Je Seite (`*` = Textspalten verschränkt):

| Seite | `split-apple` | `split-tesseract` | `unsplit-apple` | `unsplit-tesseract` | `split-paddle` | `unsplit-paddle` | `rapidocr-order` | `order_lines` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q01 | 94,7 % | 94,7 % | 99,1 % | 92,8 %* | 94,7 % | 100,0 % | 77,2 %* | 100,0 % |
| q02 | 94,8 % | 94,8 % | 90,9 %* | 100,0 % | 94,8 % | 100,0 % | 78,6 %* | 100,0 % |
| q03 | 94,9 % | 94,9 % | 97,4 %* | 82,9 %* | 94,9 % | 97,9 %* | 79,3 %* | 97,9 %* |
| q04 | 91,0 % | 91,5 % | 98,6 % | 88,8 %* | 91,7 % | 100,0 % | 73,9 %* | 100,0 % |
| q05 | 99,0 % | 99,0 % | 99,1 % | 71,2 %* | 99,0 % | 99,9 % | 77,4 %* | 99,9 % |
| q06 | 95,0 % | 93,3 % | 96,4 %* | 78,2 %* | 95,6 % | 98,5 % | 78,3 %* | 99,2 % |
| q07 | 95,0 % | 95,0 % | 99,2 % | 84,3 %* | 95,0 % | 99,2 % | 77,4 %* | 99,2 % |
| q08 | 94,8 % | 94,6 % | 99,1 % | 79,2 %* | 94,8 % | 100,0 % | 78,2 %* | 100,0 % |
| q09 | 93,6 % | 93,9 % | 99,0 % | 91,8 %* | 93,9 % | 100,0 % | 77,0 %* | 100,0 % |
| q10 | 95,1 % | 93,9 % | 73,6 %* | 99,4 % | 95,1 % | 100,0 % | 74,2 %* | 100,0 % |
| q11 | 95,1 % | 95,0 % | 97,6 %* | 97,2 % | 95,1 % | 100,0 % | 81,0 %* | 100,0 % |
| q12 | 95,3 % | 95,3 % | 93,5 %* | 79,6 %* | 95,3 % | 100,0 % | 79,4 %* | 100,0 % |
| q13 | 92,3 % | 92,3 % | 96,9 % | 76,3 %* | 92,3 % | 98,8 % | 75,5 %* | 98,8 % |

### Befunde

**Gate für `unsplit-paddle`:**
- **Median:** 100,0 % gegen die beste Split-Baseline 94,9 % (`split-apple`). Das Kriterium ist erfüllt.
- **Seitenprüfungen:** Seitenzahl und B5 bestehen auf allen 13 Seiten.
- **Vollbreite-Zeilen nicht gefunden oder doppelt:** keine. Erstmals fehlt im echten Lauf keine Kopfzeile.
- **Vollbreite-Zeilen falsch:** Das Kriterium ist verfehlt, 2 von 96. Beide Male wird der rechte Teil der Rubrikzeile („Fall N - Lösung - Seite M“) als erste Zeile der rechten Spalte gelesen, mit zwei verschiedenen Ursachen (#124):
  - **q07 (Wahrheitsgeometrie und echter Lauf):** Die Rubrikzeile steht 63 px über dem ersten Spaltenpaar, die Schwelle aus der #94-Korrektur liegt bei 1,5 Zeilenabständen (70 px). Die Zeile ist schief, ihr rechter Teil sitzt 30 px tiefer als der linke, und gemessen wird vom tieferen. Keine Zeile der Rubrikzeile kreuzt den Steg, sie bleibt im Rumpf.
  - **q06 (nur echter Lauf):** Auf dem entzerrten Bild zerfällt die rechte Spalte weitgehend in Einzelwörter. `_right_edge()` nimmt den Median der Anfänge der vollen Zeilen und landet bei 1714 statt etwa 1380 px. Der rechte Rubrikteil (Anfang bei 1735 px) gilt damit als Zeile am Spaltenrand, die Rubrikzeile als erstes Spaltenpaar, und der Kopf endet darüber.
- **Keine Verschränkung:** Das Kriterium ist verfehlt, q03 gilt als verschränkt, in `unsplit-paddle` und in `order_lines`, jeweils 97,9 %. Echter Fehler (#125): Die Seite ist unten abgeschnitten und hat Fußnoten nur links, ohne Fußzeile. Die unterste seitenweite Lücke liegt über diesen Fußnoten, sie bilden das Fußband. `_column_bands()` gibt Fußzeilen nur an die Spalten zurück, solange sie ein Spaltenpaar enthalten; Fußnoten einer Spalte tun das nie und werden nach der rechten Spalte gelesen. Alle übrigen Regionen stehen in der richtigen Reihenfolge. Auf q01, q02 und q05 (Fußnoten nur rechts, darunter eine Fußzeile) tritt das nicht auf.
- **#114 selbst:** m06-Lage auf q11 bestätigt. `order_lines` mit dem Stand vor der Korrektur liest q11 zeilenweise über beide Spalten (81,2 %*), mit der Korrektur 100,0 %; der echte Lauf ebenfalls 100,0 %. Auf den übrigen 12 neuen Seiten ändert die Korrektur `order_lines` nicht.
- **Metrik:** Der Rückfall aus Nachtrag 23 greift auf keiner der neuen Seiten.

**Split-Baselines:** 69–73 Vollbreite-Zeilen falsch, Median 94,7–94,9 %; derselbe Kopfschnitt wie in Nachtrag 19 bis 21.

**Native ungeteilte OCR:** keine Alternative. Apple verschränkt 6 Seiten, Tesseract 10.

### Einschränkungen und nächster Schritt

- **Keine Nachjustierung auf diesen Seiten:** Die Ursachen auf q03, q06 und q07 sind beschrieben (#124, #125), aber nicht behoben. Eine Korrektur entstünde an diesen Seiten und bräuchte wieder eigene, ungesehene Seiten.
- **Fehlende Seitenart (#120):** Eine Vollbreite-Überschrift zwischen zwei Spaltenbereichen fand sich im Bestand nicht; sie ist weiter nur synthetisch getestet.
- **Wahrheit auf schiefer Spalte:** Auf q10 ist die rechte Spalte gegen die linke gedreht. Die Wahrheit liest Zeilen nach der Höhe ihres linken Endes; das an der rechten Kante abgetrennte „vor,“ der ersten Zeile steht deshalb vor seiner Zeile. `order_lines` und `unsplit-paddle` erreichen dort trotzdem 100,0 %.
- **Laufzeit:** `unsplit-paddle` brauchte 138 s für die 13 Seiten, `split-paddle` 115 s; nur ein Richtwert, gemessen wird in Schritt 5.

## Nachtrag 2026-09-28 (25): Lesereihenfolge — Rubrikzeile, Einzelwörter und einspaltige Fußnoten (#124, #125) und vierte Prüfseiten

**Ergebnis: keep split mode.** Die Korrektur behebt q03, q06 und q07 und auf den neuen Seiten zwei weitere Rubrikzeilen (r02, r06 in `order_lines`, r06 auch im echten Lauf). Auf den 13 neuen Seiten steht keine Vollbreite-Zeile mehr falsch. Zwei Gate-Kriterien bleiben verletzt: 3 Kopfzeilen fehlen im echten Lauf (Erkennung), und r07 gilt als verschränkt, mit einer neuen Ursache (#127). `--engine paddle --split-columns` bleibt der unterstützte Befehl.

Vorgänger: Nachtrag 24 (Befund), Issues #124 und #125.

### Korrektur (`a3a911b`)

**Befund:** Bestätigt wie in #124 und #125 beschrieben.
- **q07:** „Familienrecht“ (Mitte 376 px) und „Fall 2 - Lösung - Seite 3“ (406 px) überlappen sich senkrecht, stehen aber 30 px versetzt. Vom tieferen Teil gemessen liegt die Zeile 64 px über dem ersten Spaltenpaar (470 px), die Schwelle ist 1,5 × 46,9 = 70,3 px.
- **q06 (echter Lauf):** Keine Box der rechten Spalte erreicht 0,7 der Spaltenbreite, `_right_edge()` nimmt den Median aller Wortanfänge (1714 px). Zusätzlich ist dort der Zeilenabstand kaputt: Die Wörter einer Zeile liegen 1–5 px auseinander, `_pitch()` ergibt 1,2 px. Auf q03 (Wahrheitsgeometrie) ebenso 1,3 px.
- **q03:** Das Fußband enthält nur die vier Zeilen der linken Fußnoten 7 und 8, kein Spaltenpaar.

**Änderung:**
- **Rubrikzeile:** Die unterste gewachsene Kopfzeile wird an ihrem oberen Teil gemessen (kleinste Mitte der Boxen neben der untersten Box mit höchstens 25 % abweichender Höhe), so wie das erste Spaltenpaar. q07: 94 px ≥ 70,3 px.
- **Einzelwörter:** `_edge()` (vorher `_right_edge()`) und `_pitch()` rechnen auf visuellen Zeilen (`_row_groups()`), eine in Wörter zerfallene Zeile zählt als eine Zeile ab ihrem ersten Wort.
- **Einspaltige Fußnoten:** Führende Fußzeilen gehen auch dann an ihre Spalte zurück, wenn sie alle auf einer Seite des Stegs stehen, die erste Box eine Fußnotenziffer ist (höchstens eine Zeilenhöhe breit, mindestens eine Viertelzeile links der Textkante der Spalte, daneben ihr Text an der Kante; die Ziffer steht oft etwas höher und bildet dann eine eigene Zeile, so auf q03) und jede Zeile an der Textkante beginnt. Seitenzahlen, Randmarken („I“ auf m07), linksbündige oder rechtsbündige Fußteile haben keine hängende Ziffer und bleiben im Fuß. Die in #125 vorgeschlagene Bedingung „keine spätere Zeile kreuzt den Steg“ wurde nicht übernommen: Die Schleife endet ohnehin an der ersten kreuzenden Zeile, und Fußnoten über einer zentrierten Fußzeile gehören ebenso in ihre Spalte.

**Grenze:** Einspaltige Fußnoten, deren Ziffer mit dem Text in einer Box steht oder die keine Ziffer haben, bleiben weiter im Fußband.

**Tests:** fünf synthetische Tests in `ocrmypdf_paddle/test/test_paddle_ordering.py`: schiefe Rubrikzeile (q07), rechte Spalte in Zeilendritteln (q06), eingerückte erste Spaltenzeile neben einer in Wörter zerfallenen linken Spalte (Zeilenabstand), linke Fußnoten ohne Fußzeile (q03), dazu einseitige Fußteile, die im Fuß bleiben (rechtsbündiger Teil, Randmarke, Seitenzahl an der linken und rechten Textkante). Die ersten vier scheitern mit `main`. Zwei weitere Regressionstests aus dem Review folgen unten. Gegenproben ohne Rückschritt gegenüber `main`: eingerückte erste Zeile mit Versatz −20…+20 px und 3–10 Zeilenhöhen Einzug (88 Fälle), einzelne Fußbox an 44 x-Positionen in drei Höhen (132 Fälle), zweiteilige Kopfzeile mit Abstand, Schräglage ±30 px und drei Höhen (225 Fälle; wo `main` den Kopf als Kopf liest, tut es die Korrektur auch; in 4 Fällen mit höherem rechtem Teil liest sie beide Teile im Kopf, aber den rechten zuerst, wo `main` ihn in die rechte Spalte stellt). 149 Paddle-Tests und `make test-fast` bestehen.

**Nachtrag aus dem Review von PR #128:** Die erste Fassung (`a3a911b`) hatte zwei synthetische Rückschritte gegenüber `main`:
- **Fußnotenregel zu weit:** Sie verlangte nur, dass jede Zeile an der Textkante beginnt und eine Zeile ein Drittel der Spalte einnimmt. Ein linksbündiger Fußteil (eine Zeile „Kurs …“ oder zwei Zeilen Copyright und Kurs) wurde damit zwischen die Spalten gelesen. Jetzt ist die hängende Fußnotenziffer Bedingung (siehe oben).
- **Kopfmessung bei gemischter Größe:** Neben einer hohen linken Überschrift (60–100 px) und einer eingerückten rechten Zeile normaler Größe in der ersten Spaltenzeile wurde vom Mittelpunkt der kleineren Box gemessen; in 12 von 108 Fällen einer Parameterreihe kam die erste Zeile dadurch in den Kopf. Jetzt zählen nur Teile ähnlicher Höhe.

Beide Fälle sind als Regressionstests aufgenommen (sie scheitern mit `a3a911b` und bestehen mit `main` und der endgültigen Fassung); 151 Paddle-Tests und `make test-fast` bestehen. Die Review-Parameterreihen zeigen keinen Fall mehr, den `main` richtig und die Korrektur falsch liest. Die Änderung folgt aus synthetischen Fällen, nicht aus einer Prüfseite, und ändert kein Ergebnis: `order_lines` ergibt auf allen 94 Zeilensätzen (55 gesehene Seiten auf der Wahrheitsgeometrie, 13 q- und 13 r-Seiten im echten Lauf, 13 r-Seiten auf der Wahrheitsgeometrie) exakt dieselbe Reihenfolge wie mit `a3a911b`. Alle Zahlen dieses Nachtrags gelten deshalb unverändert für die endgültige Fassung; keine r-Seite hat sich geändert.

**55 gesehene Seiten (t, n, m, q), `order_lines` auf der Wahrheitsgeometrie und auf den Zeilen des echten `unsplit-paddle`-Laufs der q-Seiten, alt → neu:** Keine Seite wird schlechter, alle übrigen Seiten ergeben dieselbe Bewertung.
- **q03:** 97,9 %* → 98,6 % (Wahrheitsgeometrie und echter Lauf).
- **q06 (echter Lauf):** 98,5 %, 1 Vollbreite-Zeile falsch → 99,2 %, keine.
- **q07:** 99,2 %, 1 Vollbreite-Zeile falsch → 100,0 % (Wahrheitsgeometrie und echter Lauf).

### Neue Prüfseiten (`6db7298`)

**Set:** `bench/reading_order_holdout4.json`, 13 Zweispalterseiten aus 13 Dokumenten, die in keinem der vier bisherigen Sets vorkommen, auch nicht als Original-Scan in `raw/assets/` oder als zweite Fassung desselben Falls; keine Anzeigenseiten.
- **Auswahl:** nach dem Commit der Korrektur, auf Übersichtsbildern, je Dokument eine Seite.
- **Seitenarten:** Fußnoten nur links mit Fußzeile (r11); lange rechte Fußnoten weit über der linken (r03); auf gleicher Höhe (r01, r07, r09, r12, r13) oder verschieden hoch (r02, r04, r05, r06, r08); schiefe Rubrikzeile (r06, r07); rechte Spalte endet in der Seitenmitte (r10); graue spaltenbreite Überschriften (r10, r11); Zeilen in Einzelwörter zerlegt (r01, r07, r13); Klausurenkurs-Kopf (r13); dunkler Rand (r08).
- **Vollbreite-Überschrift zwischen zwei Spaltenbereichen (#120):** auf den Übersichtsbildern der 13 Dokumente nicht gefunden; #120 bleibt offen.

**Ablauf:** wie in Nachtrag 24. Regionen auf den Rasterbildern gezeichnet, Zeilen nahe einer Regionsgrenze als Text geprüft, Overlays von Hand geprüft; keine erkannte Zeile liegt außerhalb aller Regionen. Die Wahrheit wurde committet, erst danach liefen `run` und `score`.

**Umgebung:** Repo-Stand `6db7298`. Shell-Workflows mit `ocrmypdf` aus `~/.venvs/ocrmypdf`, Paddle-Workflows, `recognize` und `score` in `~/.venvs/docling`, `run --optimize 3`, Netz über einen toten Proxy-Port gesperrt. Kein Lauf zeigt einen Engine-Fallback. Bewertet mit der Metrik aus Nachtrag 23.

### Messwerte

| Workflow | Seiten | Median | Mittel | Min | Median (gemeinsame Zeilen) | verschränkte Seiten | Vollbreite falsch / doppelt / fehlt (von 93) | nicht gefunden (von 1493) | doppelt | Seitenprüfung fehlgeschlagen | Größe |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| `split-apple` | 13 | 94,7 % | 95,1 % | 91,1 % | 94,4 % | 0 | 67 / 0 / 2 | 13 | 35 | 0 | 8,7 MB |
| `split-tesseract` | 13 | 95,2 % | 94,9 % | 90,8 % | 94,9 % | 0 | 66 / 0 / 8 | 47 | 33 | 0 | 8,7 MB |
| `unsplit-apple` | 13 | 98,2 % | 96,9 % | 91,0 % | 98,8 % | 7 | 17 / 0 / 1 | 4 | 34 | 0 | 7,9 MB |
| `unsplit-tesseract` | 13 | 92,6 % | 90,0 % | 74,2 % | 92,3 % | 8 | 2 / 0 / 9 | 66 | 30 | 0 | 8,0 MB |
| `split-paddle` | 13 | 95,2 % | 95,1 % | 91,1 % | 94,9 % | 0 | 68 / 0 / 3 | 3 | 35 | 0 | 8,7 MB |
| `unsplit-paddle` | 13 | 100,0 % | 97,8 % | 78,5 % | 100,0 % | 1 | 0 / 0 / 3 | 6 | 35 | 0 | 8,9 MB |
| `rapidocr-order` | 13 | 77,3 % | 78,1 % | 75,9 % | 77,4 % | 13 | 0 / 0 / 0 | 0 | 17 | – | – |
| `order_lines` | 13 | 100,0 % | 97,9 % | 78,8 % | 100,0 % | 1 | 0 / 0 / 0 | 0 | 35 | – | – |

Je Seite (`*` = Textspalten verschränkt):

| Seite | `split-apple` | `split-tesseract` | `unsplit-apple` | `unsplit-tesseract` | `split-paddle` | `unsplit-paddle` | `rapidocr-order` | `order_lines` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| r01 | 91,1 % | 90,8 % | 93,4 %* | 95,0 % | 91,1 % | 95,3 % | 77,6 %* | 95,3 % |
| r02 | 94,7 % | 91,6 % | 99,1 % | 79,6 %* | 94,7 % | 100,0 % | 78,6 %* | 100,0 % |
| r03 | 95,3 % | 95,3 % | 98,2 %* | 97,3 % | 95,3 % | 100,0 % | 81,9 %* | 100,0 % |
| r04 | 94,1 % | 94,3 % | 95,1 %* | 91,4 %* | 94,3 % | 100,0 % | 77,3 %* | 100,0 % |
| r05 | 93,9 % | 95,2 % | 95,3 % | 87,9 %* | 95,2 % | 100,0 % | 76,7 %* | 100,0 % |
| r06 | 98,9 % | 98,8 % | 97,3 %* | 100,0 % | 98,9 % | 100,0 % | 77,2 %* | 100,0 % |
| r07 | 96,1 % | 96,6 % | 99,2 % | 92,6 %* | 95,4 % | 78,5 %* | 78,3 %* | 78,8 %* |
| r08 | 95,4 % | 95,4 % | 99,2 % | 79,4 %* | 95,4 % | 100,0 % | 77,3 %* | 100,0 % |
| r09 | 96,6 % | 96,1 % | 99,3 %* | 74,2 %* | 96,6 % | 100,0 % | 77,2 %* | 100,0 % |
| r10 | 97,3 % | 97,1 % | 91,0 %* | 100,0 % | 97,3 % | 100,0 % | 75,9 %* | 100,0 % |
| r11 | 94,7 % | 94,9 % | 99,2 % | 77,8 %* | 94,9 % | 100,0 % | 77,3 %* | 100,0 % |
| r12 | 94,6 % | 94,1 % | 99,1 % | 99,1 % | 94,5 % | 100,0 % | 81,9 %* | 100,0 % |
| r13 | 93,1 % | 93,1 % | 94,9 %* | 96,2 %* | 93,1 % | 98,2 % | 77,7 %* | 98,8 % |

### Befunde

**Gate für `unsplit-paddle`:**
- **Median:** 100,0 % gegen die beste Split-Baseline 95,2 % (`split-tesseract`). Das Kriterium ist erfüllt.
- **Seitenprüfungen:** Seitenzahl und B5 bestehen auf allen 13 Seiten.
- **Vollbreite-Zeilen falsch oder doppelt:** keine. Das Kriterium ist erfüllt.
- **Vollbreite-Zeilen nicht gefunden:** Das Kriterium ist verfehlt, 3 von 93. Es sind Zeilen der Städteliste am oberen Bildrand (r07: 1, r09: 2), die der echte Lauf auf der entzerrten Seite nicht erkennt. Die Reihenfolge ist daran nicht beteiligt; dieselbe Art Erkennungsunterschied wie in Nachtrag 20 und 21.
- **Keine Verschränkung:** Das Kriterium ist verfehlt, r07 gilt als verschränkt, in `unsplit-paddle` (78,5 %) und in `order_lines` (78,8 %), unverändert gegenüber `main`. Echter Fehler mit neuer Ursache (#127): Die Seite ist um etwa 2° gedreht (auch auf dem entzerrten Bild des echten Laufs misst `_skew()` −2,0°). Zwischen den Kopf- und Fußanteilen kreuzt keine schmale Zeile den Steg, aber die hängenden Fußnotenziffern der rechten Spalte (26–29) ragen in ihn hinein. Der freie Streifen ist auf der Wahrheitsgeometrie 21 px breit, im echten Lauf 11 px, verlangt sind eine halbe Zeilenhöhe (28,9 bzw. 26,6 px). `_gutter()` findet keinen Steg, die Seite wird zeilenweise gelesen.
- **Wirkung der Korrektur auf den neuen Seiten:** r02 (`order_lines`) und r06 (`order_lines` und echter Lauf) hatten mit dem Stand vor der Korrektur je eine falsche Vollbreite-Zeile (Rubrikteil in der rechten Spalte), mit der Korrektur keine. r11 (Fußnote nur links, darunter eine Fußzeile) ist mit beiden Ständen richtig. Auf den übrigen Seiten ändert die Korrektur nichts.
- **r01 bei 95,3 %:** kein Ordnungsfehler. Die Seite zerfällt in Einzelwörter (278 Zeilen, 142 bewertbar); die Wahrheitsreihenfolge selbst erreicht mit der Metrik nur 95,3 %, weil kurze wiederholte Wörter der Textsuche mehrdeutig sind.
- **Metrik:** Der Rückfall aus Nachtrag 23 greift auf keiner der neuen Seiten.

**Split-Baselines:** 66–68 Vollbreite-Zeilen falsch, Median 94,7–95,2 %; derselbe Kopfschnitt wie in Nachtrag 19 bis 24.

**Native ungeteilte OCR:** keine Alternative. Apple verschränkt 7 Seiten, Tesseract 8.

### Einschränkungen und nächster Schritt

- **Keine Nachjustierung auf diesen Seiten:** Die Ursache auf r07 ist beschrieben (#127), aber nicht behoben; eine Korrektur bräuchte wieder eigene, ungesehene Seiten.
- **Verbleibender Bestand:** Nach der Dokumentliste bleiben grob 80 unbenutzte Dokumente mit Zweispalterseiten (Fallösungen der Rechtsgebiete, Original-Scans in `raw/assets/` ohne benutzte Fassung, Klausurlösungen), nicht Seite für Seite geprüft. Der Vorrat reicht für weitere Prüfsätze.
- **Fehlende Seitenart (#120):** weiter nur synthetisch getestet.
- **Laufzeit:** `unsplit-paddle` brauchte 142 s für die 13 Seiten, `split-paddle` 119 s; nur ein Richtwert.

## Nachtrag 2026-09-30 (26): Stufe-1-Benchmark — PaddleOCR behalten, Spaltentrennung für Paddle entfernen (#71)

**Ergebnis:**
- **Entscheidung behalten/verwerfen: behalten**, und zwar `--engine paddle --paddle-mode fast` (der Modus, den das Plugin seit #73 anbietet). Das Gate ist formal an einem Kriterium verfehlt (ein neuer B5-Fall auf einer um 90° gedrehten Seite, siehe unten). Diese Ausnahme ist bewusst entschieden und hier begründet.
- **Entscheidung Spaltentrennung: für PaddleOCR entfernen.** Paddle läuft immer ungeteilt (#153). Für Apple und Tesseract bleibt die Spaltentrennung, wie sie ist.
- **Lesereihenfolge:** Auf 68 handgeprüften Zweispalterseiten verschränkt `unsplit-paddle-fast` 4 Seiten, der bisherige Plugin-Standard `unsplit-apple` 30. Vollbreite-Zeilen stehen bei Paddle-fast 2-mal falsch, bei `unsplit-apple` 108-mal und mit Spaltentrennung rund 300-mal (von 438).
- **Textlayer:** `paddle-fast` liest Normzitate deutlich treuer als Apple (78,9 gegen 69,4 % auf den 40 Vektorseiten, 95,2 gegen 77,0 % auf kurzen Seiten), Wörter etwas besser (97,5 gegen 96,9 %), bei gleicher Geschwindigkeit (3,2 gegen 3,3 s/Seite).
- **Genauer Modus:** noch treuer bei Zitaten (83,6 %), aber doppelt so langsam und mit 1,9 GB Spitze statt 0,6 GB. Er bleibt aus dem Plugin draußen.

### Aufbau

Zwei Teile. Der zweite ist neu (`bench/stage1_bench.py`).

**Lesereihenfolge** mit `bench/reading_order.py` auf allen fünf handgeprüften Sätzen (t 16, n 13, m 13, q 13, r 13 Seiten; `reading_order_truth.json`, `…_holdout.json` bis `…_holdout4.json`), Workflows `split-apple`, `split-tesseract`, `unsplit-apple`, `unsplit-tesseract`, `split-paddle`, `unsplit-paddle`, `unsplit-paddle-fast`, `--optimize 3`. Repo-Stand `7483102` (vor #134; #134 ändert laut PR die Reihenfolge des Rohtexts nicht).

**Textlayer der Stufe 1** mit `bench/stage1_bench.py`: Vektorseiten werden mit 300 dpi grau gerendert, als reines Bild-PDF durch `reprocess-raw --output --min-chars 0` geschickt (den Weg des Plugins, mit Seitenzahlprüfung und Quality Gate) und je Seite per `pdftotext -raw` mit dem Textlayer der Originalseite verglichen (`vergleiche()` aus `bench_ocr.py`). B5 wird je Seite ausgewertet: Fehler, wenn die Wahrheit mindestens 50 Zeichen hat und die Ausgabe weniger. Kohorten (`bench/stage1_cohorts.json`):

| Kohorte | Seiten | Inhalt |
|---|---:|---|
| `words` | 40 | die Vektorseiten aus `bench/bench-lauf/` (Nachtrag 17, 22); 32 einspaltig, 8 zweispaltig nach Textgeometrie |
| `short` | 12 + 8 | kurze Vektorseiten (1–300 Zeichen: Titel-, Trenn- und Schlussfolien) und grafische (über 80 Pfade, unter 1.500 Zeichen), je Datei eine |
| `skew` | 10 | zehn `words`-Seiten, gedreht um +1,5°, −2,5°, +4°, 90° und 180° (je 2) |

Workflows: `tesseract` (heutige Politik mit Split-Wiederholung bei Gate-Fehler), `tesseract-split`, `apple`, `apple-split`, `paddle-fast`, `paddle-fast-split`, `paddle-accurate`, `paddle-accurate-split`; `paddle-fast` und `paddle-accurate` ein zweites Mal für die Stabilität. Repo-Stand `1f744c8` (mit #134). Alle Läufe nacheinander, nie zwei zugleich; vor jedem Workflow mindestens 25 % RAM frei.

```text
VAULT_ROOT=~/JuraExamenVault python bench/stage1_bench.py select
VAULT_ROOT=~/JuraExamenVault python bench/stage1_bench.py prepare
python bench/stage1_bench.py run && python bench/stage1_bench.py run --repeat
python bench/stage1_bench.py score --json bench/stage1-lauf/scores.json
python bench/reading_order.py --truth bench/reading_order_<set>.json --run-dir <dir> \
    prepare|recognize|run --optimize 3 <workflows>|score
```

**Umgebung:** M1, 8 GB, macOS 26.2; `~/.venvs/ocrmypdf` (Python 3.12) mit ocrmypdf 17.8.0, ocrmypdf-appleocr 0.3.4, rapidocr 3.9.2, onnxruntime 1.26.0, pyobjc-framework-Vision 12.2.1, pikepdf 10.9.1, pypdfium2 5.11.0; Tesseract 5.5.2. `ocrmypdf_paddle` aus dem jeweiligen Checkout (`PYTHONPATH`). Modelle `ch_PP-OCRv5_det_mobile.onnx`, `latin_PP-OCRv5_rec_mobile.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx` (SHA-256 wie Nachtrag 18).

### Schwellen

Der Plan nennt vorläufig 2 Punkte Gewinn und 1 Punkt Toleranz und verlangt, sie aus der Streuung von Seite zu Seite abzuleiten. Festgelegt vor dem vollen Lauf: **Schwelle = 1,96 Standardfehler der Seitenwerte der besten bestehenden Engine auf derselben Kohorte**, also das, was die Kohorte überhaupt auflösen kann. Verglichen wird gepaart je Seite, mit 95-%-Bootstrap-Intervall (10.000 Ziehungen). Auf `words` sind das 1,3 Punkte für Wörter und 12,6 Punkte für Zitate (Apple streut bei Zitaten stark: 0–100 % je Seite).

### Lesereihenfolge (68 Seiten)

| Workflow | Median je Satz (t / n / m / q / r) | verschränkte Seiten | Vollbreite falsch | Seitenprüfung fehlgeschlagen |
|---|---|---:|---:|---:|
| `split-apple` | 96,0 / 94,8 / 95,3 / 94,9 / 94,7 % | 1 | 306 von 431 | 2 |
| `split-tesseract` | 96,5 / 94,8 / 95,8 / 94,7 / 95,2 % | 1 | 304 von 431 | 2 |
| `unsplit-apple` | 99,5 / 98,9 / 94,5 / 97,6 / 97,3 % | 30 | 108 von 438 | 0 |
| `unsplit-tesseract` | 99,8 / 91,4 / 96,1 / 84,3 / 92,6 % | 37 | 26 von 438 | 0 |
| `split-paddle` | 96,1 / 94,9 / 95,0 / 94,9 / 95,2 % | 1 | 312 von 438 | 0 |
| `unsplit-paddle` | 100,0 / 100,0 / 100,0 / 100,0 / 100,0 % | 2 | 0 von 438 | 0 |
| `unsplit-paddle-fast` | 100,0 / 100,0 / 99,5 / 100,0 / 100,0 % | 4 | 2 von 438 | 0 |

Die zwei fehlgeschlagenen Seitenprüfungen der Split-Läufe liegen im n-Satz (Seiten fehlen im Ergebnis). Das Gate aus Nachtrag 19 für `unsplit-paddle` sagt für t und q „unsplit is supported“, für n, m und r „keep split mode“. Es scheitert dort an einzelnen Kriterien: je eine verschränkte Seite in n und r (r07: #127) und einzelne nicht gefundene Vollbreite-Zeilen. Dieses Gate prüft allein die Reihenfolge; die Split-Entscheidung unten wägt zusätzlich den Textlayer.

### Textlayer

| Kohorte | Workflow | Wörter | Reihenfolge | Zitate | B5 | s/Seite | Spitze RSS |
|---|---|---:|---:|---:|---:|---:|---:|
| `words` (40) | `tesseract` | 96,1 % | 93,0 % | 4,2 % | 0 | 4,4 | 326 MB |
| | `apple` | 96,9 % | 95,0 % | 69,4 % | 0 | 3,3 | 309 MB |
| | `apple-split` | 94,5 % | 91,9 % | 64,3 % | 0 | 3,4 | 281 MB |
| | `paddle-fast` | 97,5 % | 95,4 % | 78,9 % | 0 | 3,2 | 585 MB |
| | `paddle-fast-split` | 94,7 % | 92,0 % | 68,7 % | 0 | 3,0 | 536 MB |
| | `paddle-accurate` | 97,9 % | 95,8 % | 83,6 % | 0 | 6,8 | 1.878 MB |
| `words`, zweispaltig (8) | `apple` | 96,1 % | 94,9 % | 65,4 % | 0 | | |
| | `paddle-fast` | 97,9 % | 96,3 % | 74,7 % | 0 | | |
| | `paddle-fast-split` | 89,2 % | 84,3 % | 60,8 % | 0 | | |
| `short` (12) | `apple` | 92,8 % | 71,7 % | 77,0 % | 0 | 2,5 | 298 MB |
| | `paddle-fast` | 93,6 % | 68,2 % | 95,2 % | 0 | 2,4 | 491 MB |
| | `paddle-fast-split` | Quality Gate gescheitert, keine Ausgabe | | | 12 | | |
| grafisch (8) | `apple` | 94,6 % | 86,7 % | 71,7 % | 0 | | |
| | `paddle-fast` | 94,4 % | 64,3 % | 77,5 % | 0 | | |
| | `paddle-accurate` | 98,0 % | 74,6 % | 93,7 % | 0 | | |
| `skew` (10) | `tesseract` | 93,1 % | 83,8 % | 3,8 % | 0 | 4,8 | 318 MB |
| | `apple` | 87,7 % | 86,6 % | 61,0 % | 0 | 3,2 | 398 MB |
| | `paddle-fast` | 87,5 % | 86,5 % | 63,9 % | 1 | 3,5 | 638 MB |
| | `paddle-fast-split` | 58,4 % | 56,1 % | 51,7 % | 4 | 2,6 | 572 MB |

Vollständige Tabelle mit allen Workflows, Teilkohorten und Drehwinkeln: Ausgabe von `score` (nicht im Repo, Kursmaterial).

**Stabilität:** `paddle-fast` und `paddle-accurate` liefern im zweiten Lauf auf allen 70 Seiten byte-gleichen Text.

**Speicher:** kein Swap-Druck. Freier RAM nie unter 51 %; Auslagerungen während `paddle-accurate` 41.396 Seiten (≈ 650 MB), während `paddle-fast-split` 8.108, sonst 0.

### Gate für `paddle-fast` gegen die beste bestehende Engine

| Kriterium | Befund |
|---|---|
| Wort- oder Zitatgenauigkeit um die Schwelle besser | **erfüllt** auf `short`, Zitate +18,3 Punkte (Schwelle 14,7; Intervall +7,1 … +29,4). Auf `words` signifikant besser, aber unter der Schwelle: Zitate +9,5 (Schwelle 12,6; +2,7 … +17,7), Wörter +0,6 (Schwelle 1,3; +0,1 … +1,2) |
| kein Rückschritt über die Toleranz auf einer geschützten Kohorte | **erfüllt.** Größter Abstand: `skew`, Wörter −5,6 gegen Tesseract (Toleranz 6,4), allein durch eine 90°-Seite; gegen Apple −0,2. Lesereihenfolge deutlich besser |
| kein neuer B5- oder Seitenabdeckungsfehler | **formal verfehlt**, ein Fall (unten) |
| Laufzeit und Speicher in den Grenzen aus #62 (15 s/Seite, halber RAM, kein Swap-Druck) | **erfüllt:** 2,4–3,5 s/Seite, höchstens 638 MB |

**Der B5-Fall:** `skew`, Seite 9 (`UNIREP_KK_ZR_LH_16_01_2026.pdf`, S. 13, um 90° gedreht). Die Ausrichtung kommt bei allen Engines aus Tesseracts OSD (`ocrmypdf_paddle` gibt `get_orientation` an Tesseract weiter), und keine Engine dreht diese Seite zurück. Apple schreibt 2.258 Zeichen, von denen 7 % der Wörter stimmen, und besteht B5 still. Paddle schreibt 2 Zeichen, B5 schlägt an. Der Fehler liegt in der Drehungserkennung, nicht in der Erkennung; für den Nutzer ist der Paddle-Ausgang der sicherere, weil `reprocess-raw` nichts schreibt und die Seitenausnahme anbietet. Deshalb wird PaddleOCR trotzdem behalten. Die Drehungserkennung ist #152.

**Genauer Modus:** erfüllt das Hauptkriterium schon auf `words` (Zitate +14,1, Schwelle 12,6; grafisch Wörter +3,4 und Zitate +22,0), hat denselben B5-Fall und kostet doppelt so viel Zeit und dreimal so viel Speicher. Er bleibt eine CLI-Option.

### Spaltentrennung für Paddle

Durchweg schlechter als ungeteilt:
- **Reihenfolge:** Median um 95 % statt 100 %, 312 falsche Vollbreite-Zeilen statt 0 (derselbe Kopfschnitt wie in Nachtrag 19–25).
- **Wörter auf Zweispaltern:** 89,2 statt 97,9 %.
- **Folien:** Die ganze `short`-Kohorte scheitert am Quality Gate („One-sided text loss on split page“); ungeteilt besteht sie.
- **Um 180° gedrehte Seiten:** 0,5–0,8 % statt 100 %, weil `--rotate-pages` auf Hälften abgeschaltet ist.

Entscheidung: **entfernen** (#153).

### Einschränkungen

- **Keine Hand-Kohorte:** Harte Scans (Durchschlag, Handschrift, `03-durchschlag-handschrift`) sind nicht bewertet, weil keine geprüfte Transkription vorliegt. Die Scan-Seiten gehen nur über die Lesereihenfolge ein, deren Wahrheitszeilen RapidOCR-Zeilen sind (Heimvorteil bei „nicht gefunden“).
- **Kleine Teilkohorten:** 8 Zweispalter-Vektorseiten, 8 grafische Seiten, je 2 Seiten pro Drehwinkel. Die Schwellen dort sind entsprechend grob.
- **Zwei Code-Stände:** Die Lesereihenfolge lief vor #134, der Textlayer danach.
- **Wandzeit:** Tesseract und Apple laufen mit mehreren Jobs, Paddle mit einem. Die Sekunden gelten für ganze Kohorten-PDFs, nicht für eine warme Einzelseite.

## Nachtrag 2026-09-21 (27): Struktur-Referenzkorpus für die Zusammenbau-Schicht (Issue #20)

`bench/structure_bench.py`, Wahrheit in `bench/structure_truth.json`. 20
handgeprüfte Vektorseiten quer durch alle Layouts: Einspalter, Zweispalter,
Fußnotenblöcke (ein- und zweispaltig), tiefe Gliederung (bis Ebene 6),
Randmarken in beiden Bauformen (ausgerückt und inline), Tabellen (6×3,
DSL-Vergleich, QA-Raster), Diagrammseiten (linearisiert, mit Bild-Callout
in der echten Ausgabe) und Trennstrich-Auflösung. Gemessen wird Struktur,
nicht Wörter: Überschriften (Anzahl und Ebene), Absatzgrenzen, korrekt
zugeordnete Fußnoten, Reihenfolge auf Absatzebene — als exakte
Fingerabdrücke (SHA-1 über normalisiertem Text), nicht als Text: kein
urheberrechtlich geschütztes Material im Repo, dieselbe Regel wie
`BENCHMARK-SET.md` und `reading_order_truth.json`.

Stand: **20 von 20 Seiten bestehen.** Der Lauf braucht kein Modell
(Vektorseiten, Textlayer-Pfad) und wiederholt sich über den Seiten-Cache
aus #11; fünf aufeinanderfolgende Läufe liefern byte-identische Kandidaten.

### Drei Fehler, gefunden durch das Handprüfen

Jeder wurde erst repariert, dann geblesst — die Referenzen enthalten keinen
einzigen bekannten Fehler:

1. **Wortverschmelzung an Span-Grenzen** (`conversion.textlayer_lines`):
   `clean_text` entfernte nachstehende Leerzeichen jedes Spans, bevor die
   Naht gelesen wurde — aus `Gläubigerrechte stärken` wurde
   `Gläubigerrechtestärken`, aus `**Reformziel:** Die` wurde
   `**Reformziel:**Die`. Jetzt stammt der Randabstand aus dem Roh-Span.
2. **Klausur-Boilerplate** (`assembly.is_boilerplate`): `Klausurenkurs/…`,
   `Lösung - Klausur Nr. N, Seite M` und `Klausur Nr. N - Lösung, Seite M`
   standen als eigene Absätze in jeder Ausgabe. Zwei verankerte Muster.
3. **Phantom-Fußnoten im Splitter** (`assembly.split_footnote_defs`): die
   Trennung nach jedem Punkt/Leerzeichen zerlegte Zitate — aus
   `Kopp/Ramsauer, § 35 VwVfG, Rn. 18` wurden die Definitionen 8 (gekürzt)
   und 35 (Phantom). Jetzt trennt nur Satzzeichen plus Leerzeichen, und
   ein Zitatwort davor schützt die Zahl. (Review 2026-09-30: die römischen
   Ziffern sind aus dem Schutzmuster wieder entfernt — im Splitter wirkungslos,
   im Fließtext verschluckten sie Fußnotenzeichen nach `AEUV`, `BImSchV`.
   Korpus danach erneut 20/20 gegen `main` `af29c16`.)
   Regression über alle 1404 Vektorseiten (`bench/regress_footnote.py`):
   **1026 unverändert, 378 neu gruppiert, 294 Phantom-Doppelpunkte weg,
   0 Zeichen verloren.**

### Bewusst nicht enthalten

- **Scanseiten** (Kachelschnitt): Die OCR-Ausbeute schwankt zwischen Läufen
  leicht — exakte Fingerabdrücke würden flakken. Die Naht-Entdopplung ist
  über `pdf2md/test/test_seam.py` abgedeckt.
- **Drei Zweispalter ohne erkennbaren Steg** (2131_Lösung S. 1/4, 2135_Lösung
  S. 1): `_column_gap` findet dort keinen Spalt, die Spalten verschränken
  sich zeilenweise. Als Referenz unbrauchbar — das ist offener Fehler #12,
  kein Korpusfall. Ersetzt durch Seiten mit gefundenem Steg.
- **Bekannte Restfehler mit Vermerk** statt Austausch: linearisierte
  Diagrammseiten (Box-Reihenfolge), ein in Fußnote 33 eingehängter
  Fließtext-Rest, zwei am Fließtext klebende Langüberschriften. Die
  `note`-Felder im Truth-File benennen sie; jede künftige Reparatur bricht
  gezielt diese Fingerabdrücke.

## Nachtrag 2026-10-01 (28): Fußnotenblöcke zweier Spalten getrennt halten (#14, PR #129)

Stand nach dem Zusammenführen mit `main` (Seitenfälle, #99-Splitter,
#161/#163). Alle Messungen ohne Modell.

| Messung | `main` | PR #129 |
|---|---|---|
| `footnote_columns.py`, 26 Zweispalter (2131/2135/2143): Spalten richtig | – | 26/26 |
| Definitionen mit Text der anderen Spalte | 5 | 0 |
| Definitionen exakt | 88/127 | 119/127 |
| verlorene Buchstaben | 0 | 0 |
| `structure_bench.py`, 20 Seiten | 20/20 | 20/20 (s15 neu gesegnet) |
| `make check-cases`, 12 Scan-Seitenfälle, abweichende Blöcke | 109 | 109 |

- **s15** (2131, S. 7): der bekannte Restfehler aus Nachtrag 27 ist behoben —
  der Fließtext-Rest hängt nicht mehr in Fußnote 33, sondern setzt den
  Absatz der linken Spalte fort (Trennstrich aufgelöst). Fingerabdrücke
  nach Handprüfung neu gesegnet, `note` angepasst.
- **Beim Zusammenführen gefunden:** Die neue Regel „Nummer sortiert nach
  ihrem Text“ klebte auf 2135 Zusatzmaterial S. 1 die Seitenzahl an die
  Fußzeile; die Fußzeile wurde nicht mehr als laufende Zeile erkannt und
  landete im Fließtext (s16 brach). Eine nachsortierte Nummer gehört jetzt
  nur zu einem Text, der höchstens 40 Tausendstel rechts von ihr beginnt.
  Ein Ausschluss laufender Zeilen half nicht: auf 2135 Lösung S. 6/7 gilt
  eine wiederholte Fußnoten-Fundstelle selbst als laufende Zeile
  (119 → 116 exakt).
- **Seitenfälle:** die zwölf Scan-Fälle tragen keine Spaltenzuordnung
  (vor #14 erfasst); sie messen hier nur, dass der Zusammenbau ohne
  Spalten unverändert bleibt. Für die Textlayer-Seiten von #14 gibt es
  keinen Seitenfall; die Messung dafür ist `footnote_columns.py`.

Nicht gelaufen: `footnote_columns.py --all` und `regress_steg/randlabel/
randmarke` (brauchen `bench/pages.json`, das auf diesem Rechner fehlt),
OCR-Benchmark `bench_ocr.py`.

## Nachtrag 2026-10-01 (29): Review von PR #129 — zweiter Stegblick und Fußnoten-Zuordnung (#14)

Anlass: Zwei-Achsen-Review von PR #129. `bench/pages.json` lag im Vault-Archiv
(`Sonstiges/archiv/aufraeumen-2026-09-24/`, identisch mit den Worktree-Kopien),
damit liefen die in Nachtrag 28 offenen Regressionen. Alle Messungen ohne Modell,
`VAULT_ROOT=~/JuraExamenVault`.

**Befund auf ungesehenen Seiten.** Vergleich der fertigen Absätze aller 1404
Vektorseiten, `main` gegen PR-Stand `69fda0e`: 100 Seiten geändert, davon 87
außerhalb der 26 Tuning-Seiten. Drei Fehler des zweiten Stegblicks:

- Er rangierte seine Kandidaten gegen die des ersten Durchgangs, zählt Kreuzer
  aber an anderer Stelle — und ersetzte so auf 17 Seiten einen richtigen Steg
  (meist 486 → 326, z. B. `Klausur_2134/p007`). Jetzt nur, wo der erste
  Durchgang keinen findet.
- Die Trennung lag in der Mitte zwischen rechter Kante und letztem erkannten
  Wortstück; ein nicht erkanntes Wortstück am Zeilenende (x 449–480) rutschte in
  die rechte Spalte (2130 S. 4/5, 2136 S. 7, 2138 S. 9, BGB-AT_20 S. 2,
  bereicherungsrecht S. 13, schuldrecht-at-teil-4 S. 8). Jetzt im am wenigsten
  überdeckten Streifen vor der rechten Kante.
- Innerhalb einer Spalte zerlegte er eine eingerückte Gliederung
  (`schuldrecht-bt-2-loesung-17/p001`). Jetzt nur auf der ganzen Seite.

| Messung | `main` | PR `69fda0e` | nach Review |
|---|---|---|---|
| `footnote_columns.py`, 26 Seiten: Spalten / exakt / verloren | – / 88 / 0 | 26/26 / 119/127 / 0 | 26/26 / 119/127 / 0 |
| 1404 Vektorseiten: geänderte Seiten ggü. `main` | – | 100 | 82 |
| verlorene Buchstaben (Seiten) | 9 (5) | 6 (3) | 7 (4) |
| Seiten mit mehr Verlust als `main` | – | 0 | 0 |
| `regress_steg.py`: Zeichen verloren / Trennstriche aufgelöst | 0 / 83 | – | 0 / 138 |
| `regress_footnote.py`, `regress_randlabel.py`, `regress_randmarke.py`: Zeichen verloren | 0 | – | 0 |
| `structure_bench.py`, 20 Seiten | 20/20 | 20/20 | 20/20 |
| `make check-cases`, 12 Scan-Fälle | – | – | identisch mit `main` |

Der eine Buchstabe mehr als beim PR-Stand liegt auf
`schuldrecht-at-zusatzuebersichten/p008`: dort gleicht die Ausgabe wieder
`main` (Verlust 1, wie in `main`); der PR-Stand hatte ihn nebenbei behoben,
weil der zweite Blick auch innerhalb einer Spalte lief.

Der Restverlust von 1–2 Zeichen aus der Roadmap ist der `regress_steg`-Verlust
auf 2131/2135/2143; er steht jetzt bei 0.

**Handprüfung ungesehener Seiten** (Seitenbild und Absatz-Diff gegen `main`):

- 55 Seiten, auf denen erst der zweite Blick einen Steg findet: als Vorschau mit
  eingezeichnetem Steg geprüft — Zweispalter (Hemmer-Klausuren, Skripte
  5_BGB_AT_Teil_5 und schuldrecht-at-teil-4), Steg im Spaltenzwischenraum; im
  Diff lesen sie sich jetzt fortlaufend, wo `main` beide Spalten zeilenweise
  verschränkte. Unklar bleiben drei Seiten ohne Fließtext-Spalten
  (1_BGB_AT S. 3 Schaubild, arbeitsrecht S. 60 Tabelle, 2143_korrigiert S. 9
  Randnotiz): anders, nicht sauber.
- 14 Seiten, auf denen sich nur die Fußnoten ändern: in allen hängt der
  Fließtext-Rest nicht mehr an der letzten Fußnote; auf 2134 S. 12 ist eine
  zerteilte Definition wieder ganz.
- Zufallsstichprobe (seed 14) von 6 weiteren Seiten: alle besser.
- `Klausur_2136/p010`: `main` setzt den Steg bei 344 (falsch), der PR fand 486;
  mit der Einschränkung auf „nur ohne ersten Steg“ gilt wieder `main`.

**Fußnoten-Zuordnung.** Drei weitere Regeln (Streuer am Kopf einer fremden
Spalte bleibt eigener Absatz; Gleichstand entscheidet die Spalte mit der
Nachbarnummer; Absatz über den Steg zählt für beide Spalten) ändern auf keiner
der 1404 Seiten etwas; sie schließen die im Review benannten Fälle synthetisch
ab.

## Nachtrag 2026-10-02 (30): Seitenkoordinaten für jede Kachel (#146)

Bis #146 blieben die Boxen gekachelter OCR-Seiten in Kachelkoordinaten: bei
waagerechten Kacheln y, bei senkrechten x. Der Zusammenbau schneidet aber mit
seitenabsoluten Grenzen (Kopf-, Fuß- und Fußnotenzone, Seitenzahlen). Jetzt
rechnet die Kachelschleife jede Kachel sofort auf die Seite zurück
(`ocr.to_page()`); Kästen werden danach für jeden Modus nach x und y
zugeordnet.

**Aufbau.** `bench/bench_ocr.py --seiten 40` zweimal ohne Cache, PaddleOCR-VL-1.5-4bit,
150 dpi, M1 8 GB: `main` (`0629ed1`) gegen den Branch. Dieselben 40 Seiten:
24 ganz gelesen, 8 senkrecht und 8 waagerecht gekachelt. Der Modelltext ist
in beiden Läufen gleich, es ändern sich nur Boxen und damit der Zusammenbau.

| | `main` | #146 |
|---|---|---|
| Wortgenauigkeit gesamt | 98,7 % | 98,7 % |
| Zitattreue gesamt | 93,8 % | 93,8 % |
| Reihenfolge (Median) | 98,1 % | 98,1 % |

Die drei Maße zählen Wörter, keine Absatzgrenzen, und bleiben deshalb gleich.
Geändert haben sich drei Vorschauseiten, alle waagerecht gekachelt und alle
besser (gegen den Textlayer geprüft):

- `UNIREP_KK_SR_LH_12_12_2025` S. 8 und `Klausur_2134_Zivilrecht` S. 2: Ein
  Absatz riss an der Kachelnaht mitten im Satz ab. Die untere Kachel begann
  wieder bei y ≈ 0, deshalb sah der Zusammenbau einen Sprung nach oben. Jetzt
  ist es ein Absatz, wie im Textlayer.
- `UNIREP_KK_ZR_LH_23_02_2026` S. 11: Die Seitenzahl hing an der letzten
  Fußnote. Mit dem echten y liegt sie in der Fußzone und fällt weg.

Auf fünf weiteren Seiten liegen Zeilen jetzt in einem anderen Kasten oder in
keinem; die Vorschau ändert sich dadurch nicht (vier gekachelte Seiten und
`UNIREP_KK_ZR_LH_16_01_2026` S. 13, ganz gelesen).

**Seitenfälle.** Elf der zwölf Fälle im Vault sind gekachelt. Ihre Seiten
wurden mit dem Fix neu gelesen. Der Text ist zeilengleich, die erwarteten
Blöcke blieben. `make check-cases`: vorher 11 offen, 1 upstream; nachher
ebenso, kein Fall passt neu. Drei Fälle weichen anders ab:

- `SchuldR BT II Fall 14/p003`: Eine Zeile vom Spaltenende hing an Fußnote 1.
  Jetzt steht sie in ihrem Absatz. Der erwartete Block trägt noch den alten
  Fehler, deshalb zählt der Fall mehr Abweichungen.
- `Verwaltungsrecht AT Fall 2/p002`: Zwei Fußnotenzeilen standen als Fließtext
  mitten auf der Seite. Jetzt sind es die Fußnoten 1 und 2. Der erwartete
  Block hat keine Fußnoten.
- `Verwaltungsrecht AT Fall 2/p003`: Eine entgleiste Wiederholungszeile
  (upstream) stand als eigener Block da und hängt jetzt am Absatz davor.
  Falsch ist sie in beiden Fällen.

**Grenzen.** Seitencache-Einträge gekachelter Seiten im alten Format
(`line_format` < 3) werden nicht wiederverwendet. Die Seite wird beim
nächsten Lauf neu gelesen, ganz gelesene Seiten bleiben im Cache. Eine ganz
gelesene Seite aus dem alten Cache behält die Kästen, die sie damals nach
der Höhe allein bekam, bis sie neu gelesen wird.

## Nachtrag 2026-10-02 (31): Wohin die Zeit eines Paddle-fast-Laufs geht (#133, #206)

Frage aus #133: Wird die Stufe 1 schneller, wenn OCRmyPDF wegfällt? Dafür
wurde ein Paddle-fast-Lauf in seine Teile zerlegt.

**Aufbau.**
- **Seiten:** 8 Scanseiten, `raw/ZR/Erbrecht/erbrecht-fall-04.pdf` S. 2–5 und
  `raw/StR/Rep-Faelle/strafrecht-fall-14.pdf` S. 2–5. Die Seitenbilder (ein
  JPEG je Seite, 8,2–11,6 MP, im Mittel 9,6 MP; Handyfoto-Scans) wurden mit
  `pdfimages -j` herausgezogen und mit `img2pdf -s 300dpi` zu einem reinen
  Bild-PDF zusammengesetzt. Zum Vergleich: A4 bei 300 dpi hat 8,7 MP.
- **Engine:** `--engine paddle --paddle-mode fast` aus dem Checkout `906b71b`.
- **Umgebung:** M1, 8 GB, macOS 26.2; `~/.venvs/ocrmypdf` mit ocrmypdf 17.8.0,
  rapidocr 3.9.2, onnxruntime 1.26.0, pyobjc-framework-Vision 12.2.1,
  pypdfium2 5.11.0; Tesseract 5.5.2.
- **Ablauf:** Alle Varianten liefen nacheinander, nie zwei zugleich.
- **Varianten:**
  - M1: `reprocess-raw <pdf> --output <out> --engine paddle --paddle-mode fast`
    (der Weg des Plugins)
  - M2: `ocrmypdf` allein mit den Argumenten aus `build_ocr_args`
    (`--rotate-pages --deskew --optimize 3`, PDF/A, `--jobs 1`)
  - M3: wie M2 mit `--optimize 0 --output-type pdf`
  - M4: wie M3 ohne `--rotate-pages --deskew`
  - M5: ohne OCRmyPDF; je Seite pypdfium2 bei 300 dpi,
    `tesseract <png> - --psm 0` (OSD), `FastRecognizer().recognize()`,
    `order_lines()` und `render_page()`. M5 schreibt kein PDF.
- **Zeitmessung:** Wanduhr je Prozess, mit Modellladen. M5 misst ab dem
  Import, ohne den Start des Interpreters; das begünstigt M5 leicht.

```text
pdfimages -j -f 2 -l 5 erbrecht-fall-04.pdf a
pdfimages -j -f 2 -l 5 strafrecht-fall-14.pdf b
img2pdf -s 300dpi a-*.jpg b-*.jpg -o input.pdf
BASE="--plugin ocrmypdf_paddle --paddle-mode fast -l deu --skip-text --jobs 1 --max-image-mpixels 400"
reprocess-raw input.pdf --output m1.pdf --engine paddle --paddle-mode fast       # M1
ocrmypdf $BASE --rotate-pages --deskew --optimize 3 input.pdf m2.pdf              # M2
ocrmypdf $BASE --rotate-pages --deskew --optimize 0 --output-type pdf input.pdf m3.pdf   # M3
ocrmypdf $BASE --optimize 0 --output-type pdf input.pdf m4.pdf                    # M4
```

| Variante | s/Seite, Runde 1 | Runde 2 |
|---|---:|---:|
| M1 Plugin-Weg | 12,7 | 14,5 |
| M2 OCRmyPDF allein | 12,3 | 13,3 |
| M3 ohne PDF/A und Optimierung | 11,0 | 18,1 |
| M4 zusätzlich ohne Drehen und Entzerren | 5,5 | 9,0 |
| M5 ohne OCRmyPDF | 7,2 | 12,5 |

M5 je Schritt (Runde 1): Rastern 1,2, OSD 1,9, Erkennung 4,1, Ordnen 0,01,
hOCR 0,02 s/Seite.

**Befunde (Runde 1):**
- **Pipeline um OCRmyPDF** (Zusammenführen, MediaBox, Herunterrechnen, Quality
  Gate, B5): etwa 0,4 s/Seite (M1 − M2).
- **PDF/A und `--optimize 3`:** etwa 1,3 s/Seite (M2 − M3).
- **Drehen und Entzerren:** etwa 5,5 s/Seite (M3 − M4), knapp die Hälfte des
  Laufs (43 %). Darin stecken die Tesseract-Aufrufe
  (`PaddleOcrEngine.get_orientation` und `get_deskew`, die OSD allein 1,9 s in
  M5), das zusätzliche Vorschau-Raster für `--rotate-pages` sowie das Drehen
  und Schreiben des entzerrten Bildes, alles auf voller Auflösung.
- **Mehraufwand von OCRmyPDF gegenüber einem eigenen Weg:** etwa
  0,2 s/Seite. M4 (mit OCRmyPDF, ohne Drehen und Entzerren) braucht 5,5 s, M5
  ohne OSD (7,2 − 1,9) 5,3 s. Auch ein eigener Weg muss rastern
  (1,2 s in M5).
- **Textlayer (Ausgaben aus Runde 2):** M1 bis M4 liefern fast dieselbe
  Wortzahl (4.328–4.369, `pdftotext`). Die Varianten ändern das Tempo, nicht
  den Text.

**Folgerung.** OCRmyPDF zu entfernen (#133) spart für sich keine Zeit. Die
großen Posten sind Drehen/Entzerren und PDF/A/Optimierung, und beide lassen
sich innerhalb von OCRmyPDF einstellen. #133 bleibt geparkt. Der Hebel steht
in #206.

**Grenzen.**
- **Wenige Seiten:** 8 Seiten einer Scanart (große Handyfotos, über A4 bei
  300 dpi). Auf den
  gerenderten Vektorseiten des Stufe-1-Benchmarks dauert Paddle fast
  3,2 s/Seite (Nachtrag 26). Ob der Anteil von Drehen und Entzerren dort
  ebenso hoch ist, ist nicht gemessen.
- **Runde 2 unter Fremdlast:** Andere Prozesse liefen mit, die Werte liegen
  8–73 % höher und streuen. Sie bestätigen nur die Größenordnung.
- **Nicht getrennt:** Drehen und Entzerren sind zusammen gemessen. Das
  Trennen ist der erste Schritt in #206.

## Nachtrag 2026-10-04 (32): Steg neben einer gewölbten Spalte (#240)

**Anlass:** `Reymann JuS 2014 918/p004` (Zweispalter, 300 dpi) wird im
Textlayer von Paddle fast zeilenweise über beide Spalten gelesen. Die rechte
Spalte ist zum Bund hin gewölbt: Ihre Zeilen steigen um 2–6° (Steigung −0,04
bis −0,10), die linke liegt gerade, beide Spaltenkanten stehen senkrecht.
`_skew()` nimmt den Median über alle Zeilen (−0,9°); die Drehung darum kippt
die gerade linke Spalte um bis zu ±27 px in den rund 50 px breiten Steg,
`_gutter()` findet keinen.

**Änderung:** Findet `_gutter()` auf der entzerrten Seite keinen Steg, sucht
`order_lines()` noch einmal auf den ungedrehten Zeilen und nimmt diese, wenn
dort ein Steg liegt. Seiten mit Steg bleiben unverändert.

**Aufbau:** Alle fünf handgeprüften Sätze (t 16, n 13, m 13, q 13, r 13
Seiten), `reading_order.py prepare` und `recognize` (PP-OCRv5-Zeilen), dazu die
Apple-Vision-Zeilen derselben Seitenbilder (`apple.vision_lines`). Verglichen
wurde `order_lines()` von `main` (`8508f9b`) mit dem neuen Stand, bewertet mit
`score_page()` gegen die Wahrheit.

**Ergebnis:**

| Seite | Zeilen | `main` | neu |
|---|---|---:|---:|
| r07 | PP-OCRv5 | 78,8 % | 99,1 % |
| r07 | Vision | 78,4 % | 99,2 % |

Alle anderen 67 Seiten liefern in beiden Zeilenquellen dieselbe Reihenfolge wie
`main`. r07 ist der verschränkte Fall aus Nachtrag 25 (#127). Dort ragen
hängende Fußnotenziffern in den Steg, und die Spalten neigen sich verschieden
(Median links −1,0° bzw. −1,5°, rechts −1,8°); die Drehung um −1,8° schließt
den Steg, ungedreht findet `_gutter()` ihn (PP-OCRv5 bei x ≈ 1182, Vision bei x
≈ 1178). r07 war beim Entwurf nicht angesehen.

Echter Lauf (`reprocess-raw.sh --engine paddle --paddle-mode fast`, Dokument
mit 6 Seiten): p004 wird links, dann rechts gelesen; die übrigen 5 Seiten
liefern denselben Text wie vorher (`pdftotext -raw`).

**Verworfen:** Zeilen in einer Reihe nach ihrer Dicke (Fläche durch Länge)
statt der Höhe ihres Rechtecks zu gruppieren. Auf p004 sinken die Rücksprünge
in der rechten Spalte damit von 7 auf 1. Auf den fünf Sätzen ändert es aber
rund 25 Reihenfolgen mit gemischten Abweichungen unter 0,6 Punkten (schlechter:
t11, n10, m03, m05, q06, q10; besser: t02, n06, m09, m10, m11, r06), und
ungesehene Belege für den Nutzen fehlen. Folgeissue #246.

**Grenzen:**
- **p004 ist Entwurfsseite** und zählt nicht als Validierung; die einzige
  ungesehene Bestätigung ist r07.
- **Rücksprünge bleiben:** Auf p004 liest die rechte Spalte 7 Zeilenpaare
  vertauscht, weil das Rechteck einer schrägen Zeile höher ist als die Toleranz
  einer Reihe.

## Nachtrag 2026-12-04 (33): Stufe 2 archiviert

Keine Messung. Stufe 2 (`pdf2md/`) und ihre Benchmarks (`bench_ocr.py`,
`structure_bench.py`, `footnote_columns.py`, die `regress_*`-Skripte,
`layoutmodell_test.py`, `apple_vision.py`) sind seit dem Git-Tag
`pdf2md-archiv` nicht mehr auf `main`. Die Nachträge oben, die sie nennen,
beziehen sich auf den Stand dieses Tags. `vergleiche()` aus `bench_ocr.py`
lebt unverändert in `bench/text_metrics.py` weiter, weil `stage1_bench.py`
damit zählt; die Zahlen der Stufe-1-Nachträge bleiben damit vergleichbar.

## Nachtrag 2026-12-05 (34): Drehen und Entzerren in halber Zeit (#206)

Frage aus #206: Wie teilen sich die Kosten von `--rotate-pages` und
`--deskew` auf, und wie lassen sie sich halbieren, ohne den Textlayer zu
verschlechtern? Umgesetzt ist `bin/fast_deskew.py`, ein OCRmyPDF-Plugin, das
`pdf-combine` bei jeder Engine lädt, sobald es eines der beiden Flags setzt.

**Aufbau.**
- **Seiten für die Zeit:** die 8 Handyfoto-Seiten aus Nachtrag 31 (gleiches
  Bild-PDF), dazu eine schiefe Mischung aus 8 Seiten zweier ungesehener Scans
  (`raw/OeR/Baurecht/baurecht-fall-01.pdf` S. 3,
  `raw/StR/Strafrecht-BT/strafrecht-bt-diebstahl-skript-01.pdf` S. 5), um
  0 bis 4° gedreht.
- **Seiten für die Qualität:** Lesereihenfolge auf der Wahrheitsmenge und den
  Holdouts 1 und 2 (`bench/reading_order.py`, Workflow `unsplit-paddle-fast`,
  42 Seiten). Holdout 3 und 4 und die Kohorten von `stage1_bench.py` ließen
  sich nicht vorbereiten: ihre Quell-PDFs liegen nach der Umbenennung im
  Vault nicht mehr unter ihrem alten Pfad. `VAULT_ROOT` war das Backup
  `~/Backups/JuraVault-raw/2026-11-26-0215`.
- **Kippreihe:** die zwei ungesehenen Seiten um 0, 0,1, 0,2, 0,3, 0,5, 1, 2
  und 4° gekippt und um 90, 180 und 270° gedreht (22 Seiten), je mit und ohne
  `--deskew`; Wörter aus `pdftotext -bbox`.
- **Umgebung:** M1, 8 GB; ocrmypdf 17.8.0, Tesseract 5.5.3; Paddle fast aus
  diesem Checkout. Last 2,4–4,5 durch andere Sitzungen; Vorher und Nachher
  liefen immer direkt hintereinander, mindestens zwei Runden.

**Wohin die Zeit geht** (OCRmyPDF allein, `--optimize 0 --output-type pdf`,
8 Handyfoto-Seiten, s/Seite):

| Variante | s/Seite |
|---|---:|
| beide Flags | 5,37 |
| nur `--rotate-pages` | 3,56 |
| nur `--deskew` | 4,35 |
| keines | 2,51 |

Je Schritt mit beiden Flags: Entzerren 1,71 (davon Tesseracts Winkel 0,73,
Drehen 0,35, PNG schreiben 0,49), OSD 0,74, Vorschau-Raster 0,17, sichtbares
JPEG 0,16. Das Vorschau-Raster ist auf 300 dpi begrenzt; die Tesseract-Aufrufe
allein sind also nicht der große Posten, sondern das Neuzeichnen der Seite.

**Was das Plugin ändert.**
- Der Schiefwinkel wird auf der Vorschau gemessen, gleichzeitig mit der OSD.
  Vorschau- und Rasterwinkel lagen auf den 22 Seiten höchstens 0,08°
  auseinander. Nach einer Drehung um 90 oder 270° wird neu gemessen.
- Während der OSD zeichnet Ghostscript die Seite schon aufrecht; ohne Drehung
  ist das genau das Raster, das OCRmyPDF danach zeichnen würde.
- Unter 0,5° bleibt die Seite ungedreht. In der Kippreihe änderte sich die
  Wortzahl von `pdftotext -bbox` mit Paddle fast auch bei 3–4° kaum (951
  gegen 956 und 350 gegen 350, mit und ohne Entzerren); 0,5° lässt also
  reichlich Abstand. Die 442 gegen 341 Wörter der Spike-Messung
  (`docs/paddle-textlayer.md`) treten heute nicht mehr auf.
- Das entzerrte Bild wird mit PNG-Stufe 1 statt 6 geschrieben (gleiche
  Pixel, 0,19 statt 0,49 s), aber nur, wenn das sichtbare Bild ohnehin als
  JPEG neu kodiert wird. Ein PNG-Seitenbild übernimmt img2pdf unverändert;
  mit Stufe 1 wuchs eine Flate-Graustufenseite bei `--optimize 0` um 38 %.
- **B5:** Alle `pdf-combine`-Läufe bestanden das Quality Gate.

**Zeit, Aufpreis beider Flags gegenüber keinem (s/Seite):**

| Seiten, Engine | vorher | nachher | Faktor |
|---|---:|---:|---:|
| 8 Handyfotos, Paddle fast, `--jobs 1` | 2,61 | 0,66 | 4,0 |
| schiefe Mischung, Paddle fast | 2,62 | 0,93 | 2,8 |
| schiefe Mischung, Tesseract, `--jobs 2` | 1,31 | 0,57 | 2,3 |

Ohne das vorgezogene Raster lag der Aufpreis auf den Handyfotos bei 1,20
(Faktor 2,2), auf der schiefen Mischung bei 1,45 (Faktor 1,8). Ganze Läufe über `pdf-combine` (Paddle fast, mit Zusammenführen und
Quality Gate): 8 Handyfotos 5,71 → 3,44 / 3,91 s/Seite, schiefe Mischung
5,09 / 5,32 → 3,58 / 3,53. Die Wahrheitsmenge lief 102 → 70 s, Holdout
76 → 54 s, Holdout 2 84 → 58 s.

**Qualität.**
- **Lesereihenfolge** (42 Seiten): unverändert oder leicht besser. Nicht
  gefundene Zeilen 13 → 11, 13 → 14 und 5 → 3; n09 91,6 → 91,8 %, n13
  99,9 → 100 %, m07 98,7 → 98,8 %; keine Seite verschränkt mehr oder weniger.
- **Text:** Läufe sind deterministisch (zwei Runden je Stand gleich). Vorher
  gegen nachher unterscheiden sich 0–8 % der Wort-Tokens je Seite, und die
  Reihenfolge verschiebt sich auf Zweispaltern: Apple Vision liest eine um
  wenige Zehntelgrad anders gedrehte Seite anders. Auf der 4°-Seite liegt
  der Text gegen dieselbe Seite ungekippt vorher 61, nachher 60 Tokens
  daneben.
- **Gedrehte Seiten:** Die einzige Seite der Kippreihe, die OSD dreht (90°),
  ergibt vorher und nachher denselben Text. Die übrigen gedrehten Seiten
  dreht OSD weder vorher noch nachher (#152).

**Grenzen.**
- Die Kohorten von `stage1_bench.py`, auch die Schief-Kohorte, sind nicht
  gemessen, weil ihre Quellen fehlen.
- Auf Seiten über 0,5° bleibt nur der kleinere Gewinn aus vorgezogenem
  Raster, gleichzeitiger Winkelmessung und schnellerem PNG; die schiefe
  Mischung (5 von 8 Seiten gedreht) zeigt, dass das für Faktor 2 reicht.
- Mit `--jobs 2` und mehr laufen die Seiten ohnehin parallel; dort zählt vor
  allem die gesparte Arbeit, nicht das Überlappen.
- Das Plugin ersetzt drei Schritte aus OCRmyPDFs internem Modul
  `_pipelines._common`; es setzt die gepinnte Version 17.8.0 voraus und
  bricht beim Laden ab, wenn ein Schritt fehlt.
