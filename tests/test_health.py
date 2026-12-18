"""第一个测试：确认 /health 能正常返回。"""
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200          # TODO-1: 暂时改成 404 跑一次看失败长什么样，再改回 200
    body = r.json()
    assert body["status"] == "ok"        # TODO-2: 在下面补一行，断言 body 里有 "db" 这个字段
    assert "db" in body
    print(body)


def test_ask_empty_question():
    r = client.post("/ask", json={"question": ""})
    assert r.status_code == 422
    # TODO: 在下面补一行 print(r.json())，看看拦下时返回了什么
    print(r.json())
def test_create_device_duplicate():
    r = client.post("/devices", json={"device_code": "EQ-001", "name": "重复编码测试"})
    assert r.status_code == 409
    # TODO: 在下面补一行 print(r.json())，看看返回了什么
    print(r.json())
def test_ask_structured():
    r = client.post("/ask?version=v2", json={"question": "那个主轴老响的机器是谁修的？"})
    body = r.json()
    docs = [s["doc"] for s in body["sources"]]
    assert r.status_code == 200
    assert body["version"] == "v2"
    # TODO-1: 补一行，断言答案里有关键事实 "张三"
    # TODO-2: 补一行，断言 "维修记录.txt" 在 docs 里
    print(body["answer"], docs)


