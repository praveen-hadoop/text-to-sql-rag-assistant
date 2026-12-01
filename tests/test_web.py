from fastapi.testclient import TestClient

import main


def client(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    main._state.cache_clear()
    return TestClient(main.app)


def test_index_and_info(monkeypatch):
    c = client(monkeypatch)
    assert c.get("/").status_code == 200
    info = c.get("/api/info").json()
    assert info["mode"] == "demo"
    assert "Customer" in " ".join(info["tables"])
    assert len(info["examples"]) == 12


def test_demo_answers_every_example(monkeypatch):
    c = client(monkeypatch)
    for q in c.get("/api/info").json()["examples"]:
        a = c.post("/api/ask", json={"question": q}).json()
        assert a["ok"], (q, a["error"])
        assert a["rows"], q


def test_demo_refuses_unknown_question(monkeypatch):
    a = client(monkeypatch).post("/api/ask", json={"question": "Write me a poem about tables"}).json()
    assert not a["ok"] and a["error"].startswith("CANNOT_ANSWER")


def test_guard_endpoint(monkeypatch):
    c = client(monkeypatch)
    assert c.post("/api/guard", json={"sql": "DROP TABLE Customer"}).json()["allowed"] is False
    assert c.post("/api/guard", json={"sql": "SELECT 1; DELETE FROM Customer"}).json()["allowed"] is False
    ok = c.post("/api/guard", json={"sql": "SELECT Name FROM Product"}).json()
    assert ok["allowed"] and "LIMIT" in ok["sql"].upper() and ok["rows"]
