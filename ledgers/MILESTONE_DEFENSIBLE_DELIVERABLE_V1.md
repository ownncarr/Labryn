# MILESTONE: DEFENSIBLE DELIVERABLE V1

The user's second stopping milestone, superseding `MILESTONE_TRUSTWORTHY_RUN_V1.md`
as the thing building stops on. Their framing, verbatim:

> Stop building when Labrynn can reliably take a messy user request and produce
> a deliverable the user could **forward, cite, or defend**.

That is the bar, and it is a higher one than the last list: "forward, cite, or
defend" is about what a THIRD PARTY accepts, not about what the harness
recorded. A run can satisfy every criterion of V1 and still produce something
nobody would send to a colleague.

## LABRYNN MUST BE ABLE TO (verbatim, numbered for reference)

     1. Understand an ambiguous request and ask one useful clarification if needed.
     2. Recover from wrong/missing filenames, columns, or user wording.
     3. Inspect the available data/files before deciding what to do.
     4. Choose the right engines without the user naming them.
     5. Run deterministic analysis locally.
     6. Produce durable artifacts: files, charts, tables, models, or explicit refusal.
     7. Persist every step, evidence item, artifact, gate verdict, and final answer.
     8. Explain what it found in human prose.
     9. Separate answer, evidence, caveat, and next action.
    10. Refuse unsupported claims without sounding broken.
    11. Resume after clarification without requiring the user to re-prompt.
    12. Show visible progress during long work.
    13. Survive reload/restart with the full run still inspectable.
    14. Let the user verify: "what did you use, what did you compute, why can I
        trust it?"

## THE ACCEPTANCE TEST, verbatim

> Run one end-to-end task:
>
> "I uploaded messy research/data files. Figure out what's useful, recover from
> any file/name issues, analyze the main question, create the chart/table/file I
> need, explain the result, caveats, and what I should do next."
>
> Pass only if **after restart**:
> - steps are persisted,
> - evidence refs exist,
> - artifact is present or explicitly refused,
> - final answer is readable,
> - gate state is clean,
> - no internal harness text leaks,
> - progress was visible,
> - the user does not need another prompt to get the actual deliverable.

## WHAT IS DIFFERENT FROM V1, which is the part worth reading

**It is ONE task, not ten criteria.** V1 could be scored criterion by criterion
and was: five MET, one MET-WITH-LIMIT, four NOT MET. This cannot. The eight
post-restart checks are conjunctive on a SINGLE run, so a seat cannot bank a
pass on a favourable corpus row — which is how V1's criterion 9 ended up
MET-WITH-LIMIT ("0 of 73 runs would show the CTA, but by corpus coincidence,
not construction").

**The request is deliberately underspecified.** "Figure out what's useful" has
no named file, no named column, no stated question. Items 2, 3 and 4 are the
load-bearing ones and none of them has ever been measured end to end here.

**"The user does not need another prompt" is new and it is a trap for us.**
Every round of this project has produced a run where the harness did the work
and the deliverable arrived one question later. A clarification is allowed
(item 1, "one useful clarification"); a second ask to extract the result is a
FAIL.

**"Without sounding broken" is new (item 10).** A refusal that is correct and
reads as an error is a fail. `unanswerable` filed with advice to "check the
dataset is attached and readable" was correct and sounded broken.

## STANDING MAPPING FROM V1

Carried over as evidence, NOT as a pass -- every one of these must be
re-demonstrated inside the single acceptance run:

    V1 #2  steps persist             -> item 7, 13
    V1 #3  evidence refs             -> item 7, 14   (252 of 252 grounded claims)
    V1 #4  artifact or refusal       -> item 6
    V1 #5  no harness text leaks     -> acceptance check 6
    V1 #6  answer/evidence/caveat/   -> item 9       (1 of 133; the open build)
           next step
    V1 #7  visible progress          -> item 12      (9 events for 11 steps;
                                                      44.3 s invisible)
    V1 #8  clarify resumes           -> item 1, 11   (fails INSIDE the harness:
                                                      clarify.py:141 discards an
                                                      authored "Other" label)
    V1 #10 end to end                -> the acceptance test itself

Items **2, 3, 4, 8, 10 and 14 have no V1 predecessor** and are unmeasured.

## THE ONE THING THAT MUST NOT HAPPEN AGAIN

The acceptance test is a LIVE run. At the previous review HEAD could not make a
single request -- `llm_factory` imported `Field` from `pydantic.v1` into a
pydantic-v2 base class -- and `get_llm()` fell back to a mock while
`describe_active_model()` reported `is_mock: false`. **Every figure in this
milestone must be taken on a process that returned a recognisable reply
(`PONG-<nonce>`), not on one that reported a flag.**
