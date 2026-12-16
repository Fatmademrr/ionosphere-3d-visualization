# Usability study kit (S11, NFR-6, NFR-7)

This kit is for the usability study the proposal plans for S11: participants complete three tasks
taken from the use cases, then fill in the System Usability Scale (SUS) questionnaire. The target
is a mean SUS score of at least 70 (NFR-6). The last section is the cross-browser checklist for
NFR-7.

**Status: not run yet.** No participant data exists. Results go into section 6 when the study is
done; nothing here may be filled in with made-up numbers.

## 1. Procedure

| Item | Plan |
| --- | --- |
| Participants | 5-8 people per group, from the personas in [use-cases.md](../requirements/use-cases.md): students (P3), researchers (P1), at least one person outside the team's department |
| Setting | One participant at a time, 25-30 minutes, a laptop with a 1920x1080 screen, current Chrome |
| System | `ionolander serve` on the test laptop with the four observed and four demo datasets |
| Start state | `http://127.0.0.1:8000/#` (a fresh view; clear the URL hash between participants) |
| Language | Participant's choice (EN or TR); the UI language switch is in the top bar |
| Recording | Observer notes on paper or in a spreadsheet: completion, time, errors, comments. No screen or audio recording without separate written consent |
| Consent | Read the consent text (section 2) and get a yes before starting; participants may stop at any time |
| Data | Store only a participant number (P01, P02, ...), group and answers; no names or e-mail addresses with the answers |

Moderator rules: read the task text as written, do not point at controls, answer "what would you
try?" to questions, and stop a task after 5 minutes (counts as not completed).

## 2. Consent text

**EN.** We are testing a web application, not you. You will do three short tasks and fill in a
ten-question form. It takes about 25 minutes. We write down whether each task worked, how long it
took and what you say; we do not record your name with your answers. You can stop at any time
without giving a reason. Do you agree to take part?

**TR.** Sizi değil, bir web uygulamasını test ediyoruz. Üç kısa görev yapacak ve on soruluk bir
form dolduracaksınız. Yaklaşık 25 dakika sürer. Her görevin başarılı olup olmadığını, ne kadar
sürdüğünü ve söylediklerinizi not alıyoruz; adınızı yanıtlarınızla birlikte kaydetmiyoruz.
İstediğiniz zaman gerekçe göstermeden bırakabilirsiniz. Katılmayı kabul ediyor musunuz?

## 3. Tasks

| # | Use case | Task (EN) | Görev (TR) | Completed when |
| --- | --- | --- | --- | --- |
| T1 | UC-1 | Show the 3D electron density for the May 2024 storm at 10 May 2024, 21:00 UT. | Mayıs 2024 fırtınası için 3B elektron yoğunluğunu 10 Mayıs 2024 saat 21:00 UT'de gösterin. | Event storm-2024-05, observed dataset, 3D density layer on, timeline at 21:00 UT ±15 min |
| T2 | UC-2 | How much higher is the VTEC over Europe in this storm than on the quiet day? Give a rough number. | Bu fırtınada Avrupa üzerindeki VTEC, sakin güne göre yaklaşık ne kadar yüksek? Kabaca bir sayı söyleyin. | "Δ vs quiet day" layer on and a value read from the map, the colour bar or the location readout (any plausible number counts) |
| T3 | UC-3 | Pick Ankara and tell us the height of the density peak (hmF2) there, and whether it is a measurement or an estimate. | Ankara'yı seçin ve oradaki yoğunluk tepesinin yüksekliğini (hmF2) söyleyin; bu bir ölçüm mü, tahmin mi? | Location near 40°N 33°E selected, hmF2 read from the profile chart, and the participant says it is a model-based estimate |

Measures per task: completed (yes / with help / no), time in seconds, number of wrong turns
(opening an unrelated panel or layer), and comments.

## 4. SUS questionnaire

Answer on a scale from 1 (strongly disagree) to 5 (strongly agree). The English items are
Brooke's original SUS (1996) with "system" kept; the Turkish items are our translation and must be
checked by a second team member before use (back-translation).

| # | EN | TR |
| --- | --- | --- |
| 1 | I think that I would like to use this system frequently. | Bu sistemi sık sık kullanmak isteyeceğimi düşünüyorum. |
| 2 | I found the system unnecessarily complex. | Sistemi gereksiz yere karmaşık buldum. |
| 3 | I thought the system was easy to use. | Sistemin kullanımının kolay olduğunu düşündüm. |
| 4 | I think that I would need the support of a technical person to be able to use this system. | Bu sistemi kullanabilmek için teknik bir kişinin desteğine ihtiyaç duyacağımı düşünüyorum. |
| 5 | I found the various functions in this system were well integrated. | Sistemdeki çeşitli işlevlerin iyi bütünleştirildiğini düşündüm. |
| 6 | I thought there was too much inconsistency in this system. | Sistemde çok fazla tutarsızlık olduğunu düşündüm. |
| 7 | I would imagine that most people would learn to use this system very quickly. | Çoğu insanın bu sistemi çok çabuk öğreneceğini tahmin ediyorum. |
| 8 | I found the system very cumbersome to use. | Sistemi kullanmayı çok zahmetli buldum. |
| 9 | I felt very confident using the system. | Sistemi kullanırken kendimden çok emin hissettim. |
| 10 | I needed to learn a lot of things before I could get going with this system. | Bu sistemi kullanmaya başlamadan önce birçok şey öğrenmem gerekti. |

**Scoring.** For odd items subtract 1 from the answer; for even items subtract the answer from 5.
Add the ten results and multiply by 2.5, giving 0-100 per participant. Report the mean, the
standard deviation, n and each participant's score; with fewer than 8 participants also report the
range, and do not compare groups statistically.

Two open questions after the form: "What was the most confusing moment?" / "En kafa karıştırıcı an
neydi?" and "What would you change first?" / "İlk neyi değiştirirdiniz?"

## 5. Cross-browser checklist (NFR-7)

Run on each browser at 1920x1080 and once at 1280x720. Mark pass, fail (with a note) or n/a.

| Check | Chrome | Firefox | Edge |
| --- | --- | --- | --- |
| Page loads, API status shows "API online" | | | |
| Globe renders; drag rotates, wheel zooms, "Reset view" works | | | |
| 3D electron density layer draws, opacity and range sliders change it | | | |
| Altitude slice and vertical exaggeration work | | | |
| Timeline: play, pause, step, drag; Kp bars visible | | | |
| Click on the globe selects a location; profile, series and sky map appear | | | |
| "Show table" opens a table for each chart | | | |
| Δ vs quiet day layer and colour bar | | | |
| 2D view shows the same map | | | |
| PNG and CSV export download files; CSV has the attribution lines | | | |
| Share link copied; opening it in a new tab restores the view | | | |
| Language switch EN ↔ TR changes every visible label | | | |
| No errors in the browser console | | | |
| Without WebGL 2 (disable hardware acceleration) the 2D map and a notice appear | | | |

Record the browser version and operating system for each column. Chrome on macOS has been checked
during development (2026-12-16); Firefox and Edge have not.

## 6. Results

Not run yet. Template:

| Participant | Group | Language | T1 | T2 | T3 | SUS |
| --- | --- | --- | --- | --- | --- | --- |
| P01 | | | | | | |

Summary: mean SUS = …, SD = …, n = … (target ≥ 70). Main problems found and the issues opened for
them: …
