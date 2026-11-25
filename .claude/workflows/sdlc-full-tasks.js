export const meta = {
  name: 'sdlc-full-tasks',
  description: 'Generate the remaining 270 SDLC tasks: per-chunk generator (with Haiku 5.5 probe on hard tasks), independent reviewer, up to 2 revise rounds, per-category dedupe',
  phases: [
    { title: 'Generate', detail: 'generator per chunk writes tasks, self-validates, probes hard tasks on Haiku 5.5' },
    { title: 'Review', detail: 'independent reviewer per chunk' },
    { title: 'Revise', detail: 'generator applies fixes, replaces rejects' },
    { title: 'Dedupe', detail: 'one agent per category flags near-duplicates across chunks' },
  ],
}

const ROOT = '/Users/pd/sahaj-internal/PoV/Intelligent-Engineering/intelligentRouting/harness'
const SCRATCH = '/private/tmp/claude-501/-Users-pd-sahaj-internal-PoV-Intelligent-Engineering-intelligentRouting/0ac4ada7-d406-4d33-b7d0-35c261ed055f/scratchpad/full'
const CHUNKS = args.chunks

const COMMON = `Working directory: ${ROOT} (run commands from there; use \`uv run routing-eval ...\`).
Rules:
- Read data/spec/CATEGORY_SPECS.md in full before writing or changing anything (note the section "What the pilot taught us about hard"). data/sdlc.yaml has 30 accepted pilot tasks: use them as format and quality examples.
- Never open ../claude-sessions/ (real client data). The spec already has the sanitised patterns.
- Only write to the repo files named below; put scratch files under the scratch directory given.`

const GEN_SCHEMA = {type: 'object', properties: {
  file: {type: 'string'}, task_ids: {type: 'array', items: {type: 'string'}},
  validate_passes: {type: 'boolean'},
  probe: {type: 'string', description: 'per hard task: final Haiku 5.5 probe result and what you changed (harder / relabelled medium)'},
  notes: {type: 'string'}},
  required: ['file', 'task_ids', 'validate_passes', 'probe', 'notes']}

const REVIEW_SCHEMA = {type: 'object', properties: {
  review_file: {type: 'string'},
  verdicts: {type: 'array', items: {type: 'object', properties: {
    id: {type: 'string'}, verdict: {type: 'string', enum: ['accept', 'revise', 'reject']},
    failed_checks: {type: 'array', items: {type: 'string'}}},
    required: ['id', 'verdict', 'failed_checks']}},
  summary: {type: 'string'}},
  required: ['review_file', 'verdicts', 'summary']}

const REVISE_SCHEMA = {type: 'object', properties: {
  changed_ids: {type: 'array', items: {type: 'string'}},
  removed_ids: {type: 'array', items: {type: 'string'}},
  validate_passes: {type: 'boolean'}, notes: {type: 'string'}},
  required: ['changed_ids', 'removed_ids', 'validate_passes', 'notes']}

const DEDUPE_SCHEMA = {type: 'object', properties: {
  drop: {type: 'array', items: {type: 'object', properties: {
    id: {type: 'string'}, duplicate_of: {type: 'string'}, reason: {type: 'string'}},
    required: ['id', 'duplicate_of', 'reason']}},
  notes: {type: 'string'}},
  required: ['drop', 'notes']}

const KEY_CMD = `export ANTHROPIC_API_KEY="$(zsh -ic 'printf %s "$ANTHROPIC_API_KEY"' 2>/dev/null)"`

async function lane(c) {
  const draft = `data/drafts/full/${c.key}.yaml`
  const scratch = `${SCRATCH}/${c.key}`
  const gen = await agent(`You generate benchmark tasks for an LLM model-routing evaluation.
${COMMON}

Write ${c.n} tasks for category "${c.category}": ${c.mix.easy} easy, ${c.mix.medium} medium (each with a real trap, tagged), ${c.mix.hard} hard (at least one tagged frontier if you have 2+ hard).
Set them mainly in these client domains: ${c.domains.join(' and ')}. You are one of ${c.siblings} parallel authors for this category, each with different domains; also don't repeat the pilot tasks of this category in data/sdlc.yaml. Vary stacks, sub-topics and trap types within your batch.
Use a session pattern from the spec where it fits naturally (tag it).

Write the tasks to ${draft} (top-level key \`tasks:\`). Then:
1. Run \`uv run routing-eval validate --data ${draft} --check-references\` and fix until it passes.
2. For every task with an objective grader, write a plausible WRONG answer under ${scratch}/ and confirm \`uv run routing-eval check-answer --data ${draft} --task <id> --answer <file>\` FAILS; confirm a correct answer worded/written differently from the reference PASSES. Fix the grader if not.
3. PROBE your hard tasks against Haiku 5.5 (the cheapest model). This makes real, approved, paid API calls (a few cents in total):
   ${KEY_CMD}
   uv run routing-eval run --data ${draft} --setup api-cheapest --run-name probe-${c.key}-1 --difficulty hard --concurrency 4
   The output shows pass/fail per task. For each hard task Haiku 5.5 PASSES, make it genuinely harder the way the spec describes (interacting constraints, cross-referencing, completeness, deep reasoning; never obscure trivia or trickery), or relabel it medium if it can't be made harder realistically. Re-validate, then re-probe the changed tasks once with a NEW run name (probe-${c.key}-2; runs resume by name). At most 2 probe runs. Never probe easy/medium tasks.
Return the file path, task ids, validate status, the probe outcome per hard task, and brief notes (one line per task: difficulty and trap).`,
    {label: `gen:${c.key}`, phase: 'Generate', schema: GEN_SCHEMA})
  if (!gen) return {group: c.key, category: c.category, file: draft, verdicts: {}, reviews: [], error: 'generator failed'}

  const final = {}
  let toReview = gen.task_ids
  const reviews = []
  for (let round = 1; round <= 3; round++) {
    const reviewFile = `data/drafts/full/${c.key}.review${round}.yaml`
    const rev = await agent(`You are an independent reviewer of benchmark tasks for an LLM model-routing evaluation. You did not write these tasks and have not seen the author's reasoning.
${COMMON}
Read data/spec/REVIEW_CHECKLIST.md and data/spec/CATEGORY_SPECS.md in full, then review ${draft}.
${round === 1 ? 'Review every task in the file.' : `This is round ${round}. Only review these revised or replacement tasks: ${toReview.join(', ')}. The previous review is data/drafts/full/${c.key}.review${round - 1}.yaml; check its fixes were applied and apply the full checklist again.`}
Data point for C5: the author probed the hard tasks on Haiku 5.5 (cheapest model): ${gen.probe}
Hard tasks must be hard for legitimate, realistic reasons (C8): reject artificial difficulty (obscure trivia, trick wording, unrealistic puzzles).
Actually run validate and check-answer as the checklist says (scratch: ${scratch}/review${round}/). Make no model/API calls. Be strict on C1-C3 and C5.
Write your review to ${reviewFile} in the checklist format (round: ${round}). Do not edit the task file.
Return the review file path, one verdict per reviewed task, and a 2-3 sentence summary.`,
      {label: `review${round}:${c.key}`, phase: 'Review', schema: REVIEW_SCHEMA})
    if (!rev) { log(`${c.key}: reviewer round ${round} failed`); break }
    reviews.push({round, summary: rev.summary})
    for (const v of rev.verdicts) if (v.verdict === 'accept') final[v.id] = 'accept'
    const pending = rev.verdicts.filter(v => v.verdict !== 'accept')
    if (!pending.length) break
    if (round === 3) { for (const v of pending) final[v.id] = `dropped (${v.verdict}: ${v.failed_checks.join(',')})`; break }

    const fix = await agent(`You are the author of the benchmark tasks in ${draft}, revising them after an independent review.
${COMMON}
Read the review at ${reviewFile}.
- "revise": apply every listed fix (and anything else the evidence shows is wrong). Keep the id.
- "reject": remove it and write ONE replacement of the same category and difficulty, with a new id, avoiding the rejection reason.
- Don't change accepted tasks. Don't make hard tasks easier unless the review asks you to relabel them.
Then run \`uv run routing-eval validate --data ${draft} --check-references\` until it passes, and re-check with check-answer (scratch: ${scratch}/revise${round}/) that a plausible wrong answer fails for each changed objective task. Make no model/API calls.
Return the ids changed or added, ids removed, validate status, and brief notes.`,
      {label: `revise${round}:${c.key}`, phase: 'Revise', schema: REVISE_SCHEMA})
    if (!fix) { for (const v of pending) final[v.id] = 'dropped (revise failed)'; break }
    toReview = fix.changed_ids
    if (!toReview.length) break
  }
  return {group: c.key, category: c.category, file: draft, verdicts: final, reviews, probe: gen.probe}
}

const lanes = (await pipeline(CHUNKS, c => lane(c))).filter(Boolean)

// Barrier: dedupe needs every chunk of a category.
phase('Dedupe')
const cats = [...new Set(CHUNKS.map(c => c.category))]
const dedupes = await parallel(cats.map(cat => () => {
  const mine = lanes.filter(l => l.category === cat)
  const accepted = mine.flatMap(l => Object.entries(l.verdicts).filter(([, v]) => v === 'accept').map(([id]) => id))
  return agent(`You check a benchmark category for near-duplicate tasks. Working directory: ${ROOT}. Never open ../claude-sessions/. Make no edits.
Category: ${cat}. Read the ${cat} tasks in data/sdlc.yaml (pilot, keep these) and these draft files: ${mine.map(l => l.file).join(', ')}.
Only consider these accepted draft task ids: ${accepted.join(', ')}.
Flag a draft task as a near-duplicate only if it tests essentially the same thing as another task (same kind of problem with the same trap), not merely the same topic. For each pair keep the better one (always keep pilot tasks).
Return the draft ids to drop, each with the id it duplicates and a one-line reason (an empty list is fine).`,
    {label: `dedupe:${cat}`, phase: 'Dedupe', schema: DEDUPE_SCHEMA}).then(r => ({category: cat, ...(r || {drop: [], notes: 'dedupe agent failed'})}))
}))

return {lanes, dedupes: dedupes.filter(Boolean)}
