from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from ui.api_client import ApiError, CodeLensApiClient
from ui.styles import APP_CSS


st.set_page_config(
    page_title="CodeLens AI",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(APP_CSS, unsafe_allow_html=True)


# -----------------------------
# Session state
# -----------------------------
DEFAULTS = {
    "api_base_url": "http://127.0.0.1:8000",
    "project_id": "",
    "project_name": "",
    "project_status": None,
    "rag_ready": False,
    "slides_response": None,
    "chat_messages": [],
    "last_provider": "",
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


def api() -> CodeLensApiClient:
    return CodeLensApiClient(st.session_state.api_base_url)


def show_error(error: Exception) -> None:
    st.error(str(error))


def require_project_id() -> str | None:
    project_id = st.session_state.project_id.strip()
    if not project_id:
        st.warning("اختار أو ارفع project الأول.")
        return None
    return project_id


def set_project(project_id: str, project_name: str = "") -> None:
    st.session_state.project_id = project_id
    if project_name:
        st.session_state.project_name = project_name
    st.session_state.rag_ready = False
    st.session_state.slides_response = None
    st.session_state.chat_messages = []


def refresh_status(silent: bool = False) -> None:
    project_id = require_project_id()
    if not project_id:
        return
    try:
        st.session_state.project_status = api().get_status(project_id)
        if not silent:
            st.success("Project status loaded.")
    except Exception as ex:
        show_error(ex)


def safe_metric_value(value: Any) -> str:
    if value is None:
        return "0"
    return str(value)


def render_project_metrics(status: Dict[str, Any] | None) -> None:
    if not status:
        st.info("لسه مفيش project متحمّل.")
        return

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Files", safe_metric_value(status.get("total_files")))
    c2.metric("Symbols", safe_metric_value(status.get("total_symbols")))
    c3.metric("Chunks", safe_metric_value(status.get("total_chunks")))
    c4.metric("Graph Nodes", safe_metric_value(status.get("total_graph_nodes")))
    c5.metric("Graph Edges", safe_metric_value(status.get("total_graph_edges")))

    analysis_status = status.get("analysis_status") or "unknown"
    status_text = status.get("status") or "unknown"

    st.markdown(
        f"""
        <div class="small-muted">
        Project ID: <code>{status.get('project_id')}</code><br>
        Project status: <span class="badge-blue">{status_text}</span>
        Analysis: <span class="badge-ok">{analysis_status}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def make_graphviz_dot(graph: Dict[str, Any], limit: int = 80) -> str:
    nodes = graph.get("nodes", [])[:limit]
    node_ids = {node.get("id") for node in nodes}
    edges = [edge for edge in graph.get("edges", []) if edge.get("from") in node_ids and edge.get("to") in node_ids]
    edges = edges[:140]

    lines = ["digraph G {", "rankdir=LR;", "node [shape=box, style=rounded, fontsize=10];"]

    for node in nodes:
        node_id = str(node.get("id", "")).replace('"', "'")
        label = str(node.get("label") or node.get("id") or "node").replace('"', "'")
        node_type = node.get("type", "")
        color = "#38bdf8" if node_type == "file" else "#22c55e" if "function" in node_type else "#f59e0b"
        lines.append(f'"{node_id}" [label="{label}", color="{color}"];')

    for edge in edges:
        src = str(edge.get("from", "")).replace('"', "'")
        dst = str(edge.get("to", "")).replace('"', "'")
        label = str(edge.get("type") or edge.get("label") or "").replace('"', "'")
        lines.append(f'"{src}" -> "{dst}" [label="{label}"];')

    lines.append("}")
    return "\n".join(lines)


def render_sources(sources: List[Dict[str, Any]]) -> None:
    if not sources:
        st.caption("No sources returned.")
        return

    with st.expander("Sources", expanded=True):
        for source in sources:
            file_path = source.get("file", "unknown")
            start = source.get("start_line")
            end = source.get("end_line")
            symbol = source.get("symbol_name") or ""
            score = source.get("score", 0)
            preview = source.get("content_preview", "")
            st.markdown(
                f"""
                <div class="source-box">
                    <b>{file_path}</b> &nbsp; <span class="badge-blue">lines {start}-{end}</span><br>
                    <span class="small-muted">symbol: {symbol} · score: {score:.3f}</span><br>
                    <span class="small-muted">{preview}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_slide_outline(outline: List[Dict[str, Any]]) -> None:
    if not outline:
        st.caption("No outline generated yet.")
        return

    for index, slide in enumerate(outline, start=1):
        title = slide.get("title", f"Slide {index}")
        bullets = slide.get("bullets") or slide.get("bullet_points") or []
        notes = slide.get("speaker_notes") or ""
        bullet_html = "".join(f"<li>{bullet}</li>" for bullet in bullets)
        st.markdown(
            f"""
            <div class="slide-card">
                <b>Slide {index}: {title}</b>
                <ul>{bullet_html}</ul>
                <span class="small-muted">{notes}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


# -----------------------------
# Sidebar
# -----------------------------
st.sidebar.title("CodeLens AI")
st.sidebar.caption("Streamlit UI connected to your local FastAPI backend.")

st.session_state.api_base_url = st.sidebar.text_input(
    "Backend API URL",
    value=st.session_state.api_base_url,
    help="مثال: http://127.0.0.1:8000",
)

if st.sidebar.button("Test Backend", use_container_width=True):
    try:
        health = api().health()
        st.sidebar.success(f"Backend OK: {health}")
    except Exception as ex:
        st.sidebar.error(str(ex))

st.sidebar.divider()

st.session_state.project_id = st.sidebar.text_input(
    "Current Project ID",
    value=st.session_state.project_id,
    placeholder="paste project_id here",
)

c_side_1, c_side_2 = st.sidebar.columns(2)
if c_side_1.button("Load", use_container_width=True):
    refresh_status()
if c_side_2.button("Clear", use_container_width=True):
    for key in ["project_id", "project_name", "project_status", "rag_ready", "slides_response", "chat_messages"]:
        st.session_state[key] = DEFAULTS[key]
    st.rerun()

st.sidebar.divider()
st.sidebar.markdown("### Runtime")
st.sidebar.caption("لو Kaggle مربوط، خلي use LLM مفعّل في الشات. لو بتجرب Local فقط، اقفله.")


# -----------------------------
# Header
# -----------------------------
st.markdown(
    """
    <div class="hero-card">
        <h1 style="margin-bottom:0.15rem;">CodeLens AI</h1>
        <div class="small-muted">
            Upload a codebase, analyze it, chat with it using RAG, and generate a lightweight project slide deck.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

render_project_metrics(st.session_state.project_status)


# -----------------------------
# Main Tabs
# -----------------------------
tabs = st.tabs([
    "1 Upload / Import",
    "2 Analysis",
    "3 RAG Chat",
    "4 Slides",
    "5 Project Data",
])


# -----------------------------
# Tab 1: Upload / Import
# -----------------------------
with tabs[0]:
    st.subheader("Upload or Import Project")

    upload_col, github_col = st.columns(2)

    with upload_col:
        st.markdown("### Upload ZIP / Files")
        project_name = st.text_input("Project name", placeholder="my_project", key="upload_project_name")
        auto_analyze = st.checkbox("Run analysis automatically", value=True, key="upload_auto_analyze")
        uploaded_files = st.file_uploader(
            "Upload a ZIP file or multiple source files",
            accept_multiple_files=True,
            type=None,
            key="project_files",
        )

        if st.button("Upload Project", type="primary", use_container_width=True):
            if not uploaded_files:
                st.warning("اختار ZIP أو ملفات الأول.")
            else:
                with st.spinner("Uploading and analyzing project..."):
                    try:
                        response = api().upload_project(uploaded_files, project_name, auto_analyze)
                        set_project(response["project_id"], response.get("name", ""))
                        refresh_status(silent=True)
                        st.success("Project uploaded successfully.")
                        st.json(response)
                    except Exception as ex:
                        show_error(ex)

    with github_col:
        st.markdown("### Import Public GitHub Repo")
        repo_url = st.text_input(
            "GitHub repo URL",
            placeholder="https://github.com/user/repo.git",
            key="github_repo_url",
        )
        github_project_name = st.text_input("Project name", placeholder="github_project", key="github_project_name")
        github_auto_analyze = st.checkbox("Run analysis automatically", value=True, key="github_auto_analyze")

        if st.button("Import GitHub Repo", type="primary", use_container_width=True):
            if not repo_url.strip():
                st.warning("اكتب GitHub repo URL الأول.")
            else:
                with st.spinner("Cloning and analyzing repo..."):
                    try:
                        response = api().import_github(repo_url, github_project_name, github_auto_analyze)
                        set_project(response["project_id"], response.get("name", ""))
                        refresh_status(silent=True)
                        st.success("GitHub project imported successfully.")
                        st.json(response)
                    except Exception as ex:
                        show_error(ex)


# -----------------------------
# Tab 2: Analysis
# -----------------------------
with tabs[1]:
    st.subheader("Static Analysis")

    col_a, col_b, col_c = st.columns(3)
    if col_a.button("Refresh Status", use_container_width=True):
        refresh_status()

    if col_b.button("Run Analysis Again", use_container_width=True):
        project_id = require_project_id()
        if project_id:
            with st.spinner("Running static analysis..."):
                try:
                    result = api().run_analysis(project_id)
                    refresh_status(silent=True)
                    st.success("Analysis completed.")
                    st.json(result)
                except Exception as ex:
                    show_error(ex)

    if col_c.button("Build RAG Index", type="primary", use_container_width=True):
        project_id = require_project_id()
        if project_id:
            with st.spinner("Building FAISS index..."):
                try:
                    result = api().build_rag_index(project_id)
                    st.session_state.rag_ready = True
                    st.success("RAG index ready.")
                    st.json(result)
                except Exception as ex:
                    show_error(ex)

    st.divider()

    project_id = st.session_state.project_id.strip()
    if project_id:
        view_col_1, view_col_2 = st.columns([1.2, 1])

        with view_col_1:
            st.markdown("### Dependency Graph")
            if st.button("Load Graph", use_container_width=True):
                with st.spinner("Loading graph..."):
                    try:
                        graph = api().get_graph(project_id)
                        st.session_state["graph_data"] = graph
                    except Exception as ex:
                        show_error(ex)

            graph_data = st.session_state.get("graph_data")
            if graph_data:
                st.caption(f"Nodes: {graph_data.get('summary', {}).get('total_nodes')} · Edges: {graph_data.get('summary', {}).get('total_edges')}")
                try:
                    st.graphviz_chart(make_graphviz_dot(graph_data), use_container_width=True)
                except Exception:
                    st.json(graph_data.get("summary", graph_data))

        with view_col_2:
            st.markdown("### Complexity Hotspots")
            if st.button("Load Complexity", use_container_width=True):
                with st.spinner("Loading complexity..."):
                    try:
                        complexity = api().get_complexity(project_id)
                        st.session_state["complexity_data"] = complexity
                    except Exception as ex:
                        show_error(ex)

            complexity_data = st.session_state.get("complexity_data")
            if complexity_data:
                df = pd.DataFrame(complexity_data)
                if not df.empty:
                    if "complexity" in df.columns:
                        df = df.sort_values("complexity", ascending=False)
                    st.dataframe(df.head(15), use_container_width=True, hide_index=True)
                else:
                    st.info("No complexity data found.")


# -----------------------------
# Tab 3: RAG Chat
# -----------------------------
with tabs[2]:
    st.subheader("Chat with Project")

    project_id = st.session_state.project_id.strip()
    if not project_id:
        st.info("ارفع project أو حط project_id الأول.")
    else:
        settings_col_1, settings_col_2, settings_col_3 = st.columns([1, 1, 1])
        top_k = settings_col_1.slider("Top K chunks", min_value=1, max_value=10, value=5)
        use_llm = settings_col_2.toggle("Use Kaggle/Remote LLM", value=True)
        if settings_col_3.button("Build / Rebuild RAG Index", use_container_width=True):
            with st.spinner("Building RAG index..."):
                try:
                    result = api().build_rag_index(project_id)
                    st.session_state.rag_ready = True
                    st.success("RAG index ready.")
                    st.json(result)
                except Exception as ex:
                    show_error(ex)

        st.caption("لو use LLM مقفول، الرد هيبقى Retrieval-only. لو مفتوح، الـ backend هيبعت الـ context لـ Kaggle/ngrok.")

        for message in st.session_state.chat_messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                if message.get("sources"):
                    render_sources(message["sources"])

        question = st.chat_input("Ask about the uploaded project...")
        if question:
            st.session_state.chat_messages.append({"role": "user", "content": question})
            with st.chat_message("user"):
                st.markdown(question)

            with st.chat_message("assistant"):
                with st.spinner("Retrieving context and generating answer..."):
                    try:
                        response = api().ask(project_id, question, top_k=top_k, use_llm=use_llm)
                        answer = response.get("answer", "")
                        provider = response.get("provider", "unknown")
                        model_name = response.get("model_name") or ""
                        sources = response.get("sources", [])
                        st.session_state.last_provider = provider

                        st.markdown(answer)
                        st.caption(f"Provider: {provider} · Model: {model_name}")
                        render_sources(sources)

                        st.session_state.chat_messages.append(
                            {
                                "role": "assistant",
                                "content": answer + f"\n\n_Provider: {provider} · Model: {model_name}_",
                                "sources": sources,
                            }
                        )
                    except Exception as ex:
                        show_error(ex)

        history_col_1, history_col_2 = st.columns(2)
        if history_col_1.button("Load Saved Chat History", use_container_width=True):
            try:
                history = api().get_chat_history(project_id)
                st.session_state["saved_history"] = history
                st.success(f"Loaded {len(history)} saved messages.")
            except Exception as ex:
                show_error(ex)

        if history_col_2.button("Clear UI Chat", use_container_width=True):
            st.session_state.chat_messages = []
            st.rerun()

        if st.session_state.get("saved_history"):
            with st.expander("Saved Chat History"):
                for item in st.session_state["saved_history"]:
                    st.markdown(f"**Q:** {item.get('question')}")
                    st.markdown(f"**A:** {item.get('answer')}")
                    st.caption(f"Provider: {item.get('provider')} · {item.get('created_at')}")
                    st.divider()


# -----------------------------
# Tab 4: Slides
# -----------------------------
with tabs[3]:
    st.subheader("Generate Slides")

    project_id = st.session_state.project_id.strip()
    if not project_id:
        st.info("ارفع project أو حط project_id الأول.")
    else:
        st.markdown(
            """
            <div class="small-muted">
            الزرار ده بيعمل PPTX من Project Brain. لو فعلت LLM، الباك إند هيبعت كل code chunks لـ Kaggle/Mistral على batches،
            وبعدها يولد 7 slides ثابتين: Overview, Modules, Architecture, Data Flow, Functions, Complexity, Recommendations.
            </div>
            """,
            unsafe_allow_html=True,
        )

        slide_col_1, slide_col_2, slide_col_3 = st.columns(3)
        max_slides = 7
        slide_col_1.info("Slides count: 7 fixed slides")
        slides_use_llm = slide_col_2.toggle("Use Mistral/Qwen project brain", value=True)
        include_recommendations = slide_col_3.toggle("Include recommendations", value=True)

        if st.button("Build / Refresh Project Brain", use_container_width=True):
            with st.spinner("Building Project Brain from all code chunks..."):
                try:
                    brain = api().build_project_brain(project_id=project_id, use_llm=slides_use_llm, force=True)
                    coverage = brain.get("coverage", {})
                    st.success(f"Project Brain ready. Chunks analyzed: {coverage.get('analyzed_chunks')}")
                except Exception as ex:
                    show_error(ex)

        if st.button("Generate Project Slides", type="primary", use_container_width=True):
            with st.spinner("Generating PPTX deck from Project Brain..."):
                try:
                    response = api().generate_slides(
                        project_id=project_id,
                        max_slides=max_slides,
                        use_llm=slides_use_llm,
                        include_recommendations=include_recommendations,
                    )
                    st.session_state.slides_response = response
                    st.success("Slides generated successfully.")
                except Exception as ex:
                    show_error(ex)

        slides_response = st.session_state.slides_response
        if slides_response:
            st.markdown(
                f"""
                <div class="metric-card">
                    <b>Status:</b> {slides_response.get('status')}<br>
                    <b>Total slides:</b> {slides_response.get('total_slides')}<br>
                    <span class="small-muted">{slides_response.get('pptx_path')}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            outline = slides_response.get("outline") or []
            st.markdown("### Slide Outline")
            render_slide_outline(outline)

            try:
                pptx_bytes = api().download_slides(project_id)
                st.download_button(
                    "Download PPTX",
                    data=pptx_bytes,
                    file_name="CodeLens_Project_Explanation_Deck.pptx",
                    mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    use_container_width=True,
                )
            except Exception as ex:
                st.warning(f"Slides generated but download failed: {ex}")

        if st.button("Load Existing Slide Outline", use_container_width=True):
            try:
                outline = api().get_slides_outline(project_id)
                st.session_state["existing_outline"] = outline
            except Exception as ex:
                show_error(ex)

        if st.session_state.get("existing_outline"):
            st.markdown("### Existing Outline")
            render_slide_outline(st.session_state["existing_outline"])


# -----------------------------
# Tab 5: Project Data
# -----------------------------
with tabs[4]:
    st.subheader("Project Data")

    project_id = st.session_state.project_id.strip()
    if not project_id:
        st.info("ارفع project أو حط project_id الأول.")
    else:
        data_col_1, data_col_2, data_col_3 = st.columns(3)

        if data_col_1.button("Load Files", use_container_width=True):
            try:
                files = api().get_files(project_id)
                st.session_state["files_data"] = files
            except Exception as ex:
                show_error(ex)

        if data_col_2.button("Load Symbols", use_container_width=True):
            try:
                symbols = api().get_symbols(project_id)
                st.session_state["symbols_data"] = symbols
            except Exception as ex:
                show_error(ex)

        if data_col_3.button("Load Project Details", use_container_width=True):
            try:
                project = api().get_project(project_id)
                st.session_state["project_details"] = project
            except Exception as ex:
                show_error(ex)

        if st.session_state.get("project_details"):
            st.markdown("### Project Details")
            st.json(st.session_state["project_details"])

        if st.session_state.get("files_data"):
            st.markdown("### Files")
            df_files = pd.DataFrame(st.session_state["files_data"])
            st.dataframe(df_files, use_container_width=True, hide_index=True)

        if st.session_state.get("symbols_data"):
            st.markdown("### Symbols")
            df_symbols = pd.DataFrame(st.session_state["symbols_data"])
            st.dataframe(df_symbols, use_container_width=True, hide_index=True)
