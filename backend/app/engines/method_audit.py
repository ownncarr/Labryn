"""Compare source-attested paper requirements with an observed model fit.

The JSON specification names a workspace document, its full SHA-256 digest,
and requirements of the form {field, expected, quote}. A matching subset is
not a verified complete method or a reproduced paper result.
"""

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from app.engines import extract


CHECKABLE_FIELDS = frozenset({
    "target", "populationRows", "numericFeatures", "categoricalFeatures",
    "preprocessing", "selectedEstimator", "splitter",
    "folds", "repetitions", "metric", "seed",
})


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_matches(spec: dict[str, Any], document_path: Path) -> bool:
    try:
        return _sha256_file(document_path) == spec["documentSha256"].lower()
    except OSError:
        return False


def _witnessed(expected: Any, quote: str) -> bool:
    if isinstance(expected, bool) or expected is None:
        return False
    if isinstance(expected, (int, float)):
        forms = {str(expected)}
        if isinstance(expected, float) and math.isfinite(expected) and expected.is_integer():
            forms.add(str(int(expected)))
        return any(
            re.search(rf"(?<![\w.]){re.escape(form)}(?![\w.])", quote, re.IGNORECASE)
            is not None for form in forms
        )
    if isinstance(expected, str):
        normal_expected = _normal(expected)
        return bool(normal_expected) and re.search(
            rf"(?<!\w){re.escape(normal_expected)}(?!\w)", _normal(quote)
        ) is not None
    if isinstance(expected, list):
        return bool(expected) and all(_witnessed(item, quote) for item in expected)
    return False


def load_spec(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("requirements"), list):
        raise ValueError("method specification needs a requirements array")
    document = data.get("document")
    if not isinstance(document, str) or not document.strip():
        raise ValueError("method specification needs a document path")
    digest = data.get("documentSha256")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
        raise ValueError("method specification needs the paper's full documentSha256")
    if not data["requirements"]:
        raise ValueError("method specification has no requirements to check")
    for item in data["requirements"]:
        if not isinstance(item, dict) or item.get("field") not in CHECKABLE_FIELDS:
            raise ValueError(f"unknown or missing method field: {item!r}")
        if not isinstance(item.get("quote"), str) or len(item["quote"].strip()) < 12:
            raise ValueError("each method requirement needs a source quote of at least 12 characters")
        if not _witnessed(item.get("expected"), item["quote"]):
            raise ValueError(f"{item['field']}: expected value is not present in its source quote")
    fields = [item["field"] for item in data["requirements"]]
    if len(fields) != len(set(fields)):
        raise ValueError("a method field may be specified only once")
    return data


def audit(spec: dict[str, Any], document_path: Path, observed: dict[str, Any]) -> dict[str, Any]:
    try:
        before = _sha256_file(document_path)
    except OSError:
        before = None
    document = extract.extract(document_path)
    try:
        after = _sha256_file(document_path)
    except OSError:
        after = None
    readable = bool(
        document.ok and document.text and not document.truncated
        and before == after == spec["documentSha256"].lower()
    )
    text = _normal(document.text) if readable else ""
    checks = []
    for requirement in spec["requirements"]:
        field = requirement["field"]
        expected = requirement["expected"]
        actual = observed.get(field)
        quote_found = bool(readable and _normal(requirement["quote"]) in text)
        status = (
            "source_unverified" if not quote_found else
            "unobserved" if actual is None else
            "match" if not isinstance(actual, bool) and actual == expected else
            "mismatch"
        )
        checks.append({
            "field": field, "expected": expected, "observed": actual,
            "sourceQuoteFound": quote_found, "status": status,
        })
    return {
        "document": str(document_path), "documentSha256": after,
        "expectedDocumentSha256": spec["documentSha256"].lower(),
        "documentReadable": readable,
        "sourceConfidence": document.confidence if readable else 0.0,
        "checks": checks,
        "checkedFields": sorted({item["field"] for item in checks}),
        "unexaminedFields": sorted(CHECKABLE_FIELDS - {item["field"] for item in checks}),
        "consistentOnCheckedFields": bool(checks) and all(item["status"] == "match" for item in checks),
        "methodVerified": False,
        "limitation": (
            "Only explicitly quoted, reported fields were compared against extracted text. "
            "Extraction can be wrong. This does not prove the paper's complete method, "
            "fitted computation, or figure derivation is equivalent."
        ),
    }


def execution_constraints(spec: dict[str, Any], document_path: Path) -> dict[str, int]:
    checked = audit(spec, document_path, {})
    unverified = [
        item["field"] for item in checked["checks"]
        if not item["sourceQuoteFound"]
    ]
    if unverified:
        raise ValueError(
            "method requirement quotes could not be verified in the paper: "
            + ", ".join(unverified)
        )
    constraints: dict[str, int] = {}
    for item in spec["requirements"]:
        if item["field"] in ("folds", "repetitions"):
            value = item["expected"]
            minimum = 2 if item["field"] == "folds" else 1
            if type(value) is not int or not minimum <= value <= 100:
                raise ValueError(
                    f"paper {item['field']} must be an integer from {minimum} to 100"
                )
            constraints["nSplits" if item["field"] == "folds" else "nRepeats"] = value
    return constraints
