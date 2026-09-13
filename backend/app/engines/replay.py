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
        return self._record(path, Verdict(
            True,
            "re-run from the original files in a clean workspace and produced the "
            "same bytes, and produced different bytes when the data was changed",
            procedure.code, procedure.step))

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
        got = digest(shadow_root / self._relative(target))
        if got is None:
            return None
        return got == want

    # ------------------------------------------------------------------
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
        for rel in self.originals:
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
