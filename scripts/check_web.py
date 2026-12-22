"""Run inside the web container. Isolated cookies, real Redis/MySQL, replayed model."""

from unittest.mock import patch

from fastapi.testclient import TestClient
from openai.types.chat import ChatCompletionMessage

from datapilot.api import app


def replay(self, messages, tools):
    if messages[-1]["role"] == "tool":
        return ChatCompletionMessage(role="assistant", content="回放完成")
    return ChatCompletionMessage(role="assistant", tool_calls=[{
        "id": f"c{len(messages)}", "type": "function",
        "function": {"name": "query_sales", "arguments": '{"sql":"SELECT COUNT(*) AS n FROM orders"}'},
    }])


def check():
    headers = {"X-DataPilot": "1"}
    with TestClient(app) as a, TestClient(app) as b:
        assert a.get("/api/health").status_code == 200
        assert len(a.get("/api/overview").json()["months"]) == 12
        assert a.get("/api/history").json() == []
        assert a.post("/api/chat", json={}).status_code == 403
        with patch("datapilot.llm.LLMClient.chat_with_tools", replay):
            for mode in ("full", "bm25", "dense", "hybrid", "rerank", "full"):
                response = a.post("/api/chat", headers=headers,
                                  json={"question": "总订单数量？", "mode": mode})
                assert response.status_code == 200, response.text
                body = response.json()
                assert body["results"][0]["rows"][0]["n"] == 20000
                assert "tools" in body["steps"]
                print(mode, body["steps"])
        assert len(a.get("/api/history").json()) == 5
        assert b.get("/api/history").json() == []
        assert a.delete("/api/history", headers=headers).status_code == 200
        assert a.get("/api/history").json() == []
        print("Redis history, isolation and reset OK")


if __name__ == "__main__":
    check()
