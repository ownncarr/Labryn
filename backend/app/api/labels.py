"""Human judgements about rows: the door that turns an unlabelled problem supervised.

Anomaly detection here starts unsupervised, which means precision and recall are
not low — they are UNAVAILABLE, and a tournament that ranks detectors without
them is ranking them on something else. About fifty labelled rows changes that.
This module is the only way those fifty rows get in.

WHAT A LABEL IS
---------------
A judgement a PERSON made about a specific row of a specific file, so it carries
the file, the row, the verdict, who, and when — evidence with provenance, like
every other measurement in this codebase.

The file is named by its **sha256, never by its path**. `data.csv` re-uploaded
with different contents would otherwise inherit the old file's labels, which is
the same class of bug `dataset_nature` uses a content hash to avoid; here the
consequence is a precision figure computed against judgements about other rows
entirely. `datasetSha256` is already on every pipeline run, so the caller has it.

The row is named by its **0-based position in that file**. A positional index is
normally unstable — re-sort or filter the file and index 7 is a different row —
and it is safe here for exactly one reason: the index is only ever read back
under the sha256 it was stored with, and the same bytes always read back in the
same order. A re-sorted file is different bytes, so it is a different sha256, so
it matches no sample and inherits nothing. The instability becomes a MISS instead
of a MISLABEL. (A per-row digest stored beside the index would be a second
identity for one row that could disagree with the first, and it still could not
tell two identical rows apart.)

THE THREE HONESTIES THIS ROUTE OWES
-----------------------------------
1. PARTIAL LABELLING IS THE NORMAL CASE. 50 labels on a 60,000-row file is a
   precision estimate on 50 rows and says nothing about the other 59,950. Every
   response here carries `rowCount` and `unlabelled` beside `labelledCount`, so
   the denominator cannot be missed — and `rowCount` is None, never 0, when
   nobody stated it.
2. HOW THE SAMPLE WAS DRAWN CHANGES WHAT THE LABELS MEAN. `method` is required,
   and each sample comes back carrying `supportsPrecision`, `supportsRecall` and
   the caveat for its method verbatim. A `flagged_by_detector` sample says
   outright that it cannot support recall, because it holds no information about
   the rows the detector passed over.
3. ABSENCE IS A VALUE. A row nobody labelled has no row in the table and is
   absent from `labels`. It is unlabelled, never negative.

All three are `store.SAMPLING_METHODS` / `store.VERDICTS` read at request time,
not restated here: this module publishes the vocabulary the store enforces (the
pattern `knowledge.py` uses for `VERDICTS`), so a client renders the real thing
rather than a copy that drifts.

Shape follows `credentials.py`: query parameters and plain segments only, no
`{param:path}` converter, because `test_every_operation_is_guarded` walks the
router tree and a converter is a route that proof cannot walk. The body is read
as raw JSON for the same reason it is there — a Pydantic body model answers a
malformed request with FastAPI's 422, whose `input` field quotes what the client
sent, and this tree is hardened precisely so nothing echoes its input back.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app import store

router = APIRouter(tags=["labels"])


def _require_project(project_id: str) -> None:
    """404 on an unknown project BEFORE anything is written.

    `store.save_label_sample` refuses the same case with a 400, and this exists
    so a wrong URL reads as a wrong URL. Labels die with their project, so a
    batch under an id that does not exist would be evidence nothing deletes.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")


def _vocabulary() -> dict[str, Any]:
    """The verdicts and the sampling methods THIS build enforces.

    Derived from the store's own tables, so a method added there appears in the
    panel with its real caveat instead of rendering as a blank chip — and so the
    form cannot offer an option the store will refuse (house rule: a control that
    will refuse must not offer itself).
    """
    # NOT called `methods`: `labels_for_file` already returns a key by that name
    # holding the methods that actually contributed to THIS file, and spreading
    # a catalogue over it would silently replace "what drew these labels" with
    # "what could have". Two different facts, and the wrong one is the reassuring
    # one.
    return {"verdicts": list(store.VERDICTS), "samplingMethods": store.SAMPLING_METHODS}


@router.get("/projects/{project_id}/labels")
async def list_labels(
    project_id: str,
    fileSha256: str = Query(
        "",
        description=(
            "A dataset's sha256 — `datasetSha256` from a pipeline run. Omit to "
            "list every sample in the workspace."
        ),
    ),
):
    """Label samples, and — given a file — what they are collectively worth.

    With `fileSha256` the body is `store.labels_for_file` verbatim: the samples,
    the merged judgements, the denominator, and `supportsRecall` as False if ANY
    contributing sample cannot support it. Without it, every sample in the
    workspace, each still carrying its own coverage and caveat.

    Nothing is computed here. A second place that decided what a sample supports
    is a second answer to the question, and the one being shown to the user would
    be the one nobody checked.
    """
    _require_project(project_id)
    if fileSha256:
        return {**store.labels_for_file(project_id, fileSha256), **_vocabulary()}
    return {"samples": store.list_label_samples(project_id), **_vocabulary()}


@router.post("/projects/{project_id}/labels")
async def add_labels(project_id: str, request: Request):
    """File one batch of judgements about one file's rows.

    POST and not PUT: a second batch over the same file is a SECOND SAMPLE, not a
    replacement. Two samples over one file — a flagged batch and a random batch —
    are the ordinary case, and they must stay separable because they mean
    different things; a PUT that overwrote would silently destroy the frame the
    earlier numbers were computed in.

    Body::

        {"fileSha256": "<64 hex>", "method": "random", "labels": {"7": "anomaly"},
         "rowCount": 60000, "fileName": "txns.csv", "labelledBy": "asha",
         "methodNote": "rows 0-999, reviewed in full"}

    `rowCount` is OPTIONAL and its absence is preserved as absence: leave it out
    and coverage comes back as None rather than as a figure computed against a
    guess. Everything else is validated by the store, which is the only writer.
    """
    _require_project(project_id)

    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=(
                'the body must be JSON: {"fileSha256": "<the dataset sha256>", '
                '"method": "random", "labels": {"<rowIndex>": "anomaly"}}'
            ),
        )
    if not isinstance(body, dict):
        raise HTTPException(
            status_code=400,
            detail='the body must be a JSON object with "fileSha256", "method" and "labels"',
        )

    labels = body.get("labels")
    if not isinstance(labels, dict):
        raise HTTPException(
            status_code=400,
            detail=(
                '"labels" must be an object mapping a 0-based row index to one of '
                f"{', '.join(store.VERDICTS)} — e.g. {{\"7\": \"anomaly\"}}. Rows you "
                "leave out stay UNLABELLED; there is no verdict for 'not looked at', "
                "and an unlabelled row is never treated as normal."
            ),
        )

    row_count = body.get("rowCount")
    if row_count is not None and (not isinstance(row_count, int) or isinstance(row_count, bool) or row_count < 1):
        raise HTTPException(
            status_code=400,
            detail=(
                '"rowCount" must be a positive integer — how many rows the whole '
                "file has, so coverage can be reported as a fraction. Omit it "
                "entirely if you do not know; it will be reported as unknown rather "
                "than guessed."
            ),
        )

    try:
        sample = store.save_label_sample(
            project_id,
            file_sha256=str(body.get("fileSha256") or ""),
            labels=labels,
            method=str(body.get("method") or ""),
            file_name=str(body.get("fileName") or ""),
            method_note=str(body.get("methodNote") or ""),
            file_row_count=row_count,
            labelled_by=str(body.get("labelledBy") or ""),
        )
    except store.LabelError as e:
        # The store's messages all name the field and the accepted values, so
        # they are passed through rather than replaced by a generic refusal.
        raise HTTPException(status_code=400, detail=str(e))

    # The saved sample AND the file's whole picture, because the number the user
    # is about to act on is the combined one: filing a second sample can turn
    # `supportsRecall` off, and a response showing only the new batch would let
    # that happen invisibly.
    return {
        "sample": sample,
        "file": store.labels_for_file(project_id, sample["fileSha256"]),
        **_vocabulary(),
    }


@router.delete("/projects/{project_id}/labels/{sample_id}")
async def delete_labels(project_id: str, sample_id: str):
    """Forget one sample and every judgement in it.

    A 404 rather than a quiet 200 on an id that is not there: a 200 reads as
    "those labels are gone", and acting on that belief while the sample is still
    feeding a tournament is the wrong answer to give.
    """
    _require_project(project_id)
    if not store.delete_label_sample(project_id, sample_id):
        raise HTTPException(
            status_code=404,
            detail=(
                f"this workspace has no label sample {sample_id!r}, so nothing was "
                "deleted. GET /api/projects/{project_id}/labels lists the ones it has."
            ),
        )
    return {"deleted": sample_id, "samples": store.list_label_samples(project_id)}
