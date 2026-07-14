"""
CodeLens Streamlit frontend.

Talks only to the CodeLens FastAPI backend (api/main.py) over HTTP — it does
not import core/ directly, so the UI and the analysis engine can be
deployed and scaled independently.

Run:
    uvicorn api.main:app --reload --port 8000     # in one terminal
    streamlit run streamlit_app.py                # in another
"""

import os
import time

import requests
import streamlit as st

API_URL = os.getenv("CODELENS_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="CodeLens", page_icon="🔎", layout="wide")

if "project_id" not in st.session_state:
    st.session_state.project_id = None
if "project_summary" not in st.session_state:
    st.session_state.project_summary = None
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "slides_result" not in st.session_state:
    st.session_state.slides_result = None
if "video_result" not in st.session_state:
    st.session_state.video_result = None
if "graph_data" not in st.session_state:
    st.session_state.graph_data = None
if "graph_stats" not in st.session_state:
    st.session_state.graph_stats = None


def api_get(path, **kwargs):
    return requests.get(f"{API_URL}{path}", timeout=kwargs.pop("timeout", 1800), **kwargs)


def api_post(path, **kwargs):
    return requests.post(f"{API_URL}{path}", timeout=kwargs.pop("timeout", 1800), **kwargs)


def api_delete(path, **kwargs):
    return requests.delete(f"{API_URL}{path}", timeout=kwargs.pop("timeout", 1800), **kwargs)


def handle_error(response: requests.Response) -> bool:
    """Returns True if there was an error (and shows it)."""
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except Exception:
            detail = response.text
        st.error(f"API error ({response.status_code}): {detail}")
        return True
    return False


# ---------------------------------------------------------------------------
# Sidebar — connection status + project switch/reset
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("🔎 CodeLens")
    st.caption(f"API: {API_URL}")

    try:
        health = api_get("/api/health", timeout=80).json()
        st.success(f"Backend online · {health.get('active_projects', 0)} project(s) loaded")
        st.caption(f"Network mode: `{health.get('network_mode')}` · Provider: `{health.get('llm_provider')}`")
        if health.get("llm_reachable") is False:
            st.warning("Configured LLM endpoint is not reachable.")
    except Exception as exc:
        st.error(f"Backend unreachable at {API_URL}\n\n{exc}")

    if st.session_state.project_id:
        st.divider()
        st.write(f"**Active project:** {st.session_state.project_summary['project_name']}")
        st.caption(f"ID: `{st.session_state.project_id}`")
        if st.button("🗑️ Remove this project", use_container_width=True):
            api_delete(f"/api/projects/{st.session_state.project_id}")
            st.session_state.project_id = None
            st.session_state.project_summary = None
            st.session_state.chat_history = []
            st.session_state.slides_result = None
            st.session_state.video_result = None
            st.session_state.graph_data = None
            st.rerun()


# ---------------------------------------------------------------------------
# Project ingestion — ZIP upload or GitHub import
# ---------------------------------------------------------------------------

st.header("1. Load a project")

upload_tab, github_tab = st.tabs(["📦 Upload ZIP", "🐙 Import from GitHub"])

with upload_tab:
    uploaded = st.file_uploader("Project ZIP file", type=["zip"])
    if uploaded is not None and st.button("Analyze uploaded project"):
        with st.spinner("Scanning, analyzing, chunking, and indexing the project..."):
            files = {"file": (uploaded.name, uploaded.getvalue(), "application/zip")}
            response = api_post("/api/projects/upload", files=files)

        if not handle_error(response):
            st.session_state.project_summary = response.json()
            st.session_state.project_id = response.json()["project_id"]
            st.session_state.chat_history = []
            st.session_state.slides_result = None
            st.session_state.video_result = None
            st.session_state.graph_data = None
            st.success(f"Loaded '{st.session_state.project_summary['project_name']}'")
            st.rerun()

with github_tab:
    repo_url = st.text_input("Public GitHub repo URL", placeholder="https://github.com/user/repo")
    if st.button("Clone and analyze"):
        if not repo_url.strip():
            st.warning("Enter a GitHub URL first.")
        else:
            with st.spinner("Cloning repo and running the analysis pipeline..."):
                response = api_post("/api/projects/github", json={"repo_url": repo_url.strip()})

            if not handle_error(response):
                st.session_state.project_summary = response.json()
                st.session_state.project_id = response.json()["project_id"]
                st.session_state.chat_history = []
                st.session_state.slides_result = None
                st.session_state.video_result = None
                st.session_state.graph_data = None
                st.success(f"Loaded '{st.session_state.project_summary['project_name']}' from GitHub")
                st.rerun()


if not st.session_state.project_id:
    st.info("Upload a ZIP or import a GitHub repo above to get started.")
    st.stop()

project_id = st.session_state.project_id
summary = st.session_state.project_summary

st.divider()

overview_tab, graph_tab, chat_tab, slides_tab, video_tab = st.tabs(
    ["📊 Overview", "🕸️ Architecture Graph", "💬 Chat", "🎞️ Slides & Narration", "🎬 Explainer Video"]
)

# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

with overview_tab:
    st.subheader(summary["project_name"])

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Files", summary["total_files"])
    col2.metric("Readable files", summary["readable_files"])
    col3.metric("Lines of code", summary["total_lines"])
    col4.metric("RAG chunks", summary["chunks_count"])

    col5, col6 = st.columns(2)
    with col5:
        st.write("**Languages**")
        st.bar_chart(summary["languages"])
    with col6:
        st.write("**Main modules**")
        for module in summary["main_modules"]:
            st.write(f"- `{module['module']}` — {module['files']} files")

    col7, col8 = st.columns(2)
    with col7:
        st.write("**Entry point candidates**")
        for path in summary["entry_points"] or ["None detected"]:
            st.code(path, language=None)
    with col8:
        st.write("**Dependency files**")
        for path in summary["dependency_files"] or ["None detected"]:
            st.code(path, language=None)

    with st.expander("Full text summary"):
        st.text(summary["summary_text"])

# ---------------------------------------------------------------------------
# Architecture graph
# ---------------------------------------------------------------------------

with graph_tab:
    st.subheader("Project architecture graph")
    st.caption(
        "Project → Files. Click a file box to expand its classes/functions, "
        "and see how they call or extend each other across the project."
    )

    if st.button("Load / refresh graph"):
        with st.spinner("Building graph..."):
            response = api_get(f"/api/projects/{project_id}/graph-data")

        if not handle_error(response):
            data = response.json()
            st.session_state.graph_data = data["graph"]
            st.session_state.graph_stats = data["stats"]

    if st.session_state.get("graph_data"):
        from graph_widget import render_interactive_graph
        import streamlit.components.v1 as components

        components.html(
            render_interactive_graph(st.session_state.graph_data, height=720),
            height=800,
            scrolling=False,
        )
        with st.expander("Raw stats"):
            st.json(st.session_state.graph_stats)

# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

with chat_tab:
    st.subheader("Ask questions about this project")
    st.caption("Answers are grounded in retrieved code chunks from the analyzed project.")

    for turn in st.session_state.chat_history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])

    question = st.chat_input("Ask about functionality, architecture, or how something works...")

    if question:
        st.session_state.chat_history.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                history_payload = [
                    {"role": t["role"], "content": t["content"]}
                    for t in st.session_state.chat_history[:-1]
                ]
                response = api_post(
                    f"/api/projects/{project_id}/chat",
                    json={"question": question, "history": history_payload},
                )

            if handle_error(response):
                st.stop()

            data = response.json()

            rendered = [data["answer"]]

            if data.get("flow_steps"):
                rendered.append("\n**Flow steps:**")
                rendered.extend(f"{i}. {step}" for i, step in enumerate(data["flow_steps"], start=1))

            if data.get("important_files"):
                rendered.append("\n**Important files:**")
                for item in data["important_files"]:
                    reason = f" — {item['reason']}" if item.get("reason") else ""
                    rendered.append(f"- `{item['path']}`{reason}")

            rendered.append(f"\n*Confidence: {data.get('confidence', 'medium')}*")

            if data.get("warning"):
                st.warning(data["warning"])

            final_text = "\n".join(rendered)
            st.markdown(final_text)
            st.session_state.chat_history.append({"role": "assistant", "content": final_text})

# ---------------------------------------------------------------------------
# Slides + audio narration
# ---------------------------------------------------------------------------

with slides_tab:
    st.subheader("Generate a slide deck with audio narration")

    col1, col2, col3, col4 = st.columns(4)
    use_llm = col1.checkbox("Use LLM for content (falls back automatically if unavailable)", value=True)
    generate_audio = col2.checkbox("Generate audio narration", value=True)
    export_pdf = col4.checkbox("Also export as PDF", value=False)
    slide_count = col3.number_input(
        "Number of slides (leave defaults to auto-scale to project size)",
        min_value=3, max_value=100, value=7, step=1,
    )
    auto_scale = st.checkbox(
        "Auto-scale slide count to project size instead of the number above", value=True
    )

    if slide_count > 20:
        st.caption(
            f"⏱️ Decks this large ({slide_count} slides) are generated in multiple batches — "
            "in parallel where the backend has room, or safely queued one at a time on a "
            "memory-constrained backend like a single-GPU Kaggle server — and can take several "
            "minutes. A progress bar will show batch-by-batch progress after you click Generate."
        )

    if st.button("Generate slide deck"):
        start_response = api_post(
            f"/api/projects/{project_id}/slides/start",
            json={
                "use_llm": use_llm,
                "generate_audio": generate_audio,
                "export_pdf": export_pdf,
                "slide_count": None if auto_scale else int(slide_count),
            },
            timeout=30,
        )

        if not handle_error(start_response):
            job_id = start_response.json()["job_id"]
            progress_bar = st.progress(0.0)
            status_text = st.empty()

            # Poll instead of holding one giant request open. This means
            # generation can take as long as it genuinely needs — many
            # sequential LLM batches on a slow or memory-constrained backend
            # (e.g. a single-GPU Kaggle model server) — without any HTTP
            # client timeout ever making it look like nothing was created;
            # the server keeps working regardless of how long the browser/
            # Streamlit session has been polling.
            poll_seconds = 3
            max_wait_seconds = 3600  # generous outer safety net, not a real limit on the job itself
            waited = 0

            while waited < max_wait_seconds:
                status_response = api_get(
                    f"/api/projects/{project_id}/slides/status/{job_id}", timeout=30
                )
                if handle_error(status_response):
                    break

                status_data = status_response.json()
                status = status_data["status"]
                completed = status_data.get("completed_batches", 0)
                total = status_data.get("total_batches", 0)

                if status == "queued":
                    status_text.info("Queued — starting shortly...")
                elif status == "running":
                    if total:
                        progress_bar.progress(min(1.0, completed / total))
                        status_text.info(f"Generating slide content: batch {completed}/{total} done...")
                    else:
                        status_text.info("Generating slide content...")
                elif status == "done":
                    progress_bar.progress(1.0)
                    status_text.empty()
                    st.session_state.slides_result = status_data["result"]
                    break
                elif status == "error":
                    status_text.empty()
                    st.error(f"Slide generation failed: {status_data.get('error', 'unknown error')}")
                    break

                time.sleep(poll_seconds)
                waited += poll_seconds
            else:
                status_text.empty()
                st.error(
                    "Slide generation is taking unusually long (over an hour). It may still be "
                    "running on the backend — reopen this tab later, or check the API/Kaggle "
                    "backend logs directly."
                )

    result = st.session_state.slides_result
    if result:
        if result.get("warning"):
            st.warning(result["warning"])

        st.success(f"Generated {result['slide_count']} slides.")

        dl_col1, dl_col2, dl_col3, dl_col4 = st.columns(4)

        pptx_bytes = api_get(result["pptx_url"]).content
        dl_col1.download_button(
            "⬇️ Download PPTX", pptx_bytes, file_name=f"{summary['project_name']}_slides.pptx"
        )

        html_bytes = api_get(result["html_url"]).content
        dl_col2.download_button(
            "⬇️ Download HTML deck", html_bytes, file_name=f"{summary['project_name']}_deck.html"
        )

        if result.get("audio_url"):
            audio_bytes = api_get(result["audio_url"]).content
            dl_col3.download_button(
                "⬇️ Download narration MP3", audio_bytes, file_name=f"{summary['project_name']}_narration.mp3"
            )
            st.audio(audio_bytes, format="audio/mp3")

        if result.get("pdf_url"):
            pdf_bytes = api_get(result["pdf_url"]).content
            dl_col4.download_button(
                "⬇️ Download PDF", pdf_bytes, file_name=f"{summary['project_name']}_deck.pdf"
            )

        with st.expander("Slide content (Markdown)"):
            st.markdown(result["markdown"])

# ---------------------------------------------------------------------------
# Explainer video (Manim-rendered, narrated)
# ---------------------------------------------------------------------------

with video_tab:
    st.subheader("Generate a narrated explainer video")
    st.caption(
        "A single continuous, narrated video in a 3Blue1Brown-style — clean animated "
        "diagrams and real code excerpts, not a screen recording — covering six fixed "
        "sections in order: Project Overview, Hardware Requirements, Dependencies, Main "
        "Files, Functions & Classes, and Project Flow & Integration. Every section's "
        "content comes directly from this project's own analysis (real dependencies, real "
        "files, real function relationships) rather than being invented, so it stays "
        "accurate and reliable even without an LLM available. Rendered with Manim + ffmpeg "
        "on the backend (CPU only, no GPU needed), so this doesn't compete with the LLM "
        "for GPU memory."
    )

    video_use_llm = st.checkbox(
        "Use the LLM for narration wording (falls back to plain, still-accurate narration if unavailable)",
        value=True, key="video_use_llm",
    )

    st.caption(
        "⏱️ Each scene is a real Manim render plus a text-to-speech narration call, so this "
        "genuinely takes a while (roughly half a minute to a couple of minutes per scene) — "
        "a progress bar will show scene-by-scene rendering progress after you click Generate."
    )

    if st.button("Generate explainer video"):
        start_response = api_post(
            f"/api/projects/{project_id}/video/start",
            json={"use_llm": video_use_llm},
            timeout=30,
        )

        if not handle_error(start_response):
            job_id = start_response.json()["job_id"]
            progress_bar = st.progress(0.0)
            status_text = st.empty()

            # Same poll-instead-of-block pattern as slide generation — video
            # generation goes through two phases (LLM scene planning, then
            # Manim+ffmpeg rendering) that together take much longer than a
            # slide deck, so this always needs to survive well beyond any
            # single HTTP request's timeout.
            poll_seconds = 4
            max_wait_seconds = 7200  # generous outer safety net, not a real limit on the job itself
            waited = 0

            while waited < max_wait_seconds:
                status_response = api_get(
                    f"/api/projects/{project_id}/video/status/{job_id}", timeout=30
                )
                if handle_error(status_response):
                    break

                status_data = status_response.json()
                status = status_data["status"]
                completed = status_data.get("completed_steps", 0)
                total = status_data.get("total_steps", 0)

                if status == "queued":
                    status_text.info("Queued — starting shortly...")
                elif status == "planning":
                    if total:
                        progress_bar.progress(min(1.0, completed / total) * 0.3)
                        status_text.info(f"Writing the video script: chapter {completed}/{total} done...")
                    else:
                        status_text.info("Writing the video script...")
                elif status == "rendering":
                    if total:
                        progress_bar.progress(0.3 + min(1.0, completed / total) * 0.7)
                        status_text.info(f"Rendering & narrating scenes: {completed}/{total} done...")
                    else:
                        status_text.info("Rendering scenes...")
                elif status == "done":
                    progress_bar.progress(1.0)
                    status_text.empty()
                    st.session_state.video_result = status_data["result"]
                    break
                elif status == "error":
                    status_text.empty()
                    st.error(f"Video generation failed: {status_data.get('error', 'unknown error')}")
                    break

                time.sleep(poll_seconds)
                waited += poll_seconds
            else:
                status_text.empty()
                st.error(
                    "Video generation is taking unusually long (over two hours). It may still be "
                    "running on the backend — reopen this tab later, or check the API backend logs "
                    "directly."
                )

    video_result = st.session_state.video_result
    if video_result:
        if video_result.get("warning"):
            st.warning(video_result["warning"])

        st.success(f"Generated a {video_result['scene_count']}-scene explainer video.")

        video_bytes = api_get(video_result["video_url"]).content
        st.video(video_bytes)
        st.download_button(
            "⬇️ Download video (MP4)",
            video_bytes,
            file_name=f"{summary['project_name']}_explainer.mp4",
            mime="video/mp4",
        )
