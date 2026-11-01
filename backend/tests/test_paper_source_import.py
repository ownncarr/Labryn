from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import store
from app.engines import acquire, extract
from app.main import app


def test_direct_paper_url_is_read_without_replacing_dataset(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    project_id = "paper-import"
    dataset = tmp_path / project_id / "data" / "measurements.csv"
    dataset.parent.mkdir(parents=True)
    dataset.write_text("x,y\n1,2\n")
    paper = dataset.with_name("study.pdf")
    paper.write_bytes(b"%PDF-1.4\n%%EOF")
    store.upsert_project(project_id, name="Paper", dataset_path=str(dataset))
    provenance = SimpleNamespace(to_dict=lambda: {"url": "https://example.org/study.pdf"})
    monkeypatch.setattr(acquire, "download", lambda url, pid: (str(paper), provenance))
    monkeypatch.setattr(extract, "read_document", lambda path, project_id: {
        "ok": True, "summary": "Two groups and a comparison.",
    })

    response = TestClient(app).post(
        f"/api/projects/{project_id}/sources/import",
        json={"url": "https://example.org/study.pdf"},
    )
    assert response.status_code == 200
    assert response.json()["kind"] == "document"
    assert response.json()["path"] == "data/study.pdf"
    assert store.get_project(project_id)["datasetPath"] == str(dataset)


def test_direct_data_url_profiles_before_attachment(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    project_id = "data-import"
    data = tmp_path / project_id / "data" / "rows.csv"
    data.parent.mkdir(parents=True)
    data.write_text("x,y\n1,2\n")
    store.upsert_project(project_id, name="Data")
    provenance = SimpleNamespace(to_dict=lambda: {"url": "https://example.org/rows.csv"})
    monkeypatch.setattr(acquire, "download", lambda url, pid: (str(data), provenance))
    monkeypatch.setattr(acquire, "verify", lambda path: {"fileName": "rows.csv", "rowCount": 1})

    response = TestClient(app).post(
        f"/api/projects/{project_id}/sources/import",
        json={"url": "https://example.org/rows.csv"},
    )
    assert response.status_code == 200
    assert response.json()["kind"] == "dataset"
    assert store.get_project(project_id)["datasetPath"] == str(data)


def test_uploading_prose_paper_keeps_the_existing_dataset(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    project_id = "paper-upload"
    dataset = tmp_path / project_id / "data" / "observations.csv"
    dataset.parent.mkdir(parents=True)
    dataset.write_text("x,y\n1,2\n")
    store.upsert_project(project_id, name="Research", dataset_path=str(dataset))
    monkeypatch.setattr(extract, "read_document", lambda path, project_id: {
        "ok": True, "summary": "A method without a table.", "datasetPath": "",
    })

    response = TestClient(app).post(
        "/api/datasets/upload",
        data={"projectId": project_id},
        files={"file": ("paper.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
    )
    assert response.status_code == 200
    assert response.json()["referenceOnly"] is True
    assert store.get_project(project_id)["datasetPath"] == str(dataset)
    assert (dataset.parent / "paper.pdf").is_file()


def test_reproduction_page_names_a_paper_imported_to_the_data_folder(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    project_id = "paper-reproduction-listing"
    paper = tmp_path / project_id / "data" / "study.pdf"
    paper.parent.mkdir(parents=True)
    paper.write_bytes(b"%PDF-1.4\n%%EOF")
    store.upsert_project(project_id, name="Research")

    response = TestClient(app).get(f"/api/projects/{project_id}/reproduction")
    assert response.status_code == 200
    assert "data/study.pdf" in response.json()["documents"]
