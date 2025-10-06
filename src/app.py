# src/app.py
from __future__ import annotations

# --- make absolute imports work whether launched via streamlit or python ---
import os, sys
THIS_DIR = os.path.dirname(os.path.abspath(__file__))   # .../email/src
PROJECT_ROOT = os.path.dirname(THIS_DIR)                # .../email
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from datetime import date
from pathlib import Path
from typing import List

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# your modules
from src.scrape import fetch_jobs
from src.transform import filter_top_engineering, basic_stats
from src.emailer import HTML_TMPL, send_email


# --------------------------
# Helpers
# --------------------------
def get_sources_from_env() -> List[str]:
    """
    Read comma-separated SOURCE_URL(s) from .env.
    Tolerates accidental 'SOURCE_URL=' prefix in the value.
    """
    raw = os.getenv("SOURCE_URL", "https://ai-jobs.net/?category=engineering")
    raw = raw.replace("SOURCE_URL=", "")  # sanitize common mistake
    return [s.strip() for s in raw.split(",") if s.strip()]

def _is_ats(url: str) -> bool:
    u = (url or "").lower()
    # ATS sources (JSON/HTML boards that we do NOT paginate)
    return ("boards.greenhouse.io" in u) or ("jobs.ashbyhq.com" in u)

@st.cache_data(show_spinner=False, ttl=900)
def fetch_all_sources(sources: List[str], max_jobs: int, pages_each: int) -> pd.DataFrame:
    """
    Fetch jobs from multiple sources. We only paginate non-ATS HTML sources (e.g., ai-jobs.net).
    Results are concatenated and de-duplicated.
    """
    dfs = []
    for source in sources:
        if _is_ats(source):
            pages = [source]
        else:
            pages = [source] + [
                source + (("&page=" + str(p)) if "?" in source else ("?page=" + str(p)))
                for p in range(2, pages_each + 1)
            ]

        for u in pages:
            try:
                df = fetch_jobs(u, max_jobs=max(1, max_jobs // max(1, len(pages))), save_html=False)
                if not df.empty:
                    dfs.append(df)
            except Exception as e:
                st.warning(f"Fetch failed for {u}: {e}")

    if not dfs:
        return pd.DataFrame(columns=["title", "company", "link"])

    return (
        pd.concat(dfs, ignore_index=True)
        .drop_duplicates(subset=["title", "company", "link"])
        .reset_index(drop=True)
    )

def make_text_report(top: pd.DataFrame, stats: dict) -> str:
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

def demo_dataframe() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"title": "Senior ML Engineer", "company": "Anthropic", "link": "https://boards.greenhouse.io/anthropic/jobs"},
            {"title": "AI Platform Engineer", "company": "OpenAI", "link": "https://jobs.ashbyhq.com/openai"},
            {"title": "Data Scientist, Product", "company": "Mistral AI", "link": "https://boards.greenhouse.io/mistralai"},
            {"title": "Research Engineer (NLP)", "company": "Hugging Face", "link": "https://jobs.ashbyhq.com/huggingface"},
            {"title": "Software Engineer, ML Infra", "company": "Databricks", "link": "https://www.databricks.com/company/careers"},
        ]
    )


# --------------------------
# App
# --------------------------
def main():
    st.set_page_config(page_title="AI Jobs — Weekly Snapshot", layout="wide")
    load_dotenv()

    st.title("AI Jobs — Weekly Snapshot")

    with st.sidebar:
        st.header("Data Source")
        sources_env = get_sources_from_env()
        st.caption("From `.env` → `SOURCE_URL` (comma-separated):")
        for s in sources_env:
            st.caption(f"• {s}")

        st.markdown("---")
        st.header("Controls")
        pages_each = st.slider("Pages per source (only non-ATS)", 1, 5, 3, 1)
        max_jobs = st.slider("Max jobs per source", 10, 300, int(os.getenv("MAX_JOBS", "120")), 10)
        use_demo = st.toggle("Use demo data if live scrape is empty", value=True)
        refresh = st.button("Fetch / Refresh")

    if refresh or "df" not in st.session_state:
        with st.spinner("Fetching jobs..."):
            df_live = fetch_all_sources(sources_env, max_jobs=max_jobs, pages_each=pages_each)
        if df_live.empty and use_demo:
            st.info("Live scrape returned 0 rows — showing demo data so the dashboard stays useful.")
            df = demo_dataframe()
        else:
            df = df_live
        st.session_state.df = df
    else:
        df = st.session_state.df

    if df.empty:
        st.warning("No listings found. Try adding stable sources to SOURCE_URL (e.g., Ashby/Greenhouse) or increase pages.")
        st.stop()

    # Filters
    colf1, colf2 = st.columns([2, 2])
    with colf1:
        q = st.text_input("Filter by title (case-insensitive substring)", "")
    with colf2:
        companies = ["(all)"] + sorted(df["company"].dropna().unique().tolist())
        sel_company = st.selectbox("Filter by company", companies, index=0)

    dff = df.copy()
    if q:
        dff = dff[dff["title"].str.contains(q, case=False, na=False)]
    if sel_company != "(all)":
        dff = dff[dff["company"] == sel_company]

    # Stats + Top roles
    stats = basic_stats(dff)
    top_n = st.slider("Top N engineering roles", 1, 20, 5, 1)
    top = filter_top_engineering(dff, top_n=int(top_n))

    k1, k2, k3 = st.columns(3)
    k1.metric("Total scraped", stats.get("total_scraped", 0))
    k2.metric("Unique companies", stats.get("unique_companies", 0))
    top_company = next(iter(stats.get("top_companies", {}).items()), ("–", 0))
    k3.metric("Top hiring company", f"{top_company[0]} ({top_company[1]})")

    st.subheader("Top Engineering Roles")
    st.dataframe(top[["title", "company", "link"]], use_container_width=True)

    with st.expander("All filtered listings"):
        st.dataframe(dff[["title", "company", "link"]], use_container_width=True)

    # Email preview + downloads
    html = HTML_TMPL.render(top=top, stats=stats)
    text_body = make_text_report(top, stats)
    st.subheader("Email")
    st.code(text_body, language="text")
    with st.expander("HTML preview"):
        st.code(html, language="html")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button("Download CSV", dff.to_csv(index=False).encode("utf-8"), "jobs.csv", "text/csv")
    with c2:
        st.download_button("Download email (weekly.html)", html, "weekly.html", "text/html")
    with c3:
        can_send = all(os.getenv(k) for k in ["SMTP_HOST","SMTP_PORT","SMTP_USER","SMTP_PASS","EMAIL_TO"])
        send_click = st.button("Send email now", disabled=not can_send)
        if not can_send:
            st.caption("Set SMTP_* and EMAIL_* in .env to enable sending.")
        if send_click:
            try:
                subject = f"AI Jobs — Weekly Snapshot ({date.today().isoformat()})"
                send_email(subject, html, text_body)
                st.success("Email sent ✅")
            except Exception as e:
                st.error(f"Failed to send: {e}")


if __name__ == "__main__":
    main()
