"""The welcome screen's two grids describe ONE column geometry.

The rail on the right and the three shelves along the bottom are separate
grids, and for the page to have a single vertical spine the rail's left edge
must land exactly on the third shelf's left edge. That held for about a day
while the rail was `[3fr_2fr]` and the shelves were `grid-cols-3`: 60% against
66.7%, off by ~85px at 1366 wide, and off by a DIFFERENT amount at every other
width because the two ratios divide the gap differently.

The fix was to write the same track definition in both places and span the ask
across two of them. This test is here because a comment saying "change both"
is not a guard — the same defect this codebase has now hit nine times is one
fact enumerated twice, and the only thing that has ever caught it is a test
that fails mechanically when the two copies stop matching.
"""

import re
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[2] / "frontend" / "app" / "page.tsx"

COMMENT_STARTS = ("//", "/*", "*", "{/*", "*/")


def code_lines(src: str) -> list[str]:
    """Source with comment lines dropped.

    Every line-scanning guard in this file needs this, because three of them
    have now false-positived on the very comment explaining the defect they
    catch. A guard that fires on its own documentation teaches the next reader
    to delete the documentation.
    """
    out = []
    for line in src.splitlines():
        s = line.strip()
        if s.startswith(COMMENT_STARTS):
            continue
        out.append(line)
    return out



TRACKS = "grid-cols-1 items-start gap-4 lg:grid-cols-3"
SHELF_TRACKS = "grid-cols-1 gap-4 lg:grid-cols-3"


@pytest.fixture(scope="module")
def src() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_both_grids_declare_three_columns(src):
    """The count is the thing that has to agree; `items-start` differs on
    purpose (the rail's panes end where their content ends)."""
    assert src.count("lg:grid-cols-3") == 2, (
        "the welcome screen no longer has exactly two three-track grids — if a "
        "grid was added or its track count changed, the rail and the shelves "
        "are describing different geometry again"
    )
    assert TRACKS in src
    assert SHELF_TRACKS in src


def test_no_grid_declares_a_ratio_instead_of_tracks(src):
    """`lg:grid-cols-[3fr_2fr]` is how the misalignment got in: a ratio cannot
    be checked against a track count, so the two halves drifted silently."""
    offenders = [
        line.strip()
        for line in code_lines(src)
        if "lg:grid-cols-[" in line
    ]
    assert not offenders, (
        f"a ratio-based track list is back: {offenders}. The rail must be one "
        f"shelf wide, which an fr ratio can only approximate because it splits "
        f"the gap differently than three equal tracks do."
    )


def test_the_ask_spans_two_of_the_three_tracks(src):
    """Which is what leaves the rail exactly one shelf wide."""
    assert "lg:col-span-2" in src, (
        "the ask column no longer spans 2 of 3 — without the span it collapses "
        "to a third of the width and the rail grows to two thirds"
    )
    # And exactly one thing spans, so a second span cannot quietly appear and
    # push the rail onto its own row.
    assert src.count("lg:col-span-2") == 1


# ---------------------------------------------------------------------------
# The send button's footprint
# ---------------------------------------------------------------------------
# Same defect, second place. The button floats over the field, so the field has
# to reserve its width as right padding — and that width was written out twice,
# in two files, differently: the workspace composer reserved exactly the button
# plus its inset and no gap, so text touched the arrow, and the welcome
# composer reserved nothing, so a long question slid underneath it. The
# geometry now lives in `.composer-raised`'s three custom properties and the
# padding is a `calc()` over them. These tests exist so nobody types the number
# again.

CHAT = PAGE.parent.parent / "components" / "workspace" / "ChatPanel.tsx"
COMPOSERS = (PAGE, CHAT)


@pytest.mark.parametrize("path", COMPOSERS, ids=lambda p: p.name)
def test_the_field_takes_its_clearance_from_the_shared_class(path):
    src = path.read_text(encoding="utf-8")
    assert "composer-field" in src, (
        f"{path.name}'s textarea no longer uses `.composer-field`, so its "
        f"clearance from the send button is whatever it happens to be"
    )


@pytest.mark.parametrize("path", COMPOSERS, ids=lambda p: p.name)
def test_nothing_in_a_composer_hand_pads_around_its_button(path):
    """`pr-10` is how the touching-text version was written, and `pr-11` on the
    row WRAPPING the field is how a fourth copy survived the first version of
    this test — which only inspected lines containing `composer-field`, so it
    never saw the parent stacking another 2.6rem on top and leaving the field
    ending 5.6rem short of the composer's own edge.

    The rule is therefore about every element, not the field: nothing in these
    files declares a right padding. Clearance is `.composer-field`'s, derived
    from the button's own geometry, and a text-labelled button (whose width
    depends on the string) sits in flow instead.

    Anchored on `className=` so it cannot fire on the comments that explain it
    — a guard that trips on its own documentation gets the documentation
    deleted."""
    src = path.read_text(encoding="utf-8")
    offenders = [
        line.strip()
        for line in code_lines(src)
        if "className=" in line
        and re.search(r"[\s\"'`]pr-\d", line)
    ]
    assert not offenders, (
        f"{path.name} hand-pads to clear a button: {offenders}. Derive it from "
        f"`--send-*` via `.composer-field`, or put the button in flow."
    )


@pytest.mark.parametrize("path", COMPOSERS, ids=lambda p: p.name)
def test_the_button_is_not_hand_placed(path):
    """Position, size and inset come from `.composer-send`; a re-declared
    `absolute bottom-N right-N h-8 w-8` silently decouples the button from the
    padding that was computed to clear it."""
    src = path.read_text(encoding="utf-8")
    assert "composer-send" in src
    for line in code_lines(src):
        if "composer-send" not in line:
            continue
        for tok in ("absolute", "h-8", "w-8", "rounded-full"):
            assert tok not in line, (
                f"{path.name} re-declares `{tok}` on the send button; its "
                f"footprint is `.composer-send`'s to define"
            )


def test_the_clearance_is_derived_not_typed():
    css = (PAGE.parent / "globals.css").read_text(encoding="utf-8")
    assert (
        "padding-right: calc(var(--send-size) + var(--send-inset) + var(--send-gap))"
        in css
    ), "the field's padding is no longer computed from the button's own geometry"


# ---------------------------------------------------------------------------
# The two rows' heights
# ---------------------------------------------------------------------------
def test_the_shelf_bound_is_one_token(src):
    """It was `h-[21rem]` three times. The hero row above now sizes against
    the same number, so a fourth copy would let the top half of the page
    disagree with the bottom half about how tall a shelf is."""
    assert "h-[21rem]" not in src, "a hand-typed shelf height is back"
    assert src.count('className="shelf-bounded"') == 3, (
        "the welcome screen no longer bounds exactly three shelves — the "
        "bodies scroll, but only if they are given a height to scroll inside"
    )
    css = (PAGE.parent / "globals.css").read_text(encoding="utf-8")
    assert "--shelf-h: 21rem" in css
    assert "height: var(--shelf-h)" in css


def test_the_hero_row_is_derived_from_the_screen_not_a_number(src):
    """`flex-1` inside a `min-h-full` shell means the hero row is exactly the
    screen minus the shelves, at any window size. A `min-h-[Nrem]` here would
    be right on one monitor — which is the fault the whole design pass was
    called in to fix."""
    assert "min-h-full" in src, "the shell no longer fills the scroll area"
    assert "grid flex-1" in src, "the hero row no longer absorbs the leftover height"
    assert "grid shrink-0" in src, (
        "the shelf row can now be squeezed by the hero row above it, so on a "
        "short window the shelves lose the height their scroll depends on"
    )


# ---------------------------------------------------------------------------
# The auto-grow ceiling
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", COMPOSERS, ids=lambda p: p.name)
def test_the_grow_ceiling_is_css_only(path):
    """A textarea that grows with its content has ONE maximum height, and it
    was written twice: `Math.min(el.scrollHeight, 260)` in the handler and
    `max-h-[260px]` on the element. Two languages, free to disagree — and they
    did. The workspace composer clamped at 160 against a `max-h-40` that is
    10rem, which under this root font size is ~122px, so the number in the
    handler described nothing at all; the welcome composer's pair broke the
    moment the class changed.

    `max-height` already clamps an inline height, and a textarea's own
    `overflow: auto` scrolls past it, so the handler has no business knowing
    the ceiling.
    """
    src = path.read_text(encoding="utf-8")
    offenders = [
        line.strip()
        for line in code_lines(src)
        if "scrollHeight" in line and "Math.min" in line
    ]
    assert not offenders, (
        f"{path.name} clamps the grown height in JS as well as in CSS: "
        f"{offenders}. Let `max-h-*` be the only ceiling."
    )
    assert "el.scrollHeight}px" in src, (
        f"{path.name} no longer sizes the field to its content"
    )


def test_the_composer_has_no_white_focus_ring():
    """A 1px white spread immediately outside a light border reads as one thick
    pale outline, not as focus. The BORDER colour change stays — under
    `prefers-reduced-motion` the focus lift is disabled, and it is then the
    only indicator a keyboard user gets."""
    css = (PAGE.parent / "globals.css").read_text(encoding="utf-8")
    block = css[css.index(".composer-raised:focus-within {"):]
    block = block[: block.index("}")]
    assert "rgba(255, 255, 255" not in block, f"white ring is back: {block}"
    assert "border-color: var(--line-strong)" in block, (
        "the focus border was removed too — with the lift disabled under "
        "reduced motion, focusing the composer would now show nothing"
    )


# ---------------------------------------------------------------------------
# The focus ring
# ---------------------------------------------------------------------------
def test_composer_fields_are_exempt_from_the_global_focus_ring():
    """The global `:focus-visible` rule paints a 4px 62%-white ring, and it was
    suppressed for `.composer textarea` — a class used by NOTHING. Every bar in
    this product is `.composer-raised`, so the exemption matched nothing and
    all three drew the ring on click (a text field matches `:focus-visible` on
    pointer focus, not only on Tab).

    A CSS rule aimed at a class that is not in the markup is the same fault as
    a guard citing a test that does not exist: it reads as coverage and is
    absent. So this asserts both halves — the ring is suppressed, and it is
    suppressed via a selector the markup actually carries.
    """
    css = (PAGE.parent / "globals.css").read_text(encoding="utf-8")

    assert ".composer-raised :is(input, textarea):focus-visible" in css, (
        "composer fields are no longer exempt from the global focus ring"
    )
    # `.composer` (bare) is dead. If it comes back it must come back in the
    # markup too, not only in the stylesheet.
    assert "\n.composer {" not in css, (
        "the dead `.composer` block is back in the stylesheet; nothing in the "
        "app uses that class"
    )

    tsx = "".join(
        p.read_text(encoding="utf-8")
        for p in (PAGE.parent.parent).rglob("*.tsx")
        if "node_modules" not in str(p)
    )
    assert "composer-raised" in tsx, (
        "the exemption's selector is not in the markup any more, which is "
        "exactly how the last one stopped working"
    )


@pytest.mark.parametrize("bar", ["app/page.tsx", "components/workspace/ChatPanel.tsx",
                                 "app/projects/page.tsx"])
def test_every_text_bar_is_inside_a_composer_raised(bar):
    """Which is what makes the exemption above cover all of them. A bar built
    without it gets the white ring back, alone, and nobody notices until a
    screenshot."""
    src = (PAGE.parent.parent / bar).read_text(encoding="utf-8")
    assert "composer-raised" in src, f"{bar} has a text bar outside the composer class"
