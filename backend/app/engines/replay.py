"""Re-run the procedure the model wrote, from the originals, and compare bytes.

THE PROBLEM THIS EXISTS FOR, measured. DABstep 2725 spent 18 steps entirely in
`run_python` and grounded nothing. The work it needed — match fee rules to
transactions, where a rule's `card_scheme` is a list meaning "any of these" and
a null means "anything at all" — is not an equi-join, and no composition of the
harness-executed ops can express it. Tasks 1305 and 1464 answered only by
writing a CSV inside a script and reading it back through a grounded tool, which
is laundering and is now refused. Closing that hole without opening this one
would make a whole class of question permanently unanswerable.

WHAT A REPLAY ACTUALLY ESTABLISHES, stated precisely, because overclaiming here
would be worse than the hole:

    it does     prove the figure follows from the ORIGINAL data under the
                procedure that was recorded, deterministically, with no hidden
                state and no dependence on an intermediate the model made
                earlier and might have fabricated.

                "follows from the ORIGINAL data" is load-bearing and is a
                SECOND question, asked by removing the data (see `Verdict`): a
                script whose numbers are literals reproduces perfectly and reads
                nothing, and for a while that was enough to be admitted.

    it does NOT prove the procedure is the right one. Nothing can. That is an
                analytic judgement, and the honest response to it is to SHOW the
                procedure rather than to pretend it was verified.

So a replayed figure is grounded at its own tier and carries its script, and the
answer that cites it says where it came from. That is the position most real
analysis occupies: the arithmetic is checked, the choice of analysis is the
analyst's and is on the record.

WHY IT REPLAYS FROM THE ORIGINALS AND NOT IN PLACE. Re-running a script in the
live workspace would find every file the run has already made, so a script that
reads a fabricated intermediate would reproduce perfectly and prove nothing. The
shadow workspace holds ONLY what the user supplied, which makes the replay a
real test: a script that depends on the model's earlier output fails it, and
failing is the correct answer for that script.
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

#: Where a replay runs. A sibling of the real project so the sandbox's own
#: containment rules apply unchanged, and unmistakable in a directory listing.
SHADOW_SUFFIX = "__replay"


def digest(path: Path) -> Optional[str]:
    """Content hash, or None if there is nothing to hash.

    None is not a hash and must never compare equal to one: a missing file on
    both sides means the replay produced nothing, which is a failure, not a
    match. Every caller here tests for None before comparing.
    """
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def _write_perturbed(src: Path, dst: Path) -> None:
    """Copy `src` to `dst` with its VALUES changed and its shape intact.

    The alteration has to keep the file parseable — a corrupted CSV makes every
    procedure crash, and a crash is read as dependence, which is the failure
    this replaces. So: every digit is mapped to a different digit, which changes
    every number and every date while leaving delimiters, quoting, headers, JSON
    syntax and column counts exactly where they were.

    A binary or unreadable file is copied unchanged. Refusing to perturb it is
    the safe direction: the procedure then sees identical bytes from that file
    and can only be called independent if it ignored every OTHER input too.
    """
    try:
        text = src.read_text(encoding="utf-8")
    except Exception:
        shutil.copy2(src, dst)
        return
    shifted = text.translate(_DIGIT_SHIFT)
    try:
        dst.write_text(shifted, encoding="utf-8")
    except Exception:  # pragma: no cover - unwritable shadow
        shutil.copy2(src, dst)


#: d -> (d+5) mod 10. Not +1: consecutive ids and dates would stay consecutive,
#: and a procedure that only reads ORDER would be unchanged by the alteration
#: and called independent when it is not.
_DIGIT_SHIFT = str.maketrans("0123456789", "5678901234")


@dataclass
class Procedure:
    """The script that made a file, and what it was allowed to read.

    `inputs` is recorded but not enforced here — the shadow workspace enforces
    it physically by containing nothing else, which cannot be got around by a
    script that reads a path it never declared.
    """

    code: str
    step: int
    inputs: tuple[str, ...] = ()


@dataclass
class Verdict:
    """What a replay established, and the procedure it establishes it about.

    TWO QUESTIONS, not one, because reproduction alone answers the wrong half.

        `reproduced` — re-running the recorded procedure over the originals
                       gives the same bytes. This is about DETERMINISM.
        `derived`    — taking the user's files away CHANGES the result. This is
                       about whether the data took part at all.

    A script that types its numbers out as literals reproduces perfectly and
    derives from nothing: `pd.DataFrame({'merchant': list('ABCD'),
    'invented': [1.0, 999.0, 3.0, 4.0]}).to_csv(...)` passes a determinism test
    every time. MEASURED end to end: that file was admitted as a replayed
    derivation, a `transform_data` aggregate over it banked a ranking, and
    "Merchant B has the highest invented fee" came back GROUNDED off a CSV the
    model invented in one step. Reproduction was never evidence about the data;
    it was evidence about the interpreter.

    Both are kept rather than collapsed into one flag: "the arithmetic is
    deterministic but the data never entered it" is a different and more useful
    thing to tell a reader than a bare refusal, and the module's stated claim
    ("the figure follows from the ORIGINAL data") is exactly the conjunction.
    """

    reproduced: bool
    detail: str
    code: str = ""
    step: int = 0
    #: Does the output depend on the user's files? True, False, or None for
    #: "could not be determined" — a sandbox refusal during the second re-run is
    #: not evidence that the data took part. Defaults True because every failure
    #: path below fails before the question is asked, and a verdict that is
    #: already `reproduced=False` must not claim to have measured it.
    derived: Optional[bool] = True
    #: Cells that did NOT move under perturbed inputs, inside a column that
    #: DID. Empty when the question was not asked, or when nothing stood still.
    #:
    #: WHY WHOLE-FILE DEPENDENCE IS NOT ENOUGH. `derived` is one bit about a
    #: whole file, and a comparison table is not one thing: it is a column of
    #: figures the run computed beside a column of figures the paper claimed.
    #: A script that computes four rows from the data and TYPES the other four
    #: as literals changes under perturbation -- the computed four move -- so it
    #: passes as derived, and the typed four are then reported with the same
    #: standing as the measured ones.
    #:
    #: MEASURED on Raschka 2018: the run fetched iris, genuinely recomputed the
    #: holdout accuracies (0.95 -> 0.9576), the bootstrap probability (0.632 ->
    #: 0.6321) and the McNemar figure (0.996 -> 0.997, correctly flagged as a
    #: mismatch with the paper's own text) -- and in the same CSV wrote four
    #: rows from a table the paper CITES from Hawkins 2003, whose data it never
    #: had, with the paper's own values in the "labrynn_value" column and
    #: "Match" beside them. Nothing was wrong with the replay. The file
    #: reproduced and did depend on the data. Nobody could see which four
    #: figures had never been computed.
    #:
    #: NAMED, NOT REFUSED, and the distinction is the whole point: in a
    #: comparison table a `paper_value` column is SUPPOSED to be invariant, and
    #: so are units and labels. Invariance is not a defect, it is a fact, and
    #: the defect was that the fact was invisible.
    invariant_cells: list[str] = field(default_factory=list)
    value_dependencies: dict[str, Optional[bool]] = field(default_factory=dict)

    @property
    def admissible(self) -> bool:
        """May a figure read out of this file be cited? Both questions, one answer.

        `derived is True` and not merely truthy: None means the question could
        not be put, and "we could not tell whether the data took part" must not
        read as "it did".
        """
        return self.reproduced and self.derived is True

    def as_meta(self) -> dict[str, Any]:
        """What travels with the evidence, so a reader sees the procedure."""
        return {
            "replayed": self.reproduced,
            "derivedFromInputs": self.derived,
            "producedAtStep": self.step,
            "procedure": self.code[:4000],
            "detail": self.detail,
            "notDerivedCells": list(self.invariant_cells),
            "valueDependencies": dict(self.value_dependencies),
        }


@dataclass
class Replayer:
    """Per-run record of what the model authored and whether it reproduces.

    One instance per run. Holds no global state: two runs replaying at once
    must not see each other's shadows, which is why the shadow directory is
    keyed by project.
    """

    project_id: str
    #: Files present before the run took a step — the user's own uploads. The
    #: replay seeds from exactly these.
    originals: dict[str, str] = field(default_factory=dict)
    #: resolved output path -> the procedure that produced it.
    procedures: dict[str, Procedure] = field(default_factory=dict)
    #: resolved output path -> verdict, so a file is replayed once per run and
    #: not once per read.
    verdicts: dict[str, Verdict] = field(default_factory=dict)
    #: ONE REPLAY AT A TIME. `_seed_shadow` builds a directory whose name is
    #: fixed per project and deletes whatever is already there, because a
    #: leftover from a previous replay is the contamination this detects. That
    #: is right for one replay and destructive for two: parallel delegation put
    #: two subagents through `verify` at once, and the second's rmtree took the
    #: first's seeded originals out from under a script that was mid-run. The
    #: loser reports `reproduced=False` -- a file that replays perfectly refused
    #: as unreproducible, which is the confidently-wrong direction.
    #: ponytail: one lock for all replays. Per-thread shadow roots would let
    #: them overlap, at the cost of teaching `cleanup` every name in use.
    _lock: Any = field(
        default_factory=threading.RLock, repr=False, compare=False)

    # ------------------------------------------------------------------
    def remember_originals(self, root: Path) -> None:
        """Record the user's files before the run can add to them."""
        self.originals = {}
        try:
            for p in root.rglob("*"):
                if p.is_file():
                    rel = str(p.relative_to(root))
                    self.originals[rel] = digest(p) or ""
        except Exception:  # pragma: no cover - unreadable workspace
            logger.debug("could not record originals", exc_info=True)

    def remember_procedure(self, paths: list[str], code: str, step: int) -> None:
        """Attribute newly written files to the script that just ran.

        A script that writes several files gets the same procedure recorded
        against each, which is correct: replaying it reproduces all of them, and
        each is verified by the same run.

        CALLED FOR EVERY WRITE, including the ones with no script — `code=""`
        for a `write_file`. It is tempting to skip those ("re-running a literal
        verifies nothing", which is true), and skipping them is a laundering
        route: a path that earned `reproduced=True` from an honest script kept
        that verdict when the model later overwrote the file by hand, because
        nothing told the replayer the file had changed. The pass below is what
        drops it. An empty procedure is refused in `verify`, not here.
        """
        for path in paths:
            self.procedures[path] = Procedure(code=code, step=step)
            # A rewritten file is a different file. Dropping the old verdict
            # stops a second script inheriting the first one's pass.
            self.verdicts.pop(path, None)

    # ------------------------------------------------------------------
    def verify(self, path: str, invoke: Any) -> Verdict:
        """Serialise replays; see `_lock`. The work is in `_verify`."""
        with self._lock:
            return self._verify(path, invoke)

    def _verify(self, path: str, invoke: Any) -> Verdict:
        """Re-run the recorded procedure from the originals; compare the bytes.

        `invoke` is the caller's sandbox entry point, passed in rather than
        imported, so this module can be tested without a sandbox and so the
        replay uses exactly the execution path the original run used. A replay
        that ran the code differently would prove something about a procedure
        nobody executed.
        """
        cached = self.verdicts.get(path)
        if cached is not None:
            return cached

        procedure = self.procedures.get(path)
        if procedure is None:
            return self._record(path, Verdict(
                False, "no recorded procedure produced this file"))
        if not procedure.code.strip():
            # ATTRIBUTED, BUT TO NO PROCEDURE. `write_file` puts bytes the model
            # typed straight onto disk; re-running a literal verifies nothing.
            # The write is still recorded (with an empty procedure) so that a
            # rewrite DROPS whatever verdict the previous occupant of this path
            # had earned — without that, a script that legitimately replayed
            # could be overwritten by hand and the old pass inherited.
            return self._record(path, Verdict(
                False,
                "these bytes were written directly by the model, not produced by a "
                "procedure that can be re-run",
                procedure.code, procedure.step))

        target = Path(path)
        want = digest(target)
        if want is None:
            return self._record(path, Verdict(
                False, "the file it should have produced is unreadable",
                procedure.code, procedure.step))

        try:
            shadow_id, shadow_root = self._seed_shadow(target)
        except Exception as exc:  # pragma: no cover - filesystem refusal
            logger.debug("shadow seed failed", exc_info=True)
            return self._record(path, Verdict(
                False, f"the replay workspace could not be prepared: {exc}",
                procedure.code, procedure.step))

        try:
            result = invoke(procedure.code, shadow_id)
        except Exception as exc:
            return self._record(path, Verdict(
                False, f"the procedure raised when re-run: {exc}",
                procedure.code, procedure.step))
        finally:
            pass

        if not (result or {}).get("success"):
            stderr = str((result or {}).get("stderr") or "").strip()
            # THE COMMON AND CORRECT FAILURE: the script read an intermediate
            # the model made earlier, which the shadow does not contain. Named
            # explicitly, because "it crashed" and "it depended on something
            # unverified" are different facts and only the second is a finding
            # about the analysis.
            return self._record(path, Verdict(
                False,
                "re-running the procedure over only the original files failed, so "
                "its result depends on something this run produced rather than on "
                f"the data: {stderr[:300]}",
                procedure.code, procedure.step))

        produced = shadow_root / self._relative(target)
        got = digest(produced)
        if got is None:
            return self._record(path, Verdict(
                False, "the re-run produced no such file",
                procedure.code, procedure.step))
        if got != want:
            return self._record(path, Verdict(
                False,
                "the procedure produced different bytes when re-run, so its output "
                "is not determined by the data alone",
                procedure.code, procedure.step))
        # DID THE DATA TAKE PART? Asked by taking it away.
        #
        # The shadow above holds the user's files, so a script that reads none
        # of them reproduces just as perfectly as one that reads all of them —
        # determinism cannot tell a derivation from a fabrication. Running the
        # SAME procedure over an EMPTY workspace separates them physically: an
        # honest script fails (no such file) or produces something else; a
        # script whose figures are literals produces the identical bytes.
        #
        # Costs one more sandbox execution, only for a model-authored file that
        # already passed the first replay, and `verdicts` caches it per file per
        # version — so once, not once per read.
        # THREE ANSWERS, and `not same` would flatten them to two. `None` means
        # the second re-run could not be performed at all, and reading that as
        # "the data took part" admits a fabrication on a sandbox hiccup — after
        # the first replay has already passed, so nothing downstream looks twice.
        # Cleared first: this is instance state carrying the ANSWER TO THIS
        # QUESTION, and a leftover from the previous file would name cells of
        # one output on the verdict of another.
        self._last_invariant: list[str] = []
        self._last_uncomputed: list[str] = []
        self._last_value_dependencies: dict[str, Optional[bool]] = {}
        same = self._same_without_inputs(procedure, target, want, invoke)
        if same is True:
            return self._record(path, Verdict(
                True,
                "the procedure produces this file byte for byte even when the "
                "user's data is CHANGED, so its contents are asserted by the "
                "script rather than derived from the data",
                procedure.code, procedure.step, derived=False))
        if same is None:
            return self._record(path, Verdict(
                True,
                "the procedure reproduces, but whether its result depends on the "
                "user's data could not be determined — the second re-run could "
                "not be performed, and an unasked question is not a pass",
                procedure.code, procedure.step, derived=None))
        # THE FILE DEPENDS ON THE DATA. That is `derived=True` and it is the
        # right answer about the FILE -- and a comparison table is not one
        # thing. Any cell that stood still while its own column moved is named
        # on the verdict: see `invariant_cells` for the measured case where four
        # figures copied out of a paper the run had no data for sat in the
        # "labrynn_value" column, marked Match, behind a sound replay.
        #
        # Still `derived=True`, deliberately. The file IS a derivation and
        # refusing it would throw away the figures that were genuinely computed
        # beside the ones that were not. What was missing was never the refusal;
        # it was that nobody could tell which was which.
        invariant = list(getattr(self, "_last_invariant", []) or [])
        uncomputed = list(getattr(self, "_last_uncomputed", []) or [])
        detail = ("re-run from the original files in a clean workspace and produced the "
                  "same bytes, and produced different bytes when the data was changed")
        if invariant:
            detail += (
                ". SOME VALUES HAVE UNRESOLVED DEPENDENCE: "
                + "; ".join(invariant)
                + " stayed identical when input values were changed. That does "
                "not establish whether each was computed or typed; a count can "
                "legitimately stay fixed under value-only changes. Each needs "
                "a more discriminating check before it is treated as derived"
            )
        if uncomputed:
            from app.engines import selfcontradiction as _sc

            detail += "." + _sc.verdict_note(uncomputed).strip()
        return self._record(path, Verdict(
            True, detail, procedure.code, procedure.step,
            invariant_cells=invariant + uncomputed,
            value_dependencies=dict(self._last_value_dependencies)))

    def _same_without_inputs(
        self, procedure: Procedure, target: Path, want: str, invoke: Any
    ) -> Optional[bool]:
        """Does the procedure produce these exact bytes when the DATA CHANGES?

        THE INPUTS ARE CHANGED, NOT REMOVED, and that is the whole correction.
        Removing them asks "does this run without data", which any script with a
        read in it answers by crashing — so one decoy `pd.read_csv` of the
        user's file was enough to look input-dependent while the output stayed a
        row of literals. MEASURED: a fabrication carrying a single unused read
        was admitted as a replayed derivation.

        Changing them asks the question that actually matters: if the answer is
        the same when the data is different, the answer does not come from the
        data. A decoy read now reproduces byte for byte against altered inputs
        and is refused; a script that computes anything from them cannot.

        Any failure still answers "no" — independence was not DEMONSTRATED, and
        a replay that could not run demonstrates nothing. A script that crashes
        on perturbed data is reading it closely enough for that to be evidence
        of dependence rather than against it.
        """
        try:
            shadow_id, shadow_root = self._seed_shadow(target, perturb=True)
            result = invoke(procedure.code, shadow_id)
        except Exception:
            # COULD NOT TELL, which is not "the data took part". Returning False
            # here spelled ADMIT: a sandbox refusal or an rmtree race during the
            # second re-run made a literal-only fabrication admissible, and by
            # then the first replay had already passed. Three states, as this
            # codebase does everywhere else it cannot check something.
            logger.debug("independence re-run failed", exc_info=True)
            return None
        if not (result or {}).get("success"):
            # A crash on perturbed data is evidence the script reads it closely,
            # so this one IS an answer: not independent.
            return False
        produced = shadow_root / self._relative(target)
        got = digest(produced)
        if got is None:
            return None
        if got != want:
            # The file DID move, so it depends on the data -- and this is the
            # one moment both versions exist on disk together, which is the
            # only moment the finer question can be asked. See
            # `invariant_cells`: a whole-file "yes" says nothing about a column
            # that is computed for some rows and typed for others.
            self._last_invariant = self.invariant_cells(target, produced)
            self._last_value_dependencies = self.value_dependencies(target, produced)
            # AND WHETHER THE VERDICT WAS COMPUTED AT ALL. `invariant_cells`
            # skips a WHOLLY constant column, correctly -- a `paper_value`
            # transcribed from the paper is supposed to stand still. But a
            # wholly constant column of VERDICTS is not a label, it is a claim
            # about every row made once, and a verdict derived from two moving
            # values cannot itself stand still. Measured: a `match` column
            # holding the literal "EXACT MATCH" on all eight rows.
            self._last_uncomputed = self._uncomputed_verdicts(target, produced)
        return got == want

    @staticmethod
    def value_dependencies(real: Path, perturbed: Path) -> dict[str, Optional[bool]]:
        from app.engines import reproduce

        original = reproduce.values_from(str(real))
        altered = reproduce.values_from(str(perturbed))
        if not original:
            return {}
        return {
            claim_id: (
                None if claim_id not in altered or value is None
                or altered[claim_id] is None
                else value != altered[claim_id]
            )
            for claim_id, value in original.items()
        }

    # ------------------------------------------------------------------
    #: Cells named at most. A file of 200 constant cells is one fact, not 200,
    #: and the sentence has to stay readable.
    MAX_INVARIANT_NAMED = 12

    @staticmethod
    def invariant_cells(real: Path, perturbed: Path) -> list[str]:
        """Cells that did NOT move when every input was perturbed, inside a
        column that DID. Values the data cannot have decided.

        Both files are already on disk when this runs -- the real output, and
        the output of the same script over altered inputs -- and the existing
        check only asked whether their digests differed. This asks WHERE.

        A COLUMN THAT IS WHOLLY CONSTANT IS NOT REPORTED, and that exclusion is
        the whole design. In a reproduction table a `paper_value` column is
        SUPPOSED to be invariant, and so are `claim`, `unit` and every label:
        naming those would bury the signal in exactly the rows that are
        correct. What cannot be innocent is a column that moves for some rows
        and not others -- a figure computed for four rows and TYPED for four
        more, in the column a reader takes to be Labrynn's own measurement.

        MEASURED on Raschka 2018. The run fetched iris and genuinely recomputed
        the holdout accuracies (0.95 -> 0.9576), the bootstrap probability
        (0.632 -> 0.6321) and a McNemar figure (0.996 -> 0.997, correctly
        flagged as disagreeing with the paper's own text). In the same CSV it
        wrote four rows from a table the paper CITES from Hawkins 2003 -- whose
        data it never had -- putting the paper's own values in the
        `labrynn_value` column with "Match" beside them. The replay was sound:
        the file reproduced AND depended on the data, because the four real
        computations moved. `derived` is one bit about a whole file, and a
        comparison table is not one thing.

        Requires the same shape. A perturbation that changes the row count
        means the rows no longer correspond, and comparing position 4 with
        position 4 across two different groupings would name computed values as
        literals -- accusing a real measurement, which is worse than silence.

        Never raises: this runs inside a provenance decision, and a malformed
        CSV must not refuse a file that replayed.
        """
        import csv as _csv

        try:
            if real.suffix.lower() not in (".csv", ".tsv"):
                return []
            delim = "\t" if real.suffix.lower() == ".tsv" else ","
            with open(real, newline="", encoding="utf-8", errors="replace") as fh:
                a = list(_csv.reader(fh, delimiter=delim))
            with open(perturbed, newline="", encoding="utf-8", errors="replace") as fh:
                b = list(_csv.reader(fh, delimiter=delim))
        except Exception:  # pragma: no cover - unreadable output
            logger.debug("could not compare outputs cell by cell", exc_info=True)
            return []

        if len(a) < 2 or len(a) != len(b):
            return []
        header = [h.strip() for h in a[0]]
        if not header or header != [h.strip() for h in b[0]]:
            return []

        out: list[str] = []
        for col, name in enumerate(header):
            pairs = [
                (r_a[col], r_b[col])
                for r_a, r_b in zip(a[1:], b[1:])
                if col < len(r_a) and col < len(r_b)
            ]
            if len(pairs) < 2:
                continue
            same = [i for i, (x, y) in enumerate(pairs) if x == y]
            if not same or len(same) == len(pairs):
                # Nothing stood still, or EVERYTHING did -- a label column.
                continue
            label = name or f"column {col + 1}"
            for i in same:
                # Named by the row's first cell where there is one, because
                # "row 7" means nothing to a reader of the table.
                key = (a[1 + i][0] or f"row {i + 1}") if a[1 + i] else f"row {i + 1}"
                out.append(f"{label}={pairs[i][0]!r} (row {key!r})")
                if len(out) >= Replayer.MAX_INVARIANT_NAMED:
                    return out
        return out

    @staticmethod
    def _uncomputed_verdicts(real: Path, perturbed: Path) -> list[str]:
        """Verdict columns that stood still while the values moved.

        Delegates the question of "what IS a verdict column" to
        `selfcontradiction`, which already owns that vocabulary for the
        single-table check. A second copy of it here would drift the first time
        either is tuned.
        """
        import csv as _csv

        from app.engines import selfcontradiction as _sc

        try:
            if real.suffix.lower() not in (".csv", ".tsv"):
                return []
            delim = "\t" if real.suffix.lower() == ".tsv" else ","
            with open(real, newline="", encoding="utf-8", errors="replace") as fh:
                a = list(_csv.DictReader(fh, delimiter=delim))
            with open(perturbed, newline="", encoding="utf-8", errors="replace") as fh:
                b = list(_csv.DictReader(fh, delimiter=delim))
        except Exception:  # pragma: no cover - unreadable output
            logger.debug("could not compare verdict columns", exc_info=True)
            return []
        return _sc.uncomputed_verdicts(a, b)

    def _record(self, path: str, verdict: Verdict) -> Verdict:
        self.verdicts[path] = verdict
        return verdict

    def _project_root(self) -> Path:
        from app.engines import workspace_tools as wt

        return wt.resolve_in_project(self.project_id, ".")

    def _relative(self, target: Path) -> str:
        try:
            return str(target.resolve().relative_to(self._project_root().resolve()))
        except Exception:
            return target.name

    #: Where the acquisition layer records what it downloaded. A file listed
    #: here arrived through `fetch_source` / `fetch_api` / `open_page`, which
    #: means its URL, size, sha256 and licence are on the record.
    PROVENANCE_FILE = "data/.provenance.json"

    def seeded_files(self) -> dict[str, str]:
        """Every file a replay may seed: the user's own, plus ACQUISITIONS.

        WHY ACQUISITIONS COUNT. `originals` is a snapshot taken before the run's
        first step, which is the right definition of "the user's own files" and
        the wrong definition of "data this run did not invent". A paper
        reproduction has no dataset at step 0 by construction: the agent reads
        the paper, works out which dataset the authors used, and fetches it —
        and that file then arrives at step 9 with a URL, a size, a sha256 and a
        licence recorded against it, which is a STRONGER provenance record than
        an uploaded file has, since nobody hashes an upload.

        Left out of the seed, it was treated as something the run made up. So
        every statistic derived from it failed to replay — the shadow workspace
        did not contain the input the script reads — and a reproduction is
        ENTIRELY derivation: source data in, the paper's method applied,
        statistics out. Measured on Gorman et al. 2014: the dataset was fetched
        correctly and grounded, and then `recomputed_stats.csv`,
        `recomputed_summary.csv` and `recomputed_table.csv` were each refused
        as model-authored, three times over, because the one file they all read
        was missing from the replay. The run ended with nothing established.

        READ FROM THE RECORD, not from a list maintained beside it. The
        acquisition layer already writes every download to `PROVENANCE_FILE`;
        enumerating the four acquisition tools here instead would be a second
        list, and the copy that drifts the first time a fifth door is added.

        The user's own files win a collision: an upload is the more direct claim
        on "this is the user's", and a re-download to the same name should not
        silently replace it in the seed.
        """
        seeded = dict(self.originals)
        try:
            import json

            record = self._project_root() / self.PROVENANCE_FILE
            if not record.is_file():
                return seeded
            entries = json.loads(record.read_text(encoding="utf-8")) or {}
        except Exception:  # pragma: no cover - unreadable or malformed record
            logger.debug("could not read the acquisition record", exc_info=True)
            return seeded

        # ONE SPELLING FOR THE COMPARISON. `remember_originals` keys off
        # `str(Path.relative_to(root))`, which on Windows is "data\\d.csv",
        # and the key built below is "data/d.csv". Compared raw they never
        # match, so an upload and a same-named download both entered the dict
        # and both copied to the same destination -- the download landing last
        # and silently replacing the user's own file in the seed, which is the
        # one thing this function must not do. Caught by
        # `test_an_upload_still_wins_its_own_name`.
        def _key(rel: str) -> str:
            return rel.replace(chr(92), "/").lstrip("./").lower()

        taken = {_key(rel) for rel in seeded}
        root = self._project_root()
        for name in entries:
            # The record is keyed by file name within `data/`.
            rel = f"data/{name}"
            if _key(rel) in taken:
                continue
            src = root / rel
            if src.is_file():
                seeded[rel] = digest(src) or ""
                taken.add(_key(rel))
        return seeded

    def _seed_shadow(
        self, target: Path, perturb: bool = False
    ) -> tuple[str, Path]:
        """A workspace holding ONLY the user's files. Rebuilt every replay.

        Rebuilt rather than reused because a leftover from a previous replay is
        exactly the contamination this is designed to detect.

        `perturb=True` seeds ALTERED copies instead — same names, same shape,
        different values — which is how the independence question is asked.
        Seeding nothing was the first attempt and it asked the wrong question:
        a script with any read in it crashes on an empty workspace, which reads
        as dependence, so a single decoy `read_csv` beside a row of literals was
        admitted. The files have to be present and WRONG.
        """
        root = self._project_root()
        shadow_id = f"{self.project_id}{SHADOW_SUFFIX}"
        shadow_root = root.parent / shadow_id
        if shadow_root.exists():
            shutil.rmtree(shadow_root, ignore_errors=True)
        shadow_root.mkdir(parents=True, exist_ok=True)
        (shadow_root / self._relative(target)).parent.mkdir(parents=True, exist_ok=True)
        for rel in self.seeded_files():
            src = root / rel
            if not src.is_file():
                continue
            dst = shadow_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if perturb:
                _write_perturbed(src, dst)
            else:
                shutil.copy2(src, dst)
        return shadow_id, shadow_root

    def cleanup(self) -> None:
        """Remove the shadow. Never raises: this runs on the way out."""
        try:
            root = self._project_root()
            shutil.rmtree(root.parent / f"{self.project_id}{SHADOW_SUFFIX}",
                          ignore_errors=True)
        except Exception:  # pragma: no cover - nothing to clean
            pass


# ======================================================================
# WHAT CHANGED, AND WHETHER THE CONCLUSION STILL HOLDS
# ======================================================================
# THE MEASURED GAP. A replay carries the PROCEDURE and drops the FINDING.
# Reproduced twice, on two unrelated domains:
#
#   quarter 1 : "the channel with the highest total acquisition cost is
#                paid_search ($8,890.38)"
#   quarter 2 : same pipeline, next export, 2/2 steps, 0.08s, ZERO model calls,
#               three correct new figures -- and paid_search is now the
#               CHEAPEST of the three. Nothing in the record says so.
#
# The pipeline holds an `output_spec`/`outputValue` pair that looks like the
# slot for this and is not: `output_spec` belongs to STANDING SIGNALS, is
# supplied only by `signals.refresh`, and names ONE KEY of ONE STEP. Even fully
# wired it would have carried `8890.38` and still not carried "paid_search is
# the largest", which is the sentence that inverted. The gap is not a dropped
# value; it is a missing KIND of value.
#
# THE ONE DISTINCTION THIS MAKES, and it is the whole design:
#
#   a figure that MOVED     630,900 -> 120,500 is DATA CHANGING. Expected.
#                           Not a defect. Reporting it loudly is how a diff
#                           gets muted and then deleted.
#   a conclusion INVERTED   north outranked south and now south outranks
#                           north. The FINDING changed.
#
# and it is drawn WITHOUT KNOWING WHAT THE QUESTION WAS, because nothing in a
# saved pipeline records the question. The trick is that the distinction is
# carried by the TYPE OF THE FACT rather than by any understanding of it:
#
#   a MAGNITUDE fact (a number)  changing is `moved`
#   an ORDINAL fact (a string: an argmax, a ranking, a sign, a boolean)
#                                changing is `inverted`
#
# Ordinal facts are what a superlative, a comparison or a direction is made of,
# so a finding phrased over them cannot change without one of them changing.
# Deriving them needs no model, no question and no configuration -- only the
# step's own output -- which is why a replay still costs zero LLM calls.
#
# WHAT IS DELIBERATELY NOT AN ORDINAL FACT: a bare string. Paths, hashes, ids
# and timestamps change on every run, and admitting them would fire `inverted`
# on every replay in the system inside a week. LOOP.md's Gate 1 states the
# consequence: a guard that cries wolf is deleted by the next person it annoys.
# The price is named in BUILD_REPLAY.md Part 5 and is real.
#
# AND WHEN THERE IS NOTHING ORDINAL, THE ANSWER IS `unknown`. Not `unchanged`,
# which would be a lie, and not `moved`, which answers a different question. A
# replay that cannot tell whether the conclusion held says so.

#: Rows beyond this get argmax/argmin/sign facts but no per-label values and no
#: ranking. A ranking flip at position 340 of 400 is not the finding, and
#: carrying 400 labels into every stored run record is a payload problem.
MAX_LABELS = 20

#: Ceiling on facts per step, so a wide output cannot bloat the run row.
MAX_FACTS = 80

#: Where a table hides. A capability returns its rows under one of these, or IS
#: the list. The same convention `_result_preview` writes and `_extract_output`
#: reads -- not a new one.
_ROW_KEYS = ("result", "rows", "records", "data", "preview")

#: THE ENVELOPE, as opposed to the measurement. Every capability wraps its
#: result in accounting -- how many rows went in, whether the write landed, how
#: long it took -- and none of it is a finding. This is Labrynn's OWN vocabulary,
#: checkable against the capabilities that emit it, not a guess about any
#: dataset: `transform_dataset` writes the four counters, `_result_preview`
#: writes `truncated`, the sandbox writes `success`/`exitCode`.
#:
#: It has to cover BOOLEANS and not only numbers. `persisted: true` on both
#: sides of a diff is an unchanged ordinal fact, and an unchanged ordinal fact
#: is what this object reads as "there was a conclusion here and it held". A
#: step that only reported its own paperwork would then certify a finding it
#: never made.
#:
#: Row counts are not lost by this: a table states its own `rowCount`, and the
#: run summary already carries `datasetRowCount` and `datasetSha256` for the
#: input. What is dropped here is the accounting, twice recorded.
_ENVELOPE = frozenset({
    "rowsIn", "rowsOut", "columnsIn", "columnsOut", "rowCount", "index",
    "persisted", "success", "truncated", "available", "ok", "version",
    "exitCode", "returncode",
})
_ENVELOPE_SUFFIX = ("Sec", "At")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _table(output: Any) -> Optional[list]:
    """The rows, if this output has rows."""
    if isinstance(output, list) and output and all(isinstance(r, dict) for r in output):
        return output
    if isinstance(output, dict):
        for key in _ROW_KEYS:
            v = output.get(key)
            if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                return v
    return None


def _label_column(rows: list) -> Optional[str]:
    """The column that NAMES each row.

    The first column whose values are all non-empty strings and all distinct. A
    repeated value cannot name a row and a number is a measurement, so both are
    refused rather than guessed at.
    """
    for col in rows[0]:
        vals = [r.get(col) for r in rows]
        if all(isinstance(v, str) and v.strip() for v in vals) and len(set(vals)) == len(vals):
            return col
    return None


def _table_facts(rows: list, out: dict) -> None:
    label_col = _label_column(rows)
    out["rowCount"] = float(len(rows))
    if label_col is None:
        return
    small = len(rows) <= MAX_LABELS
    for col in rows[0]:
        if col == label_col:
            continue
        pairs = [(str(r.get(label_col)), r.get(col)) for r in rows]
        if not all(_is_num(v) for _, v in pairs):
            continue
        vals = [float(v) for _, v in pairs]
        top, bottom = max(vals), min(vals)
        # ALL labels at the extreme, not the first one. A tie broken silently by
        # row order is a conclusion that flips when the input is re-sorted.
        out["max:" + col] = "|".join(sorted(l for l, v in pairs if float(v) == top))
        out["min:" + col] = "|".join(sorted(l for l, v in pairs if float(v) == bottom))
        out["negative:" + col] = "|".join(sorted(l for l, v in pairs if float(v) < 0))
        if small:
            # Ties ordered by label, so the ranking is a function of the data
            # and not of the row order it happened to arrive in.
            ranked = sorted(pairs, key=lambda p: (-float(p[1]), p[0]))
            out["order:" + col] = "|".join(l for l, _ in ranked)
            for lab, v in pairs:
                out[col + "@" + lab] = float(v)


def _scalar_facts(output: dict, out: dict) -> None:
    for key, v in output.items():
        if key in _ENVELOPE or key.endswith(_ENVELOPE_SUFFIX):
            continue
        if isinstance(v, bool):
            out[key] = "true" if v else "false"
        elif _is_num(v):
            out[key] = float(v)
            out["sign:" + key] = "+" if v > 0 else ("-" if v < 0 else "0")


def findings(output: Any) -> dict:
    """The comparable facts a step's output states, as a flat `{name: value}`.

    A `str` value is an ORDINAL fact and its change is an inverted conclusion.
    A number is a MAGNITUDE fact and its change is data moving. That is the
    entire type system, and it is what lets the diff be decided without a model.

    Reads the RAW output, before any truncation: `_summarise` clips a step
    record at 2000 chars, which is exactly where a wide result's rows go.
    """
    out: dict = {}
    rows = _table(output)
    if rows is not None:
        _table_facts(rows, out)
    if isinstance(output, dict):
        _scalar_facts(output, out)
        # The codebase's existing named-output convention. A script that prints
        # its answer in a result block has stated a measurement, and reading it
        # here is the difference between diffing the analysis and diffing the
        # path it wrote to.
        stdout = output.get("stdout")
        if isinstance(stdout, str) and stdout:
            try:
                from app.engines.investigation import InvestigationEngine

                parsed = InvestigationEngine.parse_result_block(stdout)
            except Exception:  # pragma: no cover - parser is best-effort here
                parsed = None
            if isinstance(parsed, dict):
                inner = _table(parsed)
                if inner is not None:
                    _table_facts(inner, out)
                _scalar_facts(parsed, out)
    if len(out) <= MAX_FACTS:
        return out
    # Ordinal facts first: they are the ones that decide a verdict, and losing
    # one to a width ceiling would turn an inversion into silence.
    ordered = sorted(out.items(), key=lambda kv: (_is_num(kv[1]), kv[0]))
    return dict(ordered[:MAX_FACTS])


def _common_order(before: str, after: str) -> tuple:
    """Both rankings, restricted to the labels present in BOTH.

    A new group appearing in this quarter's export is not a reordering of last
    quarter's, and calling it one would fire `inverted` every time the data
    gained a row. The membership change is reported separately, as `unknown`.
    """
    b = before.split("|") if before else []
    a = after.split("|") if after else []
    shared = set(b) & set(a)
    if len(shared) < 2:
        return "", ""
    return "|".join(x for x in b if x in shared), "|".join(x for x in a if x in shared)


def diff_findings(before: dict, after: dict) -> dict:
    """Compare two fact sets. NO MODEL, no question, no configuration.

    `verdict` is one of `inverted` / `moved` / `unchanged` / `unknown`, and
    `unknown` is a real answer rather than a failure: it is what comes back when
    the two runs share no ordinal fact, so nothing in the record can say whether
    the finding held.
    """
    inverted: list = []
    moved: list = []
    unknown: list = []
    compared_ordinal = 0
    for name in sorted(set(before) | set(after)):
        if name not in before or name not in after:
            side = "this run only" if name in after else "the earlier run only"
            unknown.append(name + " was recorded on " + side
                           + ", so the two runs cannot be compared on it")
            continue
        b, a = before[name], after[name]
        if isinstance(b, str) != isinstance(a, str):
            unknown.append(name + " changed kind between the runs, so it cannot be compared")
            continue
        if isinstance(b, str):
            bb, aa = (_common_order(b, a) if name.startswith("order:") else (b, a))
            if not bb and not aa:
                continue
            # A SIGN THAT DID NOT CHANGE IS NOT EVIDENCE THAT A FINDING HELD,
            # and this very nearly shipped as the bug it exists to prevent.
            # Every capability envelope carries counters -- `rowsIn`,
            # `columnsOut` -- whose sign is `+` forever. Counting those as
            # ordinal facts turned a step with NO conclusion in it into a
            # confident "the figures moved and the conclusion held", which is
            # the exact false reassurance this object was built to kill.
            #
            # So a sign still RAISES an inversion when it flips -- a direction
            # reversing is a finding reversing -- but it never carries the
            # claim that there was anything to hold. A ranking does; a sign
            # that is positive because quantities usually are does not.
            if not name.startswith("sign:"):
                compared_ordinal += 1
            if bb != aa:
                inverted.append({"fact": name, "before": bb, "after": aa})
        elif b != a:
            moved.append({"fact": name, "before": b, "after": a, "delta": a - b})
    if inverted:
        verdict = "inverted"
    elif compared_ordinal == 0:
        verdict = "unknown"
    elif moved:
        verdict = "moved"
    else:
        verdict = "unchanged"
    return {"verdict": verdict, "inverted": inverted, "moved": moved,
            "unknown": unknown, "ordinalFactsCompared": compared_ordinal}


def _sentence(diff: dict, step_label: str, prev_run: str) -> str:
    """One line, templated from the diff. What the analyst actually reads."""
    where = ("step " + repr(step_label)) if step_label else "the final step"
    if diff["verdict"] == "inverted":
        f = diff["inverted"][0]
        more = (" (and %d more)" % (len(diff["inverted"]) - 1)) if len(diff["inverted"]) > 1 else ""
        return ("THE CONCLUSION CHANGED since run " + prev_run + ". At " + where + ", "
                + f["fact"] + " went from " + repr(f["before"]) + " to " + repr(f["after"])
                + more + ". Re-read the answer before reusing it.")
    if diff["verdict"] == "moved":
        return ("The figures moved and the conclusion held: %d value(s) changed at %s, and "
                "every ranking, argmax and sign is the same as run %s."
                % (len(diff["moved"]), where, prev_run))
    if diff["verdict"] == "unchanged":
        return "Identical to run " + prev_run + " at " + where + "."
    reason = diff["unknown"][0] if diff["unknown"] else (
        where + " states no ranking, sign or boolean, so this run holds nothing that could "
        "record a conclusion")
    return ("CANNOT SAY whether the conclusion held, compared with run %s: %s. "
            "%d value(s) moved." % (prev_run, reason, len(diff["moved"])))


def conclusion_diff(previous: dict, current: dict) -> dict:
    """Compare two pipeline run summaries. The answer step decides the verdict.

    THE ANSWER STEP, chosen without being told: the LAST step that succeeded and
    stated any fact. A pipeline ends at its conclusion -- exploration is dropped
    at promotion and what survives runs in order -- so the last fact-bearing
    step is the one the answer was read off.

    Every step is diffed regardless, and `stages` carries the per-stage verdict,
    because "the conclusion changed" is only actionable next to "and it changed
    at this stage".
    """
    prev_steps = {int(r.get("index", i)): r for i, r in enumerate(previous.get("results") or [])}
    curr_steps = {int(r.get("index", i)): r for i, r in enumerate(current.get("results") or [])}
    stages: list = []
    for i in sorted(set(prev_steps) & set(curr_steps)):
        b = prev_steps[i].get("findings") or {}
        a = curr_steps[i].get("findings") or {}
        if not b and not a:
            continue
        d = diff_findings(b, a)
        stages.append({"index": i, "label": curr_steps[i].get("label") or "",
                       "capability": curr_steps[i].get("capability") or "",
                       "verdict": d["verdict"], "inverted": d["inverted"],
                       "moved": d["moved"], "unknown": d["unknown"]})
    prev_run = str(previous.get("runId") or "the earlier run")
    if not stages:
        return {"verdict": "unknown", "comparedTo": prev_run, "stages": [],
                "inverted": [], "moved": [], "unknown": [],
                "note": ("CANNOT SAY whether the conclusion held, compared with run "
                         + prev_run + ": no step of either run stated a comparable fact.")}
    answer = stages[-1]
    diff = {k: answer[k] for k in ("verdict", "inverted", "moved", "unknown")}
    out = dict(diff)
    out["comparedTo"] = prev_run
    out["answerStep"] = {"index": answer["index"], "label": answer["label"],
                         "capability": answer["capability"]}
    out["stages"] = [{k: s[k] for k in ("index", "label", "verdict")} for s in stages]
    out["note"] = _sentence(diff, answer["label"], prev_run)
    return out
