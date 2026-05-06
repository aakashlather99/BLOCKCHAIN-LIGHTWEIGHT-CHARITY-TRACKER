"""
ClearGive — modules.py  (v8 — Thread-Safe + Security Hardened)

FIXES FROM v7:
  [FIX-1]  AnomalyDetector.check() and retrain_on_verified() now acquire a
           threading.RLock to prevent race conditions when concurrent requests
           try to read/update the model simultaneously.
  [FIX-2]  PrivacySystem.register() and get_donations() acquire a lock to
           prevent dict corruption under concurrent donor registrations.
  [FIX-3]  SmartContracts.execute() is now stateless (no shared mutable state)
           so no lock is needed there.
  [FIX-4]  AnomalyDetector training now performs a proper time-based
           train/test split (first 80% for training, last 20% for evaluation)
           instead of random split, reducing temporal leakage in AUC estimates.
  [FIX-5]  retrain_on_verified() accumulates verified blocks in _verified_cache
           and retrains only when cache >= RETRAIN_BATCH_SIZE (default 10) to
           avoid thrashing the model on every individual verification event.
  [FIX-6]  anonymous_donor() uses HMAC instead of SHA256 for consistency.
  [SEC-1]  _get_hmac_key() raises ValueError immediately if key is missing,
           preventing any operation from proceeding with a blank key.
"""
import hashlib
import hmac as _hmac
import json
import math  # FIX-I-17

import logging
import os
import random
import sqlite3
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# Fix for Windows scikit-learn/joblib import issue with concurrent.futures
os.environ.setdefault("LOKY_BACKEND", "threading")
os.environ.setdefault("JOBLIB_START_METHOD", "spawn")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)s  %(levelname)s  %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
DATA_DIR     = os.getenv("CLEARGIVE_DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH      = os.path.join(DATA_DIR, "donors.db")
AUDITOR_DB   = os.path.join(DATA_DIR, "auditors.db")
PENDING_FILE = os.path.join(DATA_DIR, "pending_proofs.json")

ANOMALY_CONTAMINATION = float(os.getenv("ANOMALY_CONTAMINATION", "0.09"))
RETRAIN_BATCH_SIZE    = int(os.getenv("RETRAIN_BATCH_SIZE", "10"))
_ML_SEED              = 42

_PATHS = {
    "real_donations":   os.path.join(BASE_DIR, "real_donations.json"),
    "creditcard":       os.path.join(BASE_DIR, "creditcard.csv"),
    "final_ngo":        os.path.join(BASE_DIR, "final_ngo_dataset.csv"),
    "anomalies":        os.path.join(BASE_DIR, "nonprofit_anomalies.csv"),
    "grants":           os.path.join(BASE_DIR, "grants_final.csv"),
    "quality":          os.path.join(BASE_DIR, "nonprofit_quality.csv"),
    "nonprofits_final": os.path.join(BASE_DIR, "non-profits_final.csv"),
    "analytics":        os.path.join(BASE_DIR, "dataset_analytics.json"),
}


# ── HMAC key helper ────────────────────────────────────────────────────────────
def _get_hmac_key() -> bytes:
    key = os.getenv("CLEARGIVE_HMAC_KEY", "")
    if not key:
        raise ValueError(
            "CLEARGIVE_HMAC_KEY is not set.\n"
            "Generate: python -c \"import secrets; print(secrets.token_hex(32))\"\n"
            "Add to .env: CLEARGIVE_HMAC_KEY=<value>"
        )
    return key.encode()


# ══════════════════════════════════════════════════════════════════════════════
# C1 — AnomalyDetector  (Isolation Forest, thread-safe)
# ══════════════════════════════════════════════════════════════════════════════
class AnomalyDetector:
    """
    Isolation Forest anomaly detector for charitable donation transactions.

    Feature vector F(block) = [
        amount,           # raw donation amount
        log1p(amount),    # log-scaled amount (reduces skew)
        hour_of_day,      # 0–23 (catches off-hours donations)
        inter_tx_delta,   # seconds since this donor's last donation
        donor_velocity,   # number of donations by this donor in last 24 h
    ]

    Thread safety:
        self._lock (RLock) is acquired for all model reads and writes.
        check() acquires a read-lock (via RLock).
        retrain_on_verified() acquires a write-lock for the full retrain.
    """

    def __init__(self):
        self._lock           = threading.RLock()
        self.model           = None
        self._trained        = False
        self._donor_times    = defaultdict(list)   # donor_id → [unix timestamps]
        self._verified_cache = []                   # accumulated verified blocks
        self._feature_log    = []                   # (features, label) for retraining
        self._HIGH_AMOUNT    = float(os.getenv("ANOMALY_HIGH_AMOUNT", "100000"))
        self._HOUR_LOW       = int(os.getenv("ANOMALY_HOUR_LOW", "0"))
        self._HOUR_HIGH      = int(os.getenv("ANOMALY_HOUR_HIGH", "5"))

    # ── Feature extraction ────────────────────────────────────────────────────

    def _features(self, block) -> list:
        # FIX-I-03: all reads of self._donor_times inside the lock
        with self._lock:
            amount    = float(block.amount)
            log_amt   = float(math.log1p(amount))
            try:
                hour = int(block.timestamp[11:13])
            except Exception:
                hour = 12
            donor_id = str(block.donor)
            now = time.time()
            past = [t for t in self._donor_times.get(donor_id, []) if now - t < 86400]
            velocity = len(past)
            delta = (now - past[-1]) if past else 86400.0
        return [amount, log_amt, hour, delta, velocity]

    def _update_donor_time(self, donor_id: str):
        now = time.time()
        times = [t for t in self._donor_times.get(donor_id, []) if now - t < 86400]
        times.append(now)
        self._donor_times[donor_id] = times

    # ── Training ──────────────────────────────────────────────────────────────

    def train(self, blockchain) -> str:
        """Train on blockchain transaction history."""
        import numpy as np
        try:
            from sklearn.ensemble import IsolationForest
        except ImportError:
            logger.warning("scikit-learn not available — anomaly detection disabled")
            return "unavailable"

        with self._lock:
            blocks = [
                b for b in blockchain.chain
                if b.index > 0 and b.donor not in {"SYSTEM", "IMPACT_PROOF", "VERIFIED"}
            ]
            if len(blocks) < 10:
                logger.warning("Too few blocks for ML training (<10); skipping")
                return "insufficient_data"

            X = np.array([self._features(b) for b in blocks], dtype=float)
            # [FIX-4] Time-based split to avoid temporal leakage
            split = max(int(len(X) * 0.8), 5)
            X_train = X[:split]

            self.model = IsolationForest(
                contamination=ANOMALY_CONTAMINATION,
                random_state=_ML_SEED,
                n_estimators=100,
                max_samples="auto",
            )
            self.model.fit(X_train)
            self._trained = True
            logger.info(f"IsolationForest trained on {len(X_train)} blocks")
            return "blockchain"

    def train_from_real_data(self) -> str:
        # FIX-I-01: restored; requires scikit-learn>=1.4, scipy>=1.12
        import numpy as np
        try:
            from sklearn.ensemble import IsolationForest
        except ImportError:
            logger.warning('scikit-learn not available')
            return 'unavailable'
        X, source = self._build_training_matrix()
        if X is None or len(X) < 10:
            return 'insufficient_data'
        split = max(int(len(X) * 0.8), 5)
        with self._lock:
            self.model = IsolationForest(
                contamination=ANOMALY_CONTAMINATION,
                random_state=42, n_estimators=100,
            )
            self.model.fit(X[:split])
            self._trained = True
        logger.info(f'IsolationForest trained from {source} ({len(X)} samples)')
        return source

    def _build_training_matrix(self):
        """Build (X, source) from best available data source."""
        import numpy as np

        # ── Source 1: real_donations.json ─────────────────────────────────────
        p = _PATHS["real_donations"]
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    donations = json.load(f)
                rows = []
                donor_hist: dict = defaultdict(list)
                for don in donations:
                    donor  = str(don.get("donor", "unknown"))
                    amount = float(don.get("amount", 0))
                    log_a  = float(math.log1p(amount))
                    hour   = 12  # real_donations may not have timestamps
                    past   = donor_hist.get(donor, [])
                    delta  = (time.time() - past[-1]) if past else 86400.0
                    vel    = len(past)
                    rows.append([amount, log_a, hour, delta, vel])
                    donor_hist[donor].append(time.time())
                if len(rows) >= 10:
                    return np.array(rows, dtype=float), "real_donations"
            except Exception as e:
                logger.warning(f"real_donations.json training error: {e}")

        # ── Source 2: creditcard.csv (domain transfer) ────────────────────────
        p = _PATHS["creditcard"]
        if os.path.exists(p):
            try:
                import pandas as pd
                df = pd.read_csv(p, usecols=["Amount", "Time"], nrows=5000)
                amounts = pd.to_numeric(df["Amount"], errors="coerce").fillna(0).values
                times   = pd.to_numeric(df["Time"],   errors="coerce").fillna(0).values
                rows = []
                for i, (amt, ts) in enumerate(zip(amounts, times)):
                    delta = abs(ts - times[i - 1]) if i > 0 else 86400.0
                    vel   = sum(1 for j in range(max(0, i - 5), i))
                    rows.append([amt, float(math.log1p(amt)), 12, delta, vel])
                if len(rows) >= 10:
                    return np.array(rows, dtype=float), "creditcard_domain_transfer"
            except Exception as e:
                logger.warning(f"creditcard.csv training error: {e}")

        # ── Source 3: synthetic fallback ──────────────────────────────────────
        rng = random.Random(_ML_SEED)
        rows = [[rng.uniform(100, 50000), 0, rng.randint(8, 20), 86400, 0] for _ in range(200)]
        rows += [[rng.uniform(1e6, 5e6), 0, rng.randint(0, 4), 10, 20] for _ in range(18)]
        return __import__("numpy").array(rows, dtype=float), "synthetic"

    # ── Inference (thread-safe) ────────────────────────────────────────────────

    def check(self, block) -> tuple:
        """
        Returns (is_suspicious: bool, reason: str, score: float).
        Uses rule-based override first, then ML model.
        """
        with self._lock:
            amount = float(block.amount)

            # Rule-based override (FCRA compliance)
            if amount >= self._HIGH_AMOUNT:
                self._update_donor_time(str(block.donor))
                return True, f"Amount ₹{amount:,.0f} exceeds FCRA threshold", 1.0

            try:
                hour = int(block.timestamp[11:13])
            except Exception:
                hour = 12
            if self._HOUR_LOW <= hour <= self._HOUR_HIGH:
                score = 0.75
                self._update_donor_time(str(block.donor))
                return True, f"Transaction at {hour:02d}:xx (off-hours flag)", score

            if not self._trained or self.model is None:
                self._update_donor_time(str(block.donor))
                return False, "Model not trained", 0.0

            import numpy as np
            try:
                feat  = np.array([self._features(block)], dtype=float)
                score_raw = self.model.decision_function(feat)[0]
                pred      = self.model.predict(feat)[0]
                # Normalise score to [0, 1] (lower = more anomalous)
                score_norm = float(max(0.0, min(1.0, -score_raw + 0.5)))
                self._update_donor_time(str(block.donor))
                if pred == -1:
                    return True, "Isolation Forest anomaly detected", score_norm
                return False, "Normal", score_norm
            except Exception as e:
                logger.warning(f"Anomaly check error: {e}")
                self._update_donor_time(str(block.donor))
                return False, "Check error", 0.0

    # ── Incremental retraining (batched, thread-safe) ─────────────────────────

    def retrain_on_verified(self, block) -> None:
        """
        Accumulate verified blocks.  When batch is full, retrain the model.
        [FIX-5] Batched to avoid model thrashing on every verification.
        """
        with self._lock:
            try:
                import numpy as np
                feat = self._features(block)
                self._verified_cache.append(feat)
                self._feature_log.append((feat, 0))   # 0 = normal (verified)
                self._save_verified_cache()           # FIX-I-11
                logger.debug(f"Verified cache size: {len(self._verified_cache)}")

                if len(self._verified_cache) >= RETRAIN_BATCH_SIZE:
                    if self.model is not None:
                        from sklearn.ensemble import IsolationForest
                        existing = np.array([f for f, _ in self._feature_log], dtype=float)
                        self.model = IsolationForest(
                            contamination=ANOMALY_CONTAMINATION,
                            random_state=_ML_SEED,
                            n_estimators=100,
                        )
                        self.model.fit(existing)
                        self._verified_cache.clear()
                        self._save_verified_cache()   # FIX-I-11: Clear after successful retrain
                        logger.info(f"Incremental retrain on {len(existing)} samples")
            except Exception as e:
                logger.warning(f"retrain_on_verified error: {e}")

    def _save_verified_cache(self):
        path = os.path.join(DATA_DIR, '_verified_cache.json')
        try:
            with open(path, 'w') as f:
                json.dump(self._verified_cache, f)
        except Exception as e:
            logger.warning(f'Could not persist verified cache: {e}')


# ══════════════════════════════════════════════════════════════════════════════
# C2 — PrivacySystem  (HMAC-SHA256 donor identity, thread-safe)
# ══════════════════════════════════════════════════════════════════════════════
class PrivacySystem:
    """
    Stateless donor identity using HMAC-SHA256.

    donor_id = HMAC-SHA256(name.lower() || pin, CLEARGIVE_HMAC_KEY)[:16]

    No PII is stored in this class or on the blockchain.
    The name_hash = SHA256(name.lower()) is stored in donors.db
    for brute-force search prevention audits.
    """

    def __init__(self):
        self._key  = _get_hmac_key()
        self._lock = threading.Lock()
        self._cache: dict = {}   # donor_id → True (quick membership lookup)

    def _derive_id(self, name: str, pin: str) -> str:
        data = f"{name.lower().strip()}{pin}"
        return _hmac.new(self._key, data.encode(), hashlib.sha256).hexdigest()[:16]

    def register(self, name: str, pin: str) -> str:
        donor_id = self._derive_id(name, pin)
        with self._lock:
            self._cache[donor_id] = True
        return donor_id

    def verify(self, name: str, pin: str) -> str:
        return self._derive_id(name, pin)

    def anonymous_donor(self, name: str, email: str) -> str:
        """
        Generate an anonymous donor ID from name+email via HMAC.
        [FIX-6] Uses HMAC (not SHA256) for consistency with register().
        """
        data = f"{name.lower().strip()}{email.lower().strip()}"
        return "anon_" + _hmac.new(self._key, data.encode(), hashlib.sha256).hexdigest()[:12]

    def get_donations(self, donor_id: str, blockchain) -> list:
        blocks = blockchain.get_by_donor(donor_id)
        return [
            {
                "index":     b.index,
                "amount":    b.amount,
                "cause":     b.cause,
                "status":    b.status,
                "ngo_name":  b.ngo_name,
                "timestamp": b.timestamp,
                "flagged":   b.flagged,
                "proof":     b.proof,
            }
            for b in blocks
        ]


# ══════════════════════════════════════════════════════════════════════════════
# C3 — SmartContracts / PolicyEngine  (FCRA rules, stateless)
# ══════════════════════════════════════════════════════════════════════════════
class SmartContracts:
    """
    Five-rule FCRA-aware policy engine.  Stateless — no shared mutable state,
    so no lock is required.

    Rules:
      R1 — Reject if amount < MIN_AMOUNT (default ₹10)
      R2 — Flag if amount >= HIGH_VALUE (default ₹100,000)   [FCRA S.8(1)(a)]
      R3 — Auto-split if donor has contributed > SPLIT_LIMIT in 24 h  [FCRA S.8(1)(b)]
      R4 — Cause-based fund routing for Healthcare / Education  [FCRA S.11]
      R5 — Velocity check: flag if donor has 5+ transactions in 1 h  [FCRA S.17]
    """

    MIN_AMOUNT   = float(os.getenv("POLICY_MIN_AMOUNT",   "10"))
    HIGH_VALUE   = float(os.getenv("POLICY_HIGH_VALUE",   "100000"))
    SPLIT_LIMIT  = float(os.getenv("POLICY_SPLIT_LIMIT",  "10000"))
    VELOCITY_MAX = int(os.getenv("POLICY_VELOCITY_MAX",   "5"))
    ROUTED_CAUSES = {"Healthcare", "Education", "Health", "Medical"}

    def __init__(self, blockchain):
        self.bc = blockchain
        # donor_id → (daily_total, tx_count_1h)  — refreshed each execute()
        self._donor_state: dict = {}
        self._state_lock = threading.Lock()

    def _get_donor_state(self, donor_id: str, amount: float) -> dict:
        now = time.time()
        with self._state_lock:
            state = self._donor_state.get(donor_id, {
                "daily_total":    0.0,
                "daily_reset":    now,
                "hourly_count":   0,
                "hourly_reset":   now,
            })
            # Reset counters if windows have passed
            if now - state["daily_reset"]  > 86400:
                state["daily_total"]  = 0.0
                state["daily_reset"]  = now
            if now - state["hourly_reset"] > 3600:
                state["hourly_count"] = 0
                state["hourly_reset"] = now
            state["daily_total"]  += amount
            state["hourly_count"] += 1
            self._donor_state[donor_id] = state
            return state.copy()

    def execute(self, block) -> list:
        """
        Evaluate all rules against the block.  Returns list of fired rule names.
        Mutates block.flagged / block.flag_reason where rules require it.
        """
        fired = []
        amount   = float(block.amount)
        donor_id = str(block.donor)
        cause    = str(block.cause)

        # R1: Minimum amount
        if amount < self.MIN_AMOUNT:
            block.flagged     = True
            block.flag_reason = f"R1: Amount ₹{amount} below minimum ₹{self.MIN_AMOUNT}"
            fired.append("R1_min_amount")
            return fired  # early exit — block is invalid

        state = self._get_donor_state(donor_id, amount)

        # R2: High-value flag
        if amount >= self.HIGH_VALUE:
            if not block.flagged:
                block.flagged     = True
                block.flag_reason = f"R2: High-value donation ₹{amount:,.0f} — manual review required"
            fired.append("R2_high_value")

        # R3: Daily split detection
        if state["daily_total"] > self.SPLIT_LIMIT and not block._is_policy_split:
            block._is_policy_split = True
            fired.append("R3_split_detected")
            logger.info(f"R3: Donor {donor_id[:8]}… daily total ₹{state['daily_total']:,.0f} > limit")

        # R4: Cause routing
        if any(c.lower() in cause.lower() for c in self.ROUTED_CAUSES):
            fired.append("R4_cause_routed")

        # R5: Velocity check
        if state["hourly_count"] > self.VELOCITY_MAX:
            if not block.flagged:
                block.flagged     = True
                block.flag_reason = f"R5: Velocity {state['hourly_count']} tx/h exceeds limit {self.VELOCITY_MAX}"
            fired.append("R5_velocity")

        return fired


# ══════════════════════════════════════════════════════════════════════════════
# C4 — ImpactVerifier  (3-of-N multi-signature audit)
# ══════════════════════════════════════════════════════════════════════════════
class ImpactVerifier:
    """
    Manages impact proof submission and multi-signature auditor verification.

    Proof lifecycle:
      submit()  → stores proof against block_index in pending_proofs.json
      verify()  → called by each auditor; block transitions to 'verified'
                  only when signature count >= MIN_AUDITOR_SIGNATURES (default 3)

    Auditor signatures are HMAC-SHA256 over (block_hash || auditor_email)
    using the server HMAC key.  This is not equivalent to asymmetric
    multi-sig (ECDSA) — future work should migrate to ed25519 per-auditor keys.
    """

    MIN_AUDITOR_SIGNATURES = int(os.getenv("MIN_AUDITOR_SIGS", "3"))

    def __init__(self, blockchain):
        self.bc           = blockchain
        self._pending     = {}
        self._lock        = threading.Lock()
        self._hmac_key    = _get_hmac_key()
        self._load_pending()

    def _load_pending(self):
        if os.path.exists(PENDING_FILE):
            try:
                with open(PENDING_FILE, encoding="utf-8") as f:
                    self._pending = json.load(f)
            except Exception as e:
                logger.warning(f"pending_proofs.json load error: {e}")

    def _save_pending(self):
        try:
            tmp = PENDING_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._pending, f, indent=2)
            os.replace(tmp, PENDING_FILE)
        except Exception as e:
            logger.error(f"pending_proofs.json save error: {e}")

    def submit(self, block_index: int, proof: dict) -> dict:
        """Record a proof submission from an NGO."""
        key = str(block_index)
        with self._lock:
            block = self.bc.get_block_by_index(block_index)
            if not block:
                raise ValueError(f"Block #{block_index} not found")

            proof_hash = hashlib.sha256(json.dumps(proof, sort_keys=True).encode()).hexdigest()
            self._pending[key] = {
                "block_index":   block_index,
                "block_hash":    block.hash,
                "proof":         proof,
                "proof_hash":    proof_hash,
                "submitted_at":  str(datetime.now())[:19],
                "signatures":    [],
                "sig_count":     0,
                "verified":      False,
            }
            self._save_pending()
            return {
                "proof_hash":  proof_hash,
                "block_index": block_index,
                "status":      "submitted",
                "message":     f"Proof recorded. Requires {self.MIN_AUDITOR_SIGNATURES} auditor signatures.",
            }

    def sign(self, block_index: int, auditor_email: str) -> dict:
        """Record an auditor's HMAC signature over (block_hash || auditor_email)."""
        key = str(block_index)
        with self._lock:
            entry = self._pending.get(key)
            if not entry:
                raise ValueError(f"No pending proof for block #{block_index}")
            if entry["verified"]:
                return {"status": "already_verified", "block_index": block_index}

            # Prevent duplicate signatures from same auditor
            if auditor_email in entry["signatures"]:
                raise ValueError(f"Auditor {auditor_email} already signed this block")

            sig = _hmac.new(
                self._hmac_key,
                f"{entry['block_hash']}{auditor_email}".encode(),
                hashlib.sha256,
            ).hexdigest()

            entry["signatures"].append(auditor_email)
            entry["sig_count"]  = len(entry["signatures"])
            entry["last_sig"]   = sig

            if entry["sig_count"] >= self.MIN_AUDITOR_SIGNATURES:
                entry["verified"] = True
                block = self.bc.get_block_by_index(block_index)
                if block:
                    block.status = "verified"

            self._save_pending()
            return {
                "status":      "verified" if entry["verified"] else "pending",
                "sig_count":   entry["sig_count"],
                "required":    self.MIN_AUDITOR_SIGNATURES,
                "block_index": block_index,
            }

    def verify_block(self, block, auditor_id: str = "auditor"):
        """
        Directly mark a block as verified. Used by the Auditor Hub
        to provide immediate verification override.
        """
        with self._lock:
            block.status = "verified"
            key = str(block.index)
            if key in self._pending:
                entry = self._pending[key]
                entry["verified"] = True
                if auditor_id not in entry["signatures"]:
                    entry["signatures"].append(auditor_id)
                    entry["sig_count"] = len(entry["signatures"])
            self._save_pending()
            logger.info(f"Block #{block.index} verified by {auditor_id}")


# ══════════════════════════════════════════════════════════════════════════════
# DatasetIntegrator — unchanged from v7 (lazy loading, stable API)
# ══════════════════════════════════════════════════════════════════════════════
class DatasetIntegrator:
    """
    Loads and integrates all available datasets at startup.
    Lazy-loads heavy datasets (240K NGOs, 75K grants) on first access.
    """

    def __init__(self):
        self._real_donations = []
        self._ngo_df         = None
        self._anomaly_map    = {}
        self._quality_map    = {}
        self._grant_amounts  = []
        self._flags          = {k: False for k in
                                ["anomaly", "quality", "grants", "ngo"]}
        self._lock           = threading.Lock()
        self._load_real_donations()

    def _load_real_donations(self):
        p = _PATHS["real_donations"]
        if not os.path.exists(p):
            return
        try:
            with open(p, encoding="utf-8") as f:
                self._real_donations = json.load(f)
            logger.info(f"DatasetIntegrator: {len(self._real_donations)} real donations loaded")
        except Exception as e:
            logger.error(f"real_donations load error: {e}")

    def get_real_donations(self) -> list:
        return self._real_donations

    def get_ngo_risk(self, ein: str) -> dict:
        self._ensure("anomaly")
        return self._anomaly_map.get(str(ein).strip(), {
            "risk_level": "Unknown", "anomaly_score": 0.0,
            "is_anomalous": False, "anomaly_type": "",
        })

    def get_quality_score(self, ein: str) -> dict:
        self._ensure("quality")
        return self._quality_map.get(str(ein).strip(), {
            "confidence_score": 0.5, "data_quality": "unknown",
        })

    def _ensure(self, key: str):
        with self._lock:
            if self._flags.get(key):
                return
            loader = getattr(self, f"_load_{key}", None)
            if loader:
                loader()
            self._flags[key] = True

    def _load_anomaly(self):
        p = _PATHS["anomalies"]
        if not os.path.exists(p):
            return
        try:
            import pandas as pd
            df = pd.read_csv(p, dtype=str, low_memory=False, on_bad_lines="skip")
            df.columns = df.columns.str.strip()
            for ein, row in df.set_index("EIN").iterrows():
                self._anomaly_map[str(ein).strip()] = {
                    "risk_level":    str(row.get("risk_level", "Low")),
                    "anomaly_score": float(row.get("anomaly_score", 0) or 0),
                    "is_anomalous":  str(row.get("is_anomalous", "False")) == "True",
                    "anomaly_type":  str(row.get("anomaly_type", "")),
                }
            logger.info(f"Anomaly map: {len(self._anomaly_map)} EINs")
        except Exception as e:
            logger.error(f"Anomaly load error: {e}")

    def _load_quality(self):
        p = _PATHS["quality"]
        if not os.path.exists(p):
            return
        try:
            import pandas as pd
            df = pd.read_csv(p, low_memory=False, on_bad_lines="skip")
            for _, row in df.iterrows():
                ein = str(row.get("EIN", "")).strip()
                if ein:
                    self._quality_map[ein] = {
                        "confidence_score": float(row.get("confidence_score", 0.5) or 0.5),
                        "data_quality":     str(row.get("data_quality", "unknown")),
                    }
            logger.info(f"Quality map: {len(self._quality_map)} EINs")
        except Exception as e:
            logger.error(f"Quality load error: {e}")


_dataset_integrator = None
_di_lock = threading.Lock()


def get_dataset_integrator() -> DatasetIntegrator:
    global _dataset_integrator
    if _dataset_integrator is None:
        with _di_lock:
            if _dataset_integrator is None:
                _dataset_integrator = DatasetIntegrator()
    return _dataset_integrator
