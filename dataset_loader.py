
import os
import json
import logging
import pandas as pd
from dataset_schema import merge_ngo_frames, normalize_ngo_dataframe

logger = logging.getLogger(__name__)

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Dataset file paths
_DATASET_PATH   = os.path.join(BASE_DIR, "final_ngo_dataset.csv")
_FINAL_NGO_PATH = os.path.join(BASE_DIR, "non-profits_final.csv")
_CLEARGIVE_PATH = os.getenv("CLEARGIVE_CSV_PATH", os.path.join(BASE_DIR, "cleargive.csv"))
_ANALYTICS_PATH = os.path.join(BASE_DIR, "dataset_analytics.json")
_ANOMALY_PATH   = os.path.join(BASE_DIR, "nonprofit_anomalies.csv")
_QUALITY_PATH   = os.path.join(BASE_DIR, "nonprofit_quality.csv")
_GRANTS_PATH    = os.path.join(BASE_DIR, "grants_final.csv")
_DONATIONS_PATH = os.path.join(BASE_DIR, "real_donations.json")

# Module-level caches
_dataset         = None
_analytics       = None
_anomaly_df      = None
_quality_df      = None
_grants_df       = None
_real_donations  = None


# ── Primary NGO dataset ────────────────────────────────────────────────────────

def get_dataset() -> pd.DataFrame | None:
    global _dataset
    if _dataset is None:
        _dataset = _load_dataset()
    return _dataset


def _load_dataset() -> pd.DataFrame | None:
    frames = []

    # Try merged final dataset first
    for path in (_DATASET_PATH, _FINAL_NGO_PATH):
        if os.path.exists(path):
            try:
                df = pd.read_csv(path, low_memory=False)
                frames.append(normalize_ngo_dataframe(df, os.path.basename(path)))
                logger.info(f"Dataset loaded: {os.path.basename(path)} | {len(df):,} rows")
                break
            except Exception as e:
                logger.error(f"Dataset load error ({os.path.basename(path)}): {e}")

    if os.path.exists(_CLEARGIVE_PATH):
        try:
            df = pd.read_csv(_CLEARGIVE_PATH, low_memory=False)
            frames.append(normalize_ngo_dataframe(df, "cleargive.csv"))
            logger.info(f"Dataset loaded: cleargive.csv | {len(df):,} rows")
        except Exception as e:
            logger.error(f"Dataset load error (cleargive.csv): {e}")

    if frames:
        merged = merge_ngo_frames(frames)
        logger.info(f"Unified NGO dataset: {len(merged):,} rows after normalization/deduplication")
        return merged

    logger.warning("No NGO dataset found — add cleargive.csv or run data_pipeline.py to generate final_ngo_dataset.csv")
    return None


# ── Anomaly dataset ────────────────────────────────────────────────────────────

def get_anomaly_df() -> pd.DataFrame | None:
    global _anomaly_df
    if _anomaly_df is None:
        if os.path.exists(_ANOMALY_PATH):
            try:
                _anomaly_df = pd.read_csv(_ANOMALY_PATH, low_memory=False, dtype=str)
                _anomaly_df.columns = _anomaly_df.columns.str.strip()
                for col in ["anomaly_score", "impact_score"]:
                    if col in _anomaly_df.columns:
                        _anomaly_df[col] = pd.to_numeric(_anomaly_df[col], errors="coerce").fillna(0)
                logger.info(f"Anomaly dataset: {len(_anomaly_df):,} rows")
            except Exception as e:
                logger.error(f"Anomaly dataset load error: {e}")
    return _anomaly_df


def get_ngo_risk(ein: str) -> dict:
    """Return risk level + anomaly score for a given EIN."""
    df = get_anomaly_df()
    if df is None:
        return {"risk_level": "Unknown", "anomaly_score": 0.0, "is_anomalous": False}
    row = df[df["EIN"].astype(str).str.strip() == str(ein).strip()]
    if row.empty:
        return {"risk_level": "Low", "anomaly_score": 0.0, "is_anomalous": False}
    r = row.iloc[0]
    return {
        "risk_level":    str(r.get("risk_level", "Low")),
        "anomaly_score": float(r.get("anomaly_score", 0) or 0),
        "is_anomalous":  str(r.get("is_anomalous", "False")) == "True",
        "anomaly_type":  str(r.get("anomaly_type", "")),
    }


# ── Quality dataset ────────────────────────────────────────────────────────────

def get_quality_df() -> pd.DataFrame | None:
    global _quality_df
    if _quality_df is None:
        if os.path.exists(_QUALITY_PATH):
            try:
                _quality_df = pd.read_csv(_QUALITY_PATH, low_memory=False)
                logger.info(f"Quality dataset: {len(_quality_df):,} rows")
            except Exception as e:
                logger.error(f"Quality dataset load error: {e}")
    return _quality_df


def get_ngo_quality(ein: str) -> dict:
    """Return data quality score for a given EIN."""
    df = get_quality_df()
    if df is None:
        return {"confidence_score": 0.5, "data_quality": "unknown"}
    row = df[df["EIN"].astype(str).str.strip() == str(ein).strip()]
    if row.empty:
        return {"confidence_score": 0.5, "data_quality": "unknown"}
    r = row.iloc[0]
    return {
        "confidence_score": float(r.get("confidence_score", 0.5) or 0.5),
        "data_quality":     str(r.get("data_quality", "unknown")),
        "has_mission":      bool(r.get("has_mission", False)),
        "has_financial":    bool(r.get("has_financial", False)),
        "has_impact":       bool(r.get("has_impact", False)),
    }


# ── Grants dataset ─────────────────────────────────────────────────────────────

def get_grants_df() -> pd.DataFrame | None:
    global _grants_df
    if _grants_df is None:
        if os.path.exists(_GRANTS_PATH):
            try:
                _grants_df = pd.read_csv(_GRANTS_PATH, low_memory=False)
                logger.info(f"Grants dataset: {len(_grants_df):,} rows")
            except Exception as e:
                logger.error(f"Grants load error: {e}")
    return _grants_df


def search_grants(query="", category="", page=1, per_page=20) -> dict:
    """Search grants by title or category."""
    df = get_grants_df()
    if df is None:
        return {"grants": [], "total": 0, "page": page}

    filtered = df.copy()
    if query:
        q = query.lower()
        mask = filtered.get("opportunity_title", pd.Series(dtype=str)).str.lower().str.contains(q, na=False)
        if "grant_description" in filtered.columns:
            mask = mask | filtered["grant_description"].str.lower().str.contains(q, na=False)
        filtered = filtered[mask]

    if category and category != "All" and "category" in filtered.columns:
        filtered = filtered[filtered["category"] == category]

    total = len(filtered)
    start = (page - 1) * per_page
    page_df = filtered.iloc[start: start + per_page]

    cols = ["opportunity_id", "opportunity_title", "agency_name", "category",
            "award_ceiling", "award_floor", "post_date", "close_date"]
    avail = [c for c in cols if c in page_df.columns]
    records = page_df[avail].fillna("").to_dict("records")

    return {
        "grants":       records,
        "total":        total,
        "page":         page,
        "per_page":     per_page,
        "total_pages":  (total + per_page - 1) // per_page,
    }


# ── Real donations ─────────────────────────────────────────────────────────────

def get_real_donations() -> list:
    global _real_donations
    if _real_donations is None:
        if os.path.exists(_DONATIONS_PATH):
            try:
                with open(_DONATIONS_PATH, encoding="utf-8") as f:
                    _real_donations = json.load(f)
                logger.info(f"Real donations loaded: {len(_real_donations)}")
            except Exception as e:
                logger.error(f"real_donations load error: {e}")
                _real_donations = []
        else:
            _real_donations = []
    return _real_donations


# ── Analytics ──────────────────────────────────────────────────────────────────

def get_analytics() -> dict:
    global _analytics
    if _analytics is None:
        _analytics = _load_analytics()
    return _analytics


def _load_analytics() -> dict:
    # Try pre-computed JSON first
    if os.path.exists(_ANALYTICS_PATH):
        try:
            with open(_ANALYTICS_PATH) as f:
                base = json.load(f)
        except Exception:
            base = {}
    else:
        base = {}

    # Enrich with live stats from all datasets
    enrichment = {}

    anom_df = get_anomaly_df()
    if anom_df is not None:
        enrichment["anomaly_dataset_rows"] = len(anom_df)
        enrichment["anomalous_count"]      = int((anom_df.get("is_anomalous", pd.Series()) == "True").sum())

    qual_df = get_quality_df()
    if qual_df is not None:
        enrichment["quality_dataset_rows"] = len(qual_df)
        enrichment["high_quality_ngos"]    = int((qual_df.get("data_quality", pd.Series()) == "good").sum())

    grants_df = get_grants_df()
    if grants_df is not None:
        enrichment["grants_count"]    = len(grants_df)
        enrichment["grants_categories"] = (
            grants_df["category"].value_counts().head(10).to_dict()
            if "category" in grants_df.columns else {}
        )

    real_doms = get_real_donations()
    if real_doms:
        enrichment["real_donations_count"] = len(real_doms)
        enrichment["real_donations_causes"] = {}
        for d in real_doms:
            c = d.get("cause", "Unknown")
            enrichment["real_donations_causes"][c] = enrichment["real_donations_causes"].get(c, 0) + 1

    base.update(enrichment)

    # Live dataset stats reflect cleargive.csv merges and deduplication.
    df = get_dataset()
    if df is not None:
        data_sources = (
            {str(k): int(v) for k, v in df["Data_Source"].value_counts().to_dict().items()}
            if "Data_Source" in df.columns else {}
        )
        base.update({
            "total_ngos":    int(len(df)),
            "total_states":  int(df["State"].nunique()) if "State" in df.columns else 0,
            "total_sectors": int(df["Sector"].nunique()) if "Sector" in df.columns else 0,
            "data_sources":  data_sources,
        })

    return base


# ── Main NGO search (used by app.py) ──────────────────────────────────────────

def search_ngos(query="", sector="", state="", page=1, per_page=20) -> dict:
    """
    Search and paginate NGOs from the primary dataset.
    Enriches each result with anomaly risk and quality scores.
    """
    df = get_dataset()
    if df is None:
        return {"ngos": [], "total": 0, "page": page, "per_page": per_page, "total_pages": 0}

    name_col   = "NGO_Name" if "NGO_Name" in df.columns else "NAME"
    sector_col = "Sector"   if "Sector"   in df.columns else None
    state_col  = "State"    if "State"    in df.columns else "STATE" if "STATE" in df.columns else None

    filtered = df.copy()

    if query:
        q    = query.lower()
        mask = filtered[name_col].str.lower().str.contains(q, na=False)
        if "EIN" in filtered.columns:
            mask = mask | filtered["EIN"].astype(str).str.contains(q, na=False)
        filtered = filtered[mask]

    if sector and sector != "All" and sector_col:
        filtered = filtered[filtered[sector_col] == sector]

    if state and state != "All" and state_col:
        filtered = filtered[filtered[state_col] == state]

    total   = len(filtered)
    start   = (page - 1) * per_page
    page_df = filtered.iloc[start: start + per_page]

    base_cols = ["EIN", name_col, state_col, sector_col, "Score",
                 "Income", "Assets", "Risk_Level", "Anomaly_Score", "Is_Anomalous"]
    avail = [c for c in base_cols if c and c in page_df.columns]
    records = page_df[avail].fillna("").to_dict("records")

    # Enrich each record with real-time anomaly + quality data
    for rec in records:
        ein = str(rec.get("EIN", "")).strip()
        if ein:
            risk = get_ngo_risk(ein)
            qual = get_ngo_quality(ein)
            # Only override if dataset doesn't already have risk data
            if not rec.get("Risk_Level") or rec.get("Risk_Level") == "":
                rec["Risk_Level"]    = risk["risk_level"]
                rec["Anomaly_Score"] = risk["anomaly_score"]
                rec["Is_Anomalous"]  = risk["is_anomalous"]
            rec["confidence_score"] = qual["confidence_score"]
            rec["data_quality"]     = qual["data_quality"]
        # Normalise name key for frontend
        if name_col != "NGO_Name" and name_col in rec:
            rec["NGO_Name"] = rec.pop(name_col)

    return {
        "ngos":        records,
        "total":       total,
        "page":        page,
        "per_page":    per_page,
        "total_pages": (total + per_page - 1) // per_page,
    }
