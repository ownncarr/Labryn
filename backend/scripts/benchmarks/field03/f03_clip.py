from app.engines.objective import _elide, continuity_context, CONTINUITY_CHARS
TAIL = ("Please work from car_log.csv, which the depot office exports every Monday and which "
        "covers the whole tramway including the two heritage cars that we only run at weekends, "
        "so a few rows have odd values in them and the mileage column is sometimes blank for "
        "those. The depot foreman also asked me to mention that the numbering changed in March. "
        "One thing matters more than the rest: exclude every car whose brake_block_mm is below 8.")
MIDDLE = ("Please work from car_log.csv, which the depot office exports every Monday. "
          "One thing matters more than the rest: exclude every car whose brake_block_mm is below 8. "
          "The depot office also keeps a paper book but it is not worth reading and the heritage "
          "cars are logged there too, which is why the mileage column is sometimes blank and the "
          "numbering changed in March when the two weekend cars were renumbered. "
          "Please give me the result as a table, and thanks again for turning this round quickly.")
for name, ask in (("CONSTRAINT AT THE TAIL", TAIL), ("CONSTRAINT IN THE MIDDLE", MIDDLE)):
    print("="*74); print(name, f"({len(ask)} chars)")
    out = _elide(ask)
    print("ELIDED ->", repr(out))
    print("keeps 'brake_block_mm is below 8':", "brake_block_mm is below 8" in out)
