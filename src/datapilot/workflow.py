"""One graph invocation represents one question. Only completed state is committed."""

import json
from dataclasses import dataclass, field, replace
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


@dataclass
class Turn:
    results: list = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    calls: int = 0
    model_steps: int = 0
    path: list[str] = field(default_factory=list)
    hits: list[str] = field(default_factory=list)


class State(TypedDict):
    messages: list[dict]
    turn: Turn
    answer: str
    failed: bool


def build_graph(agent):
    def retrieve(state):
        messages = state["messages"]
        prompt, hits = agent.retrieve(messages)
        return {"messages": [{"role": "system", "content": prompt}, *messages[1:]],
                "turn": Turn(path=["retrieve"], hits=hits)}

    def decide(state):
        messages, turn = state["messages"], state["turn"]
        msg = agent.llm.chat_with_tools(messages=messages, tools=agent.tools)
        turn = replace(turn, model_steps=turn.model_steps + 1, path=turn.path + ["decide"])
        reply = {"role": "assistant", "content": msg.content}
        if msg.tool_calls:
            reply["tool_calls"] = [c.model_dump(include={"id", "type", "function"})
                                   for c in msg.tool_calls]
        else:
            reply["content"] = msg.content or "未获得有效回答。"
            if turn.errors and not turn.results:
                reply["content"] = "查询未成功，无法确认结果。" + turn.errors[-1]
        return {"turn": turn, "messages": messages + [reply]}

    def tools(state):
        history, old = state["messages"], state["turn"]
        turn = replace(old, results=old.results.copy(), errors=old.errors.copy(),
                       path=old.path + ["tools"])
        replies = []
        for call in history[-1]["tool_calls"]:
            fn = call["function"]
            turn.calls += 1
            try:
                if not agent.csv and turn.calls > agent.max_sql_attempts:
                    raise ValueError("已达到查询次数上限")
                result = agent._execute(fn["name"], fn["arguments"])
                turn.results.append(result)
                if agent.verbose:
                    print("工具", fn["name"], "→", result if agent.csv else result["sql"])
            except (ValueError, TypeError) as exc:
                turn.errors.append(str(exc))
                result = {"error": str(exc), "action": "请根据表结构及错误提示修正参数后重试"}
                if agent.verbose:
                    print("工具反馈：", exc)
            replies.append({"role": "tool", "tool_call_id": call["id"],
                            "content": json.dumps(result, ensure_ascii=False)})
        return {"turn": turn, "messages": history + replies,
                "failed": len(turn.errors) > len(old.errors)}

    def recover(state):
        history = state["messages"]
        turn = state["turn"]
        return {"turn": replace(turn, path=turn.path + ["recover"]),
                "messages": [{"role": "system", "content": agent.system_prompt}, *history[1:]]}

    def route(state):
        turn = state["turn"]
        if turn.model_steps >= agent.max_steps or (
            not agent.csv and state["failed"] and turn.calls >= agent.max_sql_attempts
        ):
            return "finish"
        return "recover" if state["failed"] else "decide"

    def finish(state):
        history, turn = state["messages"], state["turn"]
        if history[-1]["role"] == "tool":
            history = history + [{"role": "assistant", "content": "已达到执行上限，请缩小问题范围。"}]
        return {"answer": history[-1]["content"], "messages": history,
                "turn": replace(turn, path=turn.path + ["finish"])}

    graph = StateGraph(State)
    for node in (retrieve, decide, tools, recover, finish):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "retrieve" if agent.retriever else "decide")
    graph.add_edge("retrieve", "decide")
    graph.add_conditional_edges("decide", lambda s: "tools" if s["messages"][-1].get("tool_calls")
                                else "finish", ["tools", "finish"])
    graph.add_conditional_edges("tools", route, ["decide", "recover", "finish"])
    graph.add_edge("recover", "decide")
    graph.add_edge("finish", END)
    return graph.compile()
