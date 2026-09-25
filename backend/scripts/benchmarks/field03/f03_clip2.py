from app.engines.objective import _elide, CONTINUITY_CHARS
ASK = ("Please work from car_log.csv, the depot export. It covers the whole tramway, "      # ~78
       "including the two heritage cars we only run at weekends, so a handful of rows "     # ~157
       "carry odd values and the mileage column is blank for those two. "                   # ~220
       "One thing matters more than the rest: exclude every car whose brake_block_mm "       # ~299
       "is below 8. "                                                                       # ~311
       "The depot office also keeps a paper book, which the foreman updates by hand, and "
       "the numbering changed in March when the weekend cars were renumbered, so the older "
       "rows use the previous scheme; the office has been meaning to reconcile the two for "
       "a while now but nobody has had the time, and it does not affect the mileage column. "
       "Please give me the result as a table when you have it, and thanks again for turning "
       "this round so quickly for us.")
print("ask length:", len(ASK), " CONTINUITY_CHARS:", CONTINUITY_CHARS)
out = _elide(ASK)
print("\nELIDED (%d chars):\n%s" % (len(out), out))
print("\nconstraint 'brake_block_mm' survives:", "brake_block_mm" in out)
print("constraint sentence survives:", "exclude every car whose brake_block_mm is below 8" in out)
print("\nHEAD kept:", repr(out[:60]), "...")
print("TAIL kept:", repr(out[-60:]))
