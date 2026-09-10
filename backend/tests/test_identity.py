"""What Labrynn says it is must be true, and must be said once.

Two defects this pins:

1. THREE prompts each carried their own answer to "who are you", and they
   disagreed. `converse`'s was the narrowest — "you analyse data by running
   real code" — so asking the product what it was got back "I run python code
   directly on your datasets", an accurate description of the least
   interesting thing in the harness.

2. The obvious fix is a longer description, and the obvious risk is that the
   longer description becomes marketing. This whole product rests on not
   overstating what it knows; a system prompt that oversells its own abilities
   is teaching the model to oversell everything else. So every capability names
   its implementation and this file imports it.
"""

import importlib

import pytest

from app.engines import identity


# ---------------------------------------------------------------------------
# One definition
# ---------------------------------------------------------------------------
def test_every_prompt_uses_the_same_identity():
    from app.engines.agent_loop import SYSTEM_RULES
    from app.engines.converse import SYSTEM as CONVERSE
    from app.engines.understanding import SYSTEM as UNDERSTANDING

    for name, block in (("converse", CONVERSE), ("understanding", UNDERSTANDING),
                        ("agent_loop", SYSTEM_RULES)):
        joined = "\n".join(block)
        assert identity.WHO_YOU_ARE in joined, (
            f"{name} does not use identity.WHO_YOU_ARE. Three prompts carrying three "
            f"different answers to 'who are you' is how the product came to describe "
            f"itself as a python runner."
        )


def test_identity_names_only_tests_that_exist():
    """The docstring named a test that did not exist — twice.

    `identity.py` cited `test_identity_is_not_marketing` as the mechanism
    guaranteeing every capability has an implementation. No test by that name
    was ever written. A file whose stated purpose is being hard to inflate,
    citing an imaginary guard, is the joke this codebase keeps telling itself.
    """
    import pathlib
    import re

    src = pathlib.Path(identity.__file__).read_text(encoding="utf-8")
    here = pathlib.Path(__file__).read_text(encoding="utf-8")
    cited = set(re.findall(r"`?(test_[a-z0-9_]+)`?", src))
    defined = set(re.findall(r"^def (test_[a-z0-9_]+)", here, re.M))
    missing = sorted(cited - defined)
    assert not missing, (
        f"identity.py cites {missing}, which no test in this file defines. Cite the "
        f"real guard or write the one you claimed."
    )


def test_no_prompt_writes_its_own_identity_line():
    """A second definition would drift, which is exactly what happened before."""
    import pathlib
    import re

    root = pathlib.Path(identity.__file__).resolve().parent
    pattern = re.compile(r"[\"']You are Labrynn")
    offenders = [
        p.name for p in root.rglob("*.py")
        if p.name != "identity.py" and pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, (
        f"{offenders} hard-code their own 'You are Labrynn' line. Import "
        f"identity.short_account() or identity.full_account() instead."
    )


# ---------------------------------------------------------------------------
# Not marketing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "what,module,symbol", identity.CAPABILITIES,
    ids=[f"{m.rsplit('.', 1)[-1]}.{s}" for _, m, s in identity.CAPABILITIES],
)
def test_every_claimed_capability_has_an_implementation(what, module, symbol):
    """The claim must name code that exists AND does the thing.

    The first version imported the MODULE only, and that is not enough: it
    cannot catch a claim attributed to the wrong module, and four were. BH and
    e-BH were credited to `multivariate` when they live in
    `verification_engine`; number-to-evidence provenance was credited to
    `run_ledger`, which traces steps, when it is
    `antihallucination.EvidenceLedger`. Both modules imported cleanly, so the
    suite stayed green while the system prompt told the model something false.

    Checking the symbol converts this file's central promise from a convention
    into a mechanism. It still cannot catch a stub — nothing short of running
    the thing can — but it catches the failure that actually happened.
    """
    try:
        mod = importlib.import_module(module)
    except ImportError as e:  # pragma: no cover - the failure IS the message
        pytest.fail(
            f"the identity claims {what!r} and points at {module}, which does not "
            f"import: {e}. Either the capability was removed and the claim is now a "
            f"lie the model repeats, or the module was renamed and this needs updating."
        )
    attr = getattr(mod, symbol, None)
    assert attr is not None, (
        f"the identity claims {what!r} and credits {module}.{symbol}, which is not "
        f"there. If the work moved, credit the module that does it — an attribution "
        f"to a module that merely imports cleanly is how four wrong ones survived."
    )
    assert callable(attr), (
        f"{module}.{symbol} exists but is not callable, so it cannot be the thing "
        f"that performs {what!r}."
    )


def test_the_capability_list_is_not_padded_with_duplicates():
    """Two claims may share a module — `verification_engine` genuinely does
    leakage screening AND multiplicity control — but not a module AND symbol."""
    pairs = [(m, s) for _, m, s in identity.CAPABILITIES]
    assert len(set(pairs)) == len(pairs), (
        f"two capabilities point at the same implementation: "
        f"{sorted({p for p in pairs if pairs.count(p) > 1})}. One implementation "
        f"described twice is a longer list, not a bigger product."
    )


def test_no_capability_is_unfalsifiable_puffery():
    """Words that cannot be checked have no business in a claim about ability."""
    banned = (
        "powerful", "cutting-edge", "state of the art", "state-of-the-art",
        "seamless", "revolutionary", "world-class", "best-in-class", "effortless",
        "intelligent", "smart", "advanced", "next-generation", "unparalleled",
        "enterprise-grade", "blazing",
    )
    text = identity.full_account().lower()
    found = [word for word in banned if word in text]
    assert not found, (
        f"{found} appear in the identity. None of them name something a test could "
        f"check, and a prompt that describes itself in unfalsifiable terms is "
        f"modelling exactly the behaviour the gate exists to stop."
    )


# ---------------------------------------------------------------------------
# The content the founder was missing
# ---------------------------------------------------------------------------
def test_the_account_covers_the_work_that_makes_this_a_research_engine():
    """The reply "I run python code on your datasets" omitted all of this."""
    text = identity.full_account().lower()
    for expected in (
        "leakage",          # screening before believing anything
        "pre-register",     # a hypothesis stated before it is tested
        "multiplicity",     # correction across the family of tests
        "newey-west",       # time series done properly
        "walk-forward",     # a champion a naive baseline beats
        "evidence ledger",  # provenance for every number
        "pipeline",         # the repeatable product
        "signal",           # kept current
        "withhold",         # it refuses to state what it cannot support
    ):
        assert expected in text, f"the identity no longer mentions {expected!r}"


def test_the_boundary_is_part_of_the_identity():
    """"What are you" is often really "what do I get to keep"."""
    text = identity.full_account()
    assert "leave freely" in text, "say plainly that their data is theirs"
    assert "not a script" in text, "and that the pipeline is not portable"


def test_the_short_account_is_short():
    """It opens the classifier and the loop; length there costs every turn."""
    assert len(identity.short_account().splitlines()) <= 3
    assert len(identity.short_account()) < 500


def test_the_full_account_is_used_where_the_question_is_answered():
    """`converse` is the engine that replies to "what is Labrynn"."""
    from app.engines.converse import SYSTEM

    joined = "\n".join(SYSTEM)
    assert "What you can actually do:" in joined
    assert "Newey-West" in joined


def test_the_classifier_does_not_pay_for_the_catalogue():
    """Fifteen lines of prompt on every turn to answer a question asked once."""
    from app.engines.understanding import SYSTEM

    joined = "\n".join(SYSTEM)
    assert identity.WHO_YOU_ARE in joined
    assert "Newey-West" not in joined, (
        "the classifier is carrying the full capability list; it only needs to know "
        "what it is, and a context budget disappears one 'harmless' block at a time"
    )
