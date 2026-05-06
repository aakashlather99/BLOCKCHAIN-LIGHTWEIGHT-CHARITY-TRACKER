"""Dataset normalization helpers for ClearGive NGO sources."""

from __future__ import annotations

import re
from typing import Iterable

import pandas as pd


def _key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).strip().lower())


ALIASES = {
    "EIN": ["EIN", "ein", "registration_id", "registration_number", "ngo_id", "id"],
    "NGO_Name": ["NGO_Name", "ngo_name", "name", "organization_name", "organisation_name", "charity_name", "NAME"],
    "State": ["State", "state", "STATE", "region", "province"],
    "City": ["City", "city", "CITY", "district"],
    "Sector": ["Sector", "sector", "category", "cause", "ntee_sector", "SECTOR"],
    "NTEE_Code": ["NTEE_Code", "ntee_code", "NTEE_CD", "ntee_cd"],
    "Income": ["Income", "income", "INCOME_AMT", "revenue", "total_revenue", "TOTAL_REVENUE"],
    "Assets": ["Assets", "assets", "ASSET_AMT", "asset_amt"],
    "Revenue": ["Revenue", "revenue_amt", "REVENUE_AMT"],
    "Score": ["Score", "score", "rating", "trust_score", "confidence"],
    "Risk_Level": ["Risk_Level", "risk_level", "risk", "RISK_LEVEL"],
    "Anomaly_Score": ["Anomaly_Score", "anomaly_score", "ANOMALY_SCORE"],
    "Is_Anomalous": ["Is_Anomalous", "is_anomalous", "IS_ANOMALOUS"],
}

NUMERIC_COLUMNS = ["Income", "Assets", "Revenue", "Score", "Anomaly_Score", "confidence_score"]
TEXT_COLUMNS = ["EIN", "NGO_Name", "State", "City", "Sector", "NTEE_Code", "Risk_Level"]


def normalize_ngo_dataframe(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Return a DataFrame with stable ClearGive API column names."""
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    lookup = {_key(c): c for c in out.columns}

    renames = {}
    for canonical, aliases in ALIASES.items():
        if canonical in out.columns:
            continue
        for alias in aliases:
            match = lookup.get(_key(alias))
            if match and match not in renames:
                renames[match] = canonical
                break
    if renames:
        out = out.rename(columns=renames)

    for col in TEXT_COLUMNS:
        if col not in out.columns:
            out[col] = ""
        out[col] = out[col].fillna("").astype(str).str.strip()

    if "Sector" in out.columns:
        out["Sector"] = out["Sector"].replace("", "General")
    if "Risk_Level" in out.columns:
        out["Risk_Level"] = out["Risk_Level"].replace("", "Low")
    if "Is_Anomalous" in out.columns:
        out["Is_Anomalous"] = out["Is_Anomalous"].astype(str).str.lower().isin({"true", "1", "yes", "y"})

    for col in NUMERIC_COLUMNS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0)

    if "Data_Source" not in out.columns:
        out["Data_Source"] = source
    else:
        out["Data_Source"] = out["Data_Source"].fillna(source).replace("", source)

    if "EIN" in out.columns:
        out["EIN"] = out["EIN"].str.replace(r"\.0$", "", regex=True)

    return out


def merge_ngo_frames(frames: Iterable[pd.DataFrame]) -> pd.DataFrame:
    """Merge normalized NGO frames and deduplicate by EIN, then name/state."""
    valid = [frame for frame in frames if frame is not None and not frame.empty]
    if not valid:
        return pd.DataFrame(columns=["EIN", "NGO_Name", "State", "Sector", "Data_Source"])

    combined = pd.concat(valid, ignore_index=True, sort=False)
    combined["EIN"] = combined.get("EIN", "").fillna("").astype(str).str.strip()
    combined["NGO_Name"] = combined.get("NGO_Name", "").fillna("").astype(str).str.strip()
    combined["State"] = combined.get("State", "").fillna("").astype(str).str.strip()

    with_ein = combined[combined["EIN"] != ""].drop_duplicates(subset=["EIN"], keep="last")
    without_ein = combined[combined["EIN"] == ""].drop_duplicates(subset=["NGO_Name", "State"], keep="last")
    return pd.concat([with_ein, without_ein], ignore_index=True, sort=False)
