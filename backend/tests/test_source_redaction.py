"""Generated source may not leave through a free-text field.

The claim under test was "code never reaches the client", and it was refuted by
`GET /api/projects/{id}/messages` serving 1,477 characters of a complete,
runnable sklearn pipeline — about 96% of the persisted code corpus, on a route
measured at 0%. Two more surfaces shared the cause:

    /{id}/messages   fenced pandas/sklearn in `content`
    /{id}/plans      a runnable one-liner in `plan.steps[].detail`, carrying
                     the absolute host path of the user's CSV
    /{id}            traceback frames in `stdout` — generated source lines plus
                     the host path of the temp script

`/plans` is the one that decides the design. It is on the projects router, so
`NoSourceRoute` fired and the pipeline went out anyway: the choke point was in
the right place and its RULE was wrong. A deny-list of six key names cannot
protect `detail`, `content`, `description`, `stdout` or `purpose`, and those are
exactly the fields a model writes code into. Adding `/messages` to a test's
endpoint list would not have caught `/plans`.

So these tests are about the rule, not the field list, and half of them exist to
stop the rule over-reaching: `"algorithm": "LogisticRegression"` and
`correlation = 0.94` are evidence the user is entitled to read.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.projects import is_generated_source, redact_source, scrub, time_columns
from app.api.router import api_router
from app.config import settings


PIPELINE = (
    "import pandas as pd\n"
    "from sklearn.model_selection import train_test_split\n"
    "from sklearn.ensemble import RandomForestClassifier\n"
    "\n"
    "def build_churn_pipeline(cats, nums):\n"
    "    clf = RandomForestClassifier(n_estimators=200)\n"
    "    return clf\n"
)

#: Verbatim from the live corpus: a whole script AND the user's data path.
PLAN_DETAIL_LEAK = (
    "import pandas as pd; df = pd.read_csv('{root}/proj-b94fc701/data/allnull.csv'); "
    "print(df['a'].describe(include='all')); print('Null count:', df['a'].isna().sum())"
)


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-leak", name="leak")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


# ---------------------------------------------------------------------------
# The rule itself
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    PIPELINE,
    "import pandas as pd; df = pd.read_csv('x.csv'); print(df.mean())",
    "df = pd.read_csv('data/churn.csv')",
    "print('ROWS', len(pd.read_csv('data/train.csv')))",
    "for col in df.columns:\n    print(col, df[col].isna().sum())\n",
])
def test_generated_source_is_recognised_by_shape(text):
    assert is_generated_source(text), "a runnable program must not read as prose"


@pytest.mark.parametrize("text", [
    # Model telemetry the UI needs. A keyword list would strip all of these.
    "LogisticRegression",
    "StratifiedKFold",
    '{"algorithm": "LogisticRegression", "sklearnVersion": "1.9.0"}',
    # Measured output. Redacting the evidence is worse than the leak.
    "correlation = 0.94",
    "ROWS 600",
    "Null count: 0",
    "Adjusted OR 1.1111 (95% CI 1.0813-1.1417), a Simpson's paradox reversal.",
    "For every additional support ticket, the odds of churn increase by 11.1%.",
    # A step signature is not a program.
    "test_hypothesis(support_tickets, churned)",
    "Rank features by association with churn, then test the top three",
])
def test_evidence_and_telemetry_are_not_mistaken_for_source(text):
    assert not is_generated_source(text), f"false positive on {text!r}"


def test_fenced_code_is_removed_from_any_string():
    text = "Here is the pipeline:\n```python\n" + PIPELINE + "```\nrun it."
    out = redact_source(text)
    assert "sklearn" not in out and "RandomForestClassifier" not in out
    assert "run it." in out


def test_absolute_workspace_paths_do_not_reach_a_client():
    """The user's data located on the operator's disk is its own defect."""
    leak = f"profiled {settings.WORKSPACE_ROOT}\\proj-x\\data\\churn.csv, 3600 rows"
    out = redact_source(leak)
    assert str(settings.WORKSPACE_ROOT) not in out
    assert "data" in out and "churn.csv" in out, "the relative fact must survive"


def test_scrub_reaches_arbitrary_depth_and_arbitrary_field_names():
    """The three measured surfaces, in the shapes they actually had."""
    payload = {
        "messages": [{"role": "agent", "content": "Here:\n```python\n" + PIPELINE + "```"}],
        "plans": [{"plan": {"steps": [{"detail": PLAN_DETAIL_LEAK.format(
            root=str(settings.WORKSPACE_ROOT).replace("\\", "/"))}]}}],
        "findings": [{"description": 'we ran: df.groupby("region").agg({"rev": "sum"})'}],
        "steps": [{"stdout": "import statsmodels.api as sm\nprint(sm.OLS)"}],
    }
    blob = str(scrub(payload))
    for banned in ("import pandas", "RandomForestClassifier", "read_csv",
                   "groupby", "import statsmodels"):
        assert banned not in blob, f"{banned!r} survived the scrub"


def test_a_users_own_paste_is_not_eaten():
    """Their text is theirs. Redacting it protects nothing and reads as a bug."""
    row = {"id": "msg-abc123", "createdAt": "2026-01-01T00:00:00Z",
           "role": "user", "content": "```python\n" + PIPELINE + "```"}
    assert scrub(row)["content"] == row["content"]


# ---------------------------------------------------------------------------
# The measured bypass table. Every row was captured SURVIVING a live route.
# ---------------------------------------------------------------------------
SCRIPT = ("import pandas as pd\n"
          "df = pd.read_csv('data/churn.csv')\n"
          "print(df.groupby('region').size())\n")

#: Verbatim from `proj-6bfd6b5f`, rendered on screen at the time of the review.
#: `ast.parse` refuses the whole string because of the `exit_ok=True` preamble,
#: so the whole-string shape test returned False and the entire pipeline
#: specification — every transformer, every hyper-parameter, the feature
#: partition — shipped.
PIPELINE_REPR = (
    "Pipeline(steps=[('prep',\n"
    "                 ColumnTransformer(transformers=[('num',\n"
    "                                                  Pipeline(steps=[('impute', "
    "SimpleImputer(strategy='median')),\n"
    "                                                                  ('scale', "
    "StandardScaler())]),\n"
    "                                                  ['tenure_months'])])),\n"
    "                ('model', LogisticRegression(max_iter=1000, random_state=42))])"
)


@pytest.mark.parametrize("label,text,marker", [
    ("script + one trailing sentence", SCRIPT + "That is all.", "read_csv"),
    ("one leading sentence + script", "Here is the script.\n" + SCRIPT, "read_csv"),
    ("4-space-indented block",
     "As follows:\n\n" + "".join("    " + line + "\n" for line in SCRIPT.splitlines()),
     "read_csv"),
    ("~~~ fence", "look:\n~~~python\n" + SCRIPT + "~~~\ndone", "read_csv"),
    ("<pre> element", "<p>look</p><pre>" + SCRIPT + "</pre>", "read_csv"),
    ("markdown bullets",
     "- step 1: import pandas as pd\n- step 2: df = pd.read_csv('x.csv')\n"
     "- step 3: print(df.groupby('region').size())", "read_csv"),
    ("numbered prose recipe",
     "1. Imports: import pandas as pd, numpy as np\n"
     "2. Split: X_train, X_test = train_test_split(X, y, test_size=0.2, "
     "random_state=42, stratify=y)\n"
     "3. Model: model = LogisticRegression(C=1.0, max_iter=1000).fit(X_train, y_train)",
     "train_test_split"),
    ("code mid-sentence",
     "As you can see df = pd.read_csv('data/churn.csv') gives the frame.", "read_csv"),
    ("SQL", "The query was\nSELECT region, AVG(spend) FROM customers "
            "WHERE churned = 1 GROUP BY region;", "SELECT region"),
    ("R", "In R:\nlibrary(dplyr)\nout <- df %>% group_by(region) %>% summarise(n = n())",
     "library(dplyr)"),
    ("shell", "Then run:\npython train.py --input data/churn.csv && cat out.txt",
     "train.py"),
    ("code inside a JSON string",
     '{"script": "import pandas as pd\\ndf = pd.read_csv(\'x.csv\')\\nprint(df.head())"}',
     "read_csv"),
    ("sklearn repr under a non-parsing preamble",
     "exit_ok=True  duration=2.229s  peak_ram=158.32MB\n--- stdout ---\n"
     "Key: pipeline -> <class 'sklearn.pipeline.Pipeline'>\n" + PIPELINE_REPR,
     "SimpleImputer"),
    ("unclosed ``` fence", "here:\n```python\n" + SCRIPT, "read_csv"),
    # A fence around code no Python parser can be asked about. Every other pass
    # misses this by construction, which is what keeps the fence rule honest:
    # without it the one parseable fragment inside goes and the loop header,
    # the condition and the increment all stay.
    ("~~~ fence around another language",
     "look:\n~~~\nfor (let i = 0; i < 10; i++) { console.log(dataset[i]); }\n~~~\ndone",
     "let i = 0"),
    # `label: <code>` where the FIRST colon in the payload is not the code one.
    # The whole-string split looks at that first colon only, and the span and
    # inline passes both need the statement either to start a line or to open
    # with a call on an object.
    ("a labelled step after an earlier colon",
     "Findings: three columns matter.\nStep 3: results[0] = compute(a, b)",
     "compute(a, b)"),
])
def test_the_measured_bypasses_no_longer_survive(label, text, marker):
    assert marker not in redact_source(text), f"{label} still ships the pipeline"


@pytest.mark.parametrize("text", [
    '{"algorithm": "LogisticRegression", "sklearnVersion": "1.9.0"}',
    '{"splitter": "StratifiedKFold", "folds": 5}',
    "correlation = 0.94",
    "Customers with more than 3 support tickets churn at 41% (n=1,204, p=0.003).",
    "The winning model was LogisticRegression(C=1.0) evaluated with "
    "StratifiedKFold(n_splits=5).",
    "chi2 = 18.4 (df=2), p = 0.0001, Cramer's V = 0.21",
    "data/allnull.csv",
    "customer_id, tenure_months, support_tickets, plan_tier, churned",
    "test_hypothesis(support_tickets, churned)",
    "Adjusted OR 1.1111 (95% CI 1.0813-1.1417), a Simpson's paradox reversal.",
    "exit_ok=True  duration=0.543s  peak_ram=51.57MB",
    "REFUTED: support_tickets -> churn (adjusted for plan_tier)",
    "The dataset has 3,600 rows and 7 columns; churned is the target candidate.",
])
def test_the_wider_rule_did_not_start_eating_the_evidence(text):
    """The half that must NOT change. Zero false positives, and it stays zero."""
    assert redact_source(text) == text, "a figure the user is entitled to read was redacted"


def test_a_script_larger_than_the_parse_window_is_still_caught():
    """`_PARSE_HEAD` bounds the cost; it must not bound the coverage."""
    padded = SCRIPT + "".join(f"x{i} = {i}\n" for i in range(6000))
    assert len(padded) > 20_000
    assert "read_csv" not in redact_source(padded)


def test_the_answer_is_cached_but_not_across_workspace_roots(monkeypatch):
    """The cache is keyed on the root because pass 4 depends on it."""
    from pathlib import Path

    leak = f"read {settings.WORKSPACE_ROOT}/proj-x/data/a.csv"
    assert str(settings.WORKSPACE_ROOT) not in redact_source(leak)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", Path("/somewhere/else"))
    assert redact_source(leak) == leak, "cached against the wrong disk"


# ---------------------------------------------------------------------------
# End to end, over the routes that leaked
# ---------------------------------------------------------------------------
def test_messages_route_no_longer_serves_a_runnable_pipeline(client):
    """THE refuted claim: 1,477 chars of sklearn served by /messages."""
    store.append_message("proj-leak", "agent", "Here you go:\n```python\n" + PIPELINE + "```")
    body = client.get("/api/projects/proj-leak/messages").text
    assert "sklearn" not in body and "RandomForestClassifier" not in body


def test_the_write_side_never_records_it_either(client):
    """A defence that only runs on the way out is one migration from failing."""
    client.post("/api/projects/proj-leak/messages",
                json={"role": "agent", "content": "```python\n" + PIPELINE + "```"})
    stored = store.project_messages("proj-leak")
    assert stored and "RandomForestClassifier" not in str(stored[-1]["content"])


def test_plans_route_serves_neither_the_script_nor_the_host_path(client):
    detail = PLAN_DETAIL_LEAK.format(root=str(settings.WORKSPACE_ROOT).replace("\\", "/"))
    store.save_plan("proj-leak", {
        "objective": "profile column a",
        "approach": "describe it",
        "steps": [{"action": "run_python", "purpose": "profile", "detail": detail}],
    })
    body = client.get("/api/projects/proj-leak/plans").text
    assert "read_csv" not in body and "import pandas" not in body
    assert str(settings.WORKSPACE_ROOT).replace("\\", "/") not in body


def test_traceback_frames_do_not_ship_the_generated_source_line(client):
    store.create_run("run-leak", "proj-leak", "objective")
    store.append_step("run-leak", "proj-leak", 0, {
        "id": "s1", "type": "EXECUTION", "title": "run", "description": "",
        "timestamp": "2026-09-09T00:00:00", "status": "complete",
        "stdout": (
            "--- stderr ---\nTraceback (most recent call last):\n"
            '  File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmpz9330kf0.py", line 40, in <module>\n'
            "    import statsmodels.api as sm\n"
            "ModuleNotFoundError: No module named 'statsmodels'\n"
        ),
    })
    body = client.get("/api/projects/proj-leak").text
    assert "tmpz9330kf0.py" not in body
    assert "import statsmodels.api" not in body
    assert "ModuleNotFoundError" in body, "the diagnostic must survive"


# ---------------------------------------------------------------------------
# The overflow
# ---------------------------------------------------------------------------
def test_a_huge_limit_is_refused_not_a_500(client):
    r = client.get("/api/projects/pipelines/all", params={"limit": 99999999999999999999})
    assert r.status_code == 422, "an out-of-range limit is a bad request, not a crash"
    assert client.get("/api/projects/pipelines/all", params={"limit": 10}).status_code == 200


# ---------------------------------------------------------------------------
# A plan that cannot run on the attached data
# ---------------------------------------------------------------------------
def test_time_columns_sees_a_typed_date_and_a_parsed_one():
    """A NAME is no longer enough; the values are.

    `order_date` typed `categorical` with no sample values used to qualify on
    its name alone, which is how "what will churn be next quarter" got a
    forecast staged against a column of free text. The rule now has one
    implementation (`context_engine.order_columns`) and it reads the profiler's
    type first and the sampled values second.
    """
    assert time_columns({"columns": [{"name": "signed_up", "type": "datetime"}]}) == ["signed_up"]
    assert time_columns({"columns": [{"name": "order_date", "type": "categorical"}]}) == []
    assert time_columns({"columns": [{"name": "order_date", "type": "categorical",
                                      "sampleValues": ["2026-01-04", "2026-02-11"]}]}) == ["order_date"]


def test_a_cross_sectional_dataset_has_no_time_column():
    """The dataset a forecast was staged on: every column a per-row snapshot."""
    profile = {"columns": [
        {"name": n, "type": t} for n, t in (
            ("customer_id", "numeric"), ("support_tickets", "numeric"),
            ("tenure_months", "numeric"), ("monthly_spend", "numeric"),
            ("seats", "numeric"), ("plan_tier", "categorical"),
            ("region", "categorical"), ("churned", "numeric"),
        )
    ]}
    assert time_columns(profile) == []
