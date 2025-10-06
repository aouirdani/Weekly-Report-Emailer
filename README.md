# AI Jobs — Weekly Snapshot

A portfolio-ready data app that:
- Scrapes AI/ML job listings from stable sources (Ashby, Greenhouse) + optional HTML sources (ai-jobs.net)
- Filters, ranks, and summarizes “Top Engineering Roles”
- Generates an HTML+text weekly email (SMTP), and
- Presents everything in a Streamlit dashboard

> Live UI (Streamlit): interactive filtering, KPIs, CSV/HTML download, optional email sending.

---

## ✨ Features
- **Robust scraping**  
  - ✅ Greenhouse via official API (`boards-api.greenhouse.io`)  
  - ✅ Ashby (jobs.ashbyhq.com) HTML parser  
  - 🟨 Optional Lever API adapter  
  - 🟨 ai-jobs.net HTML fallback (brittle; use as extra source only)
- **Portfolio polish**  
  - Streamlit dashboard with KPIs & filters  
  - HTML email preview + download  
  - Optional SMTP send
- **Weekly automation**  
  - CLI mode (`python -m src.run`) for cron/GitHub Actions

---

## 🗂 Project Structure
