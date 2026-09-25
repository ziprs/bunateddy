import operator
import os
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph

from app.tools.rag_tool import RAG_TOOL_SCHEMA, rag_search
from app.tools.sql_tool import SQL_TOOL_SCHEMA, query_data_operasional


MAX_TOOL_ROUNDS = int(os.environ.get("MAX_TOOL_ROUNDS", "3"))


SQL_ALLOWED_ROLES = {"staff_finance", "supervisor"}

# Module 27: SEMUA tool ditawarkan ke SEMUA role; RBAC ditegakkan saat eksekusi di call_tool.
# (Menyembunyikan tool per role membuat model mengarang dan percobaannya tidak tercatat.)
ALL_TOOLS = [RAG_TOOL_SCHEMA, SQL_TOOL_SCHEMA]


class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]
    role: str
    called_tools: Annotated[list[dict], operator.add]


def _count_tool_rounds(messages: list[dict]) -> int:
    return sum(1 for m in messages if m.get("role") == "tool")


def build_agent(
    ollama_client,
    vector_store,
    ollama_base_url: str,
    reranker=None,
    trace=None,
    model_name: str = "llama3.2:3b",
):
    def call_model(state: AgentState) -> dict:
        generation = trace.generation(
            name="agent_call_model", model=model_name, input=state["messages"]
        ) if trace else None

        # Semua role ditawari semua tool; keputusan izin ada di call_tool.
        response_message = ollama_client.chat(state["messages"], tools=ALL_TOOLS)

        if generation:
            generation.end(output=response_message)
        return {"messages": [response_message]}

    def call_tool(state: AgentState) -> dict:
        last_message = state["messages"][-1]
        tool_messages = []
        called = []
        for call in last_message.get("tool_calls", []):
            name = call["function"]["name"]
            args = call["function"]["arguments"]

            span = trace.span(name=f"agent_tool:{name}", input=args) if trace else None

            try:
                if name == "query_data_operasional" and state.get("role") not in SQL_ALLOWED_ROLES:
                    # RBAC: tolak SEBELUM satu query pun dijalankan ke database
                    result = (
                        "Akses ditolak: role Anda tidak berwenang mengakses data "
                        "operasional. Hubungi supervisor kalau ini seharusnya diizinkan."
                    )
                    called.append({"tool": name, "diizinkan": False})
                elif name == "cari_dokumen_sop":
                    result, sumber = rag_search(
                        args["query"], vector_store, ollama_base_url, reranker=reranker
                    )
                    # "sumber" ikut mengalir lewat called_tools ke /chat -> lampiran di UI
                    called.append({"tool": name, "diizinkan": True, "sumber": sumber})
                elif name == "query_data_operasional":
                    result = query_data_operasional(**args)
                    called.append({"tool": name, "diizinkan": True})
                else:
                    result = f"Tool '{name}' tidak dikenal."
                    called.append({"tool": name, "diizinkan": False})
            except (TypeError, KeyError) as e:
                result = f"Tool '{name}' dipanggil dengan argumen tidak lengkap/tidak valid ({e}). Coba tanyakan ulang dengan lebih spesifik."
                # akses_diizinkan = keputusan RBAC (role berwenang), bukan keberhasilan eksekusi
                called.append({"tool": name, "diizinkan": True})

            if span:
                span.end(output={"result": result[:300], "diizinkan": called[-1]["diizinkan"]})
            tool_messages.append({"role": "tool", "content": result, "tool_call_id": call.get("id"), "name": name})
        return {"messages": tool_messages, "called_tools": called}

    def force_answer(state: AgentState) -> dict:
        generation = trace.generation(
            name="agent_force_answer", model=model_name, input=state["messages"]
        ) if trace else None

        response_message = ollama_client.chat(state["messages"])  # tanpa parameter tools

        if generation:
            generation.end(output=response_message)
        return {"messages": [response_message]}

    def should_continue(state: AgentState) -> str:
        last_message = state["messages"][-1]
        if last_message.get("tool_calls"):
            if _count_tool_rounds(state["messages"]) >= MAX_TOOL_ROUNDS:
                return "force_answer"
            return "call_tool"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("call_model", call_model)
    graph.add_node("call_tool", call_tool)
    graph.add_node("force_answer", force_answer)
    graph.set_entry_point("call_model")
    graph.add_conditional_edges(
        "call_model",
        should_continue,
        {"call_tool": "call_tool", "force_answer": "force_answer", END: END},
    )
    graph.add_edge("call_tool", "call_model")
    graph.add_edge("force_answer", END)

    return graph.compile()
