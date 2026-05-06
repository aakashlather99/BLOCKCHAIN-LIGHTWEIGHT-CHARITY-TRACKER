"""
ClearGive — utils.py (CONSOLIDATED UTILITIES)

Eliminates code duplication across modules by centralizing:
- Environment variable loading
- HMAC key derivation  
- File path utilities
- CSV loading patterns
- Error handling

This reduces duplication from ~150 LOC to single point-of-truth implementations.
"""
import os
import logging
import json
from pathlib import Path
from typing import Optional, Dict, Any
import hashlib
import hmac as _hmac

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Environment & Configuration
# ─────────────────────────────────────────────────────────────────────────────

def load_env_file(env_file: Optional[str] = None) -> None:
    """
    Load .env file into os.environ. Tries python-dotenv first, falls back to
    manual parsing. Handles both formats:
      KEY=value
      KEY="value"
      KEY='value'
    
    Args:
        env_file: Path to .env file (default: .env in project root)
    """
    try:
        import dotenv
        dotenv.load_dotenv(env_file, override=True)
        logger.debug(f"Loaded env from {env_file} using python-dotenv")
        return
    except ImportError:
        pass
    
    # Fallback: manual parsing
    path = Path(env_file or ".env").resolve()
    if not path.exists():
        logger.debug(f"No .env file found at {path}")
        return
    
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip("\"'")
            os.environ.setdefault(key, val)
    logger.debug(f"Loaded env from {path} via manual parser")


def get_env_str(key: str, default: str = "", required: bool = False) -> str:
    """
    Get string environment variable.
    
    Args:
        key: Environment variable name
        default: Default value if not set
        required: If True, raises RuntimeError if not set
    
    Returns:
        Environment variable value or default
    
    Raises:
        RuntimeError: If required=True and variable not set
    """
    val = os.getenv(key, default).strip()
    if required and not val:
        raise RuntimeError(
            f"[FATAL] {key} is required but not set.\n"
            f"Add to .env: {key}=<value>"
        )
    return val


def get_hmac_key(required: bool = True) -> bytes:
    """
    Get CLEARGIVE_HMAC_KEY from environment.
    
    Args:
        required: If True, raises error if not set
    
    Returns:
        HMAC key as bytes
    
    Raises:
        RuntimeError: If required=True and key not set
    """
    key = get_env_str("CLEARGIVE_HMAC_KEY", required=required)
    if not key:
        return b""
    return key.encode()


# ─────────────────────────────────────────────────────────────────────────────
# File Paths (Centralized)
# ─────────────────────────────────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = get_env_str("CLEARGIVE_DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)

# Database paths
DB_DONORS = os.path.join(DATA_DIR, "donors.db")
DB_AUDITORS = os.path.join(DATA_DIR, "auditors.db")
DB_NONCES = os.path.join(DATA_DIR, "nonces.db")

# Blockchain state
BLOCKCHAIN_FILE = os.path.join(DATA_DIR, "chain.json")
PENDING_PROOFS_FILE = os.path.join(DATA_DIR, "pending_proofs.json")

# Dataset files (with fallbacks)
DATASET_PATHS = {
    "real_donations": os.path.join(BASE_DIR, "real_donations.json"),
    "creditcard": os.path.join(BASE_DIR, "creditcard.csv"),
    "ngo_dataset": os.path.join(BASE_DIR, "final_ngo_dataset.csv"),
    "ngo_backup": os.path.join(BASE_DIR, "non-profits_final.csv"),
    "ngo_anomalies": os.path.join(BASE_DIR, "nonprofit_anomalies.csv"),
    "ngo_quality": os.path.join(BASE_DIR, "nonprofit_quality.csv"),
    "grants": os.path.join(BASE_DIR, "grants_final.csv"),
    "analytics": os.path.join(BASE_DIR, "dataset_analytics.json"),
}

# Upload directory
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def get_dataset_path(name: str, must_exist: bool = False) -> Optional[str]:
    """
    Get path to a dataset file. Optionally check existence.
    
    Args:
        name: Dataset name (key in DATASET_PATHS)
        must_exist: If True, return None if file doesn't exist
    
    Returns:
        File path or None if must_exist=True and file missing
    """
    if name not in DATASET_PATHS:
        logger.warning(f"Unknown dataset: {name}")
        return None
    
    path = DATASET_PATHS[name]
    if must_exist and not os.path.exists(path):
        logger.warning(f"Dataset file not found: {path}")
        return None
    
    return path


# ─────────────────────────────────────────────────────────────────────────────
# Cryptography Utilities
# ─────────────────────────────────────────────────────────────────────────────

def derive_hmac_id(name: str, pin: str, key: bytes, length: int = 16) -> str:
    """
    Derive deterministic ID from name + PIN using HMAC-SHA256.
    
    Args:
        name: Donor/user name
        pin: PIN/password
        key: HMAC key (from CLEARGIVE_HMAC_KEY)
        length: Length of hex digest to return
    
    Returns:
        Hex string of specified length
    """
    data = f"{name.lower().strip()}{pin}"
    digest = _hmac.new(key, data.encode(), hashlib.sha256).hexdigest()
    return digest[:length]


def anonymize_hmac_id(name: str, email: str, key: bytes, prefix: str = "anon") -> str:
    """
    Create anonymous ID from name + email.
    
    Args:
        name: Donor name
        email: Donor email
        key: HMAC key
        prefix: String prefix for anonymized ID
    
    Returns:
        Anonymized ID (e.g., "anon_a1b2c3d4e5")
    """
    data = f"{name.lower().strip()}{email.lower().strip()}"
    digest = _hmac.new(key, data.encode(), hashlib.sha256).hexdigest()
    return f"{prefix}_{digest[:12]}"


# ─────────────────────────────────────────────────────────────────────────────
# File I/O Utilities
# ─────────────────────────────────────────────────────────────────────────────

def load_json_safe(path: str, default: Any = None) -> Any:
    """
    Safely load JSON file with error handling.
    
    Args:
        path: File path
        default: Value to return if load fails
    
    Returns:
        Parsed JSON or default value
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.debug(f"JSON file not found: {path}")
        return default
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error in {path}: {e}")
        return default
    except Exception as e:
        logger.error(f"Error loading JSON {path}: {e}")
        return default


def save_json_safe(path: str, data: Any, backup: bool = True) -> bool:
    """
    Safely save JSON file with atomic write (temp file + rename).
    
    Args:
        path: File path
        data: Data to serialize
        backup: If True, create .backup before overwriting
    
    Returns:
        True if successful, False otherwise
    """
    try:
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        
        if backup and os.path.exists(path):
            backup_path = path + ".backup"
            if os.path.exists(backup_path):
                os.remove(backup_path)
            os.rename(path, backup_path)
        
        os.rename(tmp_path, path)
        return True
    except Exception as e:
        logger.error(f"Error saving JSON to {path}: {e}")
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except:
                pass
        return False


# ─────────────────────────────────────────────────────────────────────────────
# CSV Loading Pattern (DRY - Don't Repeat Yourself)
# ─────────────────────────────────────────────────────────────────────────────

def load_csv_safe(path: str, **pd_kwargs) -> Optional['pd.DataFrame']:
    """
    Safely load CSV file with pandas.
    
    Args:
        path: File path
        **pd_kwargs: Arguments to pass to pd.read_csv()
    
    Returns:
        DataFrame or None if load fails
    """
    try:
        import pandas as pd
    except ImportError:
        logger.error("pandas required for load_csv_safe()")
        return None
    
    try:
        if not os.path.exists(path):
            logger.warning(f"CSV file not found: {path}")
            return None
        
        df = pd.read_csv(path, low_memory=False, **pd_kwargs)
        logger.info(f"Loaded CSV: {os.path.basename(path)} | {len(df):,} rows")
        return df
    except Exception as e:
        logger.error(f"Error loading CSV {path}: {e}")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Configuration Constants
# ─────────────────────────────────────────────────────────────────────────────

# Blockchain
POW_DIFFICULTY = int(get_env_str("CLEARGIVE_POW_DIFFICULTY", "2"))
POW_TARGET = "0" * POW_DIFFICULTY

# Anomaly detection
ANOMALY_CONTAMINATION = float(get_env_str("ANOMALY_CONTAMINATION", "0.09"))
RETRAIN_BATCH_SIZE = int(get_env_str("RETRAIN_BATCH_SIZE", "10"))

# Smart contracts
POLICY_MIN_AMOUNT = float(get_env_str("POLICY_MIN_AMOUNT", "10"))
POLICY_HIGH_VALUE = float(get_env_str("POLICY_HIGH_VALUE", "100000"))
POLICY_SPLIT_LIMIT = float(get_env_str("POLICY_SPLIT_LIMIT", "10000"))
POLICY_VELOCITY_MAX = int(get_env_str("POLICY_VELOCITY_MAX", "5"))

# Rate limiting
DONOR_RATE_LIMIT_PER_HOUR = int(get_env_str("DONOR_RATE_LIMIT_PER_HOUR", "20"))
NONCE_MAX_AGE = 300  # seconds

# File uploads
MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
ALLOWED_MAGIC = {
    b"%PDF": "application/pdf",
    b"\x89PNG": "image/png",
    b"\xFF\xD8\xFF": "image/jpeg",
}
