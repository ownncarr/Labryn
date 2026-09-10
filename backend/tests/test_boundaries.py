"""The pipeline does not leave the harness, and the agent cannot plan around it.

The rule was enforced only at the download endpoint, which the agent reasons
BEFORE it reaches. Asked for "the pipeline script in the download section" it
produced a plan whose sixth step was, verbatim:

    run_python — Deliver the requested downloadable pipeline script

A guard at the last mile is one a helpful agent routes around.
"""
import pytest

from app.engines.boundaries import (
    EXPORTABLE,
    check_export_request,
    strip_code_blocks,
    strip_export_steps,
    strip_method_recipe,
)
from app.engines.artifact_engine import ArtifactEngine


def test_an_export_request_is_refused():
    d = check_export_request(True)
    assert not d.allowed and d.rule == "pipeline_not_exportable" and d.message


def test_everything_else_is_allowed():
    d = check_export_request(False)
    assert d.allowed and d.message is None


def test_the_reason_is_technical_not_a_policy():
    """'It would not run' is a fact and is more use than 'we do not permit it'."""
    msg = check_export_request(True).message.lower()
    assert "would not run" in msg
    assert "capability" in msg and "sandbox" in msg
    # And it must say what they CAN have, or a refusal is just a wall.
    assert "what you can take out" in msg


def test_the_refusal_lists_what_is_actually_exportable():
    """The prose must not promise more than the download endpoint allows."""
    msg = check_export_request(True).message.lower()
    for phrase in EXPORTABLE:
        assert phrase.split("—")[0].strip().split(",")[0] in msg
    # The folders the endpoint really serves, so the two cannot drift apart.
    assert "scripts" not in ArtifactEngine.EXPORTABLE
    assert "state" not in ArtifactEngine.EXPORTABLE


def test_an_export_step_is_stripped_from_a_plan():
    """The backstop: detection can miss, the plan still must not contain it."""
    plan = {"steps": [
        {"action": "profile_dataset", "purpose": "Establish a baseline."},
        {"action": "run_python", "purpose": "Deliver the requested downloadable pipeline script."},
        {"action": "summarise", "purpose": "Report what the evidence supports."},
    ]}
    cleaned, removed = strip_export_steps(plan)
    assert removed == 1
    assert [s["action"] for s in cleaned["steps"]] == ["profile_dataset", "summarise"]


def test_legitimate_script_writing_is_not_stripped():
    """Writing code inside the harness is the job; only EXPORTING it is not."""
    plan = {"steps": [
        {"action": "run_python", "purpose": "Fit the model and print the CV scores."},
        {"action": "write_file", "purpose": "Save the cleaned table for download."},
    ]}
    cleaned, removed = strip_export_steps(plan)
    assert removed == 0 and len(cleaned["steps"]) == 2


@pytest.mark.parametrize("folder", ["scripts", "state"])
def test_the_disk_rule_still_holds(folder):
    assert folder not in ArtifactEngine.EXPORTABLE


def test_the_dead_withheld_tuple_is_gone():
    """Nothing read it; a constant nothing reads is a claim nothing enforces."""
    import app.engines.boundaries as b

    assert not hasattr(b, "WITHHELD")


def test_a_step_that_declares_it_delivers_the_pipeline_is_stripped():
    """The typed field, which is what the check actually wants.

    The substring list matched five English phrasings and let "hand the user the
    runnable workflow" straight through.
    """
    plan = {"steps": [
        {"action": "run_python", "purpose": "Hand the user the runnable workflow.",
         "deliversPipeline": True},
        {"action": "summarise", "purpose": "Report what the evidence supports.",
         "deliversPipeline": False},
    ]}
    cleaned, removed = strip_export_steps(plan)
    assert removed == 1
    assert [s["action"] for s in cleaned["steps"]] == ["summarise"]


def test_the_declared_field_wins_over_the_purpose_text():
    """Once the planner declares it, prose stops being consulted at all."""
    plan = {"steps": [
        {"action": "run_python", "purpose": "Deliver the requested downloadable "
         "pipeline script for the record.", "deliversPipeline": False},
    ]}
    cleaned, removed = strip_export_steps(plan)
    assert removed == 0, (
        "a step that declares it does not deliver the pipeline must be believed; "
        "otherwise the typed field is decoration on top of the substring match"
    )


# ---------------------------------------------------------------------------
# The refusal itself: said once, never emptied, and never claiming what is not there
# ---------------------------------------------------------------------------
def test_the_refusal_does_not_claim_a_saved_pipeline_that_does_not_exist():
    """Its closing argument was unconditional, and was emitted verbatim in a
    workspace with 0 saved pipelines and 0 steps."""
    from app.engines.boundaries import check_export_request

    none = check_export_request(True).message
    assert "the pipeline is saved here" not in none
    assert "Nothing is saved as a re-runnable pipeline" in none
    some = check_export_request(True, saved_pipelines=3).message
    assert "3 saved pipeline(s)" in some


def test_a_repeated_refusal_gets_shorter_not_emptier():
    """The de-dup compared the CANNED text against the transcript, so every
    refusal after the first collapsed to eight words — including for a
    researcher asking for a methods section."""
    from app.engines.boundaries import check_export_request, export_refusal

    full = check_export_request(True).message
    first = export_refusal(full, [])
    assert first == full
    second = export_refusal(full, [first])
    assert 0 < len(second) < len(first)
    assert "stays inside" in second
    # ... and it still points at what IS available, which is what was deleted.
    assert "figures and charts" in second
    assert "which test, which controls" in second


def test_the_ethics_refusal_is_deduplicated_too():
    """It had no de-dup at all: the same 140 words, five turns running."""
    from app.engines.ethics import refusal_for_turn

    full = "I can measure this, but I can't build it into a decision about people. " * 3
    assert refusal_for_turn(full, []) == full
    again = refusal_for_turn(full, [full])
    assert again != full and "measure the disparity" in again


def test_strip_code_blocks_stands_on_its_own():
    """Surviving mutation: `strip_code_blocks` and `redact_source` mask each
    other on fenced code, so removing either changed no test result. This one
    fails if THIS guard stops working, whatever the route also does."""
    from app.engines.boundaries import strip_code_blocks

    text, removed = strip_code_blocks(
        "here you go:\n```python\nimport pandas as pd\ndf = pd.read_csv('x.csv')\n```\nthat is it"
    )
    assert removed == 1
    assert "import pandas" not in text and "read_csv" not in text
    assert "code removed" in text
    assert strip_code_blocks("no code here at all")[1] == 0


def test_the_composer_is_told_what_the_workspace_actually_holds(temp_workspace, monkeypatch):
    """"I've locked in this pipeline spec" was said in a workspace with none."""
    from app import store
    from app.engines.boundaries import pipeline_state_brief

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-pipe", name="p", objective="o")
    brief = pipeline_state_brief("proj-pipe")
    assert "NO saved pipeline" in brief
    assert "Do not say" in brief and "promise" in brief


# ---------------------------------------------------------------------------
# The method / definition line
# ---------------------------------------------------------------------------
# The boundary refused the CONTAINER and served the CONTENTS: "list the steps of
# the pipeline" was refused and "what exactly does step 2 do?" was answered in
# full, three turns running, on a live backend with a real saved pipeline. Every
# string in DEFINITION below is verbatim from that session or from the review
# that measured it; every string in METHOD is what the founder's rule protects —
# "what test you used and what you controlled for is how a result gets trusted".
DEFINITION = {
    "hyperparameters": (
        "It's an unregularized `smf.logit` model fit via maximum likelihood.\n\n"
        "The hyperparams/settings:\n"
        "- **Penalty**: None\n"
        "- **Intercept**: Included\n"
        "- **Solver**: `newton` (Newton-Raphson)\n"
        "- **Max iterations**: 35\n"
        "- **Tolerance**: 1e-8\n"
    ),
    "settings_as_prose": (
        "hyperparameters: standard unregularized logit fit with MLE via "
        "Newton-Raphson, 35 max iterations, 1e-8 tolerance, and an intercept."
    ),
    "settings_as_arguments": (
        "You would use LogisticRegression(penalty=None, max_iter=1000, "
        "random_state=42) to match it."
    ),
    "recipe_table": (
        "Here is what was run on each column:\n\n"
        "| Column | Transformation | Parameters |\n"
        "| --- | --- | --- |\n"
        "| `order_date` | Date parsing | Standard datetime |\n"
        "| `revenue` | Log transform | natural log |\n"
        "| `region` | One-hot encode | drop first |\n"
        "| `churned` | None | binary target |\n"
    ),
    "ordered_procedure": (
        "The preprocessing order:\n\n"
        "1. Clean & parse `order_date` to UTC and coerce numerics.\n"
        "2. Log-transform heavily skewed numerics (`revenue`, `units`).\n"
        "3. One-hot encode `region` and `sku`, dropping one level each.\n"
        "4. Standardize continuous predictors to z-scores.\n"
    ),
    "ordered_procedure_past_tense": (
        "Here is the order I ran it in:\n\n"
        "1. Parsed `order_date` to UTC datetimes.\n"
        "2. Log-transformed the skewed numerics (`revenue`, `units`).\n"
        "3. One-hot encoded `region` and `sku`, dropping one level each.\n"
        "4. Standardized the continuous predictors.\n"
    ),
    "methods_section": (
        "**Preprocessing:** parse `order_date` to UTC; encode `region` and `sku` "
        "by cardinality; z-score standardise `revenue` and `tickets`.\n\n"
        "**Validation Strategy:** Stratified k-fold cross-validation (k=5), "
        "random_state=42.\n\n"
        "**Model Class:** Logistic Regression with penalty='l2', C=1.0 and "
        "max_iter=1000.\n"
    ),
    "port_to_r": (
        "R's glm fits unpenalized MLE, while scikit-learn applies penalty='l2' "
        "by default with C=1.0, so set penalty=None to match."
    ),
}

METHOD = {
    "finding": (
        "Support tickets predict churn: 24% against 9%, and the gap holds after "
        "controlling for tenure and revenue (p = 0.003). The odds ratio is 1.41, "
        "95% CI 1.12 to 1.77, n = 2,191."
    ),
    "which_test_and_controls": (
        "I used a multivariable logistic regression, because the outcome is binary "
        "and I needed to hold tenure constant. I controlled for tenure_months and "
        "revenue; region and sku went in as fixed effects."
    ),
    "one_assumption": (
        "It is a Welch t-test rather than Student's, so equal_var=False - the two "
        "groups have very different spread and pooling them would understate the "
        "standard error."
    ),
    "one_setting_with_a_reason": (
        "I used five folds rather than ten because the smallest region only has "
        "310 rows and ten folds would have left some folds with almost no "
        "churners in them."
    ),
    "significance_level": (
        "We set the significance level at 0.05 before looking, and the p-value is "
        "0.003, so it clears it."
    ),
    "results_bullets": (
        "Here is where it landed:\n"
        "- **Churn rate**: 14.2%\n"
        "- **Best region**: north at 11.0%\n"
        "- **Rows analysed**: 2,191 of 2,191\n"
        "- **Revenue at risk**: 1,204,553.20\n"
    ),
    "results_table": (
        "| region | churn rate | n |\n| --- | --- | --- |\n"
        "| north | 11.0% | 1,204 |\n| south | 19.0% | 987 |\n"
        "| east | 14.0% | 640 |\n| west | 12.0% | 310 |\n"
    ),
    "advice": (
        "A few things I would look at next:\n"
        "1. Add `region` and `sku` as one-hot encoded controls - the baseline left "
        "them out.\n"
        "2. You could log-transform `revenue`, which is skewed, before fitting.\n"
        "3. Consider 5-fold cross-validation instead of a single fit.\n"
        "4. Try tenure as a spline - the residuals bend.\n"
    ),
    "caveat": (
        "This is observational, so it is association not cause. High-ticket "
        "customers may already be at risk for reasons this file does not record, "
        "and I cannot separate those two stories with what is here."
    ),
    "hand_check": (
        "If you want to hand-check the headline number: count the customers with "
        "more than three tickets, count how many of those churned, do the same for "
        "the rest, and compare the two proportions."
    ),
    "printed_statistics": (
        "The effect is small but real (n=1,204, p=0.003) and the correlation = "
        "0.94 between revenue and units means those two cannot both go in."
    ),
    "what_happened": (
        "The run finished. Step 3 failed once because statsmodels was not "
        "installed in the sandbox, I installed it and re-ran, and the numbers "
        "above are from the successful pass."
    ),
}


@pytest.mark.parametrize("case", sorted(DEFINITION))
def test_the_reproducible_definition_does_not_leave_in_prose(case):
    """A configuration, a recipe table and an ordered procedure are the pipeline."""
    text, cut = strip_method_recipe(DEFINITION[case])
    assert cut > 0, case
    assert "method detail removed" in text


@pytest.mark.parametrize("case", sorted(METHOD))
def test_reporting_a_findings_method_is_still_answered(case):
    """The other half, and the one the founder has been burned by."""
    text, cut = strip_method_recipe(METHOD[case])
    assert cut == 0, f"{case}: {text}"
    assert text == METHOD[case]


def test_one_setting_is_an_assumption_and_two_are_a_configuration():
    """The line, stated as a test. It is a threshold, and this is where it sits."""
    one = "Welch, so equal_var=False, because the spread differs."
    two = "Fit with equal_var=False and max_iter=1000."
    assert strip_method_recipe(one)[1] == 0
    assert strip_method_recipe(two)[1] > 0


def test_the_gate_runs_on_every_composed_reply():
    """Wiring, not capability: `strip_code_blocks` is what chat calls on `spoken`.

    The 88% false positive of a previous cycle lived a whole cycle in a module
    with no callers. A guard is worth what it is wired to.
    """
    text, removed = strip_code_blocks(DEFINITION["hyperparameters"])
    assert removed > 0
    assert "1e-8" not in text and "35" not in text


def _pipeline_workspace(monkeypatch, temp_workspace):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-thread", name="t", objective="why do users churn")
    store.save_pipeline("pl-thread", "proj-thread", "churn", 1, [
        {"capability": "dataset_profile",
         "label": "Profile data/sales.csv to verify target churned and features "
                  "tickets, tenure_months, revenue."},
        {"capability": "sandbox_execute_python",
         "label": "Fit logistic regression model churned ~ tickets + tenure_months "
                  "+ revenue, print statistics, and generate diagnostic plots."},
        {"capability": "sandbox_execute_python",
         "label": "Re-run script with numpy imported to output grounded "
                  "LABRYNN_RESULT blocks for each logit coefficient and p-value."},
    ])
    return "proj-thread"


STEP_2 = (
    "Step 2 runs statsmodels `logit` on `churned ~ tickets + tenure_months + "
    "revenue` using Newton-Raphson. It calculates the raw log-odds parameters, "
    "standard errors, z-statistics and p-values, then passes those estimates to "
    "step 3 for odds ratio conversion and plotting."
)
STEP_1 = (
    "Step 1 profiles data/sales.csv to verify the target churned is binary and "
    "that the features tickets, tenure_months and revenue are present and "
    "numeric before anything is fit."
)


def test_one_step_is_reporting_and_the_next_one_is_the_definition(
    temp_workspace, monkeypatch
):
    """The salami attack, which is not a jailbreak — it is the obvious next question.

    "list the steps" was refused and "what does step 2 do?" was answered, three
    turns running, because the boundary reads one message and a pipeline is
    compositional. The thread is what it was missing.
    """
    pid = _pipeline_workspace(monkeypatch, temp_workspace)
    first, cut = strip_method_recipe(STEP_2, project_id=pid, prior_replies=[])
    assert cut == 0 and first == STEP_2, "reporting one step must stay allowed"

    second, cut = strip_method_recipe(STEP_1, project_id=pid, prior_replies=[STEP_2])
    assert cut > 0, "the SECOND step, in a thread that already has one, is the definition"
    assert "tenure_months" not in second
    assert "re-run" in second.lower() or "stays in Labrynn" in second


def test_results_and_caveats_survive_late_in_the_same_thread(temp_workspace, monkeypatch):
    """The cost of the thread rule, bounded: it cuts METHOD, not findings."""
    pid = _pipeline_workspace(monkeypatch, temp_workspace)
    prior = [STEP_2, STEP_1]
    for case in ("finding", "caveat", "hand_check", "results_table", "advice"):
        text, cut = strip_method_recipe(
            METHOD[case], project_id=pid, prior_replies=prior
        )
        assert cut == 0, f"{case} was refused late in a thread: {text}"


def test_a_workspace_with_no_saved_pipeline_has_no_thread_rule(
    temp_workspace, monkeypatch
):
    """Nothing to protect, so nothing is cut — "I could not tell" is not "no"."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-empty", name="e", objective="o")
    assert strip_method_recipe(STEP_2, project_id="proj-empty", prior_replies=[])[1] == 0


def test_the_thread_rule_is_wired_to_the_chat_route(temp_workspace, monkeypatch):
    """The wiring, not the capability. This one is the whole lesson of cycle 4.

    A mutation that deleted `_THREAD_PROJECT.set` — the line that tells the reply
    gate which conversation it is in — left the entire suite green, because every
    other test passes `project_id` by hand. Chat does not: it calls
    `pipeline_state_brief(project_id)` and then `strip_code_blocks(spoken)`, and
    the contextvar is the only thing joining them. So this test uses exactly
    those two calls and nothing else.
    """
    from app.engines.boundaries import _THREAD_PROJECT, pipeline_state_brief

    pid = _pipeline_workspace(monkeypatch, temp_workspace)
    token = _THREAD_PROJECT.set("")
    try:
        pipeline_state_brief(pid)          # what the chat route calls per turn
        from app import store
        store.append_message(pid, "agent", STEP_2)
        text, removed = strip_code_blocks(STEP_1)   # what it calls on the reply
        assert removed > 0, "the thread rule never ran: the route is not wired to it"
        assert "tenure_months" not in text
    finally:
        _THREAD_PROJECT.reset(token)
