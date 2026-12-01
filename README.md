# testrunner

Generischer Testrunner für willinsight-Projekte. Er führt die volle Testsuite eines Projekts aus und
schreibt das Ergebnis in eine Datei `result.json`. Später meldet er es auch als Haken im Pull Request.
**Keine GitHub Actions nötig.**

Geplant (ein PR pro Schritt):

| PBI | Inhalt | Stand |
|---|---|---|
| 1 | Werkzeug liest `testrunner.toml`, führt die Schritte aus, schreibt `result.json` | PR #1 |
| 2 | «main + Branch» in einem Zwischenordner zusammenlegen | PR #2 |
| 3 | Haken und PR-Kommentar über die GitHub-API | PR #3 |
| 4 | multichannel-lab anschliessen + PowerShell-Anleitung | PR im multichannel-lab |
| 5 | Terraform-Modul für Google Cloud Build (nur Code), siehe [`infra/gcp/`](infra/gcp/README.md) | PR #4 |
| 6 | Erster Cloud-Lauf, Dauer und Kosten messen (nach Go des PO) | offen |
| 7, 8 | Cloud-Kosten-Cockpit (Ops Console) | offen |
| 9 | Arbeiter im Heimnetz: `ssh` über privaten Tunnel (z. B. Tailscale) und Docker-Container (Linux-Laptop, NAS) | offen |
| 10 | Orchestrator `testrunner dispatch` + Arbeiter-Liste `workers.toml` (neuer Rechner/NAS = neuer Eintrag) | offen |
| 11 | Cockpit-Seite «Testrunner»: wer testet was, Schritt, seit wann | offen |
| 12 | Betrieb: Sicherheit, Aufräumen, Caches, Updates, wackelige Tests, Nachtlauf | offen |

## Bausteine

| Baustein | Aufgabe |
|---|---|
| Runner (`testrunner run`) | führt die Schritte in einem Ordner aus; weiss nicht, wo er läuft |
| Arbeiter (`local`, `ssh`, `cloudbuild`, …) | gleiche Schnittstelle; ein neuer Arbeiter = ein kleiner Adapter |
| Arbeiter-Liste `workers.toml` | Name, Art, Adresse, Priorität, CPUs/RAM; neuer Rechner = neuer Eintrag |
| Orchestrator (`testrunner dispatch`) | findet PRs ohne Haken, wählt den ersten freien Arbeiter, meldet «läuft» und das Urteil im PR |

## So funktioniert es

Jedes Projekt legt im Hauptordner eine Datei `testrunner.toml` an. Darin steht pro Schritt ein Befehl,
als Liste von Wörtern (ohne Shell), damit er unter Windows und Linux gleich läuft:

```toml
[project]
name = "multichannel-lab"

[[steps]]
name = "backend-pytest"   # Buchstaben, Ziffern, . _ -
cwd = "backend"           # Ordner relativ zum Projekt (Standard ".")
run = ["uv", "run", "pytest", "-q"]
timeout_min = 30          # danach wird der Schritt gestoppt (Standard 30, höchstens 600)
env = { CI = "1" }        # optional, nur Textwerte
```

Unbekannte Schlüssel sind ein Fehler, damit ein Tippfehler nie still eine Einstellung verschluckt.
Ein vollständiges Beispiel liegt in [`examples/testrunner.toml`](examples/testrunner.toml).

## Starten (Windows PowerShell)

Einmal das Werkzeug installieren:

```powershell
uv tool install git+https://github.com/willinsight-ch/testrunner
```

Dann im Projektordner:

```powershell
cd F:\GIT_REPOS\willinsight\multichannel-lab
testrunner list
```

```powershell
cd F:\GIT_REPOS\willinsight\multichannel-lab
testrunner run
```

Nur einzelne Schritte erneut laufen lassen (zum Beispiel nach einem Fix):

```powershell
cd F:\GIT_REPOS\willinsight\multichannel-lab
testrunner run --only backend-pytest
```

«main + Branch» testen, so wie es nach dem Merge aussähe (nichts wird gepusht, dein Checkout bleibt unverändert):

```powershell
cd F:\GIT_REPOS\willinsight\multichannel-lab
testrunner merge --branch feat/28-outlook-konfig
```

Der Runner holt `main` und den Branch frisch von GitHub, legt sie in einem Zwischenordner im Temp-Ordner
zusammen, testet dort mit der `testrunner.toml` aus dem zusammengelegten Stand und löscht den Ordner danach.
Ein Merge-Konflikt ergibt `ERROR` mit dem Grund, ohne Testlauf. Mit `--expect-head <Commit>` verweigert er
den Lauf, falls der Branch inzwischen weitergerückt ist. Der Checkout braucht die volle Git-Historie (kein
`--depth`-Klon).

Einen Pull Request testen und das Ergebnis direkt im PR melden:

```powershell
cd F:\GIT_REPOS\willinsight\multichannel-lab
testrunner pr 281
```

Der Runner liest den PR bei GitHub (Branch, Ziel-Branch, exakter Commit), setzt sofort den Haken
«testrunner: running on <Arbeiter>» (gelb), testet «Ziel + Branch» wie oben und setzt am Ende grün oder rot.
Dazu schreibt er **einen** Kommentar mit der Tabelle der Schritte; bei jedem weiteren Lauf wird dieser Kommentar
aktualisiert statt neu geschrieben. Geschlossene PRs und PRs aus fremden Forks testet er nicht.
`--no-report` testet ohne Meldung.

Anmeldung bei GitHub ohne Token kopieren: einmal pro Rechner `gh auth login` (Bestätigung im Browser). Der
Runner nimmt das Token von `gh`. Alternativ `GH_TOKEN` setzen (Rechte: Commit statuses write, Pull requests
write, Contents read). Keine GitHub Actions, die Status-API ist auf jedem Plan gratis.

Weitere Optionen: `--fail-fast` (nach dem ersten roten Schritt aufhören), `--quiet` (nur Zusammenfassung),
`--results <Ordner>`, `--worker <Name>`, `--config <Datei>` (eine andere `testrunner.toml`, z. B. bevor das
Projekt eine eigene hat).

## Ergebnis

Jeder Lauf schreibt nach `.testrunner/runs/<run_id>/` (diesen Ordner in `.gitignore` aufnehmen):

* `result.json` – Schema `willinsight-testrunner-result/1`: Urteil, Gründe, Commit, Schritte mit Dauer
  und Testzahlen, Arbeiter, Plattform. Ohne Pfade, Benutzernamen oder Umgebungswerte.
* `steps/<name>.log` – die volle Ausgabe jedes Schritts.

Urteile (wie beim JOB-HUB-Runner, nur `PASSED` ist grün):

| Urteil | Bedeutung |
|---|---|
| `PASSED` | Befehl mit Exit-Code 0 beendet |
| `FAILED` | anderer Exit-Code (Tests rot, Lint-Befunde) |
| `TIMEOUT` | `timeout_min` überschritten, Schritt samt Unterprozessen gestoppt |
| `ERROR` | Schritt konnte nicht starten (Befehl oder Ordner fehlt) |
| `SKIPPED` | wegen `--fail-fast` nicht gelaufen |
| `ABORTED` | mit Ctrl+C abgebrochen |

Das Gesamturteil ist das schlechteste Schritt-Urteil. Ein übersprungener Schritt macht einen Lauf nie grün.
Exit-Code des Befehls: 0 grün, 1 rot, 2 sonst, 3 Konfigurationsfehler.

Die Testzahlen (`912 passed`) liest der Runner aus der letzten Zusammenfassungszeile von pytest, vitest
oder Playwright. Sie sind nur Information, das Urteil kommt immer vom Exit-Code.

## Herkunft

Ideen (Ergebnisformat, Urteilsregeln, keine Pfade im Ergebnis) aus `williste2/JOB_HUB_TEST_RUNNER`.
Code neu und schlank, ohne JOB_HUB-Abhängigkeiten.

## Checks dieses Repos (lokal, keine Actions)

```powershell
cd F:\GIT_REPOS\willinsight\testrunner
uv run pytest -q
```

```powershell
cd F:\GIT_REPOS\willinsight\testrunner
uv run ruff check .
```

```powershell
cd F:\GIT_REPOS\willinsight\testrunner
uv run mypy
```
