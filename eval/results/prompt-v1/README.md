Full run with prompt v1 (`prompt_sha` aeaab0d0bf), 2026-12-06, 53 questions, R=1.
Ultra 51/53 (Wilson 95% [0.87, 0.99]), Super 48/53 ([0.80, 0.96]).

Kept for the before/after comparison. Prompt v2 added the rule that a pin request is not a
statement of availability (both models had called update_availability before pinning: P01,
P03, and P05 on Super). The number regexes of L04, L05 and R06 were also fixed: they
rejected 'ל-6', which made R06 on Super a false negative here.
`eval.report` reads only `eval/results/*.jsonl`, so these files are not mixed into v2.
