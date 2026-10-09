# Review report

## g1-discovery-design

Accepted 6, dropped 0.

- Round 1: Two tasks are accepted and four need revising. The batch matches the spec on difficulty mix, domains and the session pattern, every reference passes validate --check-references, and the facts I checked are correct. Checks with check-answer show the contains gates in the audit-backlog and slot-booking tasks let a realistic wrong answer through and reject a correct one worded differently. The payout task's pence group rejects valid wording like "50 GBP" or "£50:", and its frontier label isn't credible because the £5,000 mismatch sits in one sentence. The provisioning ADR's long_context tag is wrong because the 30-day replay requirement isn't buried.
- Round 2: All four round-1 fixes were applied and validate --check-references passes. story-audit-findings-backlog (now judge-only, rubric 1,041 chars) and adr-provisioning-event-stream (tag fixed) are accepted. Two tasks need small contains-list changes: in reqrev-delivery-slot-booking, the bare "hold" phrase I suggested in round 1 matches "stakeholder" and "holders", so three wrong answers pass the contains part. In reqrev-claims-payout-api (now credibly frontier), the new PP-10 group rejects correct answers that say "dispatched", "delivery time" or "reject every attempt as expired". The exact replacement phrase lists are in the review; I tested them on a scratch copy: all wrong answers fail, all correct variants and the reference pass.
- Round 3: The round-2 fixes were applied to both tasks and validate --check-references passes. Facts, rubrics, labels and prompts are still sound. Both tasks still fail C2/C3 because of their free-text "explain why" contains groups. New wrong answers pass through generic phrases ("expir", "released", "time limit"; "every attempt", "per attempt", "dispatch"), and correct answers worded naturally fail. Fix: drop the DS-06 explanation group, and replace the PP-10 explanation group with a ["pp-10", "pp 10", "pp10"] id group, leaving the explanations to the rubric points that already require them. I tested this on a scratch copy (review3/g1-fixed3.yaml): references pass, all correct variants pass, and wrong payout answers that skip PP-10 now fail.
- Round 3-fix: Applied the round-3 reviewer's own tested fix (id-only contains groups; explanations left to the judge) to both reqrev tasks, which were otherwise sound; accepted on that basis.

## g2-build

Accepted 6, dropped 0.

- Round 1: Four of the six tasks are accepted and two need revising. All 6 references pass validate --check-references, and 20 of the 22 plausible wrong answers I ran through check-answer fail. The two that pass are both for refactor-shipping-rate-table: one writes the EU limits as 1.99/9.99, the other keeps the old if/elif chain and adds an empty RATES dict. The fix is new asserts at 1.995/9.995 kg plus a check that removing a zone from RATES makes it unknown. refactor-cdr-dedupe-linear is labelled hard, but the obvious dict-index translation of the loop passes first time. It needs either a medium label (the group would then be one hard task short) or a match rule a dict key can't express, such as a 60-second window around the record currently kept, whose anchor moves on replacement. Scratch answers and fuzz scripts are in /private/tmp/claude-501/-Users-pd-sahaj-internal-PoV-Intelligent-Engineering-intelligentRouting/0ac4ada7-d406-4d33-b7d0-35c261ed055f/scratchpad/pilot/g2-build/review1/.
- Round 2: Both round-1 fixes were applied, validate --check-references passes, and both references match the original code on fuzzing with 0 mismatches. Each task still lets one plausible wrong answer through. In the shipping refactor, an inclusive EU table with limits 1.999/9.999 passes; the fix is to add math.nextafter() boundary cases. In the CDR dedupe, grouping by MSISDN and keeping the original inner scan passes even though it is quadratic for a busy number (more than 20 s on 20k calls, against 0.01 s for the reference); a single-MSISDN performance assert would close this and make the hard label credible.
- Round 3: Both round-2 fixes were applied as specified: the nextafter limit cases for the shipping table, and the 20k-call busy-MSISDN timing test for the CDR dedupe. validate --check-references passes for all 6 tasks, and both references matched the original code with 0 mismatches on fresh fuzzing. Every plausible wrong answer now fails: epsilon-encoded EU limits, the per-MSISDN quadratic scan (timeout), anchor bugs, tie handling with >=, and missing +44 normalisation. Correct answers written in a different style pass, so both tasks are accepted.

## g3-data-test

Accepted 6, dropped 0.

- Round 1: All six tasks pass validate --check-references. I tested the graders with check-answer against 31 realistic wrong answers and 11 correct answers written in a different style: every wrong answer failed and every correct alternative passed, so C1-C3 hold across the batch. The difficulty mix matches the pilot spec (2 easy, 2 medium with traps, 2 hard/frontier), with traps that turned out to be real, such as date(x) = x letting a NULL through; the only nit is that the edit clause in the policy-version task slightly hints that an update trigger is needed. Scratch answers are in /private/tmp/claude-501/-Users-pd-sahaj-internal-PoV-Intelligent-Engineering-intelligentRouting/0ac4ada7-d406-4d33-b7d0-35c261ed055f/scratchpad/pilot/g3-data-test/review1/.

## g4-review-operate

Accepted 6, dropped 0.

- Round 1: I accepted 1 of the 6 tasks and sent 5 back for revision; none were rejected. validate passes and every reference passes its grader. The batch has the right difficulty mix, and every wrong answer I wrote failed as it should. The main problem is that in 4 of the 6 tasks, a correct answer worded a little differently fails the substring check, so those phrase lists need more variants, e.g. "new TLS certificate", "4,200m", "corvid-databind:2.9.7" and "query parameter". Separately, the group's only frontier task (incident-quote-retry-storm-tz) states in its prompt that catalog-svc is not on the quote path and names the time zone outright, so the frontier label isn't credible until those giveaways are removed. devops-sca-databind-transitive also carries a recency tag it shouldn't have, because the library and CVE are made up and fully described in the prompt.
- Round 2: All round-1 fixes were applied, validate --check-references passes, and 29 check-answer runs behaved as expected except in one task. incident-ledger-cert-expiry still fails C3: three correct fixes ("update the TLS certificate on ledger-svc", "replace ledger-svc's expired certificate", "install a current certificate") fail its fix-phrase group, so the review recommends dropping that group and leaving the fix check to the judge. incident-quote-retry-storm-tz is now a credible hard/frontier task with a buried time zone and two decoy triggers, but it needs two small fixes: add the missing false_premise tag, and trim its 1,317-char rubric to under about 1,200. The other three tasks are accepted.
- Round 3: Both round-2 fixes were applied: the ledger task dropped the fix-verb contains group, and the retry-storm task added the false_premise tag and cut its rubric to 1,072 chars. validate --check-references passes for all 6 tasks, and 14 check-answer runs behaved as expected: all wrong answers fail, and all correctly worded variants pass, including the three that failed in round 2. Both tasks are accepted, so the g4 group is 6/6 accepted. One non-blocking nit is recorded: 'TRIGGER_UTC:15:02' with no space after the colon fails.

## g5-knowledge

Accepted 6, dropped 0.

- Round 1: Two of the six tasks are accepted and four need small fixes; validate passes, all six references are correct, and every plausible wrong answer I wrote failed check-answer. The difficulty mix and domain spread match the pilot spec. The fixes: two contains graders (meter escalation, DaemonSet) reject a correct answer that puts the identifier in backticks; the Kafka prompt lets segment.bytes count as a valid answer, but the grader rejects it; and the Go task's "any defect already present" hint plus a 4-way menu make its frontier tag not credible.
- Round 2: All four round-1 fixes were applied: the backtick variants are added, the Go task has a neutral question and a free-text MISPLACED_STATEMENT line in place of the menu, and the Kafka task's bursty volume rules out segment.bytes. validate --check-references passes. check-answer shows that the correct-answer variants pass and the plausible wrong answers fail for every reviewed task, so all four are accepted. One non-blocking nit: "ingest-oncall, 300" passes the RAG grader because "30" is a prefix of "300", but no realistic reading of the runbook gives 300.

## Dataset now

30 tasks in `data/sdlc.yaml`.

| Category | easy | medium | hard |
|---|---|---|---|
| architecture_decision | 1 | 1 | 0 |
| bug_fix | 1 | 1 | 0 |
| code_and_pr_review | 1 | 1 | 0 |
| code_explanation | 0 | 1 | 1 |
| code_generation | 1 | 0 | 1 |
| data_api_design | 1 | 0 | 1 |
| devops_and_dependencies | 0 | 1 | 1 |
| incident_and_logs | 1 | 0 | 1 |
| quick_facts | 1 | 1 | 0 |
| rag_qa | 1 | 0 | 1 |
| refactoring | 0 | 1 | 1 |
| requirements_review | 0 | 1 | 1 |
| sql_generation | 0 | 1 | 1 |
| stories_and_backlog | 1 | 0 | 1 |
| unit_test_generation | 1 | 1 | 0 |
