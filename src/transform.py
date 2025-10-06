import pandas as pd

ENGINEERING_KEYWORDS = ["engineer", "ml", "machine learning", "data", "ai", "platform", "mlops", "research", "scientist"]

def _ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    for col in ["title", "company", "link"]:
        if col not in df.columns:
            df[col] = None
    df["title"] = df["title"].fillna("")
    df["company"] = df["company"].fillna("Unknown")
    df["link"] = df["link"].fillna("")
    return df

def filter_top_engineering(df: pd.DataFrame, top_n: int = 5) -> pd.DataFrame:
    df = _ensure_columns(df.copy())
    if df.empty:
        return df
    mask = df["title"].str.lower().apply(lambda t: any(k in t for k in ENGINEERING_KEYWORDS))
    filtered = df[mask].drop_duplicates(subset=["title","company"]).head(top_n)
    if filtered.empty:
        # fallback: just take the first N
        filtered = df.head(top_n)
    return filtered.reset_index(drop=True)

def basic_stats(df: pd.DataFrame) -> dict:
    df = _ensure_columns(df.copy())
    if df.empty:
        return {"total_scraped": 0, "unique_companies": 0, "top_companies": {}}
    by_company = df.groupby("company", dropna=False).size().sort_values(ascending=False)
    return {
        "total_scraped": int(len(df)),
        "unique_companies": int(df["company"].nunique(dropna=True)),
        "top_companies": by_company.head(5).to_dict(),
    }
