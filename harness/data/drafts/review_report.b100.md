# Review report

## stories_and_backlog

Accepted 5, dropped 0.

- Round 1: I reviewed all 5 tasks: 3 accepted, 2 need revision. Validation passes, and my own brute-force scheduler gets every CoP value (unique best pair A+C at sprint 7). Every wrong answer I tried fails the objective graders. Both hard tasks are hard for real, multi-constraint reasons; Haiku 5.5 failing them by running out of tokens is a credible signal.

The two revisions:
- **Gift-card (easy):** the rubric requires security controls the prompt never asks for (a non-revealing error message and limits on PIN guessing). Either relax the rubric or relabel the task medium/trap/security.
- **PSP migration (hard):** the reference schedules the SAP change ("S5 by 4 Jan") inside the change freeze that its own rubric forbids. The grader also rejects the correct answer when the date is in backticks. The rubric is 1,428 characters, over the ~1,200 limit, and says notice is due "before 1 Mar" when the true deadline is 2 Mar.

Batch-level: 3 of the 5 tasks are retail, and 3 are judge-only with no objective check.
- Round 2: I accepted both revised tasks: every round-1 fix was applied, and `validate --check-references` passes. The gift-card task is now a fair "easy": its required points all come from the manager's request, and the security controls only earn extra credit. In the PSP task the SAP change now ships before the freeze, the backtick variants and notice date are fixed, and the rubric is down to 1,124 characters. I re-checked its dates (2027-08-07 is correct). `check-answer` fails five plausible wrong dates and passes the correct date written three different ways. I reviewed only the two tasks named for this round, so I did not review the revised story-cop-cross-team-sequencing task described in the probe notes.

## requirements_review

Accepted 5, dropped 0.

- Round 1: The five tasks are realistic and use only invented names. Their references are correct, validate --check-references passes, and every planted wrong answer I tried failed check-answer. The two hard tasks are hard for legitimate cross-referencing reasons (Haiku 5.5 failed them on real misses). The main problem is graders that fail correct answers, which I confirmed with check-answer: in the hotel task, the 365-vs-500-day group rejects natural correct wording such as "pushed for 365 days but bookings allowed up to 500 days", and requirement-ID groups reject range citations such as "WC-05/06" and "HG-05/06". There are also smaller fixes: the hotel rubric's "CM-09 is correct" line is too broad, the grant rubric is about 1,490 characters (the limit is about 1,200), and the rail task misses a real conflict between DR-03's "return fare" band and DR-07. Only the VOD comment-triage task is accepted as is.
- Round 2: All round-1 fixes were applied, validate --check-references passes, and the council and rail tasks are accepted. The two hard tasks are hard for legitimate cross-reading reasons and their probe failures were real misses, but each still has a contains group that fails a correct answer. In the hotel task, the new overbook and horizon phrase lists fail natural phrasings ('stale ... final room', '365 nights ... 500-night window'), and an answer that misses the horizon issue passes on a stray '365'. In the grant task, the BST group fails a '9am UK time is 8am UTC' phrasing. The fixes are a few phrases each and were tested on a scratch copy.
- Round 3: Both round-2 fixes were applied to both tasks, and validate --check-references passes. I tested with check-answer: the round-2 correct phrasings that used to fail now pass, and the wrong answers (missing HG-12, BST, x52, the horizon point or the overbooking point) fail. Both tasks are accepted as hard for legitimate cross-section reasons, and the facts, rubric lengths and C10 all hold. Two non-blocking gaps are left to the judge. The cm-06/cm-07 group can't confirm the days-vs-nights point was found. Rare horizon phrasings without '500 day(s)' fail; an optional fix is tested on a scratch copy.

## architecture_decision

Accepted 5, dropped 0.

- Round 1: I accepted the three easy and medium tasks. All references pass validate. Wrong option numbers fail check-answer and other correct formats pass. Their facts check out; one small nit is that Aurora Serverless v2 can now scale to 0 ACU. Both hard tasks need revision. Each reference is correct, and the Haiku-style wrong answers fail the contains check. But the probe evidence shows Haiku 5.5 handled every real trap, so I recommend relabelling both as medium and dropping the frontier tag (C5). Each also has one fairness gap. In eMAR, the "refining details is fine" wording still makes "C2: ACT with a 1 s throttle" defensible. In remote-unlock, nothing bounds an `issued_at` in the future, so "K2: VIOLATED" is defensible: a phone clock that runs fast extends the unlock expiry. Also, remote-unlock's "requests can arrive in either order" fact gives away K3 path (a), and its rubric should accept other sound K3 fixes. Across the batch, 3 of the 5 tasks are healthcare.
- Round 2: Both revised tasks applied every round-1 fix: eMAR has the tightened ACT definition and is relabelled medium; remote-unlock has the 2 s future bound, the leaking sentence removed and a K3 rubric that accepts equivalent fixes, and is also medium. I ran validate --check-references and check-answer on both. Every single-verdict wrong answer fails on exactly the right group (including the probe-2 Haiku answer, C14: ACT), and correct answers in other formats pass. Remote-unlock still has four optional, non-blocking nits: the K4 wording, the K2 "27 s" phrasing, a rubric of 1,345 chars and the Bluetooth clock in the K3 fix. Batch-level: this chunk now has 0 hard tasks out of 5, so architecture_decision's hard share must come from later chunks.

## data_api_design

Accepted 4, dropped 0.

- Round 1: All four references pass validate --check-references, and most traps are caught by the graders. Two sql_schema graders accept a realistic wrong answer. On the soft-delete task, a COALESCE(deleted_at,'') unique index passes. On the ledger task, a one-directional or set-based reversal-mirror check passes even though requirement 11 asks for a line-for-line (multiset) mirror. The ledger's frontier tag is not credible, because Haiku 5.5 missed only one check. The status-code task fails correct answers written with backticks or "HTTP 201". The review gives concrete fixes for each; I checked the two grader fixes in a scratch copy (scratchpad/b100/data_api_design/review1/fixed.yaml): the reference still passes and the wrong answers now fail.
- Round 2: All three tasks are accepted: the round-1 fixes were applied, and validate --check-references passes for every task. The graders now catch every realistic wrong answer I tried, including the COALESCE sentinel index, the one-way, set-based and amount-only reversal mirrors, and the unconditional account lock, while correct answers written differently still pass. The ledger task no longer has the `frontier` tag and keeps `hard`; Haiku 5.5 failed narrowly on a legitimate precision point, so the full run should confirm that label.

## code_generation

Accepted 3, dropped 2.

- Round 1: All 5 references pass validate --check-references. I graded about 60 wrong and alternative answers with check-answer. Only the SMS task caught every wrong answer. In 4 of 5 tasks a realistic wrong answer still passes. The worst is codegen-tou-tariff-charge: 7 wrong answers pass, and the 'autumn DST' and 'highest version' tests don't actually tell right from wrong. The other three slips are a strip-all-non-digits phone parser, VAT on unrounded amounts, and COMPLETE requiring `>` instead of `>=` port_at. Each fix in the review is a concrete assert, and I checked every one against the reference and the wrong answer. Relabelling the two probed tasks as medium is honest because Haiku 5.5 passed both, but it leaves the batch with 0 hard tasks (1 easy, 4 medium) when the spec asks for about 30% hard.
- Round 2: All round-1 fixes were applied and every reference passes validate --check-references. The energy-bill and TOU graders now catch every wrong answer I wrote, including all 7 TOU survivors from round 1, so both are accepted. Two tasks still let one realistic slip through each and each needs one or two extra asserts. In E.164, an answer that strips `(0)` anywhere still passes, and the stated `0044 (0)` form is never tested. In port-order, an answer that takes the cutoff from port_at's UTC date still passes. The batch still has 0 hard tasks (1 easy, 4 medium) because both former hard tasks were honestly relabelled medium after Haiku 5.5 passed them.
- Round 3: Both round-2 fixes were applied. validate --check-references passes 5/5, and the round-2 survivors now fail check-answer (E.164: 8 of 9 wrong answers fail; port: 25 of 28 fail). The full checklist found new realistic survivors in both tasks. E.164: stripping parentheses and then dropping a 0 after +44 passes the tests but accepts '+44 07700 900123'. Port: checking the PAC only on the first SCHEDULE passes, and so does having no CANCEL from SUBMITTED/VALIDATED, because neither path is tested. Each task needs one to three extra asserts, which are already verified against the reference and the survivors. The easy and medium labels are honest. No C8 or C10 problems.
- Dropped `codegen-uk-mobile-e164`: dropped (revise: C2)
- Dropped `codegen-port-order-replay`: dropped (revise: C2)

## bug_fix

Accepted 5, dropped 0.

- Round 1: Four of the five tasks pass review and one needs a small revision. Validate with --check-references passes, all 20 plausible wrong answers I wrote fail their graders, and correct answers written differently pass. bugfix-territory-rights-checks needs a revision for C3: a fix that binds only the territory key and reads the windows dict when called fixes both bugs and meets every documented rule, but fails the last assert. That assert needs the windows saved at build time, which the prompt never asks for, so either drop the assert or state the requirement in the docstring. The batch ends up 1 easy and 4 medium with no hard task, because Haiku 5.5 passed both probed tasks; the relabels are honest, but later bug_fix chunks need to supply the hard share.
- Round 2: I accepted bugfix-territory-rights-checks. The round-1 C3 fix was applied: the docstring now says the checks use the windows as they are when built, so the reused-dict assert is fair. validate --check-references passes. Four plausible wrong answers fail check-answer: a fix that keeps the exclusive end, one that keeps late binding, one that reads the dict lazily, and one that adds end+1 but keeps `<`. Two correct answers written differently (functools.partial, a callable class) pass. The batch still has no hard task (1 easy, 4 medium), so later bug_fix chunks need to make up the hard share.

## refactoring

Accepted 4, dropped 0.

- Round 1: All 4 references pass validate --check-references. The guard-clause and carrier-label tasks catch every realistic wrong answer I graded with check-answer. Two medium tasks have a grader gap I confirmed with check-answer. In claims-summary, `claims = list(claims)` passes because the single-pass constraint is not tested; the fix is a weakref laziness test, verified in scratch. In bom-explosion, an item-keyed memo that scales linearly from the first quantity it saw passes, because no test reaches a non-linear shared sub-assembly at two quantities; the fix is a KIT-DUO assert, verified in scratch. After the relabel the file has no hard task (1 easy, 3 medium). Medium is the right label for bom given the two Haiku 5.5 passes, and none of the tasks duplicates the pilot refactoring tasks.
- Round 2: Both round-1 fixes are in the file and work. I ran validate and check-answer on 14 answers. The materialising answers (list() and a settled-list) and the linear-scaling memo now fail, along with item-only memos, a global visited set, and topological demand aggregation even with first-seen key order rebuilt. Correct alternatives still pass. Both tasks are accepted. bom-explosion is correctly labelled medium after two Haiku 5.5 passes. That leaves this file with 1 easy and 3 medium tasks and no hard one, so other refactoring chunks must provide the hard share.

## sql_generation

Accepted 5, dropped 0.

- Round 1: I accept all 5 tasks. Every reference passes validate --check-references and matches my own row-by-row working, all 33 realistic wrong answers I wrote fail check-answer, and correct answers written in a different style pass, including a recursive-CTE solution for the overage task and a correlated-subquery FIFO. The two multi-constraint tasks are labelled medium, which follows the spec's rule for hard tasks that Haiku 5.5 passes, so this batch has 1 easy, 4 medium and 0 hard tasks and other batches need to supply the hard sql_generation tasks. I couldn't check the author's Haiku probe results myself because no API calls were allowed; my scratch files are in /private/tmp/claude-501/-Users-pd-sahaj-internal-PoV-Intelligent-Engineering-intelligentRouting/0ac4ada7-d406-4d33-b7d0-35c261ed055f/scratchpad/b100/sql_generation/review1/.

## unit_test_generation

Accepted 5, dropped 0.

- Round 1: I accepted all 5 tasks (1 easy, 2 medium, 2 hard). Validate and the reference check pass, and every reference kills all its mutants. For each task, a plausible wrong test set I wrote failed check-answer, and a correct test set written differently from the reference passed. The two rebuilt hard tasks are hard for legitimate reasons: you have to kill every mutant where rules combine (the waiver checked on the unrounded total, a child born exactly on the limit date, which work allowance applies, an award of exactly 10.00), and my own thorough-looking wrong answers missed the same mutants as the Haiku probe. Minor non-blocking notes: the FOI bug-report wording hints at the 17:00 cutoff mutant, and both hard tasks share a 'round half up, then apply a threshold' shape.

## code_and_pr_review

Accepted 6, dropped 0.

- Round 1: All five references are technically correct and pass validate --check-references, and the objective graders reject the obvious wrong answers. Three tasks need revision. In geo-licence, a correct Java 21 answer (getLast(), 'last XFF value') fails both contains groups. In tou-daily-totals, '(they use January data)' gives away the DST trap. In meter-ingest, the rubric marks down real extra findings such as a bad kwh value crash-looping instead of going to the DLQ (C3). It is also not hard (C5): in both probes Haiku 5.5 found every planted defect with correct fixes, so it should be relabelled medium. After that change the group has 1 easy, 4 medium and 0 hard tasks, so it needs a new hard task that is probed on Haiku 5.5.
- Round 2: I accepted three tasks: geo, TOU and meter. The round 1 fixes were applied, and when I ran validate and check-answer, each task passed correct answers written in a different style and failed the obvious wrong ones. review-psp-refund-webhook needs revision. Its reference is correct, but it has not been probed, and it follows the same layout as the meter task, which Haiku 5.5 solved, with each context bullet pointing straight at one planted defect, so the hard label is not credible yet (C5). Its rubric also rejects valid alternative fixes: a conditional UPDATE ... WHERE seq < :seq, or dropping the processed-event marker (C3). The batch is 1 easy, 4 medium and 1 hard (the author's note says 3 medium, but there are 4).
- Round 3: I accepted review-psp-refund-webhook. All four round 2 fixes are in: real code replaces the bullets that gave the defects away, the rubric now accepts @Version, a conditional UPDATE or dropping the marker, and the task stays hard but unprobed so measured difficulty can decide. I re-checked all five defects as correct. Validate passed, a correct answer in a different style passed, and the obvious wrong answers failed. As in round 2, the contains check only looks at line numbers, so the judge does most of the work. One small fairness risk is left: an answer that cites only line 23 for the rotation defect fails. The batch is actually 1 easy, 4 medium and 1 hard, not the 3 medium the author reported.

## incident_and_logs

Accepted 5, dropped 0.

- Round 1: All 5 references pass validate and check-answer, and every planted wrong answer fails. Two tasks are accepted (jwt-clock-skew, and payment-double-debits, where every customer and the 1594.50 total check out). Three need revision. hsm-pool rejects natural correct lines such as "CAUSE: cfg-sync revision 5521" (C3). otp-sms rejects a defensible "vault-agent" answer (C3). In the hard rebalance-loop task, the batch log is called complete but contradicts its own metrics (no batches logged from 09:56 to 10:52 at 640 ms/record, and idle pods with an 880k backlog), so the exact 2192 count is not well supported. Its proposal-E answer also depends on billing-svc's Kafka client, which the prompt never states (C1/C6).
- Round 2: All three revised tasks are accepted. Every round-1 fix was applied, the reference check passes, every planted wrong answer fails check-answer (on the CDR task: 2192, 2692, 1980, 2456, 1222, D=no, E=yes, V414), and reworded correct answers pass. On the CDR task I re-derived the duplicate count of 2462 and checked that the timeline and metrics now agree (scale to 0 at 09:55:41, then back to 6 at 10:53:10). Hard/frontier is a credible label, though the latest changes to the CDR task were never re-run on Haiku. I left optional nits: two extra CAUSE format variants for the HSM task, and an owner for partition p3 in the CDR log.

## devops_and_dependencies

Accepted 4, dropped 0.

- Round 1: I reviewed all four tasks: validate and every reference check pass, and every plausible wrong answer I wrote fails the grader. Two tasks need small fixes. The npm task's RANGE line rejects correct answers that use backticks or spaces after the operators (C3). The scan-triage reference relies on an unstated fact (that config-loader is CommonJS), and its feedImport.ts snippet uses top-level await together with __dirname, so it can't run as written (C1, C6). The probe data supports relabelling scan-triage as medium, but that leaves the batch with no hard task (1 easy, 3 medium), and 3 of the 4 tasks are retail; the review suggests one probed hard, non-retail devops task if the 100-task cap allows.
- Round 2: I accepted both revised tasks. All round-1 fixes were applied, validate and the reference check pass, every plausible wrong answer I wrote fails the objective grader, and correctly formatted variants pass. Downgrading the scan-triage task to medium is justified because Haiku 5.5 passed both probes. One batch-level concern is still open: the batch has no hard task (1 easy, 3 medium) and is mostly retail, so any extra devops task should be a genuinely hard, non-retail one.

## rag_qa

Accepted 4, dropped 0.

- Round 1: All 4 tasks are accepted. Validate and the reference check pass, correct answers written in other ways pass, and every plausible wrong answer I tried fails (6 for the detention task). I recomputed the detention total of GBP 5,755 by hand and checked the weekdays with Python. The batch still has 0 hard tasks against the requested 1, and it has no long_context task and narrow domains, so it needs one new, probed hard task: not another multi-container arithmetic audit (Haiku 5.5 passed that twice), but a conflict across two separately read long passages, ideally in banking, healthcare or telecom.

## code_explanation

Accepted 4, dropped 0.

- Round 1: I accepted all four tasks. Each reference is correct and passes validate --check-references. Every plausible wrong answer I wrote fails check-answer, including every single-trap miss on the telematics task, and correct answers written differently pass. The problem is at batch level: after the telematics task was relabelled to medium (correctly, since Haiku 5.5 passed both probes), the batch is 1 easy / 3 medium / 0 hard against a ~30% hard target, so a new hard, ideally frontier, code_explanation task should be added in a later batch. The EV-tariff task reuses the pilot's async-forEach format, but its trap is different, so it is not a near-duplicate.

## quick_facts

Accepted 5, dropped 0.

- Round 1: I reviewed 5 quick_facts tasks: 4 accepted, 1 sent back for revision. All references pass `validate --check-references`, and every fact checks out against the RFCs, the Java spec (JLS), the Kafka 3.7 producer config and source, and PostgreSQL 16 lock and foreign-key behaviour. With check-answer, correct answers in other formats passed and the realistic wrong answers failed (including the answer Haiku gave on the Kafka task), with one exception. In the TLS task, the grader looks for 'answer: 1' anywhere in the text, so a wrong 'ANSWER: 1.5' (a real mutual-TLS misconception) also passes; the fix is to require 'ANSWER: <integer> RTT' and match on that. The Kafka task earns its hard label because real config rules interact (Haiku failed it), and relabelling the Postgres task to medium is correct. Neither repeats the pilot quick_facts tasks. Minor note: 3 of the 5 tasks use domain:healthcare.
- Round 2: Round 2 re-reviewed only fact-tls13-mtls-round-trips. The round-1 fix is in: the answer line is now 'ANSWER: <integer> RTT' and the reference ends 'ANSWER: 1 RTT'. With check-answer, 'ANSWER: 1.5 RTT', '1.5RTT', '2 RTT', '3 RTT', '10 RTT' and '1-2 RTT' all fail, and the correct answer passes in several phrasings; validate --check-references passes for the whole file. The fact matches RFC 8446, the medium + trap/false_premise label is credible, and the task is not a near-duplicate of the pilot quick_facts tasks, so it is accepted. Two small nits do not block it: a bare 'ANSWER: 1' (no 'RTT') fails, and so does 'ANSWER:1 RTT' (no space).

## Dataset now

99 tasks in `data/sdlc.yaml`.

| Category | easy | medium | hard |
|---|---|---|---|
| architecture_decision | 2 | 5 | 0 |
| bug_fix | 2 | 5 | 0 |
| code_and_pr_review | 2 | 5 | 1 |
| code_explanation | 1 | 4 | 1 |
| code_generation | 1 | 3 | 1 |
| data_api_design | 2 | 2 | 2 |
| devops_and_dependencies | 1 | 4 | 1 |
| incident_and_logs | 2 | 3 | 2 |
| quick_facts | 2 | 4 | 1 |
| rag_qa | 2 | 3 | 1 |
| refactoring | 1 | 4 | 1 |
| requirements_review | 1 | 3 | 3 |
| sql_generation | 1 | 5 | 1 |
| stories_and_backlog | 2 | 2 | 3 |
| unit_test_generation | 2 | 3 | 2 |
