# BUILD_GATE3 evidence

Measurement code behind `ledgers/BUILD_GATE3.md` (Standing Order 4).

    g3_corpus.py   the partial-report census: 45 units, 37 blocking,
                   18 blocked on nothing but a bare year
    g3_derive.py   the same-span collision -- characters 1016-1020 of
                   dab-batch-1681 carry BOTH a grounded numeric `2023`
                   and an ungrounded temporal `2023`
    g3_double.py   the double judge: 253 runs, 506 gate judgements,
                   64,982 field-level comparisons
    g3_attr.py     attribution -- which runs move safe/certifiable, by name
    g3_five.py     the five runs that newly certify
    g3_show.py     renders one run's verdicts for reading
    g3_manifest.json  md5 of all 288 evidence/findings pairs; 0 drifted

The corpus was PINNED by that manifest because two other Architects were
writing to the tree throughout.
