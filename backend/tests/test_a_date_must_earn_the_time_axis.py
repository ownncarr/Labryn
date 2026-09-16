"""Parsing as a date is not being the clock.

MEASURED, BLADE `soccer` -- the Silberzahn many-analysts file, the real 28 MB
copy in the benchmark's own package: 146,028 player-referee dyads over 27
columns. `order_column` found exactly ONE candidate, `birthday`: coverage 1.00,
1,726 distinct values, `monotone_frac` 0.4966. The question under test was "are
players with a dark skin tone more likely than those with a light skin tone to
receive red cards from referees", which has no time dimension at all, and the
run emitted:

    TEST: timeseries  feature=avgSkin  target=redCards  n=124621  ordered by birthday

Newey-West standard errors on an axis of players' dates of birth.

`_earned_clock` is not the fault and is not touched here: it answers "are these
values a real date", correctly, and `birthday` IS a real date -- it must keep
typing as `datetime` for both leakage screens. The missing question is the one
`order_column` is actually asked: is this the clock THIS analysis runs on.

THE CONTROLS COME FIRST IN THIS FILE, ON PURPOSE. A checker that stops correct
work gets switched off, and every signal here is one a genuine time series also
shows. `_attribute_of` alone would refuse an invoice-line table whose
`invoice_no` determines `invoice_date`; the row order alone would refuse the
shuffled monthly frame `test_order_column` requires all three ordered modules to
find. Only the conjunction -- nothing corroborates it -- refuses.

AND TIES ARE NOT ORDER. Building the dyad fixture below exposed a second
defect: `monotone_frac` asks `step >= 0`, so the 19-in-20 steps that stand still
inside one player's rows all count as ordered and the fixture scored 0.9758 --
above every threshold -- on birthdays in no order whatsoever. `ordered_frac`
(added to `order_kind` beside it, not in place of it) asks only of the steps
that MOVE, and scores the same column 0.50, which is what the real 146,028-row
file scores. Any grouped export hides its shuffle inside `monotone_frac`.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.data_engine import _attribute_of, order_column, order_kind


# ---------------------------------------------------------------------------
# 1. PAIRED CONTROLS. Genuine time series stay time series.
# ---------------------------------------------------------------------------
def _daily_price_series(n=400, seed=1):
    """One row per day. The shape every temporal consumer is built for."""
    rng = np.random.default_rng(seed)
    days = pd.date_range("2021-01-03", periods=n, freq="D")
    return pd.DataFrame({
        "date": days.astype(str),
        "close": 100 + np.cumsum(rng.normal(size=n)),
        "volume": rng.integers(1_000, 9_000, n),
    })


def _monthly_panel(states=25, months=60, seed=2):
    """A real date index that REPEATS across entities -- a panel, not a series.

    The date is duplicated 25x over and `state` repeats, so every duplication
    signal fires here. It is still the clock: `state` does not determine it.
    """
    rng = np.random.default_rng(seed)
    idx = pd.period_range("2015-01", periods=months, freq="M").astype(str)
    rows = [(s, m) for m in idx for s in range(states)]
    return pd.DataFrame({
        "month": [m for _, m in rows],
        "state": [f"S{s:02d}" for s, _ in rows],
        "gdp": rng.normal(size=len(rows)),
        "unemployment": rng.normal(size=len(rows)),
    })


def _sales_log(orders=900, seed=3):
    """An invoice-LINE table: `order_no` (finer, repeating) determines
    `order_date` (coarser), which is the exact structural shape of the soccer
    defect -- and here `order_date` really is the clock. The ledger is exported
    in date order, and that is what tells the two apart.
    """
    rng = np.random.default_rng(seed)
    days = pd.date_range("2023-01-01", periods=200, freq="D")
    date, order_no, sku = [], [], []
    for i in range(orders):
        d = days[i * len(days) // orders]
        for line in range(int(rng.integers(1, 4))):
            date.append(str(d.date()))
            order_no.append(f"INV-{i:05d}")
            sku.append(f"SKU{rng.integers(0, 40):02d}")
    return pd.DataFrame({"order_date": date, "order_no": order_no, "sku": sku,
                         "amount": rng.normal(200, 40, len(date)),
                         "units": rng.integers(1, 9, len(date))})


@pytest.mark.parametrize("name,frame,axis", [
    ("daily_price_series", _daily_price_series(), "date"),
    ("monthly_panel", _monthly_panel(), "month"),
    ("sales_log", _sales_log(), "order_date"),
])
def test_a_genuine_time_series_is_still_detected_and_still_routes_temporal(name, frame, axis):
    found = order_column(frame)
    assert found is not None, f"{name}: a real time axis was refused"
    assert found["column"] == axis, f"{name}: picked {found['column']!r}"


@pytest.mark.parametrize("name,frame,axis,feature,target", [
    ("daily_price_series", _daily_price_series(), "date", "volume", "close"),
    ("monthly_panel", _monthly_panel(), "month", "unemployment", "gdp"),
    ("sales_log", _sales_log(), "order_date", "amount", "units"),
])
def test_the_temporal_route_is_still_taken_end_to_end(name, frame, axis, feature, target):
    """Through `timeseries.analyse`, which is where the defect was seen."""
    from app.engines import timeseries as _ts

    res = _ts.analyse(frame, feature, target)
    assert res["order_by"] == axis, f"{name}: {res['order_by']!r}, kind {res.get('order_kind')!r}"


def test_a_shuffled_monthly_frame_is_still_found_because_nothing_owns_it():
    """The control `test_order_column` already depends on: `monotone_frac` must
    never be a gate on its own. Here the rows are shuffled AND the axis is
    unique per row, so no column can be its entity."""
    frame = _monthly_panel(states=1, months=300).sample(frac=1, random_state=0)
    found = order_column(frame)
    assert found is not None and found["column"] == "month"
    assert found["monotone_frac"] < 0.95, "the frame must really be shuffled"


def test_a_row_identifier_with_more_levels_than_the_date_still_owns_nothing():
    """MUTATION HOLE, found and closed. `levels >= rows` and `levels <= n_periods`
    both exclude a candidate owner, and every earlier control was covered by
    BOTH -- so neutering either changed no test. Here only `levels >= rows` can
    save the axis: `row_id` is unique (400) and the date has 300 distinct values,
    so the finer-than rule lets it through and an id would own every date."""
    rng = np.random.default_rng(11)
    n = 400
    days = pd.date_range("2022-01-01", periods=300, freq="D")
    frame = pd.DataFrame({
        "row_id": np.arange(n),
        "event_date": rng.choice(days.astype(str), n),
        "tier": rng.choice(["a", "b", "c"], n),
        "value": rng.normal(size=n),
    })
    assert _attribute_of(frame, "event_date", frame["event_date"].nunique()) is None
    found = order_column(frame)
    assert found is not None and found["column"] == "event_date"
    assert found["ordered_frac"] < 0.95, "the rows must really be out of order"


def test_two_spellings_of_one_clock_do_not_own_each_other():
    """MUTATION HOLE, found and closed. `batch_id` and `batch_date` are in
    BIJECTION -- the same event named twice -- so the dependency holds in both
    directions and neither is an attribute of the other. `levels <= n_periods`
    is the only thing that tells this apart from a player owning a birthday:
    there the finer column had strictly MORE entities than the date had values,
    which is what makes the date a property of it rather than another name
    for it."""
    rng = np.random.default_rng(12)
    batches, per = 200, 5
    days = pd.date_range("2022-01-01", periods=batches, freq="D")
    rows = [(b, r) for b in range(batches) for r in range(per)]
    frame = pd.DataFrame({
        "batch_id": [f"B{b:04d}" for b, _ in rows],
        "batch_date": [str(days[b].date()) for b, _ in rows],
        "sku": [f"S{rng.integers(0, 30):02d}" for _ in rows],
        "qty": rng.integers(1, 99, len(rows)),
    }).sample(frac=1, random_state=0)
    assert _attribute_of(frame, "batch_date", frame["batch_date"].nunique()) is None
    found = order_column(frame)
    assert found is not None and found["column"] == "batch_date"
    assert found["ordered_frac"] < 0.95, "the rows must really be out of order"


# ---------------------------------------------------------------------------
# 2. THE DEFECT. A dyad table whose only date is an entity's attribute.
# ---------------------------------------------------------------------------
def _dyads(players=300, referees=20, seed=4):
    """The soccer shape at 1/24 scale: one row per (player, referee).

    Every proportion that matters is preserved -- the birthday is CONSTANT
    within a player, players outnumber distinct birthdays, and the file is not
    in birthday order.
    """
    rng = np.random.default_rng(seed)
    born = pd.to_datetime("1980-01-01") + pd.to_timedelta(
        rng.integers(0, 6000, players), unit="D")
    rows = [(p, r) for p in range(players) for r in range(referees)]
    return pd.DataFrame({
        "playerShort": [f"p{p:04d}" for p, _ in rows],
        "birthday": [str(born[p].date()) for p, _ in rows],
        "refNum": [f"r{r:03d}" for _, r in rows],
        "avgSkin": [round(float(rng.random()), 2) for _ in rows],
        "redCards": [int(rng.poisson(0.1)) for _ in rows],
    })


def test_an_entity_attribute_date_does_not_become_the_time_axis():
    frame = _dyads()
    # It is still a DATE -- `_earned_clock` is untouched and must keep saying so,
    # or both leakage screens go blind to the column.
    assert order_kind(frame["birthday"]) is not None
    # It is not this frame's CLOCK.
    assert order_column(frame) is None


def test_the_refusal_names_the_entity_the_date_belongs_to():
    notes: list[str] = []
    assert order_column(_dyads(), notes=notes) is None
    assert notes, "a decision with no account of itself is not a decision"
    said = " ".join(notes)
    assert "birthday" in said and "playerShort" in said
    assert "ATTRIBUTE" in said


def test_the_ownership_is_measured_not_assumed():
    """`_attribute_of` is a functional dependency, not a guess: the finer column
    must really hold ONE date per entity. On the real file `playerShort` (2,053
    levels) determines `birthday` (1,726 distinct) and `player` (2,034 full
    names, which collide) does not."""
    frame = _dyads()
    assert _attribute_of(frame, "birthday", frame["birthday"].nunique()) is not None
    # Break the dependency -- same names, same column, one player now carrying
    # two birthdays per row group -- and the ownership claim must go with it.
    broken = frame.copy()
    broken["birthday"] = np.where(
        np.arange(len(broken)) % 2 == 0, broken["birthday"], "1975-06-15")
    assert _attribute_of(broken, "birthday", broken["birthday"].nunique()) is None


def test_a_row_identifier_never_owns_a_date():
    """An id determines every column trivially. If `levels >= rows` were not
    excluded, every dated table carrying a primary key would go cross-sectional."""
    frame = _daily_price_series()
    frame.insert(0, "row_id", np.arange(len(frame)))
    frame = frame.sample(frac=1, random_state=0)
    assert _attribute_of(frame, "date", frame["date"].nunique()) is None
    assert order_column(frame) is not None


def test_the_dataset_is_reported_cross_sectional_with_the_reason(tmp_path):
    """End to end through `dataset_nature`, which is what `agent_loop` asks."""
    from app.engines import dataset_nature as dn

    path = tmp_path / "dyads.csv"
    _dyads().to_csv(path, index=False)
    nature = dn.describe(path)

    assert nature.ordering == dn.CROSS_SECTIONAL
    assert nature.order_column is None
    # And the reader is TOLD it went cross-sectional and why, rather than
    # inferring it from the absence of a time axis.
    assert "birthday" in nature.order_reason
    assert "EARNED" in nature.order_reason or "ATTRIBUTE" in nature.order_reason
    assert dn.TEMPORAL_GUIDANCE not in nature.as_prompt_block()


def test_the_cross_sectional_route_is_taken_end_to_end():
    """`timeseries.analyse` on the dyads must not invent an axis."""
    from app.engines import timeseries as _ts

    res = _ts.analyse(_dyads(), "avgSkin", "redCards")
    assert res["order_by"] is None
    assert res["order_kind"] == "assumed_row_order"


# ---------------------------------------------------------------------------
# 3. THE NAME HINT. Weak, demote-only, and load-bearing for nothing.
# ---------------------------------------------------------------------------
def _one_row_per_player(players=800, seed=5):
    """The case structure cannot reach: one row per entity, so the entity key is
    a row id and owns nothing. Only the name hint catches it."""
    rng = np.random.default_rng(seed)
    born = pd.to_datetime("1980-01-01") + pd.to_timedelta(
        rng.integers(0, 6000, players), unit="D")
    return pd.DataFrame({
        "playerShort": [f"p{p:04d}" for p in range(players)],
        "birthday": [str(b.date()) for b in born],
        "avgSkin": rng.random(players).round(2),
        "redCards": rng.poisson(0.1, players),
    })


def test_a_name_hint_can_refuse_an_axis_structure_cannot_reach():
    frame = _one_row_per_player()
    assert _attribute_of(frame, "birthday", frame["birthday"].nunique()) is None
    assert order_column(frame) is None


def test_a_name_hint_can_never_supply_an_axis():
    """A column NAMED like a date but holding none is still not an axis, and the
    hint list is demote-only so it cannot promote one either."""
    rng = np.random.default_rng(6)
    frame = pd.DataFrame({
        "birthday": rng.choice(["small", "medium", "large"], 400),
        "date_of_birth": rng.normal(100, 10, 400),
        "x": rng.normal(size=400),
    })
    assert order_column(frame) is None


def test_the_name_hint_cannot_refuse_a_column_the_rows_arrive_in():
    """A natality table: one row per DATE OF BIRTH, in order. The name says
    entity attribute; the file says clock, and the file wins."""
    n = 400
    days = pd.date_range("1990-01-01", periods=n, freq="D")
    frame = pd.DataFrame({"birth_date": days.astype(str),
                          "births": np.random.default_rng(7).poisson(900, n)})
    found = order_column(frame)
    assert found is not None and found["column"] == "birth_date"


# ---------------------------------------------------------------------------
# 4. A REFUSED CANDIDATE DOES NOT VETO THE FRAME.
# ---------------------------------------------------------------------------
def test_a_second_date_column_still_wins_the_axis():
    """Both a birthday and a real match date. Refusing the first must not cost
    the analysis the second."""
    frame = _dyads(players=120, referees=8)
    days = pd.date_range("2010-01-01", periods=len(frame), freq="D")
    frame["matchDate"] = days.astype(str)
    found = order_column(frame)
    assert found is not None and found["column"] == "matchDate"


def test_two_credible_candidates_are_declared_rather_than_picked_silently():
    frame = _daily_price_series(n=300)
    frame["settled_on"] = (pd.to_datetime(frame["date"]) + pd.Timedelta(days=2)).astype(str)
    notes: list[str] = []
    found = order_column(frame, notes=notes)
    assert found is not None
    said = " ".join(notes)
    assert "outranked" in said and "settled_on" in said
