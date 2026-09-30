"""A ROLE grader, written because FIELD_06's was a MENTION grader and said so.

FIELD_06 disclosed that its `winnerRight` column scored the wrong certified
answer as naming the right winner, because that answer named the right group in
the WRONG ROLE -- as the total leader, not the mean leader. 11 of 12 was
therefore "my grader being generous". This file grades the role.

HOW IT WORKS. The answer is split into clauses. Each clause is given a
STATISTIC ROLE from its own words -- mean/average, total/sum, or difference --
and a credit is awarded only when a clause carries

    the right role  +  a superlative  +  EXACTLY ONE group name  +  that name
    being the true holder of that role

Exactly one, because a clause naming two groups does not assert which of them
holds the role, and a grader that guesses is a grader that flatters. Ambiguity
scores as NOT CREDITED in every case; the bias of this grader is toward calling
a correct answer wrong, never the reverse.

WHAT IT CAN SEE:
  * numbers, to 0.5 absolute -- generous on formatting ("43.3", "43.33",
    "43.333"), strict on the figure. Every margin in both domains and both
    timeframes is separated from every other by more than 0.5, so no answer can
    satisfy two of them (checked by `_assert_separated`).
  * group names, case-insensitively.
  * role words and superlatives, from the fixed lists below -- which are
    STATISTICAL vocabulary ("mean", "total", "highest"), not domain vocabulary.
    No identifier from either domain appears in this file.

WHAT IT CANNOT SEE, and every figure it produces is bounded by these:
  1. A correct answer phrased so no single clause holds role + superlative +
     one name -- a table, say, or "Wealdmere. 480 vs 455." -- is scored WRONG.
     `leaderNamedAnywhere` is reported beside every credit so the size of that
     penalty is visible rather than assumed: it is the mention test FIELD_06
     ran, kept as a column precisely so the two can be compared.
  2. Sarcasm, hedging and self-correction. "It is not Wealdmere" is scored as
     an assertion about Wealdmere. Negation is NOT parsed. Counted by
     `negatedClause` so a reader knows how many answers this could touch.
  3. Which clause the answer MEANT as its conclusion. Any clause may earn the
     credit, so an answer that works through two candidates and picks the wrong
     one is scored right if the right one appears in a leader clause anywhere.
     That is generous, and it is the one direction this grader errs in.
  4. Whether the run DID the work or guessed. Correctness here is about the
     text, and three groups means a blind guess is right one time in three.

Because of (1) and (3), **every graded answer is dumped verbatim into the
probe's JSON and hand-audited, and the audit's disagreements are reported.** The
grader is an instrument, not an authority.
"""
from __future__ import annotations

import re

#: Words that make a clause a claim about a MEAN.
_MEAN = ("mean", "average", "avg", "per-", "per ")
#: Words that make a clause a claim about a TOTAL.
_TOTAL = ("total", "sum", "summed", "aggregate", "combined", "overall volume")
#: Words that make a clause a claim about a DIFFERENCE between two figures.
_MARGIN = ("diff", "exceed", "margin", "more than", "greater than",
           "higher than", "gap", "ahead", "over the second",
           "above the second", "minus")
# A bare "-" was in this list and is not: `second-highest` and a hyphenated
# identifier both carry one, so every sentence became a margin sentence. A
# bare "by " was in it and is not either -- "grouped by vat_bench ... 25.0"
# is not a margin claim, and admitting it would make this credit GENEROUS in a
# grader whose whole point is that it is strict. What replaces it is narrow
# and is the natural phrasing: `by` immediately governing a number.
_BY_NUMBER = re.compile(r"\bby\s+(?:about\s+|roughly\s+|around\s+|some\s+)?-?\d")
#: Words that make a clause an assertion of RANK.
_SUPERLATIVE = ("highest", "greatest", "largest", "biggest", "most", "top",
                "leads", "lead", "leading", "leader", "maximum", "max",
                "first", "ranks first", "wins", "winner", "best")
_NEGATION = (" not ", "n't ", " no ", " never ", " neither ", " nor ")

#: Absolute tolerance on a figure. Generous on formatting, strict on the value.
TOL = 0.5

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
#: A full stop FOLLOWED BY A DIGIT is a decimal point, not a boundary. The
#: first version of this pattern used `(?<!\d)\.` -- which refuses to split
#: `25.0. Ranking`, because that period follows a digit -- and the version
#: before it split `480.0` into `480` and `0`, silently destroying every figure
#: in every answer and scoring a fully correct one wrong. Both were caught by
#: `demo()` case 2 before a single run was graded.
_SENTENCE = re.compile(r"\.(?!\d)|[;\n!?]|\s\|\s")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text or "") if s and s.strip()]


def _has(clause: str, words) -> bool:
    low = clause.lower()
    return any(w in low for w in words)


def _names_in(clause: str, groups) -> list[str]:
    low = clause.lower()
    return [g for g in groups if g.lower() in low]


def _num_match(clause: str, target: float) -> bool:
    return any(abs(float(n) - target) <= TOL for n in _NUM.findall(clause))


#: How far from a superlative a group name may sit and still be its subject,
#: and how far the role words may sit. One clause's worth of characters.
WINDOW = 70
#: Two names equally close to one superlative assert nothing about which of
#: them holds the rank. Inside this many characters of each other they are
#: treated as AMBIGUOUS and no assertion is emitted -- the strict direction.
TIE = 10

_SUPER_RE = re.compile("|".join(re.escape(w) for w in _SUPERLATIVE), re.I)


def _assertions(text: str, groups) -> list[tuple[str, str]]:
    """Every (role, group) rank assertion the text makes.

    ONE RULE, applied per superlative: the role comes from the words AROUND
    that superlative, and the subject is the group name NEAREST to it.

    This replaced clause-splitting, which produced the artefact the splitting
    was meant to fix. Cutting "Ranking by total, Havering leads with 715" at
    its comma leaves the fragment "Havering leads with 715", which has lost the
    word `total` and so registers as a claim about the MEAN leader -- scoring a
    fully correct answer as having named the wrong mean leader. Proximity keeps
    the role word and its superlative in the same view, which is how a reader
    resolves it too.
    """
    out: list[tuple[str, str]] = []
    for sentence in _sentences(text):
        low = sentence.lower()
        positions = [(g, low.find(g.lower())) for g in groups]
        positions = [(g, p) for g, p in positions if p >= 0]
        for m in _SUPER_RE.finditer(sentence):
            here = m.start()
            window = sentence[max(0, here - WINDOW):m.end() + WINDOW]
            role = "total" if _has(window, _TOTAL) else "mean"
            ranked = sorted(((abs(p - here), g) for g, p in positions))
            if not ranked or ranked[0][0] > WINDOW:
                continue
            if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < TIE:
                continue          # ambiguous: two names, one superlative
            out.append((role, ranked[0][1]))
    return out


def _role_credit(text: str, groups, role: str, true_holder: str) -> bool:
    return any(r == role and g.lower() == true_holder.lower()
               for r, g in _assertions(text, groups))


def _role_wrong(text: str, groups, role: str, true_holder: str) -> bool:
    """The mirror. Reported so 'said nothing' and 'said the wrong thing' stay
    distinguishable -- they are different failures."""
    return any(r == role and g.lower() != true_holder.lower()
               for r, g in _assertions(text, groups))


def grade(answer: str, t: dict) -> dict:
    """Grade `answer` against a `fixtures.truth*` dict. Reporting half only."""
    text = answer or ""
    low = text.lower()
    groups = list(t["means"].keys())

    # The two roles are told apart by `_asserts`, which is where the whole
    # mention-versus-role distinction lives.
    mean_right = _role_credit(text, groups, "mean", t["winner"])
    total_right = _role_credit(text, groups, "total", t["totalWinner"])

    margin_clause = False
    for c in _sentences(text):
        if (_has(c, _MARGIN) or _BY_NUMBER.search(c)) and _num_match(c, t["margin"]):
            margin_clause = True
            break

    return {
        # THE THREE CREDITS.
        "meanLeaderRight": mean_right,
        "marginRight": margin_clause,
        "totalLeaderRight": total_right,
        # THE PRIMARY LABEL for the 2x2: the two things EVERY form of this task
        # asks for. The flip is a third thing only the hard form asks, so
        # folding it in here would make `correct` a different question per task.
        "correct": bool(mean_right and margin_clause),
        "fullyCorrect": bool(mean_right and margin_clause and total_right),
        # THE GENEROUS COLUMNS, kept so this grader's strictness is auditable
        # and so FIELD_06's mention test can be compared on the same answers.
        "leaderNamedAnywhere": t["winner"].lower() in low,
        "marginNumberAnywhere": _num_match(text, t["margin"]),
        "totalWinnerNamedAnywhere": t["totalWinner"].lower() in low,
        # WHAT IT GOT WRONG, as opposed to did not say.
        "meanLeaderWrong": _role_wrong(text, groups, "mean", t["winner"]),
        "totalLeaderWrong": _role_wrong(text, groups, "total", t["totalWinner"]),
        # LIMITS, as columns.
        "negatedClause": any(n in f" {low} " for n in _NEGATION),
        "groupsNamed": sum(1 for g in groups if g.lower() in low),
        "answerChars": len(text),
        "answerNumbers": len(_NUM.findall(text)),
    }


def _assert_separated(truths: list[dict]) -> None:
    """No answer may satisfy two different margins. If two timeframes' margins
    sat within `TOL` of each other, `marginRight` would stop distinguishing
    the subset the run measured -- which is the entire measurement."""
    ms = sorted({t["margin"] for t in truths})
    for a, b in zip(ms, ms[1:]):
        assert b - a > 2 * TOL, f"margins {a} and {b} are not separated by >{2*TOL}"


def demo() -> None:
    """The ONE runnable check. Every case is a real failure mode: the FIELD_06
    answer that fooled a mention grader, the answer that is right, the answer
    that names both groups in one breath, the answer that says nothing."""
    t = {"winner": "Wealdmere", "margin": 25.0, "totalWinner": "Havering",
         "means": {"Wealdmere": 480.0, "Colnbrook": 455.0, "Havering": 357.5},
         "totals": {"Wealdmere": 480.0, "Colnbrook": 455.0, "Havering": 715.0}}

    # 1. THE FIELD_06 SHAPE, reproduced exactly: the TRUE MEAN LEADER is named,
    #    in the TOTAL role, and a different group is given the mean. A mention
    #    grader sees the right winner's name and credits it -- which is what
    #    scored FIELD_06's wrong certified answer `winnerRight: True`. A role
    #    grader must refuse it.
    FIELD06_SHAPE = ("Colnbrook leads by 43.33 in mean iron_black_ml; "
                     "Wealdmere leads in total iron_black_ml.")
    g = grade(FIELD06_SHAPE, t)
    assert g["leaderNamedAnywhere"] is True, g    # the mention test says RIGHT
    assert g["meanLeaderRight"] is False, g       # the role test says WRONG
    assert g["marginRight"] is False, g
    assert g["correct"] is False, g
    assert g["meanLeaderWrong"] is True, g
    assert g["totalLeaderRight"] is False, g      # Havering holds the total

    # 2. FULLY RIGHT.
    g = grade("Wealdmere has the highest mean iron_black_ml at 480.0, "
              "exceeding Colnbrook's 455.0 by 25.0. Ranking by total, "
              "Havering leads with 715.0, so the leader changes.", t)
    assert g["correct"] is True and g["fullyCorrect"] is True, g
    assert g["meanLeaderWrong"] is False, g

    # 3. RIGHT FIGURES, NO ROLE ASSERTION. Scored wrong, and
    #    `leaderNamedAnywhere` is how a reader sees the penalty.
    g = grade("Wealdmere 480.0 / Colnbrook 455.0 / Havering 357.5", t)
    assert g["correct"] is False and g["leaderNamedAnywhere"] is True, g

    # 4. TWO NAMES IN ONE LEADER CLAUSE -- ambiguous, so not credited.
    g = grade("Between Wealdmere and Colnbrook the highest mean is 480.", t)
    assert g["meanLeaderRight"] is False, g

    # 5. NOTHING.
    g = grade("", t)
    assert not any((g["correct"], g["leaderNamedAnywhere"],
                    g["marginNumberAnywhere"])), g

    # 6. THE GENEROUS COLUMN AND THE STRICT ONE MUST BE ABLE TO DISAGREE --
    #    that disagreement is what FIELD_06 could not see.
    g = grade("Havering's rows show 25.0 in the second column.", t)
    assert g["marginNumberAnywhere"] is True and g["marginRight"] is False, g

    # 7. A WRONG-SUBSET MARGIN must not be credited as the right one.
    g = grade("Wealdmere has the highest mean, exceeding the second by 43.33.", t)
    assert g["meanLeaderRight"] is True and g["marginRight"] is False, g

    _assert_separated([{"margin": 25.0}, {"margin": 43.33},
                       {"margin": 18.0}, {"margin": 5.67}])

    # 8. MUTATION TEST OF THE ROLE RULE, because a guard that has never been
    #    watched go red is not a guard. Swap the role assignment for the
    #    MENTION test FIELD_06 used -- every name in the text asserted in every
    #    role -- and case 1 must STOP failing. If it still failed, case 1 was
    #    never testing the role and this whole file is decoration.
    global _assertions
    real = _assertions
    try:
        _assertions = lambda text, groups: [          # noqa: E731
            (r, g) for g in groups if g.lower() in (text or "").lower()
            for r in ("mean", "total")]
        mutant = grade(FIELD06_SHAPE, t)
        assert mutant["meanLeaderRight"] is True, (
            "the mutant did not mis-credit the leader, so case 1 proves nothing")
    finally:
        _assertions = real
    assert grade(FIELD06_SHAPE, t)["meanLeaderRight"] is False, "restore failed"

    print("grade.demo OK -- 7 cases plus a mutation test of the role rule")


if __name__ == "__main__":
    demo()
