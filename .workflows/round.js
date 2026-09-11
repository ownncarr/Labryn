export const meta = {
  name: 'labrynn-round',
  description: 'One Labrynn round: build disjoint areas, gap-analyse, adversarially review, fix',
  whenToUse: 'Continuous build loop. Pass args.areas = [{key,label,owns,task}].',
  phases: [
    { title: 'Build', detail: 'one builder per area, disjoint file ownership' },
    { title: 'Gap', detail: 'what the build did NOT do, and what is unreachable' },
    { title: 'Review', detail: 'adversarial reviewer, refute-first' },
    { title: 'Fix', detail: 'confirmed findings only' },
    { title: 'Critic', detail: 'cross-area conflicts and the next queue' },
  ],
}

const REPO = 'C:\\Users\\Admin\\Desktop\\Onkar\\Labryn'

const HOUSE_RULES = `
REPO: ${REPO}  (backend/ FastAPI + SQLite, frontend/ Next.js 16)

HOW TO RUN THINGS
- Python is ONLY backend/.venv/Scripts/python — the PATH python is 3.15 with no deps.
  cd ${REPO}\\backend && .venv/Scripts/python -m pytest tests/<your_files> -q
- Typecheck: cd ${REPO}\\frontend && npx tsc --noEmit   (expect 0 errors)
- Frontend checks: node frontend/lib/<name>.check.ts (Node 22+ strips types itself).
- DO NOT run the whole backend suite — it takes 7 minutes and other agents are working
  concurrently. Run YOUR test files plus the ones most likely to regress.
- DO NOT git commit / checkout / stash / push / reset. The tree is shared. Leave work
  uncommitted; the orchestrator commits.
- DO NOT edit any file outside the list you are given. Other agents are editing this
  repo right now; a stray edit to a shared file will be lost or will break them. Need a
  change in a file you do not own? Put it in sharedEdits, exactly enough to apply.
- DO NOT edit source while a long test run of yours is in flight: several tripwires here
  use inspect.getsource, which resolves the loaded module's line numbers against the
  file ON DISK, so a mid-run edit makes them read shifted text and fail for no reason.

HOW THIS CODEBASE JUDGES WORK — rules this project has paid for, not style preferences:

1. NEVER SHOW GENERATED CODE TO THE USER — not in a reply, an API response, or a React
   component. Guard tests exist (test_no_code_leaves.py, test_source_redaction.py).
2. DERIVE, NEVER DUPLICATE. The recurring defect here is ONE FACT ENUMERATED TWICE that
   then drifts. If a value exists somewhere (a registry input_schema, a CSS token, a
   store column, an allow-list), READ it. Where two copies are unavoidable, add a test
   that fails mechanically when they disagree.
3. EVERY NEW GUARD MUST BE MUTATION-CHECKED. Break the logic it guards, run the test,
   SEE IT FAIL, restore. A guard nobody has seen fail is not a guard. Guards shipped
   here have: cited a test that did not exist; keyed off a CSS class the markup never
   used; fired on their own explanatory comment (five times); searched zero files while
   reporting a pass; and been vacuous by construction because every input satisfied both
   sides of the assertion. Report mutationChecked:false honestly if you did not do it —
   an honest false is worth far more than a claimed true.
4. GUARDS THAT SCAN SOURCE MUST STRIP COMMENTS: \`from tests.conftest import code_text\`.
5. ABSENCE IS A REAL VALUE. "Not measured" must never render as 0 or as a guess. An
   unread list and an empty list are different and must look different.
6. A REFUSAL MUST SAY WHAT TO DO. A control that will refuse must not offer itself.
7. NO NEW DEPENDENCIES. frontend has exactly clsx, lucide-react, next, react, react-dom,
   tailwind-merge. Hand-rolled SVG is the precedent (Sparkline.tsx, BarChart.tsx).
8. Match the surrounding comment density: this codebase explains WHY, especially the
   why-not. A comment naming the failure a piece of code prevents is the norm here.

ARCHITECTURE YOU MAY NEED
- Capabilities: backend/app/engines/capabilities.py, REGISTRY from register_builtins().
  Each declares input_schema (validate_portable_schema enforces a portable subset) and
  Requires(llm=...), which is what execute-mode gates on (engines/modes.py).
- Adding a capability means SIX name sets in lockstep: the registry; agent_loop
  ACTION_SCHEMA's tool enum; an _execute branch; _GROUNDING_TOOLS if it can ground a
  claim; planner.PLANNABLE; pipeline_engine.REPLAYABLE + _TOOL_TO_CAPABILITY (+
  _NEEDS_PROJECT if it writes into a project); and pipeline_graph.KIND_CAPABILITIES for
  a node kind. tests/test_tool_contract.py is the tripwire — its docstring records the
  bug: train_model was plannable and not a loop tool, so every plan asking for a model
  had that step silently marked "skipped".
- Pipelines: a stored step holds NO absolute path. \`\${DATASET}\` is the run's file and
  \`\${INPUT:<node_id>}\` is a node's own file; both are substituted in
  PipelineStep.resolved_args. \`model_id\` is a REFERENCE resolved to an artefact path at
  run time (REFERENCE_ARGS) so _refuse_stale can keep refusing literal artefact paths.
- The live stream: one emitter, api/workflows.py emit(), through client_step()'s
  allow-list, to frontend lib/api.ts connectWorkflowSSE.
`

const BUILD_SCHEMA = {
  type: 'object',
  properties: {
    summary: { type: 'string', description: 'What you changed and why, 3-6 sentences.' },
    filesChanged: { type: 'array', items: { type: 'string' } },
    testsAdded: { type: 'array', items: { type: 'string' } },
    mutationChecked: {
      type: 'boolean',
      description: 'TRUE only if you actually broke each new guard, saw it fail, and restored it.',
    },
    mutationEvidence: { type: 'string' },
    testResult: { type: 'string', description: 'Exact pytest/tsc output tail.' },
    sharedEdits: {
      type: 'array',
      items: {
        type: 'object',
        properties: { file: { type: 'string' }, change: { type: 'string' } },
        required: ['file', 'change'],
      },
    },
    openConcerns: { type: 'array', items: { type: 'string' } },
  },
  required: ['summary', 'filesChanged', 'mutationChecked', 'testResult'],
}

const GAP_SCHEMA = {
  type: 'object',
  properties: {
    unreachable: {
      type: 'array',
      items: { type: 'string' },
      description: 'Built and NOT reachable from the product: no route mounted, no caller, no registration, no emitter.',
    },
    claimedNotDone: {
      type: 'array',
      items: { type: 'string' },
      description: 'Things the builder claimed or implied that the code does not actually do.',
    },
    missingTests: { type: 'array', items: { type: 'string' } },
    nextIncrements: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          title: { type: 'string' },
          why: { type: 'string' },
          files: { type: 'array', items: { type: 'string' } },
        },
        required: ['title', 'why'],
      },
      description: 'The next concrete piece of work in this area, in priority order.',
    },
  },
  required: ['unreachable', 'nextIncrements'],
}

const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          file: { type: 'string' },
          line: { type: 'number' },
          severity: { type: 'string', description: 'blocker | serious | minor' },
          claim: { type: 'string' },
          failureScenario: { type: 'string', description: 'Concrete inputs -> wrong result.' },
          verdict: { type: 'string', description: 'CONFIRMED (proved it) or REFUTED' },
        },
        required: ['file', 'claim', 'failureScenario', 'verdict'],
      },
    },
    vacuousGuards: { type: 'array', items: { type: 'string' } },
    duplicatedFacts: { type: 'array', items: { type: 'string' } },
    verdict: { type: 'string' },
  },
  required: ['findings', 'verdict'],
}

const FIX_SCHEMA = {
  type: 'object',
  properties: {
    fixed: { type: 'array', items: { type: 'string' } },
    skipped: { type: 'array', items: { type: 'string' }, description: 'Each with its reason.' },
    mutationChecked: { type: 'boolean' },
    testResult: { type: 'string' },
  },
  required: ['fixed', 'testResult'],
}

const AREAS = (args && args.areas) || []
if (!AREAS.length) throw new Error('round.js needs args.areas = [{key,label,owns,task}]')

log(`Round over ${AREAS.length} area(s): ${AREAS.map((a) => a.key).join(', ')}`)

const results = await pipeline(
  AREAS,

  // ---- Build -------------------------------------------------------------
  (area) =>
    agent(
      `You are implementing one block of the Labrynn product. Work only inside your own files.

${HOUSE_RULES}

FILES YOU OWN (edit ONLY these):
${(area.owns || []).map((f) => `  - ${f}`).join('\n')}

${area.task}

Finish by running your tests and reporting the exact output. If you could not complete
something, say so in openConcerns — a partial honest result beats a claim.`,
      { label: `build:${area.key}`, phase: 'Build', schema: BUILD_SCHEMA }
    ),

  // ---- Gap analysis ------------------------------------------------------
  (built, area) => {
    if (!built) return null
    return agent(
      `You are the GAP ANALYST for one area of the Labrynn repo. READ-ONLY: edit nothing.

${HOUSE_RULES}

AREA: ${area.label}
THE BUILDER SAYS: ${built.summary}
FILES IT CHANGED: ${(built.filesChanged || []).join(', ')}
TESTS IT ADDED: ${(built.testsAdded || []).join(', ') || '(none)'}
ITS OWN CONCERNS: ${(built.openConcerns || []).join(' | ') || '(none)'}

Your question is not "is this correct" — a reviewer handles that. Yours is
"IS THIS FINISHED, AND IS IT REACHABLE".

Read the code on disk. Do not trust the report.

1. UNREACHABLE. Is what was built actually reachable from the product? A route needs
   mounting in api/router.py; an engine function needs a caller; a capability needs all
   six name sets; an event needs an emitter AND a client handler; a component needs a
   parent that renders it. This project's single most repeated defect is a complete
   mechanism with nothing attached to its input — six found so far: the credential vault
   with no callers, a CSS focus exemption keyed to an unused class, a chart renderer with
   no producer, four check files run by nothing, a /source picker never opened, and a
   score endpoint the browser never called. Name anything finished and unreachable.
2. CLAIMED, NOT DONE. Anything the summary says or implies that the code does not do.
   Quote the code.
3. MISSING TESTS. The specific case nobody covered — not "more tests", a named case.
4. NEXT INCREMENTS. The next concrete piece of work in this area, priority order, with
   the files it would touch. These feed the next round directly, so make them
   actionable: a title someone can start from, and why it matters.`,
      { label: `gap:${area.key}`, phase: 'Gap', schema: GAP_SCHEMA }
    ).then((gap) => ({ built, gap }))
  },

  // ---- Adversarial review ------------------------------------------------
  (prev, area) => {
    if (!prev) return null
    const { built, gap } = prev
    return agent(
      `You are an ADVERSARIAL reviewer. REFUTE the work below; do not praise it.
READ-ONLY on source — you MAY run tests. Read the actual code; the reports may be wrong.

${HOUSE_RULES}

AREA: ${area.label}
FILES CHANGED: ${(built.filesChanged || []).join(', ')}
BUILDER'S CLAIM: ${built.summary}
BUILDER SAYS mutationChecked=${built.mutationChecked}. Evidence: ${built.mutationEvidence || '(none)'}
GAP ANALYST FOUND UNREACHABLE: ${((gap && gap.unreachable) || []).join(' | ') || '(nothing)'}
GAP ANALYST FOUND CLAIMED-NOT-DONE: ${((gap && gap.claimedNotDone) || []).join(' | ') || '(nothing)'}

Mark CONFIRMED only when you can state a concrete failure: specific inputs or state,
and the wrong output or crash that follows. Otherwise REFUTED. A plausible worry with
no failure path is noise and costs the next person time.

Attack these, because they are this codebase's real failure history:
1. VACUOUS GUARDS. For each new test: would it still pass if the logic it names were
   deleted or inverted? Check the traps that have actually bitten here —
   (a) every input satisfies both sides of the assertion, so it can never fail;
   (b) it greps source text that survives the change;
   (c) an upstream filter drops the input before it reaches the code under test;
   (d) it asserts the right outcome for the wrong reason;
   (e) it fires on its own explanatory comment.
   Verify the builder's mutation claim by reasoning about the mutation yourself.
2. ONE FACT ENUMERATED TWICE — a second copy of a schema field, token, column or
   allow-list. Name both places.
3. ABSENCE RENDERED AS ZERO, or a guess where "not recorded" is the truth.
4. A REFUSAL THAT DOES NOT SAY WHAT TO DO; a control offering what it will refuse.
5. GENERATED CODE OR A HOST PATH reaching a response or a component.
6. SOMETHING BROKEN OUTSIDE THIS AREA — check the tests the builder did not run.

An empty findings list is legitimate if the work is sound. Say so plainly rather than
inventing something.`,
      { label: `review:${area.key}`, phase: 'Review', schema: REVIEW_SCHEMA }
    ).then((review) => ({ built, gap, review }))
  },

  // ---- Fix ---------------------------------------------------------------
  (prev, area) => {
    if (!prev) return null
    const { built, gap, review } = prev
    const confirmed = ((review && review.findings) || []).filter((f) =>
      String(f.verdict || '').toUpperCase().startsWith('CONFIRM')
    )
    const vacuous = (review && review.vacuousGuards) || []
    const claimed = (gap && gap.claimedNotDone) || []
    if (!confirmed.length && !vacuous.length && !claimed.length) {
      log(`${area.key}: nothing confirmed — no fix pass.`)
      return { built, gap, review, fix: { fixed: [], skipped: [], testResult: 'no fix needed' } }
    }
    return agent(
      `Fix the CONFIRMED problems below. You own the same files the builder owned and
NOTHING else — other agents are working concurrently.

${HOUSE_RULES}

FILES YOU OWN (edit ONLY these):
${(area.owns || []).map((f) => `  - ${f}`).join('\n')}

CONFIRMED FINDINGS:
${confirmed
  .map(
    (f, n) =>
      `${n + 1}. [${f.severity || '?'}] ${f.file}${f.line ? `:${f.line}` : ''}\n   ${f.claim}\n   FAILS WHEN: ${f.failureScenario}`
  )
  .join('\n') || '  (none)'}

CLAIMED BUT NOT DONE (make it true, or delete the claim — a comment or docstring that
describes behaviour the code does not have is worse than silence, because the next
reader believes it):
${claimed.map((c) => `  - ${c}`).join('\n') || '  (none)'}

VACUOUS GUARDS TO MAKE REAL (a test that cannot fail reads as coverage and is absent):
${vacuous.map((g) => `  - ${g}`).join('\n') || '  (none)'}

DUPLICATED FACTS TO COLLAPSE:
${((review && review.duplicatedFacts) || []).map((d) => `  - ${d}`).join('\n') || '  (none)'}

REVIEWER'S VERDICT: ${(review && review.verdict) || '(none)'}

Rules:
- Root cause, not symptom. A vacuous guard must be made to FAIL when the logic breaks —
  then mutation-check it and say what you broke.
- A finding you disagree with goes in \`skipped\` WITH THE REASON. Do not fix something
  you believe is wrong; do not silently drop it either.
- A fix needing a file you do not own goes in skipped, naming the file.
- Re-run your tests; report the exact output.`,
      { label: `fix:${area.key}`, phase: 'Fix', schema: FIX_SCHEMA }
    ).then((fix) => ({ built, gap, review, fix }))
  }
)

// ---- Critic --------------------------------------------------------------
phase('Critic')
const rows = AREAS.map((a, i) => ({ area: a.key, ...(results[i] || {}) }))

const critic = await agent(
  `You are the completeness critic for one round of parallel work in the Labrynn repo at
${REPO}. READ-ONLY.

${HOUSE_RULES}

WHAT THIS ROUND REPORTED:
${JSON.stringify(rows, null, 2)}

Answer, from the code on disk rather than the reports:

1. CONFLICTING SHARED EDITS. Collect every sharedEdits entry. Any two that touch the
   same file must be checked for incompatibility — say plainly whether they conflict and
   in what way. These are applied by hand afterwards, so a conflict found here saves a
   broken tree.
2. STILL UNREACHABLE. After the fix pass, what remains built-and-unreachable across all
   areas? Be specific: the route not mounted, the caller that does not exist.
3. CROSS-AREA DAMAGE. They edited disjoint files by instruction, but may have made
   incompatible assumptions about a shared one. Name any.
4. THE NEXT QUEUE. Merge every nextIncrements entry into ONE priority-ordered list for
   the next round, and for each say which files it would own. Areas in the same round
   must have DISJOINT file ownership — group or split them so that holds, and say
   explicitly which items cannot run in the same round as which.

Return prose, specific and short. A list of named gaps beats an essay.`,
  { label: 'critic', phase: 'Critic' }
)

return { round: AREAS.map((a) => a.key), areas: rows, critic }
