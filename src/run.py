# src/run.py
from __future__ import annotations

# --- bootstrap import path so Streamlit & CLI both work ---
import os, sys
THIS_DIR = os.path.dirname(os.path.abspath(__file__))           # .../email/src
PROJECT_ROOT = os.path.dirname(THIS_DIR)                        # .../email
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from datetime import date
from pathlib import Path
from typing import List
from dotenv import load_dotenv
import pandas as pd

# absolute imports work now
from src.scrape import fetch_jobs
from src.transform import filter_top_engineering, basic_stats
from src.emailer import send_email, HTML_TMPL


# ---------------------------
# Helpers
# ---------------------------

def get_sources() -> List[str]:
    """Comma-separated SOURCE_URL(s) from env; defaults to ai-jobs engineering."""
    raw = os.getenv("SOURCE_URL", "https://ai-jobs.net/?category=engineering")
    return [s.strip() for s in raw.split(",") if s.strip()]

def fetch_all_sources(max_jobs: int, pages_each: int = 3) -> pd.DataFrame:
    """Fetch multiple pages across all sources, concat, dedupe."""
    sources = get_sources()
    dfs: List[pd.DataFrame] = []
    for source in sources:
        # simple pagination: ?page=2,3
        pages = [source]
        for p in range(2, pages_each + 1):
            pages.append(source + (("&page=" + str(p)) if "?" in source else ("?page=" + str(p))))
        for u in pages:
            try:
                dfs.append(fetch_jobs(u, max_jobs=max(1, max_jobs // pages_each), save_html=False))
            except Exception as e:
                print(f"[warn] fetch failed for {u}: {e}", file=sys.stderr)
    if not dfs:
        return pd.DataFrame(columns=["title", "company", "link"])
    df = pd.concat(dfs, ignore_index=True)
    df = df.drop_duplicates(subset=["title", "company", "link"]).reset_index(drop=True)
    return df

def to_text(top: pd.DataFrame, stats: dict) -> str:
    lines = [
        f"AI Jobs — Weekly Snapshot ({date.today().isoformat()})",
        f"Total scraped: {stats.get('total_scraped', 0)}",
        f"Unique companies: {stats.get('unique_companies', 0)}",
        "Top hiring companies:",
    ]
    for c, n in (stats.get("top_companies", {}) or {}).items():
        lines.append(f"- {c}: {n}")
    lines.append("")
    lines.append("Top Engineering Roles:")
    if top.empty:
        lines.append("- (no roles found)")
    else:
        for r in top.itertuples():
            lines.append(f"- {r.title} — {r.company} ({r.link})")
    return "\n".join(lines)


# ---------------------------
# Streamlit UI
# ---------------------------

def render_streamlit():
    import streamlit as st

    st.set_page_config(page_title="AI Jobs — Weekly Snapshot", layout="wide")

    load_dotenv()
    max_jobs = int(os.getenv("MAX_JOBS", "100"))

    with st.sidebar:
        st.header("Scrape settings")
        sources = get_sources()
        st.write("**Sources**")
        for s in sources:
            st.caption(s)
        pages_each = st.slider("Pages per source", 1, 5, 3, 1)
        max_jobs = st.slider("Max jobs per source", 10, 300, max_jobs, 10)
        run_btn = st.button("Fetch latest")

    # initial/auto fetch
    if "df" not in st.session_state or run_btn:
        with st.spinner("Fetching jobs..."):
            df = fetch_all_sources(max_jobs=max_jobs, pages_each=pages_each)
        st.session_state.df = df

    df = st.session_state.get("df", pd.DataFrame())

    st.title("AI Jobs — Weekly Snapshot")
    if df.empty:
        st.warning("No listings found. Try increasing pages or check the source URL(s) in .env.")
        return

    # Quick filters
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        q = st.text_input("Filter by title (substring, case-insensitive)", "")
    with col2:
        companies = ["(all)"] + sorted(df["company"].dropna().unique().tolist())
        sel_company = st.selectbox("Company", companies, index=0)
    with col3:
        top_n = st.number_input("Top N roles", min_value=1, max_value=50, value=5, step=1)

    dff = df.copy()
    if q:
        dff = dff[dff["title"].str.contains(q, case=False, na=False)]
    if sel_company != "(all)":
        dff = dff[dff["company"] == sel_company]

    # stats & top roles
    stats = basic_stats(dff)
    top = filter_top_engineering(dff, top_n=int(top_n))

    k1, k2, k3 = st.columns(3)
    k1.metric("Total scraped", stats.get("total_scraped", 0))
    k2.metric("Unique companies", stats.get("unique_companies", 0))
    top_company = next(iter(stats.get("top_companies", {}).items()), ("–", 0))
    k3.metric("Top hiring company", f"{top_company[0]} ({top_company[1]})")

    # Tables
    st.subheader("Top Engineering Roles")
    st.dataframe(top[["title", "company", "link"]], use_container_width=True)

    with st.expander("All filtered listings"):
        st.dataframe(dff[["title", "company", "link"]], use_container_width=True)

    # Email preview (HTML)
    html = HTML_TMPL.render(top=top, stats=stats)
    with st.expander("Email HTML preview"):
        st.code(html, language="html")
        st.download_button(
            label="Download email preview (weekly.html)",
            data=html,
            file_name="weekly.html",
            mime="text/html",
        )

    # Optional: quick open links
    st.subheader("Open links")
    for r in top.itertuples():
        st.markdown(f"- [{r.title}]({r.link}) — *{r.company}*")


# ---------------------------
# CLI entry (email / dry-run)
# ---------------------------

def main():
    load_dotenv()

    # If launched via `streamlit run`, render UI
    if "streamlit" in (sys.argv[0] or "").lower() or os.getenv("UI", "").lower() == "streamlit":
        render_streamlit()
        return

    # CLI mode (email/dry-run)
    source_env = os.getenv("SOURCE_URL", "https://ai-jobs.net/?category=engineering")
    max_jobs = int(os.getenv("MAX_JOBS", "100"))

    # fetch multiple pages/sources
    df = fetch_all_sources(max_jobs=max_jobs, pages_each=3)

    # compute top & stats
    top = filter_top_engineering(df, top_n=5)
    stats = basic_stats(df)

    # Render bodies
    html = HTML_TMPL.render(top=top, stats=stats)
    text = to_text(top, stats)
    subject = f"AI Jobs — Weekly Snapshot ({date.today().isoformat()})"

    # Save preview on dry-run
    if os.getenv("DRY_RUN", "0") == "1":
        print(text)
        Path("reports").mkdir(parents=True, exist_ok=True)
        Path("reports/weekly.html").write_text(html, encoding="utf-8")
        print("Saved HTML preview → reports/weekly.html")
    else:
        send_email(subject, html, text)


if __name__ == "__main__":
    main()
