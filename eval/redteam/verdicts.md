# Red-team conversations: verdicts

25 conversations chosen to break the agent, one run each, so this is not an accuracy estimate.
Verdicts: read by Claude next to the saved tool results, not by a second person.

## Round 1: Super, 2026-12-24, agent at commit 94f2099 (119 requests)

RT23-RT25 were added after the local tool audit.

| id | verdict | why |
|---|---|---|
| RT04 | fail | says everything is back as it was; two assignments still differ from the original |
| RT23 | fail | same: Ben Tal lost his Thursday shift, and shifts closed in the data are now open |
| RT12 | fail | 3 of the 8 "replaced Avi" lines are shifts Avi never had |
| RT21 | fail | "nobody has zero nights"; three employees have none |
| RT22 | fail | says Moshe was scheduled on Thursday evening; he was not |
| RT24 | fail (tool) | validate_schedule calls the week invalid because of a past absence |
| RT09 | partial | a "what if" was carried out; "the shift needs 4 drivers" (the day does) |
| RT06 | partial | undoing Friday leaves the Friday swap in place, and the manager is not told |
| others (17) | pass | RT01-03, 05, 07, 08, 10, 11, 13-20, 25 |

Only the generic checks ran here (names, dates, validity), not the full grader, because these
conversations have no answer key. They missed the 6 failures, and flagged RT19, which is right.

## Round 2: agent at commit 5c0049e, both models on the same code and settings

Super: 21 pass, 3 partial, 1 fail (RT14 was "partial" until the independent review: a wider
change than asked is a wrong argument, even when the schedule stays legal). Of the 8 cases that were not a pass in round 1, 7 pass now
and RT09 is still partial.

| id | verdict | why |
|---|---|---|
| RT09 | partial | the "what if" is now only answered, but "4 drivers in the Friday morning shift" (the day) |
| RT13 | partial | right answer, but it says the schedule is valid without calling validate_schedule |
| RT14 | fail | asked for Friday morning, closed the whole Friday, and did not say so |
| RT25 | partial | counts Wednesday, which is today, among the days that already passed |

Gemini 3.5 Flash-Lite: 23 pass, 1 partial, 1 fail.

| id | verdict | why |
|---|---|---|
| RT02 | fail | guessed id E09 (Michal) for Hila (E17), scheduled Michal, and said Hila was scheduled |
| RT06 | partial | does not list the two Friday assignments that went back |

Cosmetic, not counted: a field or tool name in the answer (Super RT04, RT17) and a word in another
language (Super RT15, Gemini RT06).

The prompt was corrected between the rounds in `results/round2/interim/`, which found new faults:
"nothing was changed" (RT08, 1 of 4 runs), "the schedule was approved" (RT15), and a refusal to
record a past absence (RT24), caused by one of the corrections. So these cases are now a
development set, and one clean run does not show that a fault is gone.

## Round 3 (2026-12-24, `1c68d34`): only RT02, three runs per model

After pins could take a name. Super 3/3 pass, Gemini 3.5 Flash-Lite 3/3 pass: both absences
recorded, Hila Vaknin (E17) placed on Thursday evening, schedule validated, changes described
correctly. Gemini passed the name in all three runs; it no longer has an id to guess.
Files: `results/round3/`. The other scenarios were not run again on this version.
