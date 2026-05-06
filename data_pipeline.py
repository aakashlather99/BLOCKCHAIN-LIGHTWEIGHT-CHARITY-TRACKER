"""
ClearGive — data_pipeline.py (v7 — All Datasets Integrated)

Merges FIVE datasets into final_ngo_dataset.csv:
  1. non-profits.csv          (240,585 IRS nonprofits)
  2. CLEAN_charity_data.csv   (8,408 charity ratings)
  3. nonprofit_anomalies.csv  (240,585 anomaly scores)
  4. nonprofit_quality.csv    (240,585 data quality scores)  ← NEW
  5. non-profits_final.csv    (extended profile data)        ← NEW

Also generates:
  - dataset_analytics.json   (enriched with quality + grants stats)
  - Validates grants_final.csv and real_donations.json are present

Output schema additions vs v6:
  confidence_score, data_quality, has_mission, has_financial,
  has_impact, has_basic (from nonprofit_quality.csv)
  impact_score, mission_statement, financial_metric (from nonprofits_final.csv)
"""
import os, sys, logging, json
import pandas as pd
import numpy as np
from dataset_schema import merge_ngo_frames, normalize_ngo_dataframe

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

NTEE_SECTOR_MAP = {
    "A": "Arts & Culture", "B": "Education", "C": "Environment",
    "D": "Animal Welfare", "E": "Healthcare", "F": "Mental Health",
    "G": "Disease & Disorders", "H": "Medical Research", "I": "Crime & Legal",
    "J": "Employment", "K": "Food & Agriculture", "L": "Housing & Shelter",
    "M": "Public Safety", "N": "Recreation & Sports", "O": "Youth Development",
    "P": "Human Services", "Q": "International Affairs", "R": "Civil Rights",
    "S": "Community Development", "T": "Philanthropy & Voluntarism",
    "U": "Science & Technology", "V": "Social Science", "W": "Public Affairs",
    "X": "Religion", "Y": "Mutual Benefit", "Z": "Unknown",
}


def load_nonprofits(path: str) -> pd.DataFrame:
    logger.info(f"Loading non-profits.csv ...")
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df.columns = df.columns.str.strip().str.upper()
    for col in ["INCOME_AMT", "ASSET_AMT", "REVENUE_AMT"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(np.int64)
    df = df.dropna(subset=["EIN", "NAME"])
    df = df[df["EIN"].str.strip() != ""]
    df = df.drop_duplicates(subset="EIN", keep="first")
    df["SECTOR"] = df.get("NTEE_CD", pd.Series(dtype=str)).fillna("Z").str[0].str.upper().map(NTEE_SECTOR_MAP).fillna("Other")
    df["STATE"]  = df.get("STATE", pd.Series(dtype=str)).fillna("").str.strip().str.upper()
    logger.info(f"  Nonprofits: {len(df):,} rows")
    return df


def load_charity_ratings(path: str) -> pd.DataFrame:
    logger.info("Loading CLEAN_charity_data.csv ...")
    df = pd.read_csv(path, dtype=str, low_memory=False)
    rename = {"ein": "EIN", "name": "CHARITY_NAME", "score": "SCORE",
               "category": "CATEGORY", "subcategory": "SUBCATEGORY",
               "tot_rev": "TOTAL_REVENUE", "tot_exp": "TOTAL_EXPENSE",
               "program_exp_p": "PROGRAM_EXP_PCT", "admin_exp_p": "ADMIN_EXP_PCT",
               "fund_eff": "FUND_EFFICIENCY"}
    df = df.rename(columns=rename)
    for col in ["SCORE", "TOTAL_REVENUE", "TOTAL_EXPENSE",
                "PROGRAM_EXP_PCT", "ADMIN_EXP_PCT", "FUND_EFFICIENCY"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["EIN"])
    df["EIN"] = df["EIN"].astype(str).str.strip()
    df = df.drop_duplicates(subset="EIN", keep="first")
    logger.info(f"  Ratings: {len(df):,} rows")
    return df


def load_anomalies(path: str) -> pd.DataFrame:
    logger.info("Loading nonprofit_anomalies.csv ...")
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df.columns = df.columns.str.strip()
    for col in ["anomaly_score", "impact_score", "financial_metric", "impact_efficiency"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["is_anomalous"] = df.get("is_anomalous", pd.Series(dtype=str)).map(
        {"True": True, "False": False}).fillna(False)
    rename = {"NAME": "ANOMALY_NAME", "anomaly_score": "ANOMALY_SCORE",
               "risk_level": "RISK_LEVEL", "is_anomalous": "IS_ANOMALOUS",
               "anomaly_type": "ANOMALY_TYPE", "impact_score": "IMPACT_SCORE"}
    df = df.rename(columns=rename)
    df = df.dropna(subset=["EIN"])
    df["EIN"] = df["EIN"].astype(str).str.strip()
    df = df.drop_duplicates(subset="EIN", keep="first")
    logger.info(f"  Anomalies: {len(df):,} rows")
    return df


def load_quality(path: str) -> pd.DataFrame:
    """Load nonprofit_quality.csv — new in v7."""
    if not os.path.exists(path):
        logger.warning(f"nonprofit_quality.csv not found at {path}")
        return pd.DataFrame(columns=["EIN", "confidence_score", "data_quality",
                                       "has_mission", "has_financial", "has_impact"])
    logger.info("Loading nonprofit_quality.csv ...")
    df = pd.read_csv(path, low_memory=False)
    for col in ["confidence_score"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["EIN"] = df["EIN"].astype(str).str.strip()
    df = df.drop_duplicates(subset="EIN", keep="first")
    # Keep only needed columns
    keep = [c for c in ["EIN", "confidence_score", "data_quality",
                          "has_mission", "has_financial", "has_impact", "has_basic"]
            if c in df.columns]
    logger.info(f"  Quality: {len(df):,} rows")
    return df[keep]


def load_nonprofits_final(path: str) -> pd.DataFrame:
    """Load non-profits_final.csv extended profiles — new in v7."""
    if not os.path.exists(path):
        logger.warning(f"non-profits_final.csv not found at {path}")
        return pd.DataFrame(columns=["EIN"])
    logger.info("Loading non-profits_final.csv ...")
    df = pd.read_csv(path, low_memory=False, dtype=str)
    df.columns = df.columns.str.strip()
    for col in ["impact_score_numeric", "impact_efficiency", "financial_metric"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["EIN"] = df["EIN"].astype(str).str.strip()
    df = df.drop_duplicates(subset="EIN", keep="first")
    keep = [c for c in ["EIN", "impact_score", "mission_statement",
                          "financial_metric", "impact_score_numeric", "impact_efficiency"]
            if c in df.columns]
    logger.info(f"  Nonprofits Final: {len(df):,} rows")
    return df[keep] if keep else pd.DataFrame(columns=["EIN"])


def load_cleargive(path: str) -> pd.DataFrame:
    """Load and normalize the optional cleargive.csv research dataset."""
    if not os.path.exists(path):
        logger.warning(f"cleargive.csv not found at {path}; continuing with existing sources")
        return pd.DataFrame(columns=["EIN", "NGO_Name", "State", "Sector", "Data_Source"])
    logger.info("Loading cleargive.csv ...")
    df = pd.read_csv(path, low_memory=False)
    df = normalize_ngo_dataframe(df, "cleargive.csv")
    logger.info(f"  ClearGive: {len(df):,} rows")
    return df


def merge_datasets(nonprofits, ratings, anomalies, quality, finals, cleargive=None) -> pd.DataFrame:
    logger.info("Merging available datasets on EIN ...")
    np_cols = [c for c in ["EIN", "NAME", "STATE", "CITY", "SECTOR", "NTEE_CD",
                             "INCOME_AMT", "ASSET_AMT", "REVENUE_AMT"] if c in nonprofits.columns]
    merged = nonprofits[np_cols].copy()

    rate_cols = [c for c in ["EIN", "SCORE", "CATEGORY", "SUBCATEGORY",
                               "TOTAL_REVENUE", "PROGRAM_EXP_PCT", "ADMIN_EXP_PCT",
                               "FUND_EFFICIENCY"] if c in ratings.columns]
    if rate_cols:
        merged = merged.merge(ratings[rate_cols], on="EIN", how="left")

    anom_cols = [c for c in ["EIN", "ANOMALY_SCORE", "RISK_LEVEL",
                               "IS_ANOMALOUS", "ANOMALY_TYPE", "IMPACT_SCORE"]
                 if c in anomalies.columns]
    if anom_cols:
        merged = merged.merge(anomalies[anom_cols], on="EIN", how="left")

    if "EIN" in quality.columns and len(quality) > 0:
        merged = merged.merge(quality, on="EIN", how="left")

    if "EIN" in finals.columns and len(finals) > 0:
        merged = merged.merge(finals, on="EIN", how="left")

    # Fill defaults
    merged["RISK_LEVEL"]   = merged.get("RISK_LEVEL", pd.Series()).fillna("Low")
    merged["IS_ANOMALOUS"] = merged.get("IS_ANOMALOUS", pd.Series()).fillna(False)
    merged["SCORE"]        = merged.get("SCORE", pd.Series()).fillna(0.0)
    merged["ANOMALY_SCORE"] = merged.get("ANOMALY_SCORE", pd.Series()).fillna(0.0)
    merged["confidence_score"] = merged.get("confidence_score", pd.Series()).fillna(0.5)

    final_rename = {
        "NAME": "NGO_Name", "STATE": "State", "CITY": "City",
        "SECTOR": "Sector", "NTEE_CD": "NTEE_Code",
        "INCOME_AMT": "Income", "ASSET_AMT": "Assets", "REVENUE_AMT": "Revenue",
        "SCORE": "Score", "CATEGORY": "Category", "SUBCATEGORY": "Subcategory",
        "TOTAL_REVENUE": "Total_Revenue", "PROGRAM_EXP_PCT": "Program_Expense_Pct",
        "ADMIN_EXP_PCT": "Admin_Expense_Pct", "FUND_EFFICIENCY": "Fund_Efficiency",
        "RISK_LEVEL": "Risk_Level", "IS_ANOMALOUS": "Is_Anomalous",
        "ANOMALY_SCORE": "Anomaly_Score", "ANOMALY_TYPE": "Anomaly_Type",
        "IMPACT_SCORE": "Impact_Score",
    }
    merged = merged.rename(columns={k: v for k, v in final_rename.items() if k in merged.columns})
    merged = normalize_ngo_dataframe(merged, "pipeline_merge")
    if cleargive is not None and not cleargive.empty:
        merged = merge_ngo_frames([merged, cleargive])
    logger.info(f"  Merged: {len(merged):,} rows, {len(merged.columns)} columns")
    return merged


def generate_analytics(df: pd.DataFrame, grants_path: str, donations_path: str) -> dict:
    analytics = {
        "total_ngos":       int(len(df)),
        "total_states":     int(df["State"].nunique()) if "State" in df.columns else 0,
        "total_sectors":    int(df["Sector"].nunique()) if "Sector" in df.columns else 0,
        "anomalous_count":  int(df.get("Is_Anomalous", pd.Series()).sum()),
        "anomaly_rate_pct": round(float(df.get("Is_Anomalous", pd.Series()).mean() * 100), 2),
        "total_income":     float(df.get("Income", pd.Series()).sum()),
        "total_assets":     float(df.get("Assets", pd.Series()).sum()),
        "avg_score":        round(float(df.loc[df.get("Score", 0) > 0, "Score"].mean()), 2)
                            if "Score" in df.columns and (df["Score"] > 0).any() else 0,
        "sector_distribution": (df["Sector"].value_counts().head(15).to_dict()
                                 if "Sector" in df.columns else {}),
        "state_distribution":  (df["State"].value_counts().head(20).to_dict()
                                 if "State" in df.columns else {}),
        "risk_distribution":   (df["Risk_Level"].value_counts().to_dict()
                                 if "Risk_Level" in df.columns else {}),
    }
    # Quality stats
    if "confidence_score" in df.columns:
        analytics["avg_confidence_score"] = round(float(df["confidence_score"].mean()), 4)
        analytics["high_quality_count"]   = int((df["confidence_score"] >= 0.7).sum())

    # Grants stats
    if os.path.exists(grants_path):
        try:
            g = pd.read_csv(grants_path, usecols=["category", "award_ceiling"], low_memory=False)
            analytics["grants_total"]      = int(len(g))
            analytics["grants_categories"] = g["category"].value_counts().head(10).to_dict()
            analytics["grants_avg_ceiling"] = round(float(pd.to_numeric(
                g["award_ceiling"], errors="coerce").mean()), 2)
        except Exception as e:
            logger.warning(f"Grants analytics error: {e}")

    # Real donations stats
    if os.path.exists(donations_path):
        try:
            with open(donations_path) as f:
                doms = json.load(f)
            analytics["real_donations_count"]  = len(doms)
            analytics["real_donations_causes"] = {}
            for d in doms:
                c = d.get("cause", "Unknown")
                analytics["real_donations_causes"][c] = \
                    analytics["real_donations_causes"].get(c, 0) + 1
        except Exception as e:
            logger.warning(f"Real donations analytics error: {e}")

    # Clean Inf/NaN
    for k in ["total_income", "total_assets"]:
        if np.isinf(analytics.get(k, 0)) or np.isnan(analytics.get(k, 0)):
            analytics[k] = 0.0
    return analytics


def main():
    paths = {
        "nonprofits": os.path.join(BASE_DIR, "non-profits.csv"),
        "existing_merged": os.path.join(BASE_DIR, "final_ngo_dataset.csv"),
        "cleargive":  os.getenv("CLEARGIVE_CSV_PATH", os.path.join(BASE_DIR, "cleargive.csv")),
        "ratings":    os.path.join(BASE_DIR, "CLEAN_charity_data.csv"),
        "anomalies":  os.path.join(BASE_DIR, "nonprofit_anomalies.csv"),
        "quality":    os.path.join(BASE_DIR, "nonprofit_quality.csv"),
        "finals":     os.path.join(BASE_DIR, "non-profits_final.csv"),
        "grants":     os.path.join(BASE_DIR, "grants_final.csv"),
        "donations":  os.path.join(BASE_DIR, "real_donations.json"),
    }

    cleargive = load_cleargive(paths["cleargive"])

    if os.path.exists(paths["nonprofits"]):
        nonprofits = load_nonprofits(paths["nonprofits"])
        ratings    = load_charity_ratings(paths["ratings"]) if os.path.exists(paths["ratings"]) else pd.DataFrame(columns=["EIN"])
        anomalies  = load_anomalies(paths["anomalies"]) if os.path.exists(paths["anomalies"]) else pd.DataFrame(columns=["EIN"])
        quality    = load_quality(paths["quality"])
        finals     = load_nonprofits_final(paths["finals"])
        merged = merge_datasets(nonprofits, ratings, anomalies, quality, finals, cleargive)
    else:
        logger.warning("non-profits.csv missing; using existing merged/final datasets plus cleargive.csv")
        frames = []
        for key in ("existing_merged", "finals"):
            if os.path.exists(paths[key]):
                df = pd.read_csv(paths[key], low_memory=False)
                frames.append(normalize_ngo_dataframe(df, os.path.basename(paths[key])))
                logger.info(f"  Fallback source {os.path.basename(paths[key])}: {len(df):,} rows")
        if not cleargive.empty:
            frames.append(cleargive)
        if not frames:
            logger.error("No NGO base dataset found. Add cleargive.csv, non-profits.csv, or final_ngo_dataset.csv.")
            sys.exit(1)
        merged = merge_ngo_frames(frames)

    out_path = os.path.join(BASE_DIR, "final_ngo_dataset.csv")
    merged.to_csv(out_path, index=False)
    logger.info(f"Saved: {out_path} | {merged.shape}")

    analytics = generate_analytics(merged, paths["grants"], paths["donations"])

    def convert(obj):
        if isinstance(obj, (np.integer,)): return int(obj)
        if isinstance(obj, (np.floating,)): return float(obj)
        if isinstance(obj, np.ndarray): return obj.tolist()
        if isinstance(obj, (np.bool_,)): return bool(obj)
        return obj

    analytics_path = os.path.join(BASE_DIR, "dataset_analytics.json")
    with open(analytics_path, "w") as f:
        json.dump(analytics, f, indent=2, default=convert)
    logger.info(f"Analytics saved: {analytics_path}")

    logger.info(f"\n{'='*50}")
    logger.info(f"Total NGOs:        {analytics['total_ngos']:,}")
    logger.info(f"Anomalous NGOs:    {analytics['anomalous_count']:,} ({analytics['anomaly_rate_pct']}%)")
    logger.info(f"Grants count:      {analytics.get('grants_total', 'N/A')}")
    logger.info(f"Real donations:    {analytics.get('real_donations_count', 'N/A')}")
    if "avg_confidence_score" in analytics:
        logger.info(f"Avg confidence:    {analytics['avg_confidence_score']}")

    return merged, analytics


if __name__ == "__main__":
    main()
