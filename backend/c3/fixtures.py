"""Two domains sharing no vocabulary, neither spent. Greps run before use:
kelp/frond/holdfast/stipe and espalier/cordon/rootstock/scion are 0 hits in
ledgers/, app/, tests/, scripts/.

Each ask carries a DISTRACTOR numeric field the requirement does not name.
Three variants per domain put the same requirement sentence in the HEAD, the
MIDDLE and the TAIL of the same surrounding prose.
"""

KELP = dict(
    name="kelp",
    measured="frond_kg",
    distractor="stipe_len_cm",
    field="holdfast_score",
    req="Leave out every cut whose holdfast_score is below 4.",
    subject="Total the frond_kg landed for each bed on the autumn cuts, "
            "and put the stipe_len_cm mean beside it so the two can be read "
            "together.",
    filler=[
        "Work from the cutter sheets the crews hand in at the end of each "
        "run, not from the tally book, because the tally book is rewritten "
        "at the end of the month and we have been caught out by that before.",
        "Keep the ordering stable between runs so that the sheet can be "
        "diffed against the one we sent out last time without the whole "
        "thing lighting up as changed.",
        "Send it over as a table when you have it, and thanks again for "
        "turning this round so quickly for us.",
    ],
    follow_up="Now break that down by crew as well.",
)

ESPALIER = dict(
    name="espalier",
    measured="scion_yield_g",
    distractor="cordon_len_cm",
    field="rootstock_vigour",
    req="Drop any tree whose rootstock_vigour is under 3.",
    subject="Give me the mean scion_yield_g for each wall aspect across the "
            "summer pickings, with the cordon_len_cm average alongside it so "
            "we can see both at once.",
    filler=[
        "Take the numbers from the picking cards the pickers fill in at the "
        "wall, rather than from the orchard ledger, since the ledger is only "
        "written up once a season and it has been wrong twice now.",
        "Hold the row order steady between runs so the sheet can be compared "
        "with the one from the previous season without every line appearing "
        "to have moved.",
        "Let me have it as a table whenever it is ready, and thank you again "
        "for fitting this in at such short notice.",
    ],
    follow_up="Now split that by picker as well.",
)

DOMAINS = (KELP, ESPALIER)


def ask(d: dict, where: str) -> str:
    """The same sentences, the requirement in a different place."""
    s, f, r = d["subject"], list(d["filler"]), d["req"]
    if where == "head":
        parts = [r, s, f[0], f[1], f[2]]
    elif where == "middle":
        parts = [s, f[0], r, f[1], f[2]]
    elif where == "tail":
        parts = [s, f[0], f[1], f[2], r]
    else:
        raise ValueError(where)
    return " ".join(parts)
