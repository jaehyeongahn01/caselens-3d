"""Backend endpoints added for the redesigned viewer: patient panel values and the local feedback log."""
import json
from fastapi.testclient import TestClient
from caselens_server.server import create_app
HOST = "http://127.0.0.1:8000"
def client(tmp_path):
    return TestClient(create_app(port=8000, feedback_path=tmp_path / "out" / "fb.jsonl"), base_url=HOST)
def test_patient_values_come_from_clinical_table(tmp_path):
    r = client(tmp_path).get("/api/patient/ReMIND-013")
    assert r.status_code == 200
    p = r.json()
    assert (p["sex"], p["age"], p["diagnosis"], p["who_grade"]) == ("Male", 28, "Astrocytoma", "3")
    assert p["tumor_location"] == "Left Temporal" and p["preop_volume_ml"] == 35.3
def test_patient_rejects_bad_ids(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/patient/BraTS-GLI-02132-100").status_code == 404
    assert c.get("/api/patient/ReMIND-999").status_code == 404
    assert c.get("/api/patient/ReMIND-013", headers={"Origin": "http://evil.example"}).status_code == 403
def test_feedback_is_appended_as_jsonl(tmp_path):
    c = client(tmp_path)
    body = {"rating": "up", "question": "질문", "answer": "답변", "case_id": "ReMIND-013_pre"}
    assert c.post("/api/feedback", json=body).status_code == 200
    assert c.post("/api/feedback", json={**body, "rating": "down"}).status_code == 200
    lines = (tmp_path / "out" / "fb.jsonl").read_text(encoding="utf-8").splitlines()
    recs = [json.loads(x) for x in lines]
    assert [r["rating"] for r in recs] == ["up", "down"] and recs[0]["question"] == "질문" and "ts" in recs[0]
def test_feedback_validation(tmp_path):
    c = client(tmp_path)
    assert c.post("/api/feedback", json={"rating": "meh", "question": "q", "answer": "a"}).status_code == 422
    assert c.post("/api/feedback", json={"rating": "up", "question": "", "answer": "a"}).status_code == 422
    assert c.post("/api/feedback", json={"rating": "up", "question": "q", "answer": "a", "x": 1}).status_code == 422
    assert c.post("/api/feedback", json={"rating": "up", "question": "q", "answer": "a"}, headers={"Origin": "http://evil.example"}).status_code == 403
