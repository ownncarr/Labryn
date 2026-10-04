"""The preamble is measured for EQUALITY, because the ceiling has 36 tokens in it.

BUILDER-D1's point, made this session and turned into a guard here.
`test_the_preamble_stays_smaller_than_the_uncompressed_prompt` asserts
`after <= ALPHA_RUN_CEILING`. The ceiling is 9,280 and the preamble measures
9,254, so **a regression of +35 tokens passes that assertion** -- and the
things that move this number do not move it by one:

    a new top-level ACTION_SCHEMA property   +644 to +1,225
        (it repeats on all 31 `_as_union` branches)
    a declared tool, even unoffered          +94

So the ceiling test cannot see the change that is most likely to happen, and
the number it protects has 0.4% of headroom. This asserts the MEASUREMENT, not
the bound.

WHEN THIS GOES RED, IT IS NOT NECESSARILY A BUG. It says the preamble moved.
The right response is to find out by how much and why, decide whether the run
can afford it against `ALPHA_RUN_CEILING`, and then move `ALPHA_PREAMBLE_TOKENS`
in the same commit with the reason -- never to loosen this back into a bound.

THROUGH THE REAL FIXTURE, never a hand-built stand-in. `alpha_reachable` is
imported from `test_prompt_compression` rather than reconstructed, because a
local copy that omitted the affordance block would pin a ceiling on a prompt no
run ever pays for -- which is what that fixture's own docstring says it exists
to prevent.
"""
from app.engines import agent_loop

from tests.test_prompt_compression import (          # noqa: F401 -- fixture
    ALPHA_RUN_CEILING, alpha_reachable,
)

#: Measured at `4742785` plus BUILDER-G1's three items, through the fixture
#: above. Landing those three items moved it by ZERO: none of them touches the
#: schema, declares a tool or writes a line of preamble.
ALPHA_PREAMBLE_TOKENS = 9_254


def test_the_alpha_preamble_is_exactly_what_it_was(alpha_reachable):
    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == ALPHA_PREAMBLE_TOKENS, (
        f"the alpha preamble measures {measured}, not {ALPHA_PREAMBLE_TOKENS} "
        f"({measured - ALPHA_PREAMBLE_TOKENS:+d}). The ceiling is "
        f"{ALPHA_RUN_CEILING}, so there are only "
        f"{ALPHA_RUN_CEILING - ALPHA_PREAMBLE_TOKENS} tokens of headroom and the "
        "ceiling test would not have caught this. Decide whether the run can "
        "afford it, then move the constant WITH THE REASON."
    )


def test_the_headroom_is_small_enough_to_need_this_file(alpha_reachable):
    """The premise, executed rather than asserted in prose.

    If the headroom ever becomes large, this file is ceremony and should go.
    While it is a fraction of one schema property, the ceiling alone is not a
    guard.
    """
    headroom = ALPHA_RUN_CEILING - agent_loop.preamble_tokens(alpha_reachable)
    assert 0 <= headroom < 644, (
        f"headroom is {headroom}; the cheapest schema-property regression is "
        "+644, so the ceiling test now catches one on its own"
    )
