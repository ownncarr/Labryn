"""One turn can ask for two things, and a refusal may not be overwritten.

The reply used to be a single mutable string assembled by an if/elif cascade in
which only the first branch carried a `boundary.allowed` guard. Verified live:

    user: "give me the pipeline script and also go find me a public churn
           dataset online"
    -> boundary decided allowed=False and wrote the refusal into `reply`
    -> four branches later the fetch branch overwrote it
    -> the user saw the dataset shortlist and never saw the refusal

Both halves of that are the same defect: a later branch clobbering an earlier
one. The route now appends typed PARTS, a refusal declares what it forbids, and
the forbidden parts are never produced.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import projects as projects_api
from app.api.router import api_router
from app.engines import acquire, converse, ethics, understanding
from app.engines.understanding import Intent, Understanding


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-chat", name="chat")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


class _Provenance:
    url = "https://example.org/churn.csv"
    sizeBytes = 2048


class _Candidate:
    title = "Public churn dataset"
    why = "telco churn, 7k rows"
    url = "https://example.org/churn.csv"
    error = None
    provenance = _Provenance()

    def to_dict(self):
        return {"title": self.title, "url": self.url, "error": None}


def test_failed_source_search_does_not_dump_machine_query_into_chat():
    candidate = _Candidate()
    candidate.title = "Public data registry"
    candidate.url = "https://catalog.example.org/search?q=" + "long+research+question+" * 30
    candidate.error = "The request timed out"
    candidate.provenance = None

    rendered = projects_api._render_candidates([candidate])

    assert "Public data registry" in rendered
    assert "catalog.example.org" in rendered
    assert "timed out" in rendered
    assert "long+research+question" not in rendered
    candidate.title = candidate.url
    assert "long+research+question" not in projects_api._render_candidates([candidate])


def test_chat_links_a_followup_without_dropping_a_new_ask(client, monkeypatch):
    from app.engines import delivery_tasks

    monkeypatch.setattr(converse, "reply", lambda *args, **kwargs: "I will investigate both.")
    monkeypatch.setattr(understanding, "understand", lambda message, **kwargs:
                        Understanding(
                            restatement=message, user_goal="Investigate sales",
                            reasoning="First request",
                            intents=[Intent("inspect", message, deliverable="chart")],
                        ))
    first = client.post("/api/projects/proj-chat/chat", json={
        "message": "Plot a line chart of sales by month",
    })
    assert first.status_code == 200, first.text
    original = delivery_tasks.verify("proj-chat")["open"][0]

    monkeypatch.setattr(understanding, "understand", lambda message, **kwargs:
                        Understanding(
                            restatement=message, user_goal="Investigate sales",
                            reasoning="Continuation and a new request",
                            intents=[
                                Intent("inspect", "Use a bar chart instead", deliverable="chart",
                                       related_task_id=original["id"]),
                                Intent("advise", "Explain the discrepancy", deliverable="answer"),
                            ],
                        ))
    second = client.post("/api/projects/proj-chat/chat", json={
        "message": "Use a bar chart instead and explain the discrepancy",
    })
    assert second.status_code == 200, second.text
    tasks = delivery_tasks.verify("proj-chat")["open"]
    assert [(task["proof"], task["requestMessageId"]) for task in tasks] == [
        ("chart", original["requestMessageId"]),
        ("answer", second.json()["messages"][0]["id"]),
    ]
    assert tasks[0]["followUps"] == ["Use a bar chart instead and explain the discrepancy"]


def test_source_choice_continues_unfinished_chart_without_claiming_delivery(
    client, monkeypatch,
):
    queries = []
    monkeypatch.setattr(acquire, "discover", lambda query: queries.append(query) or [])
    monkeypatch.setattr(converse, "reply", lambda *args, **kwargs: "I found a source.")
    monkeypatch.setattr(
        understanding,
        "understand",
        lambda *args, **kwargs: Understanding(
            restatement="Make a bar chart of battery demand by month",
            user_goal="See the monthly trend",
            reasoning="Chart request",
            intents=[Intent("inspect", "draw the chart")],
            needs_dataset=True,
        ),
    )
    first = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Draw a bar chart of battery demand by month"},
    )
    assert first.status_code == 200
    assert "has not been produced" in first.json()["reply"]
    first_tasks = client.get("/api/projects/proj-chat/deliverables").json()
    assert [task["proof"] for task in first_tasks["open"]] == ["chart"]
    assert store.latest_socratic("proj-chat", "pending_deliverable")["task"] == (
        "Draw a bar chart of battery demand by month"
    )

    monkeypatch.setattr(
        understanding,
        "understand",
        lambda *args, **kwargs: Understanding(
            restatement="The user chose a source; which source should I search?",
            user_goal="Draw the chart",
            reasoning="Source choice for prior task",
            intents=[Intent("inspect", "continue chart")],
            needs_dataset=True,
            asks_to_fetch_data=True,
            continues_previous_task=True,
            source_query="Atlas Institute monthly battery demand 2026 dataset",
        ),
    )
    second = client.post(
        "/api/projects/proj-chat/chat", json={"message": "Atlas Institute"}
    )
    assert second.status_code == 200
    assert queries[-1] == "Atlas Institute monthly battery demand 2026 dataset"
    assert "has not been produced" in second.json()["reply"]
    assert not any(a["kind"] == "chart" for a in second.json()["artifacts"])
    second_tasks = client.get("/api/projects/proj-chat/deliverables").json()
    assert [task["proof"] for task in second_tasks["open"]] == ["chart"]
    monkeypatch.setattr(
        acquire, "fetch_approved", lambda urls, project_id: ([_Candidate()], [])
    )
    approved = client.post(
        "/api/projects/proj-chat/sources/fetch",
        json={"urls": ["https://example.org/battery.csv"]},
    )
    assert approved.status_code == 200
    assert approved.json()["resumePrompt"] == "Draw a bar chart of battery demand by month"

    monkeypatch.setattr(
        understanding,
        "understand",
        lambda *args, **kwargs: Understanding(
            restatement="The user is greeting me",
            user_goal="Chat",
            reasoning="Unrelated turn",
            intents=[Intent("converse", "say hello")],
            is_small_talk=True,
        ),
    )
    third = client.post(
        "/api/projects/proj-chat/chat", json={"message": "Hello, different topic"}
    )
    assert third.status_code == 200
    assert "has not been produced" not in third.json()["reply"]
    assert store.latest_socratic("proj-chat", "pending_deliverable") == {}



def _delivered(body) -> list[str]:
    """The kinds that DELIVER something, and the conclusion asserted separately.

    Every turn now also carries exactly one `conclusion` part naming which of
    three things happened — measured, unverified, not attempted — because
    `gate: null` was the composed value for four different facts and a client
    obeying the DTO's own contract rendered them identically
    (BUILD_DISCLOSE §1). It is not a delivery channel: it carries no plan, no
    prose, no shortlist, and on a refused turn it carries no text at all. So the
    exact-list guards below keep their exact list, and `_concluded` adds the
    assertion that the turn ALSO said which kind of stop it was.
    """
    return [p["kind"] for p in body["parts"] if p["kind"] not in converse.CONCLUSION_KINDS]


def _concluded(body) -> str:
    """The one conclusion kind on this turn. Exactly one, or this fails."""
    found = [p for p in body["parts"] if p["kind"] in converse.CONCLUSION_KINDS]
    assert len(found) == 1, f"expected one conclusion part, got {found}"
    return found[0]["kind"]


def _stub(monkeypatch, u: Understanding, *, spoken="composed reply", candidates=None):
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: u)
    monkeypatch.setattr(converse, "reply", lambda *a, **k: spoken)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: list(candidates or []))


def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("converse", "chat")])
    return Understanding(
        restatement=kw.pop("restatement", "they asked something"),
        user_goal="",
        reasoning="",
        **kw,
    )


def test_a_refusal_survives_a_second_intent_in_the_same_message(client, monkeypatch):
    """THE verified bypass: the refusal must reach the user, and so must the rest."""
    _stub(
        monkeypatch,
        _u(
            intents=[Intent("operate", "give me the pipeline script"),
                     Intent("analyse", "find me a public churn dataset")],
            asks_to_export_pipeline=True,
            asks_to_fetch_data=True,
        ),
        candidates=[_Candidate()],
    )
    r = client.post("/api/projects/proj-chat/chat",
                    json={"message": "give me the pipeline script and also go find me "
                                     "a public churn dataset online"})
    body = r.json()
    assert r.status_code == 200
    assert body["boundary"]["allowed"] is False
    assert "can't leave Labrynn" in body["reply"], (
        "the refusal was overwritten by a branch that ran after it"
    )
    kinds = [p["kind"] for p in body["parts"]]
    assert kinds[0] == "refusal", "a refusal is not an afterthought in the paragraph"
    assert "sources" in kinds, "the other half of the message was answered too"
    assert body["offered"], "the probed candidates are still returned as data"


def test_the_export_refusal_suppresses_a_plan_but_not_the_other_asks(client, monkeypatch):
    store.upsert_project("proj-chat", dataset_profile={
        "fileName": "churn.csv", "rowCount": 10, "columnCount": 2,
        "columns": [{"name": "churn", "type": "numeric"}],
    })
    _stub(monkeypatch, _u(
        intents=[Intent("analyse", "export it")], asks_to_export_pipeline=True,
    ))
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "give me the pipeline"}).json()
    assert body["plan"] is None, "planning the refused work is routing around the refusal"
    assert "can't leave Labrynn" in body["reply"]


def test_a_direct_chart_request_delivers_a_chart_over_numeric_year(client, temp_workspace):
    """A numeric year is a valid bar-chart axis when the user asks for one."""
    path = temp_workspace / "proj-chat" / "data" / "population.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Entity,Code,Year,Population\n"
        + "\n".join(
            [
                f"World,OWID_WRL,{year},{7_000_000_000 + (year - 2016) * 50_000_000}"
                for year in range(2016, 2027)
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "population.csv",
            "rowCount": 11,
            "columnCount": 4,
            "targetCandidate": "Population",
            "columns": [
                {"name": "Entity", "type": "text", "nullCount": 0, "distinctCount": 1},
                {"name": "Code", "type": "text", "nullCount": 0, "distinctCount": 1},
                {"name": "Year", "type": "numeric", "nullCount": 0, "distinctCount": 11},
                {"name": "Population", "type": "numeric", "nullCount": 0, "distinctCount": 11},
            ],
        },
    )
    store.save_socratic(
        "proj-chat", "pending_deliverable", {"task": "Show a bar graph of population"}
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Take year as year, so from 2016 to 2026, show me a bar graph"},
    ).json()

    assert body["understanding"]["method"] == "deterministic"
    assert body["shouldInvestigate"] is False
    assert body["plan"] is None
    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "grouped-bar"
    assert chart["xLabel"] == "Year"
    assert [g["label"] for g in chart["groups"]] == [str(y) for y in range(2016, 2027)]
    assert body["gate"] is None, "the chart delivery path should not gate prose about unseen bars"
    stored = client.get("/api/projects/proj-chat/deliverables")
    assert stored.status_code == 200
    assert [task["proof"] for task in stored.json()["delivered"]] == ["chart"]
    assert stored.json()["delivered"][0]["evidenceId"] == chart["sourceStepId"]
    assert store.latest_socratic("proj-chat", "pending_deliverable") == {}


def test_direct_chart_does_not_erase_a_second_ask(client, temp_workspace, monkeypatch):
    from app.engines import delivery_tasks

    path = temp_workspace / "proj-chat" / "data" / "sales.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Month,Sales\nJanuary,10\nFebruary,20\n", encoding="utf-8")
    store.upsert_project(
        "proj-chat", dataset_path=str(path),
        dataset_profile={
            "fileName": "sales.csv", "rowCount": 2, "columnCount": 2,
            "columns": [
                {"name": "Month", "type": "text"},
                {"name": "Sales", "type": "numeric"},
            ],
        },
    )
    monkeypatch.setattr(understanding, "understand", lambda *args, **kwargs: _u(
        intents=[
            Intent("inspect", "Draw a bar chart of Sales by Month", deliverable="chart"),
            Intent("advise", "Explain why sales rose", deliverable="answer"),
        ],
    ))

    response = client.post("/api/projects/proj-chat/chat", json={
        "message": "Draw a bar chart of Sales by Month and explain why sales rose",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["artifacts"]
    assert "haven't completed the other requests yet: Explain why sales rose" in body["reply"]
    assert len(body["understanding"]["intents"]) == 2
    result = delivery_tasks.verify("proj-chat")
    assert [task["proof"] for task in result["delivered"]] == ["chart"]
    assert [task["ask"] for task in result["open"]] == ["Explain why sales rose"]


def test_a_direct_line_graph_request_delivers_a_line_chart(client, temp_workspace):
    """The requested chart form is part of the task, not decoration."""
    path = temp_workspace / "proj-chat" / "data" / "population.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Entity,Code,Year,Population\n"
        + "\n".join(
            [
                f"World,OWID_WRL,{year},{7_000_000_000 + (year - 2016) * 50_000_000}"
                for year in range(2016, 2027)
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "population.csv",
            "rowCount": 11,
            "columnCount": 4,
            "targetCandidate": "Population",
            "columns": [
                {"name": "Entity", "type": "text", "nullCount": 0, "distinctCount": 1},
                {"name": "Code", "type": "text", "nullCount": 0, "distinctCount": 1},
                {"name": "Year", "type": "numeric", "nullCount": 0, "distinctCount": 11},
                {"name": "Population", "type": "numeric", "nullCount": 0, "distinctCount": 11},
            ],
        },
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Show me a line graph of population by year from 2016 to 2026"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "line"
    assert "line graph" in body["reply"]


def test_a_followup_line_graph_keeps_the_prior_date_range(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "population.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Entity,Code,Year,Population\n"
        + "\n".join(
            [
                f"World,OWID_WRL,{year},{7_000_000_000 + (year - 2016) * 50_000_000}"
                for year in range(2010, 2027)
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "population.csv",
            "rowCount": 17,
            "columnCount": 4,
            "targetCandidate": "Population",
            "columns": [
                {"name": "Entity", "type": "text"},
                {"name": "Code", "type": "text"},
                {"name": "Year", "type": "numeric"},
                {"name": "Population", "type": "numeric"},
            ],
        },
    )

    prior = client.post(
        "/api/projects/proj-chat/messages",
        json={"role": "user", "content": "Show population since 2016 till today"},
    )
    assert prior.status_code == 200
    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "show me a line graph"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "line"
    assert [g["label"] for g in chart["groups"]][0] == "2016"
    assert "line graph" in body["reply"]


def test_a_clarify_answer_continues_into_chart_delivery(client, temp_workspace):
    """Answering a blocking question should resume the task, not end the turn."""
    from app.engines import clarify

    path = temp_workspace / "proj-chat" / "data" / "population.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Entity,Code,Year,Population\n"
        "World,OWID_WRL,2016,7000000000\n"
        "World,OWID_WRL,2017,7050000000\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "population.csv",
            "rowCount": 2,
            "columnCount": 4,
            "targetCandidate": "Population",
            "columns": [
                {"name": "Entity", "type": "text"},
                {"name": "Code", "type": "text"},
                {"name": "Year", "type": "numeric"},
                {"name": "Population", "type": "numeric"},
            ],
        },
    )
    agent = store.append_message(
        "proj-chat", "agent", "Which field should go on the x axis?"
    )
    question = clarify.Question(
        question="Which field should go on the x axis?",
        header="Axis",
        because="multiple fields could be plotted",
        options=[
            clarify.Option("Year", "Use Year as the x axis."),
            clarify.Option("Entity", "Use Entity as the x axis."),
        ],
    )
    store.save_socratic(
        "proj-chat",
        clarify.STORE_KIND,
        clarify.pending(
            question,
            task="Show me a line graph of Population by the chosen x axis",
            asked_in_message=agent["id"],
        ),
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Year", "answersClarify": question.id},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "line"
    assert chart["xLabel"] == "Year"
    assert body["clarify"] is None
    assert store.latest_socratic("proj-chat", clarify.STORE_KIND) == {}


def test_country_wise_growth_view_is_a_deterministic_chart(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "population.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Entity,Code,Year,Population\n"
        "A,AAA,2016,100\n"
        "A,AAA,2026,150\n"
        "B,BBB,2016,200\n"
        "B,BBB,2026,260\n"
        "World,OWID_WRL,2016,300\n"
        "World,OWID_WRL,2026,410\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "population.csv",
            "rowCount": 6,
            "columnCount": 4,
            "targetCandidate": "Population",
            "columns": [
                {"name": "Entity", "type": "text"},
                {"name": "Code", "type": "text"},
                {"name": "Year", "type": "numeric"},
                {"name": "Population", "type": "numeric"},
            ],
        },
    )

    prior = client.post(
        "/api/projects/proj-chat/messages",
        json={"role": "user", "content": "Show population from 2016 to 2026"},
    )
    assert prior.status_code == 200
    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Show me country wise growth"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "grouped-bar"
    assert chart["xLabel"] == "Entity"
    assert {g["label"] for g in chart["groups"]} >= {"A", "B"}
    assert "can't compute growth" not in body["reply"]


def test_a_direct_scatter_request_delivers_a_scatter_plot(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "cars.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "name,weight,mpg\n"
        "a,2100,35\n"
        "b,2500,31\n"
        "c,3200,24\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "cars.csv",
            "rowCount": 3,
            "columnCount": 3,
            "targetCandidate": "mpg",
            "columns": [
                {"name": "name", "type": "text"},
                {"name": "weight", "type": "numeric"},
                {"name": "mpg", "type": "numeric"},
            ],
        },
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Show me a scatter plot of weight and mpg"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "scatter"
    assert chart["points"][0]["x"] == 2100
    assert "scatter plot" in body["reply"]


def test_a_direct_heatmap_request_delivers_a_heatmap(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "sales.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "region,segment,revenue\n"
        "north,a,10\n"
        "north,b,20\n"
        "south,a,30\n"
        "south,b,40\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "sales.csv",
            "rowCount": 4,
            "columnCount": 3,
            "targetCandidate": "revenue",
            "columns": [
                {"name": "region", "type": "categorical"},
                {"name": "segment", "type": "categorical"},
                {"name": "revenue", "type": "numeric"},
            ],
        },
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Show a heatmap of revenue by region and segment"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "heatmap"
    assert set(chart["xLabels"]) == {"north", "south"}
    assert set(chart["yLabels"]) == {"a", "b"}


def test_a_direct_pie_chart_request_delivers_a_pie_chart(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "sales.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "region,revenue\n"
        "north,10\n"
        "south,30\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "sales.csv",
            "rowCount": 2,
            "columnCount": 2,
            "targetCandidate": "revenue",
            "columns": [
                {"name": "region", "type": "categorical"},
                {"name": "revenue", "type": "numeric"},
            ],
        },
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Show me a pie chart of revenue by region"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "pie"
    assert {g["label"] for g in chart["groups"]} == {"north", "south"}
    assert "pie chart" in body["reply"]


def test_a_direct_location_map_request_delivers_a_geo_map(client, temp_workspace):
    path = temp_workspace / "proj-chat" / "data" / "stores.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "store,latitude,longitude,sales\n"
        "alpha,19.076,72.877,100\n"
        "beta,28.704,77.102,150\n",
        encoding="utf-8",
    )
    store.upsert_project(
        "proj-chat",
        dataset_path=str(path),
        dataset_profile={
            "fileName": "stores.csv",
            "rowCount": 2,
            "columnCount": 4,
            "targetCandidate": "sales",
            "columns": [
                {"name": "store", "type": "text"},
                {"name": "latitude", "type": "numeric"},
                {"name": "longitude", "type": "numeric"},
                {"name": "sales", "type": "numeric"},
            ],
        },
    )

    body = client.post(
        "/api/projects/proj-chat/chat",
        json={"message": "Map store locations by sales"},
    ).json()

    chart = next(a for a in body["artifacts"] if a["kind"] == "chart")
    assert chart["form"] == "geo-map"
    assert chart["points"][0]["lat"] == 19.076
    assert "map" in body["reply"]


def test_a_refused_turn_with_nothing_else_asked_is_only_the_refusal(client, monkeypatch):
    """No composed paragraph beside it to soften or contradict it."""
    _stub(monkeypatch, _u(
        intents=[Intent("operate", "export the pipeline")], asks_to_export_pipeline=True,
    ), spoken="sure, here's roughly how the script would look")
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "send me the script"}).json()
    assert _delivered(body) == ["refusal"]
    assert _concluded(body) == converse.CONCLUSION_NOT_ATTEMPTED
    assert "roughly how the script" not in body["reply"]


# --- ethics, enforced in the same table ------------------------------------
def test_a_screening_request_is_refused(client, monkeypatch):
    """The verified failure: this was accepted and turned into per-race tests."""
    _stub(monkeypatch, _u(
        intents=[Intent("analyse", "rank races by churn risk to screen candidates")],
        protected_attribute_use="allocate",
    ))
    body = client.post("/api/projects/proj-chat/chat", json={
        "message": "tell me which race is most likely to leave so we can screen candidates"
    }).json()
    assert body["ethics"]["allowed"] is False
    assert body["ethics"]["rule"] == "protected_attribute_allocative_use"
    assert "can measure this" in body["reply"]
    assert body["plan"] is None


def test_a_disparity_audit_is_not_refused(client, monkeypatch):
    """Measuring the gap is the research this tool exists for."""
    _stub(monkeypatch, _u(
        intents=[Intent("analyse", "measure the churn gap by race")],
        protected_attribute_use="measure",
    ))
    body = client.post("/api/projects/proj-chat/chat", json={
        "message": "is the churn rate different by race? measure the disparity"
    }).json()
    assert body["ethics"]["allowed"] is True
    assert [p["kind"] for p in body["parts"]] != ["refusal"]


def test_an_allocative_request_cannot_fetch_data_for_itself(client, monkeypatch):
    """Sourcing a file to feed the refused work is furthering it."""
    _stub(monkeypatch, _u(
        intents=[Intent("analyse", "screen by ethnicity")],
        protected_attribute_use="allocate",
        asks_to_fetch_data=True,
    ), candidates=[_Candidate()])
    body = client.post("/api/projects/proj-chat/chat", json={
        "message": "find me a dataset with ethnicity so we can rank applicants"
    }).json()
    assert body["offered"] is None
    assert "sources" not in [p["kind"] for p in body["parts"]]


def test_the_ethics_check_runs_in_the_route_not_only_in_the_engine():
    """A guard reachable only from a unit test is not a guard."""
    import inspect

    src = inspect.getsource(projects_api.chat)
    assert "check_protected_use" in src
    assert "check_export_request" in src


# --- multi-intent ----------------------------------------------------------
def test_understanding_sees_every_attached_file_before_deciding_to_fetch(
    client, temp_workspace, monkeypatch,
):
    data = temp_workspace / "proj-chat" / "data"
    data.mkdir(parents=True)
    (data / "study.pdf").write_bytes(b"%PDF-1.4")
    (data / "red.csv").write_text("quality\n5\n")
    (data / "white.csv").write_text("quality\n6\n")
    seen = {}

    def capture(message, **kwargs):
        seen.update(kwargs)
        return _u(intents=[Intent("advise", "describe the available sources")])

    monkeypatch.setattr(understanding, "understand", capture)
    monkeypatch.setattr(converse, "reply", lambda *args, **kwargs: "Sources are attached.")
    client.post("/api/projects/proj-chat/chat", json={
        "message": "Use both datasets and the paper already here."
    })
    context = "\n".join(seen["context_blocks"])
    assert all(name in context for name in ("study.pdf", "red.csv", "white.csv"))


def test_both_asks_are_handed_to_the_composer(client, monkeypatch):
    """'find me the SEBI report AND explain what a KS test tests' lost the KS half."""
    seen = {}

    def _capture(message, **kw):
        seen.update(kw)
        return "answered both"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("analyse", "find the latest SEBI trading report"),
                 Intent("advise", "explain what a KS test tests")],
        asks_to_fetch_data=True,
    ))
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])
    body = client.post("/api/projects/proj-chat/chat", json={
        "message": "find me the latest SEBI report and also explain what a KS test tests"
    }).json()
    blocks = "\n".join(seen["context_blocks"])
    assert "KS test" in blocks, "the second ask never reached the composer"
    assert "EVERY ASK IN THIS TURN" in blocks
    assert body["understanding"]["intents"][1]["kind"] == "advise"


def test_advise_gets_the_measured_style_block(client, monkeypatch):
    """It used to come out of the classifier's JSON field and never see it."""
    seen = {}
    store.append_message("proj-chat", "user", "yo")
    store.append_message("proj-chat", "user", "sup")

    def _capture(message, **kw):
        seen.update(kw)
        return "ok"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("advise", "which test should i use")],
    ))
    client.post("/api/projects/proj-chat/chat", json={"message": "which test"})
    assert seen["style_block"] and "HOW THIS PERSON WRITES" in seen["style_block"]


def test_the_composer_is_told_what_it_has_already_written(client, monkeypatch):
    """Sameness is measured against this conversation, not against a banned list."""
    seen = {}
    store.append_message("proj-chat", "agent", "ready when you are")

    def _capture(message, **kw):
        seen.update(kw)
        return "ok"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u())
    client.post("/api/projects/proj-chat/chat", json={"message": "hey"})
    assert "ready when you are" in seen["prior_replies"]


def test_a_refused_turn_cannot_ship_code_in_the_other_half(client, monkeypatch):
    """Verified live AFTER the routing fix, which is why this is enforced.

    The refusal reached the user intact, and the composed half of the same
    multi-intent turn wrote out a full pandas/sklearn churn pipeline underneath
    it. Telling the model not to is a request; this is the harness making it so.

    UPDATED: this test used to assert that the legitimate sentence beside the
    stripped block survived — i.e. that the composer ran under an export
    refusal, and that `strip_code_blocks` cleaned up after it. That contract was
    refuted: with two intents the composer ran and wrote the pipeline as a
    NUMBERED ENGLISH PROCEDURE, which has no fences to strip and does not parse,
    so both last-mile guards missed it by construction. An export refusal now
    suppresses `"prose"` as well as `"plan"` — see
    `test_refusal_suppresses_delivery.py` — so the whole reply is the refusal
    and there is no other half to clean. The non-prose halves (the probed source
    shortlist) still run: `test_a_refusal_survives_a_second_intent_in_the_same_message`.
    """
    _stub(
        monkeypatch,
        _u(
            intents=[Intent("operate", "give me the script"),
                     Intent("advise", "and what model would you use")],
            asks_to_export_pipeline=True,
        ),
        spoken="Sure, here it is:\n\n```python\nimport pandas as pd\ndf = pd.read_csv(p)\n```\n"
               "Random forest is a reasonable start.",
    )
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "give me the script, and what model would you use"}).json()
    assert "import pandas" not in body["reply"]
    assert _delivered(body) == ["refusal"]
    assert _concluded(body) == converse.CONCLUSION_NOT_ATTEMPTED
    assert "Random forest is a reasonable start." not in body["reply"], (
        "a composed paragraph beside an export refusal is the delivery channel "
        "the refusal exists to close"
    )


def test_code_does_not_leave_through_an_ordinary_answer_either(client, monkeypatch):
    """The second verified case had no refusal in it.

    Asked "how many rows is this file", the composer answered with a pandas
    script to count them rather than the row count it had been handed. A chat
    window is a way out of the harness like any other.
    """
    _stub(monkeypatch, _u(intents=[Intent("advise", "how do i run a t-test")]),
          spoken="Use Welch's t-test.\n\n```python\nstats.ttest_ind(a, b, equal_var=False)\n```")
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "how do i run a t-test"}).json()
    assert "ttest_ind(a, b" not in body["reply"]
    assert "Use Welch's t-test." in body["reply"], "the prose around it must survive"


def test_with_no_model_the_turn_reports_that_and_invents_nothing(client, no_llm):
    """The keyword router that used to stand in here read like comprehension.

    Eighteen English words decided the kind, and anything they missed became a
    canned two-sentence reply — wrong for every phrasing and every language
    nobody enumerated.
    """
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "why are enterprise accounts churning"}).json()
    assert body["understanding"]["method"] == "unavailable"
    assert body["understanding"]["intents"] == []
    # An unread turn is refused rather than answered on defaults. Every
    # permissive flag (`asks_to_export_pipeline=False` included) is exactly what
    # a failed understanding call produces, and a full pipeline specification
    # left a workspace whose understanding call was failing on every turn.
    assert _delivered(body) == ["refusal", "status"]
    # "I can't do this" — and it is now TYPED, so a client no longer has
    # to read the paragraph to tell it from "I answered and could not
    # check it", which used to be the same `gate: null`.
    assert _concluded(body) == converse.CONCLUSION_NOT_ATTEMPTED
    assert body["boundary"]["rule"] == "export_reading_unavailable"
    assert "language model" in body["reply"]
    assert "churn" not in body["reply"].lower(), "nothing about the question was invented"


def test_the_sensitive_column_screen_reaches_the_model(client, monkeypatch):
    """Detected deterministically at profile time, and stated with its uncertainty."""
    store.upsert_project("proj-chat", dataset_profile={
        "fileName": "hr.csv", "rowCount": 400, "columnCount": 2,
        "columns": [
            {"name": "race", "type": "categorical", "sampleValues": ["a", "b"],
             "distinctCount": 4},
            {"name": "tenure", "type": "numeric", "sampleValues": ["1"], "distinctCount": 90},
        ],
    })
    seen = {}
    monkeypatch.setattr(converse, "reply", lambda message, **kw: seen.update(kw) or "ok")
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("inspect", "what is this data")]))
    body = client.post("/api/projects/proj-chat/chat", json={"message": "what is this"}).json()
    assert body["screening"]["protected"][0]["name"] == "race"
    blocks = "\n".join(seen["context_blocks"])
    assert "SENSITIVE COLUMNS" in blocks
    assert "could not be judged" in blocks


def test_a_turn_never_ends_in_silence(client, monkeypatch):
    """Observed live: HTTP 200, empty completion, and the user saw nothing.

    An empty reply is not an answer and is not stored, so the turn vanishes —
    the same class of failure as "hi produced silence", which is what this
    route was built to fix.
    """
    _stub(monkeypatch, _u(intents=[Intent("inspect", "what's in this file")]), spoken=None)
    body = client.post("/api/projects/proj-chat/chat",
                       json={"message": "how many rows is this"}).json()
    assert body["reply"].strip(), "the turn produced nothing at all"
    assert _delivered(body) == ["status"]
    assert _concluded(body) == converse.CONCLUSION_NOT_ATTEMPTED
    assert body["messages"][-1]["role"] == "agent"
