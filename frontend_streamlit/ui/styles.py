APP_CSS = """
<style>
:root {
    --bg: #0f172a;
    --panel: #111827;
    --panel-2: #1e293b;
    --text: #f8fafc;
    --muted: #94a3b8;
    --border: #334155;
    --blue: #38bdf8;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
}

.stApp {
    background: radial-gradient(circle at top left, #172554 0%, #0f172a 36%, #020617 100%);
    color: var(--text);
}

.block-container {
    padding-top: 1.2rem;
    padding-bottom: 2rem;
    max-width: 1280px;
}

[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #020617 0%, #0f172a 100%);
    border-right: 1px solid var(--border);
}

h1, h2, h3 {
    color: #f8fafc;
}

.small-muted {
    color: #94a3b8;
    font-size: 0.85rem;
}

.hero-card {
    padding: 1.1rem 1.25rem;
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 18px;
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(30, 41, 59, 0.72));
    box-shadow: 0 16px 40px rgba(0,0,0,0.24);
    margin-bottom: 1rem;
}

.metric-card {
    padding: 1rem;
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 16px;
    background: rgba(15, 23, 42, 0.75);
}

.source-box {
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 12px;
    padding: 0.65rem 0.8rem;
    background: rgba(15, 23, 42, 0.74);
    margin-bottom: 0.45rem;
    font-size: 0.88rem;
}

.slide-card {
    border: 1px solid rgba(148, 163, 184, 0.23);
    border-radius: 14px;
    padding: 0.8rem 1rem;
    background: rgba(15, 23, 42, 0.66);
    margin-bottom: 0.75rem;
}

.badge-ok {
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    background: rgba(34, 197, 94, 0.16);
    color: #86efac;
    border: 1px solid rgba(34, 197, 94, 0.25);
    font-size: 0.78rem;
}

.badge-warn {
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.15);
    color: #fcd34d;
    border: 1px solid rgba(245, 158, 11, 0.25);
    font-size: 0.78rem;
}

.badge-blue {
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.14);
    color: #7dd3fc;
    border: 1px solid rgba(56, 189, 248, 0.25);
    font-size: 0.78rem;
}

hr {
    border-color: rgba(148, 163, 184, 0.18);
}

[data-testid="stMetricValue"] {
    color: #f8fafc;
}

.stButton > button {
    border-radius: 12px;
    border: 1px solid rgba(148, 163, 184, 0.24);
}

.stDownloadButton > button {
    border-radius: 12px;
    border: 1px solid rgba(34, 197, 94, 0.28);
}
</style>
"""
