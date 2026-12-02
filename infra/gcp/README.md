# testrunner in Google Cloud (Terraform)

Richtet in einem eigenen Google-Cloud-Projekt alles ein, damit **jeder Pull Request** der eingetragenen Repos
automatisch in Google Cloud Build als «main + Branch» getestet wird, auch wenn kein Rechner zuhause läuft.
Den grünen oder roten Haken im PR setzt die GitHub-App «Google Cloud Build». **Keine GitHub Actions.**

> Stand: nur Code. Eingerichtet wird erst nach dem Go des PO (`--apply`). `bash setup.sh <projekt>` ohne
> Option ändert nichts, es zeigt nur, was angelegt würde.

## Was angelegt wird

| Teil | Wozu |
|---|---|
| APIs Cloud Build, Budgets, Logging, IAM | nötig für die übrigen Teile |
| Dienstkonto `testrunner-build` | darf nur Logs schreiben, **keine Schlüsseldatei** |
| ein Cloud-Build-Trigger pro Repo | testet einen PR auf `main`, standardmässig **nur auf Abruf**: Kommentar `/gcbrun` im PR (nach jedem neuen Push erneut) |
| Budget mit Alarm bei 50, 90, 100 % | E-Mail an dich, z. B. CHF 16 pro Monat (Obergrenze 50 im Code). Die Währung muss die des Rechnungskontos sein (`budget_currency`), sonst lehnt Google mit Fehler 400 ab |

Ein weiteres Projekt anschliessen = eine Zeile in `terraform.tfvars` unter `repos`, dann erneut `--apply`.
Das Projekt braucht nur eine `testrunner.toml` im Hauptordner.

## Einrichten (Google Cloud Shell im Browser)

Cloud Shell: <https://shell.cloud.google.com>. Dort sind `gcloud` und `terraform` schon installiert und du bist
angemeldet. Nichts auf Windows installieren, keine Keys austauschen.

1. Repo holen (einmal):

   ```bash
   gh auth login || true
   git clone https://github.com/willinsight-ch/testrunner.git ~/testrunner
   ```

2. Anschauen, was passieren würde (ändert nichts):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh willinsight-testrunner
   ```

3. Einrichten (erst nach Go; fragt vor jeder Änderung «yes»):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh willinsight-testrunner --apply
   ```

   Unterwegs zeigt das Skript einmal einen Link, um die GitHub-App «Google Cloud Build» für die Repos
   zuzulassen. Das ist ein Klick, kein Key. Dabei nur die Repos verbinden, die getestet werden
   (z. B. multichannel-lab, nicht testrunner selbst), und beim Schritt «Create a trigger» nur **Done**
   klicken: den Trigger legt Terraform an.

4. Wieder abbauen (Projekt bleibt, Trigger, Konto und Budget werden entfernt):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh willinsight-testrunner --destroy
   ```

**Terraform-Zustand nicht löschen:** Ohne `terraform.tfstate` kann Terraform nichts mehr ändern oder abbauen.
Eingerichtet am 01.12.2026 vom Windows-Laptop aus; der Zustand liegt dort (nicht im Git). Sonst liegt er in der Cloud Shell unter `~/testrunner/infra/gcp/terraform.tfstate` (bleibt dort
erhalten, nicht im Git).

## Kosten

**Auf Abruf (Standard, PO 01.12.2026):** Bei vielen PRs pro Tag wäre «jeder Push startet einen Lauf» teuer
(ein voller multichannel-lab-Lauf ca. 30-40 Minuten). Darum startet ein Lauf nur, wenn ein Owner oder
Mitarbeiter `/gcbrun` in den PR schreibt, sinnvollerweise einmal direkt vor dem Merge.

**Ohne Kommentar (für Agenten):** Ein zweiter Trigger pro Repo startet einen Lauf, wenn ein Commit auf einen
Branch mit dem Präfix `gcbrun/` gepusht wird: `git push origin <PR-Head-SHA>:refs/heads/gcbrun/<name>`. Der Haken
landet auf diesem Commit und erscheint deshalb im PR. Danach den Branch `gcbrun/<name>` wieder löschen.
(Hintergrund: Kommentare aus Claude-Cloud-Sitzungen werden von einem Filter verändert, `/gcbrun` kommt dort nicht an.) Wer jeden Push testen
will, setzt pro Repo `mode = "push"`.

Gerechnet wird pro Build-Minute. Cloud Build hat ein monatliches Gratis-Kontingent im Standard-Pool
(`E2_MEDIUM`); **vor dem Einrichten auf der Google-Preisseite prüfen**, wie gross es aktuell ist. Grössere
Maschinen (`machine = "E2_HIGHCPU_8"`) sind schneller, aber nicht gratis. Das Budget meldet sich per E-Mail,
es stoppt Builds nicht von selbst.

## Offen bis zum ersten echten Lauf (PBI 6)

- **Entschieden (PO 01.12.2026):** `willinsight-ch/testrunner` wird öffentlich, damit Cloud Build den Runner ohne Schlüssel installieren kann. Vor dem ersten Cloud-Lauf prüfen, dass das Repo öffentlich ist.

- Prüfen, dass der Cloud-Build-Checkout den `.git`-Ordner behält und `origin` holen kann (`build-step.sh`).
- Dauer und Kosten eines vollen multichannel-lab-Laufs messen; danach Maschinentyp festlegen.
- Das Standard-Bild `mcr.microsoft.com/playwright:v1.65.1-noble` passt zu multichannel-lab (Playwright 1.65.1); bei einem Versionswechsel im Projekt `build_image` mitziehen.
