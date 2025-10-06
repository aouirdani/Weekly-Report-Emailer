# src/scrape.py
"""
Robust job board scraper adapters
- Greenhouse: boards-api.greenhouse.io (token extracted from page URL)
- Ashby:      jobs.ashbyhq.com/<company> (HTML parsing)
- Lever:      api.lever.co (optional; used if a Lever board is passed)
- ai-jobs:    ai-jobs.net (HTML parsing; brittle vs. ATS but useful as extra source)

Python 3.9 compatible (uses typing.Optional, no PEP 604 unions).

Public entry: fetch_jobs(source_url: str, max_jobs: int = 100, save_html: bool = False) -> pd.DataFrame
Columns: title, company, link
"""

from __future__ import annotations

import re
import requests
from typing import Optional
from urllib.parse import urljoin, urlparse
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

# --- HTTP headers to avoid simple bot filters ---
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.8",
    "Cache-Control": "no-cache",
}


# ---------------------------
# Utilities
# ---------------------------
def _clean_df(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure expected columns, strip, drop dupes, keep only http links."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["title", "company", "link"])

    for col in ["title", "company", "link"]:
        if col not in df.columns:
            df[col] = None

    df["title"] = df["title"].fillna("").astype(str).str.strip()
    df["company"] = df["company"].fillna("Unknown").astype(str).str.strip()
    df["link"] = df["link"].fillna("").astype(str).str.strip()

    df = df[df["link"].str.startswith("http")]
    df = df.drop_duplicates(subset=["title", "company", "link"]).reset_index(drop=True)
    return df


def _save_html(name: str, html: str) -> None:
    Path("data/raw").mkdir(parents=True, exist_ok=True)
    Path(f"data/raw/{name}.html").write_text(html, encoding="utf-8")


def _company_from_host(url: str) -> Optional[str]:
    """Best-effort company guess from hostname/ATS-specific patterns."""
    if not url:
        return None
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return None

    # Lever subpath: jobs.lever.co/<company>/
    m = re.search(r"jobs\.lever\.co/([^/]+)/?", url, re.I)
    if m:
        return m.group(1).replace("-", " ").title()

    # Greenhouse subpath: boards.greenhouse.io/<company> or job-boards.greenhouse.io/<company>
    m = re.search(r"(?:boards|job-boards)\.greenhouse\.io/([^/?#]+)/?", url, re.I)
    if m:
        return m.group(1).replace("-", " ").title()

    # Ashby path: jobs.ashbyhq.com/<company>/
    m = re.search(r"jobs\.ashbyhq\.com/([^/]+)/?", url, re.I)
    if m:
        return m.group(1).replace("-", " ").title()

    # Workable subdomain: <company>.workable.com
    m = re.search(r"([a-z0-9-]+)\.workable\.com", host, re.I)
    if m:
        return m.group(1).replace("-", " ").title()

    # Generic fallback: second-level domain
    parts = host.split(".")
    if len(parts) >= 2:
        sld = parts[-2]
        if sld not in {"www", "jobs", "careers", "boards", "app", "workday"}:
            return sld.replace("-", " ").title()
    return None


# ---------------------------
# Greenhouse (API)
# ---------------------------
def _fetch_greenhouse(board_url: str, max_jobs: int) -> pd.DataFrame:
    """
    Use Greenhouse Job Board API:
      GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs
    Accepts page URLs or API URLs; extracts board_token robustly.
    """
    # board token from page url or api url
    m = (
        re.search(r"(?:boards|job-boards)\.greenhouse\.io/([^/?#]+)", board_url, re.I)
        or re.search(r"boards-api\.greenhouse\.io/v1/boards/([^/?#]+)/?", board_url, re.I)
    )
    if not m:
        return pd.DataFrame(columns=["title", "company", "link"])
    token = m.group(1)

    api = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    r = requests.get(api, timeout=25, headers=HEADERS)
    r.raise_for_status()
    data = r.json() or {}
    jobs = data.get("jobs", [])

    rows = []
    company_name = token.replace("-", " ").title()
    for j in jobs[:max_jobs]:
        rows.append(
            {
                "title": j.get("title"),
                "company": company_name,
                "link": j.get("absolute_url"),
            }
        )
    return _clean_df(pd.DataFrame(rows))


# ---------------------------
# Ashby (HTML)
# ---------------------------
def _fetch_ashby(board_url: str, max_jobs: int, save_html: bool = False) -> pd.DataFrame:
    """
    Parse jobs.ashbyhq.com/<company> board (HTML).
    We grab anchors pointing to /<company>/... and use their text as title.
    """
    m = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", board_url, re.I)
    if not m:
        return pd.DataFrame(columns=["title", "company", "link"])
    company_slug = m.group(1)
    company_name = company_slug.replace("-", " ").title()

    r = requests.get(board_url, timeout=25, headers=HEADERS)
    r.raise_for_status()
    if save_html:
        _save_html("ashby_latest", r.text)
    soup = BeautifulSoup(r.text, "html.parser")

    rows = []
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        if f"/{company_slug}/" not in href:
            continue
        link = href if href.startswith("http") else urljoin(board_url, href)
        title = a.get_text(" ", strip=True)
        # Basic sanity checks
        if not title or len(title) < 6:
            continue
        bad = {"privacy", "terms", "login", "account", "media", "about", "contact", "careers"}
        if any(b in title.lower() for b in bad):
            continue
        rows.append({"title": title, "company": company_name, "link": link})
        if len(rows) >= max_jobs:
            break

    return _clean_df(pd.DataFrame(rows))


# ---------------------------
# Lever (API) - optional adapter
# ---------------------------
def _fetch_lever(board_url: str, max_jobs: int) -> pd.DataFrame:
    """
    Lever API:
      https://api.lever.co/v0/postings/{company}?mode=json
    Accepts page URL like https://jobs.lever.co/<company>.
    """
    m = re.search(r"jobs\.lever\.co/([^/?#]+)", board_url, re.I)
    if not m:
        return pd.DataFrame(columns=["title", "company", "link"])
    company = m.group(1)

    api = f"https://api.lever.co/v0/postings/{company}?mode=json"
    r = requests.get(api, timeout=25, headers=HEADERS)
    if r.status_code == 404:
        # board might not exist on Lever
        return pd.DataFrame(columns=["title", "company", "link"])
    r.raise_for_status()
    data = r.json() or []

    rows = []
    company_name = company.replace("-", " ").title()
    for job in data[:max_jobs]:
        title = job.get("text")
        link = job.get("hostedUrl") or job.get("applyUrl")
        if title and link:
            rows.append({"title": title, "company": company_name, "link": link})
    return _clean_df(pd.DataFrame(rows))


# ---------------------------
# ai-jobs.net (HTML)
# ---------------------------
def _fetch_ai_jobs(source_url: str, max_jobs: int, save_html: bool = False) -> pd.DataFrame:
    r = requests.get(source_url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    if save_html:
        _save_html("ai_jobs_latest", r.text)
    soup = BeautifulSoup(r.text, "html.parser")

    rows = []

    # Primary card selector used by ai-jobs.net
    for card in soup.select("a.job-listing"):
        title_el = card.select_one(".job-title") or card.select_one(".title")
        comp_el = card.select_one(".company")
        link = card.get("href")
        rows.append(
            {
                "title": title_el.get_text(strip=True) if title_el else None,
                "company": comp_el.get_text(strip=True) if comp_el else None,
                "link": urljoin(r.url, link) if link else "",
            }
        )
        if len(rows) >= max_jobs:
            break

    # Fallback: anchors that look like job detail pages
    if len(rows) < max_jobs:
        for a in soup.select('a[href*="/job/"], a[href*="job/"]'):
            text = a.get_text(" ", strip=True)
            link = urljoin(r.url, a.get("href", ""))
            if not text or len(text) < 6:
                continue
            # Avoid nav/boilerplate
            bad = {"privacy", "terms", "login", "account", "media", "about", "contact"}
            if any(b in text.lower() for b in bad):
                continue
            rows.append({"title": text, "company": _company_from_host(link), "link": link})
            if len(rows) >= max_jobs:
                break

    return _clean_df(pd.DataFrame(rows))


# ---------------------------
# Router
# ---------------------------
def fetch_jobs(source_url: str, max_jobs: int = 100, save_html: bool = False) -> pd.DataFrame:
    """
    Route to the correct adapter based on URL.
    - Greenhouse: use official API
    - Ashby: parse HTML
    - Lever: use API (optional; if board exists)
    - ai-jobs.net: parse HTML
    """
    if not source_url or not source_url.startswith("http"):
        raise ValueError(f"Bad SOURCE_URL: {source_url!r}")

    u = source_url.lower()

    # Greenhouse family (page or API)
    if "greenhouse.io" in u:
        df = _fetch_greenhouse(source_url, max_jobs)
        if not df.empty:
            return df

    # Ashby
    if "jobs.ashbyhq.com" in u:
        df = _fetch_ashby(source_url, max_jobs, save_html=save_html)
        if not df.empty:
            return df

    # Lever
    if "jobs.lever.co" in u:
        df = _fetch_lever(source_url, max_jobs)
        if not df.empty:
            return df

    # ai-jobs.net (or default HTML)
    if "ai-jobs.net" in u:
        return _fetch_ai_jobs(source_url, max_jobs, save_html=save_html)

    # Last-resort: try HTML parse using ai-jobs logic (generic-ish)
    return _fetch_ai_jobs(source_url, max_jobs, save_html=save_html)


# ---------------------------
# Manual test
# ---------------------------
if __name__ == "__main__":
    # Quick smoke test (reads SOURCE_URL from env if present)
    try:
        from dotenv import load_dotenv
        import os

        load_dotenv()
        url = os.getenv("SOURCE_URL", "https://jobs.ashbyhq.com/openai")
        print("Testing fetch_jobs on:", url)
        df_test = fetch_jobs(url, max_jobs=50, save_html=True)
        print(df_test.head(10))
        print("Rows:", len(df_test))
    except Exception as e:
        print("Error:", e)
