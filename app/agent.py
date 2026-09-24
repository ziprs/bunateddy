import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph

from app.tools.rag_tool import RAG_TOOL_SCHEMA, rag_search


class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]


def build_agent(
    ollama_client,
    vector_store,
    ollama_base_url: str,
    reranker=None,
    trace=None,
    model_name: str = "llama3.2:3b",
):
    tools_schema = [RAG_TOOL_SCHEMA]

    def call_model(state: AgentState) -> dict:
        generation = trace.generation(
            name="agent_call_model", model=model_name, input=state["messages"]
        ) if trace else None

        response_message = ollama_client.chat(state["messages"], tools=tools_schema)

        if generation:
            generation.end(output=response_message)
        return {"messages": [response_message]}

    def call_tool(state: AgentState) -> dict:
        last_message = state["messages"][-1]
        tool_messages = []
        for call in last_message.get("tool_calls", []):
            name = call["function"]["name"]
            args = call["function"]["arguments"]

            span = trace.span(name=f"agent_tool:{name}", input=args) if trace else None

            if name == "cari_dokumen_sop":
                result = rag_search(args["query"], vector_store, ollama_base_url, reranker=reranker)
            else:
                result = f"Tool '{name}' tidak dikenal."

            if span:
                span.end(output={"result": result[:300]})
            tool_messages.append({"role": "tool", "content": result})
        return {"messages": tool_messages}

    def should_continue(state: AgentState) -> str:
        last_message = state["messages"][-1]
        if last_message.get("tool_calls"):
            return "call_tool"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("call_model", call_model)
    graph.add_node("call_tool", call_tool)
    graph.set_entry_point("call_model")
    graph.add_conditional_edges(
        "call_model", should_continue, {"call_tool": "call_tool", END: END}
    )
    graph.add_edge("call_tool", "call_model")

    return graph.compile()
