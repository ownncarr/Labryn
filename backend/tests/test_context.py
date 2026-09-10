"""Context assembly must never silently shorten a referent, or evict the user.

The first bug: history was passed as `content[:200]` per message, so an answer
listing ten ideas was cut after the first. Asked to "describe the 5th idea", the
model could not see item five and invented one — a confident, plausible, wrong
answer in exactly the situation where the user has most reason to trust it.

The second bug: everything durable — the dataset, the findings, and (once it
existed) what the user had told us about themselves — was rendered as blocks
that sat in front of a transcript which ate the whole budget. Forty exchanges
after stating a standing preference, the preference was not summarised, it was
absent, and 74 turns were dropped with the header still calling them
"shortened".

Truncation is not the fault; a budget always binds eventually. Silent truncation
is, and so is truncating the wrong thing first.
"""
from app.engines.context import _must_keep, build
from app.engines.llm.budget import estimate_tokens

TEN_IDEAS = "Here are 10 ideas:\n" + "\n".join(
    f"{i}. **Idea number {i}**: a description of idea {i} that runs on a while."
    for i in range(1, 11)
)


def _msgs(*pairs):
    return [{"role": r, "content": c} for r, c in pairs]


def test_a_long_answer_survives_whole():
    """The original failure: item 5 must still be there on the next turn."""
    ctx = build(_msgs(("user", "give me 10 ideas"), ("agent", TEN_IDEAS)))
    joined = "\n".join(ctx.transcript)
    for i in range(1, 11):
        assert f"Idea number {i}" in joined, f"item {i} was dropped from context"
    assert ctx.complete


def test_the_last_exchange_is_kept_even_under_an_absurd_budget():
    """A follow-up refers to the answer just given; dropping it guarantees a guess."""
    ctx = build(
        _msgs(("user", "give me 10 ideas"), ("agent", TEN_IDEAS)),
        budget_tokens=1,
    )
    joined = "\n".join(ctx.transcript)
    assert "Idea number 5" in joined
    assert "give me 10 ideas" in joined


def test_what_is_kept_verbatim_is_derived_from_roles_not_a_count():
    """Keep back to the last USER turn, however many answers followed it.

    The literal 2 was right only while turns alternate, and wrong the moment
    the agent answered twice.
    """
    assert _must_keep(_msgs(("user", "q"), ("agent", "a1"), ("agent", "a2"))) == 3
    assert _must_keep(_msgs(("agent", "a"), ("user", "q"))) == 1
    assert _must_keep([]) == 1


def test_a_shortened_turn_says_it_was_shortened():
    """A placeholder that hides itself lets a fragment read as the whole answer."""
    ctx = build(
        _msgs(("agent", TEN_IDEAS), ("user", "and the fifth?"), ("agent", "idea five is...")),
        budget_tokens=60,
    )
    assert ctx.shortened_turns > 0
    assert not ctx.complete
    header = ctx.as_blocks()[-1]
    assert "stub" in header, "the model must be told the transcript is partial"


def test_dropped_turns_are_not_described_as_shortened():
    """'Shortened' implies a stub the model can point at. Dropped turns have none.

    The header used to say 74 turns were "shortened" while showing zero trace of
    them, which invites exactly the confident invention this module prevents.
    """
    old = [("user", f"question number {i} with some length to it") for i in range(60)]
    ctx = build(_msgs(*old, ("agent", "ok")), budget_tokens=80)
    assert ctx.dropped_turns > 0
    header = ctx.as_blocks()[-1]
    assert "NOT SHOWN AT ALL" in header
    assert ctx.omitted_turns == ctx.dropped_turns + ctx.shortened_turns


def test_omitted_characters_are_counted_not_hidden():
    long_turn = "x" * 4000
    ctx = build(
        _msgs(("agent", long_turn), ("user", "a"), ("user", "b")),
        budget_tokens=60,
    )
    joined = "\n".join(ctx.transcript)
    assert "characters omitted" in joined


def test_durable_facts_lead_the_context():
    ctx = build(
        _msgs(("user", "hi")),
        dataset_summary="churn.csv — 500 rows",
        findings=["tickets is associated with churn"],
    )
    blocks = ctx.as_blocks()
    assert "churn.csv" in blocks[0]
    assert any("tickets is associated" in b for b in blocks)


def test_what_the_user_told_us_outlives_eviction():
    """THE second-brain property, checked deterministically with no model.

    Measured before the fix: the standing preference stated at turn 2 was gone
    after forty exchanges, with 74 turns dropped and nothing warning anyone.
    """
    preference = "always give effect sizes, never just p values"
    buried = _msgs(
        ("user", "standing rule for me: " + preference),
        *[
            (role, f"turn {i} {role} message with enough words in it to cost tokens")
            for i in range(80)
            for role in ("user", "agent")
        ],
    )
    ctx = build(
        buried,
        memory_block=f"WHAT THEY HAVE TOLD YOU:\n  preference:\n    - {preference}",
        budget_tokens=400,
    )
    assert ctx.omitted_turns > 0, "the transcript must actually have been evicted"
    assert preference not in "\n".join(ctx.transcript), "test is not exercising eviction"
    assert any(preference in b for b in ctx.as_blocks()), (
        "the preference was evicted with the transcript — the exact failure this "
        "block exists to prevent"
    )


def test_refuted_findings_are_separated_from_established_ones():
    """A finding the user refuted must stop being offered as citable."""
    ctx = build(
        _msgs(("user", "hi")),
        findings=["churn is seasonal  [find-1]"],
        refuted_findings=["march spike is seasonal  [find-0]"],
    )
    blocks = "\n".join(ctx.as_blocks())
    assert "ESTABLISHED FINDINGS" in blocks
    assert "REFUTED" in blocks
    established = [b for b in ctx.as_blocks() if b.startswith("ESTABLISHED")][0]
    assert "find-0" not in established


def test_conversation_scope_drops_the_work_but_keeps_the_person():
    """A model handed a column list finds the data angle in 'how was your weekend'.

    Their standing preferences are not work context; they are who is talking.
    """
    ctx = build(
        _msgs(("user", "hey")),
        dataset_summary="churn.csv — 500 rows",
        findings=["something measured"],
        memory_block="WHAT THEY HAVE TOLD YOU:\n  preference:\n    - keep it short",
        scope="conversation",
    )
    blocks = "\n".join(ctx.as_blocks())
    assert "churn.csv" not in blocks and "something measured" not in blocks
    assert "keep it short" in blocks


def test_no_dataset_is_stated_not_omitted():
    """Silence about the dataset reads as 'there is one'; say there is not."""
    assert "ATTACHED DATASET: none" in build(_msgs(("user", "hi"))).as_blocks()[0]


def test_empty_transcript_is_not_an_error():
    ctx = build([])
    assert ctx.transcript == [] and ctx.complete


def test_blank_messages_do_not_consume_budget():
    ctx = build(_msgs(("user", "   "), ("agent", ""), ("user", "real question")))
    assert len(ctx.transcript) == 1
    assert "real question" in ctx.transcript[0]


def test_the_findings_block_is_bounded_by_size_and_says_what_it_dropped():
    """`findings[-8:]` was a guess about how long a finding title is.

    The durable blocks are unevictable by design, so what bounds them has to be
    their measured size — and an omission the model cannot see is one it will
    talk over.
    """
    many = [f"finding number {i} with a reasonably long descriptive title" for i in range(200)]
    ctx = build(_msgs(("user", "hi")), findings=many, budget_tokens=2000)
    assert 0 < len(ctx.findings) < 200
    assert ctx.findings_omitted == 200 - len(ctx.findings)
    block = [b for b in ctx.as_blocks() if b.startswith("ESTABLISHED")][0]
    assert "not shown here" in block


def test_no_block_is_exempt_from_the_budget():
    """The memory block was documented as unreachable by the budget.

    That held until a workspace had enough facts to matter: 600 recorded
    preferences rendered 41,213 tokens ahead of the transcript, the whole call
    was refused before it left the process, and this object still reported
    `complete: true` because it only ever counted turns.
    """
    huge = "WHAT THEY HAVE TOLD YOU:\n" + "\n".join(
        f"    - a standing preference number {i} about how results are reported"
        for i in range(4000)
    )
    ctx = build(_msgs(("user", "hi")), memory_block=huge, budget_tokens=2000)
    assert estimate_tokens("".join(ctx.as_blocks())) <= 2000 * 2
    assert ctx.trimmed_blocks == ["memory"]
    assert ctx.complete is False, "a trimmed block is not a complete context"
    assert "did not fit the context budget" in (ctx.memory_block or "")
    assert ctx.to_dict()["trimmedBlocks"] == ["memory"]


def test_the_durable_blocks_are_charged_before_the_transcript_is_measured():
    """Priority, not exemption: they are capped first, the transcript takes the
    rest, and the reported cost is everything that will enter the prompt."""
    big_dataset = "\n".join(f"column_{i} (float64)" for i in range(300))
    ctx = build(
        _msgs(*[("user", f"turn {i} " + "x" * 400) for i in range(40)]),
        dataset_summary=big_dataset,
        budget_tokens=3000,
    )
    assert ctx.tokens_used >= estimate_tokens("".join(ctx.as_blocks())) * 0.9
    assert ctx.omitted_turns > 0
    # The transcript could not have spent the whole budget on its own.
    assert ctx.tokens_used <= 3000 * 1.2


def test_a_standing_preference_is_still_the_last_thing_to_go():
    """Capping the durable blocks must not reintroduce the original bug."""
    ctx = build(
        _msgs(*[("user", f"turn {i} " + "y" * 600) for i in range(60)]),
        memory_block="WHAT THEY HAVE TOLD YOU:\n  preference:\n    - effect sizes always",
        budget_tokens=1500,
    )
    assert "effect sizes always" in "".join(ctx.as_blocks())
    assert ctx.omitted_turns > 0
