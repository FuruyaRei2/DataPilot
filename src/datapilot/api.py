"""Local analytics UI and session-scoped LangGraph API."""

import json
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError
from pydantic import BaseModel, Field
from redis import Redis, RedisError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from datapilot.agent import DataPilotAgent
from datapilot.database.executor import execute_query
from datapilot.database.schema import reflect_schema
from datapilot.retrieval.search import Retriever

app = FastAPI(title="DataPilot")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
store = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"),
                       decode_responses=True, socket_timeout=3, socket_connect_timeout=3)
TTL = 3600
COOKIE = "dp_session"


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    mode: Literal["full", "bm25", "dense", "hybrid", "rerank"] = "full"


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method in ("POST", "DELETE") and request.headers.get("x-datapilot") != "1":
        return JSONResponse({"detail": "缺少本地请求头"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(RedisError)
@app.exception_handler(SQLAlchemyError)
@app.exception_handler(APIError)
@app.exception_handler(ValueError)
def unavailable(request, exc):
    if isinstance(exc, RedisError):
        message = "Redis 会话服务暂不可用。"
    elif isinstance(exc, APIError):
        message = "模型请求失败，请检查服务或 API 额度。"
    else:
        message = "请检查数据库只读配置及所选模式的模型文件。"
    return JSONResponse({"detail": message}, status_code=503)


@lru_cache(maxsize=1)
def schema():
    return reflect_schema()


@lru_cache(maxsize=1)
def index():
    return Retriever(schema())


def session_key(request, response):
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch("[a-f0-9]{64}", token):
        token = secrets.token_hex(32)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=TTL)
    return "dp:chat:" + token


@app.get("/api/health")
def health():
    store.ping()
    reflect_schema()
    return {"status": "ok"}


@app.get("/api/overview")
def overview():
    cached = store.get("dp:overview")
    if cached:
        return json.loads(cached)
    body = {}
    for key, expr, order in [
        ("months", "DATE_FORMAT(o.order_time,'%Y-%m')", "label"),
        ("regions", "o.region", "sales DESC"),
    ]:
        sql = f"""SELECT {expr} AS label, SUM(i.unit_price*i.quantity) AS sales,
                   COUNT(DISTINCT o.order_id) AS orders FROM orders o
                   JOIN order_items i ON o.order_id=i.order_id WHERE o.status='paid'
                   GROUP BY label ORDER BY {order}"""
        body[key] = execute_query(sql, schema())["rows"]
    store.setex("dp:overview", 60, json.dumps(body))
    return body


@app.get("/api/history")
def history(request: Request, response: Response):
    key = session_key(request, response)
    data = json.loads(store.get(key) or "{}")
    return data.get("history", [])


@app.delete("/api/history")
def clear(request: Request, response: Response):
    key = session_key(request, response)
    with store.lock(key + ":lock", timeout=10, blocking_timeout=1):
        store.delete(key)
    response.delete_cookie(COOKIE)
    return {"cleared": True}


@app.post("/api/chat")
def chat(body: Question, request: Request, response: Response):
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "请输入问题")
    key = session_key(request, response)
    lock = store.lock(key + ":lock", timeout=600, blocking=False)
    if not lock.acquire():
        raise HTTPException(409, "当前会话正在处理上一条问题")
    try:
        data = json.loads(store.get(key) or "{}")
        agent = DataPilotAgent(schema=schema(), retriever=index() if body.mode != "full" else None,
                               retrieval=body.mode, verbose=False)
        agent.messages.extend(data.get("messages", []))
        answer = agent.run(question)
        record = {"question": question, "answer": answer, "mode": body.mode,
                  "steps": agent.turn.path, "hits": agent.turn.hits,
                  "results": agent.turn.results}
        data = {"messages": agent.messages[1:],
                "history": (data.get("history", []) + [record])[-agent.max_history_turns:]}
        if not lock.owned():
            raise HTTPException(409, "会话锁过期，请重试")
        store.setex(key, TTL, json.dumps(data, ensure_ascii=False))
        return record
    finally:
        if lock.owned():
            lock.release()


app.mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True))
