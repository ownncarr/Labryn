"""Register is measured from the person, never matched against a word list.

A greeting vocabulary — (hi|hey|hello|yo) — can only recognise the registers
somebody thought to enumerate, and silently misreads every one they did not.
That is what made replies feel canned regardless of what was typed. Every signal
here is structural (length, capitalisation, punctuation, symbols), so it works on
slang, on abbreviations, and on registers that did not exist when it was written.
"""
from app.engines.style import MIN_MESSAGES, StyleProfile, measure

TERSE = [
    {"role": "user", "content": "yo"},
    {"role": "user", "content": "sup"},
    {"role": "user", "content": "u there"},
    {"role": "user", "content": "wanna look at some data"},
]
FORMAL = [
    {"role": "user", "content": "Good afternoon."},
    {"role": "user", "content": "I hope this message finds you well."},
    {"role": "user", "content": "I would like to discuss a modelling question."},
]


def test_the_two_registers_measure_differently():
    terse, formal = measure(TERSE), measure(FORMAL)
    assert terse.lowercase_start == 1.0 and formal.lowercase_start == 0.0
    assert terse.terminal_punctuation == 0.0 and formal.terminal_punctuation == 1.0
    assert terse.median_words < formal.median_words


def test_the_prompt_block_reports_what_was_measured():
    block = measure(TERSE).as_prompt_block()
    assert block and "lowercase" in block
    assert "n=4" in block


def test_too_few_messages_reports_unknown_rather_than_guessing():
    """One message is not a style; an invented one matches a person who isn't there."""
    one = measure([{"role": "user", "content": "yo"}])
    assert one.sample_size == 1 and not one.measured
    assert one.as_prompt_block() is None
    assert MIN_MESSAGES >= 2


def test_only_the_user_is_measured():
    """Matching our own prior output would drift further from them each turn."""
    mixed = TERSE + [{"role": "agent", "content": "A long, formal, fully punctuated reply."}]
    assert measure(mixed).sample_size == len(TERSE)


def test_no_vocabulary_is_consulted():
    """Two greetings of identical shape must measure identically.

    Checked behaviourally rather than by grepping the source: what matters is
    that no word is privileged, not whether a word appears in a comment.
    """
    known = [{"role": "user", "content": "hey"}, {"role": "user", "content": "hi"}]
    unknown = [{"role": "user", "content": "oi"}, {"role": "user", "content": "ey"}]
    assert measure(known) == measure(unknown), (
        "a recognised greeting measured differently from an unrecognised one, "
        "which means a vocabulary is being consulted"
    )


def test_unknown_registers_still_measure():
    """Slang and other scripts are structural to this, not special cases."""
    exotic = [
        {"role": "user", "content": "оке давай"},
        {"role": "user", "content": "ok 👍"},
    ]
    p = measure(exotic)
    assert p.measured and p.symbol_rate > 0


def test_empty_transcript_is_not_measured():
    assert measure([]) == StyleProfile()


def test_every_signal_is_reported_with_no_dead_band():
    """Nine hand-picked cut-offs, each gating an English sentence, had gaps.

    A person starting 45% of messages in lowercase matched neither the >=0.6
    branch nor the <=0.2 branch, so the model was told nothing at all about
    their capitalisation. A percentage has no dead band.
    """
    mixed = [
        {"role": "user", "content": "Hello there."},
        {"role": "user", "content": "yeah ok"},
        {"role": "user", "content": "Fine."},
        {"role": "user", "content": "sure"},
    ]
    block = measure(mixed).as_prompt_block()
    assert "50%" in block, "the measured rate itself must reach the model"
    for label in ("first letter lowercase", "ends with", "contains a question",
                  "contains an exclamation", "contains emoji", "ALL-CAPS"):
        assert label in block, f"{label} was measured and then not reported"


def test_no_word_ceiling_is_asserted():
    """`max(3, median*3)` turned a one-word sample into a 3-word ceiling.

    Live consequence: "hey" came back as the verbatim echo "hey".
    """
    block = measure(TERSE).as_prompt_block()
    assert "overexplaining" not in block
    assert "will read as" not in block


def test_other_scripts_are_not_counted_as_emoji():
    """`[^\x00-\x7F]` read a Hindi or Russian user as 100% emoji."""
    cyrillic = [
        {"role": "user", "content": "оке давай"},
        {"role": "user", "content": "что там по данным"},
    ]
    assert measure(cyrillic).symbol_rate == 0.0
    emoji = [
        {"role": "user", "content": "ok 👍"},
        {"role": "user", "content": "nice 🎉"},
    ]
    assert measure(emoji).symbol_rate == 1.0


def test_the_agent_can_be_measured_too():
    """Its own habits, measured — what 'do not end every message with a question'
    was trying and failing to be."""
    convo = [
        {"role": "agent", "content": "what do you want to look at?"},
        {"role": "agent", "content": "shall i start with tenure?"},
        {"role": "user", "content": "no"},
    ]
    p = measure(convo, include="agent")
    assert p.sample_size == 2 and p.question_rate == 1.0
    assert "YOU HAVE BEEN WRITING" in p.as_prompt_block(subject="YOU HAVE BEEN WRITING")
