from pathlib import Path
import html

import streamlit as st

from core.config import get_settings
from core.ingestion import save_uploaded_zip
from core.github_loader import clone_github_repo
from core.pipeline import run_project_pipeline
from core.chunker import format_chunk_for_prompt
from core.llm_client import RemoteLLMClient
from core.output_parser import parse_llm_json, format_answer_for_ui
from core.graph_builder import create_plotly_graph
from core.slides_generator import generate_slides, create_pptx, format_slides_markdown


settings = get_settings()


st.set_page_config(
    page_title=settings.app_name,
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="collapsed",
)


CUSTOM_CSS = """
<style>
    .stApp {
        background: #000000;
        color: #f8fafc;
    }

    [data-testid="stHeader"] {
        background: transparent;
    }

    .main-title {
        text-align: center;
        font-size: 28px;
        font-weight: 600;
        margin-top: 20px;
        margin-bottom: 18px;
    }

    .project-card {
        border: 1px solid #2f2f2f;
        background: #111111;
        border-radius: 16px;
        padding: 16px 18px;
        margin-bottom: 16px;
    }

    .metric-row {
        display: flex;
        gap: 10px;
        flex-wrap: wrap;
        margin-top: 8px;
    }

    .metric-pill {
        background: #1f1f1f;
        border: 1px solid #333333;
        border-radius: 999px;
        padding: 7px 11px;
        font-size: 13px;
    }

    .small-muted {
        color: #a3a3a3;
        font-size: 13px;
    }

    div[data-testid="stPopover"] button {
        border-radius: 999px;
    }

    .stChatInputContainer {
        background: transparent;
    }
</style>
"""

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def init_state() -> None:
    defaults = {
        "project": None,
        "messages": [],
        "show_summary": True,
        "show_graph": False,
        "slides_markdown": None,
        "slides_file_path": None,
        "slides_warning": None,
        "last_error": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def load_prompt_template() -> str:
    prompt_path = Path("prompts") / "chat_prompt.txt"
    return prompt_path.read_text(encoding="utf-8")


def reset_chat() -> None:
    st.session_state.messages = []


def clear_project_outputs() -> None:
    st.session_state.show_graph = False
    st.session_state.slides_markdown = None
    st.session_state.slides_file_path = None
    st.session_state.slides_warning = None


def analyze_project(project_path: Path, project_name: str) -> None:
    with st.spinner("Running project analysis and building RAG index..."):
        result = run_project_pipeline(project_path=project_path, project_name=project_name)

    st.session_state.project = result
    st.session_state.messages = []
    st.session_state.last_error = None
    clear_project_outputs()


def render_project_card() -> None:
    project = st.session_state.project

    if not project:
        st.markdown(
            """
            <div class="project-card">
                <div class="small-muted">No project loaded yet.</div>
                <div style="margin-top: 8px;">
                    Upload a ZIP file or import a public GitHub repository from the + menu.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    analysis = project["analysis"]
    languages = analysis.get("languages", {})
    symbols = analysis.get("symbols", [])
    graph_stats = project.get("graph_stats", {})
    retrieval_mode = project.get("retrieval_mode", "unknown")

    top_languages = ", ".join(
        f"{lang} ({count})"
        for lang, count in list(languages.items())[:4]
    ) or "Unknown"

    html_block = f"""
    <div class="project-card">
        <div style="font-size: 18px; font-weight: 600;">
            {html.escape(project["project_name"])}
        </div>
        <div class="small-muted">
            {html.escape(project["project_path"])}
        </div>

        <div class="metric-row">
            <div class="metric-pill">Files: {analysis.get("total_files", 0)}</div>
            <div class="metric-pill">Readable: {analysis.get("readable_files", 0)}</div>
            <div class="metric-pill">Lines: {analysis.get("total_lines", 0)}</div>
            <div class="metric-pill">Symbols: {len(symbols)}</div>
            <div class="metric-pill">Chunks: {len(project.get("chunks", []))}</div>
            <div class="metric-pill">Graph: {graph_stats.get("nodes", 0)} nodes / {graph_stats.get("edges", 0)} edges</div>
            <div class="metric-pill">RAG: {html.escape(retrieval_mode)}</div>
        </div>

        <div style="margin-top: 12px;" class="small-muted">
            Languages: {html.escape(top_languages)}
        </div>
    </div>
    """

    st.markdown(html_block, unsafe_allow_html=True)


def render_project_actions() -> None:
    if st.session_state.project is None:
        return

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("Load Graph", use_container_width=True, key="visible_load_graph"):
            st.session_state.show_graph = not st.session_state.show_graph
            st.rerun()

    with col2:
        if st.button("Generate Slides", use_container_width=True, key="visible_generate_slides"):
            try:
                handle_generate_slides()
                st.rerun()
            except Exception as exc:
                st.session_state.last_error = str(exc)
                st.error(str(exc))

    with col3:
        if st.button("Show / Hide Summary", use_container_width=True, key="visible_summary"):
            st.session_state.show_summary = not st.session_state.show_summary
            st.rerun()


def render_summary() -> None:
    project = st.session_state.project
    if not project:
        return

    if st.session_state.show_summary:
        with st.expander("Project analysis summary", expanded=True):
            st.code(project["summary_text"], language="text")


def render_graph() -> None:
    project = st.session_state.project
    if not project or not st.session_state.show_graph:
        return

    with st.expander("Project Graph", expanded=True):
        fig = create_plotly_graph(project["graph"])
        st.plotly_chart(fig, use_container_width=True)

        stats = project.get("graph_stats", {})
        st.caption(
            f"Nodes: {stats.get('nodes', 0)} | Edges: {stats.get('edges', 0)} | "
            f"Relations: {stats.get('relations', {})}"
        )


def render_slides_output() -> None:
    if not st.session_state.slides_markdown:
        return

    with st.expander("Generated Slides", expanded=True):
        if st.session_state.slides_warning:
            st.warning(st.session_state.slides_warning)

        st.markdown(st.session_state.slides_markdown)

        file_path = st.session_state.slides_file_path
        if file_path and Path(file_path).exists():
            pptx_path = Path(file_path)
            st.download_button(
                label="Download PPTX",
                data=pptx_path.read_bytes(),
                file_name=pptx_path.name,
                mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                use_container_width=True,
            )


def build_context(chunks) -> str:
    if not chunks:
        return "No relevant chunks were retrieved."

    formatted = []
    for idx, chunk in enumerate(chunks, start=1):
        formatted.append(
            f"--- Retrieved Chunk {idx} | Score: {chunk.get('score', 0):.4f} ---\n"
            f"{format_chunk_for_prompt(chunk)}"
        )

    return "\n\n".join(formatted)

def is_function_inventory_question(question: str) -> bool:
    q = (question or "").lower().strip()

    patterns = [
        "foreach function",
        "for each function",
        "each function",
        "every function",
        "all functions",
        "all methods",
        "main functions",
        "list functions",
        "list all functions",
        "explain functions",
        "explain each function",
        "function do",
        "functions do",
        "methods do",
    ]

    return any(pattern in q for pattern in patterns)


def _find_chunk_for_symbol(project: dict, symbol: dict):
    symbol_file = symbol.get("file", "")
    symbol_line = int(symbol.get("line", 0) or 0)

    for chunk in project.get("chunks", []):
        if chunk.get("path") != symbol_file:
            continue

        start_line = int(chunk.get("start_line", 0) or 0)
        end_line = int(chunk.get("end_line", 0) or 0)

        if start_line <= symbol_line <= end_line:
            return chunk

    return None


def _symbol_priority(symbol: dict) -> int:
    file_path = symbol.get("file", "").lower()
    name = symbol.get("name", "").lower()

    score = 0

    if "controller" in file_path:
        score += 50
    if "service" in file_path:
        score += 45
    if "repository" in file_path:
        score += 35
    if "interface" in file_path:
        score += 20
    if "program.cs" in file_path or file_path.endswith("main.py") or file_path.endswith("app.py"):
        score += 50

    important_names = [
        "login",
        "register",
        "upload",
        "create",
        "update",
        "delete",
        "get",
        "post",
        "predict",
        "generate",
        "analyze",
        "process",
        "read",
        "save",
        "build",
        "search",
    ]

    if any(word in name for word in important_names):
        score += 20

    return score


def build_function_inventory_context(project: dict, max_symbols: int = 35, max_code_chars: int = 900) -> str:
    analysis = project.get("analysis", {})
    symbols = analysis.get("symbols", [])

    function_symbols = [
        symbol
        for symbol in symbols
        if symbol.get("type") in {"function", "method"}
    ]

    if not function_symbols:
        return (
            "FUNCTION INVENTORY CONTEXT:\n"
            "No functions or methods were detected by the static analyzer."
        )

    function_symbols = sorted(
        function_symbols,
        key=lambda s: (
            -_symbol_priority(s),
            s.get("file", ""),
            int(s.get("line", 0) or 0),
        ),
    )

    selected_symbols = function_symbols[:max_symbols]

    parts = [
        "FUNCTION INVENTORY CONTEXT:",
        (
            "The user is asking to explain the detected functions/methods. "
            "Do not ask for more context. Use the inventory below and explain each function/method responsibility. "
            "If there are too many functions, explain the listed important ones first."
        ),
        "",
        f"Total detected functions/methods: {len(function_symbols)}",
        f"Functions/methods included in this answer: {len(selected_symbols)}",
        "",
    ]

    for idx, symbol in enumerate(selected_symbols, start=1):
        name = symbol.get("name", "unknown")
        symbol_type = symbol.get("type", "function")
        file_path = symbol.get("file", "unknown")
        line = symbol.get("line", "unknown")
        language = symbol.get("language", "unknown")

        chunk = _find_chunk_for_symbol(project, symbol)
        code_excerpt = ""

        if chunk:
            text = chunk.get("text", "") or ""
            code_excerpt = text[:max_code_chars]
            if len(text) > max_code_chars:
                code_excerpt += "\n... [truncated]"

        parts.append(
            f"--- Function/Method {idx} ---\n"
            f"Name: {name}\n"
            f"Type: {symbol_type}\n"
            f"File: {file_path}\n"
            f"Line: {line}\n"
            f"Language: {language}\n"
            f"Code Excerpt:\n{code_excerpt if code_excerpt else '[No code excerpt available]'}"
        )

    return "\n\n".join(parts)


def build_conversation_history_for_prompt(max_messages: int = 6) -> str:
    """
    Builds recent conversation history for follow-up questions.

    Important:
    - The current user question is excluded because it is already passed
      separately as {question}.
    - History is used only to resolve follow-up intent.
    - The LLM prompt still forces every technical claim to come from the
      retrieved project context.
    """
    messages = st.session_state.messages[:-1]

    if not messages:
        return "No previous conversation."

    recent_messages = messages[-max_messages:]

    lines = []
    for message in recent_messages:
        role = message.get("role", "unknown")
        content = message.get("content", "")

        if not content:
            continue

        content = str(content).strip()

        # Keep the prompt compact so chat history does not consume the
        # context window instead of the retrieved code.
        if len(content) > 1200:
            content = content[:1200] + "... [truncated]"

        lines.append(f"{role.upper()}: {content}")

    return "\n\n".join(lines) if lines else "No previous conversation."


def answer_question(question: str) -> str:
    project = st.session_state.project

    if not project:
        return "Upload or import a project first."

    retriever = project["retriever"]

    if is_function_inventory_question(question):
        context = build_function_inventory_context(
            project=project,
            max_symbols=35,
            max_code_chars=900,
        )

        question_for_model = (
            f"{question}\n\n"
            "Interpretation: The user is asking for a clear explanation of the detected "
            "functions/methods in the uploaded project. Explain the functions/methods listed "
            "in the Function Inventory Context. Group them by file/module where possible. "
            "Do not ask the user to specify a function unless no functions were detected."
        )
    else:
        chunks = retriever.search(question, top_k=settings.top_k_chunks)
        context = build_context(chunks)
        question_for_model = question

    conversation_history = build_conversation_history_for_prompt(max_messages=6)

    prompt_template = load_prompt_template()
    prompt = prompt_template.format(
        project_summary=project["summary_text"],
        conversation_history=conversation_history,
        context=context,
        question=question_for_model,
    )

    client = RemoteLLMClient()
    raw_response = client.generate(
        prompt=prompt,
        temperature=0.15,
        max_tokens=2600,
    )

    parsed = parse_llm_json(raw_response)
    return format_answer_for_ui(parsed)


def handle_generate_slides() -> None:
    project = st.session_state.project
    if not project:
        st.warning("Upload or import a project first.")
        return

    with st.spinner("Generating slides using project analysis..."):
        client = RemoteLLMClient()
        slides, warning = generate_slides(project=project, llm_client=client)
        pptx_path = create_pptx(slides=slides, project_name=project["project_name"])

    st.session_state.slides_markdown = format_slides_markdown(slides)
    st.session_state.slides_file_path = str(pptx_path)
    st.session_state.slides_warning = warning


def render_plus_menu() -> None:
    with st.popover("＋", use_container_width=False):
        st.markdown("### Project Source")

        uploaded_file = st.file_uploader(
            "Upload project ZIP",
            type=["zip"],
            accept_multiple_files=False,
            key="zip_uploader",
        )

        if st.button("Analyze ZIP", use_container_width=True):
            if uploaded_file is None:
                st.warning("Choose a ZIP file first.")
            else:
                try:
                    project_path = save_uploaded_zip(
                        zip_bytes=uploaded_file.getvalue(),
                        original_filename=uploaded_file.name,
                    )
                    analyze_project(
                        project_path=project_path,
                        project_name=Path(uploaded_file.name).stem,
                    )
                    st.success("ZIP project analyzed successfully.")
                    st.rerun()
                except Exception as exc:
                    st.session_state.last_error = str(exc)
                    st.error(str(exc))

        st.divider()

        repo_url = st.text_input(
            "Public GitHub repo URL",
            placeholder="https://github.com/user/repo",
            key="github_url",
        )

        if st.button("Import GitHub Repo", use_container_width=True):
            if not repo_url.strip():
                st.warning("Enter a GitHub repository URL first.")
            else:
                try:
                    project_path = clone_github_repo(repo_url)
                    analyze_project(
                        project_path=project_path,
                        project_name=Path(project_path).name,
                    )
                    st.success("GitHub project analyzed successfully.")
                    st.rerun()
                except Exception as exc:
                    st.session_state.last_error = str(exc)
                    st.error(str(exc))

        st.divider()
        st.markdown("### Actions")

        graph_disabled = st.session_state.project is None

        if st.button("Load Graph", disabled=graph_disabled, use_container_width=True):
            st.session_state.show_graph = not st.session_state.show_graph
            st.rerun()

        if st.button("Generate Slides", disabled=graph_disabled, use_container_width=True):
            try:
                handle_generate_slides()
                st.rerun()
            except Exception as exc:
                st.session_state.last_error = str(exc)
                st.error(str(exc))

        if st.button("Show / Hide Summary", disabled=graph_disabled, use_container_width=True):
            st.session_state.show_summary = not st.session_state.show_summary
            st.rerun()

        if st.button("New Chat", use_container_width=True):
            reset_chat()
            st.rerun()


def render_chat() -> None:
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    disabled = st.session_state.project is None

    question = st.chat_input(
        "Ask about the uploaded project...",
        disabled=disabled,
    )

    if question:
        st.session_state.messages.append(
            {
                "role": "user",
                "content": question,
            }
        )

        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Thinking using retrieved project context..."):
                try:
                    answer = answer_question(question)
                except Exception as exc:
                    answer = (
                        "Failed to generate an answer.\n\n"
                        f"Error: `{exc}`\n\n"
                        "Check your Kaggle/ngrok LLM URL and API key in `.env`."
                    )

                st.markdown(answer)

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer,
            }
        )


def main() -> None:
    init_state()

    st.markdown(
        "<div class='main-title'>How can I help with this project?</div>",
        unsafe_allow_html=True,
    )

    left, right = st.columns([0.08, 0.92], vertical_alignment="top")

    with left:
        render_plus_menu()

    with right:
        render_project_card()
        render_project_actions()
        render_summary()
        render_graph()
        render_slides_output()

        if st.session_state.last_error:
            st.error(st.session_state.last_error)

        render_chat()


if __name__ == "__main__":
    main()