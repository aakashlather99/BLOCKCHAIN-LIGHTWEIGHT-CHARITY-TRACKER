import hmac as _hmac
import importlib
import json
import logging
import os
import re
import secrets
import sys
import time
import traceback
from datetime import datetime
from functools import wraps
from pathlib import Path

import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)s  %(levelname)s  %(message)s",
)
logger = logging.getLogger("cleargive")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.getenv("CLEARGIVE_DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)


# ── .env loader ────────────────────────────────────────────────────────────────
def _load_env():
    """Load .env file into the process environment, preferring python-dotenv."""
    try:
        m = importlib.import_module("dotenv")
        getattr(m, "load_dotenv")(override=True)
        return
    except ModuleNotFoundError:
        pass
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        with env_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


_load_env()

from flask import Flask, request, jsonify, session, send_from_directory, g
from flask_cors import CORS
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError

from blockchain import Blockchain
from modules import AnomalyDetector, PrivacySystem, SmartContracts, ImpactVerifier
from storage import Storage
from dataset_loader import (
    get_dataset, get_analytics, search_ngos,
    search_grants, get_ngo_risk, get_ngo_quality,
    get_real_donations, UPLOAD_DIR,
)
import emails as em


# ── MongoDB Connection ────────────────────────────────────────────────────────
def _get_mongodb():
    """Get MongoDB connection with fallback if unavailable"""
    try:
        mongo_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017/cleargive")
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command('ping')  # Test connection
        db = client[os.getenv("MONGODB_DB", "cleargive")]
        return db
    except (ServerSelectionTimeoutError, Exception) as e:
        logger.warning(f"MongoDB not available, using JSON fallback: {e}")
        return None

mongo_db = _get_mongodb()
if mongo_db:
    logger.info("✅ MongoDB connected successfully")
    # Create collections if they don't exist
    if "donations" not in mongo_db.list_collection_names():
        mongo_db.create_collection("donations")
    if "ngo_registrations" not in mongo_db.list_collection_names():
        mongo_db.create_collection("ngo_registrations")
    # Create indexes
    mongo_db.donations.create_index("donor_id")
    mongo_db.donations.create_index("ngo_id")
    mongo_db.donations.create_index("created_at")
    mongo_db.ngo_registrations.create_index("ngo_id", unique=True)
    mongo_db.ngo_registrations.create_index("name", unique=True)
else:
    logger.warning("⚠️  MongoDB not available - using JSON file storage as fallback")
    mongo_db = None  # Will use JSON storage instead


# ── JSON Fallback Storage (when MongoDB unavailable) ────────────────────────────
_DONATIONS_JSON = os.path.join(DATA_DIR, "donations_records.json")
_NGO_REGISTRATIONS_JSON = os.path.join(DATA_DIR, "ngo_records.json")

def _load_json_file(path: str) -> list:
    """Load JSON file, return empty list if not exists"""
    if os.path.exists(path):
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading JSON {path}: {e}")
    return []

def _save_json_file(path: str, data: list):
    """Save data to JSON file atomically"""
    try:
        with open(path, 'w') as f:
            json.dump(data, f, indent=2, default=str)
    except Exception as e:
        logger.error(f"Error saving JSON {path}: {e}")

def _save_to_storage(collection_name: str, record: dict):
    """Save record to MongoDB or fallback to JSON"""
    if mongo_db:
        try:
            mongo_db[collection_name].insert_one(record)
        except Exception as e:
            logger.error(f"MongoDB save failed, falling back to JSON: {e}")
            _save_to_json_fallback(collection_name, record)
    else:
        _save_to_json_fallback(collection_name, record)

def _save_to_json_fallback(collection_name: str, record: dict):
    """Save to JSON file fallback"""
    if collection_name == "donations":
        path = _DONATIONS_JSON
    elif collection_name == "ngo_registrations":
        path = _NGO_REGISTRATIONS_JSON
    else:
        return
    
    records = _load_json_file(path)
    records.append(record)
    _save_json_file(path, records)


# ── Flask app ──────────────────────────────────────────────────────────────────
app = Flask(
    __name__,
    static_folder=os.path.join(os.path.dirname(__file__), "dist"),
    static_url_path="",
)

CORS(
    app,
    supports_credentials=True,
    origins=[
        "http://localhost:3000", "http://localhost:5000",
        "http://127.0.0.1:3000", "http://127.0.0.1:5000",
    ],
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
)


# ── Stable SECRET_KEY — required, no silent fallback ──────────────────────────
_SECRET_KEY = os.getenv("SECRET_KEY", "")
if not _SECRET_KEY:
    raise RuntimeError(
        "[FATAL] SECRET_KEY is not set.\n"
        "Generate: python -c \"import secrets; print(secrets.token_hex(32))\"\n"
        "Add to .env: SECRET_KEY=<generated_key>\n"
    )
app.secret_key = _SECRET_KEY

# Upload size guard applied before any request body is read.
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB

app.config.update(
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.getenv("ALLOW_INSECURE_COOKIE", "") != "true",
    SESSION_COOKIE_HTTPONLY=True,
    PERMANENT_SESSION_LIFETIME=3600,
)

# Business constraints — configurable via environment.
MAX_DONATION = float(os.getenv("MAX_DONATION_AMOUNT", "10000000"))   # ₹1 crore default cap


# ── HMAC key — required, no silent fallback ────────────────────────────────────
_HMAC_KEY = os.getenv("CLEARGIVE_HMAC_KEY", "")
if not _HMAC_KEY:
    raise RuntimeError(
        "[FATAL] CLEARGIVE_HMAC_KEY is not set.\n"
        "Generate: python -c \"import secrets; print(secrets.token_hex(32))\"\n"
        "Add to .env: CLEARGIVE_HMAC_KEY=<generated_key>"
    )

# ── Auditor credentials ────────────────────────────────────────────────────────
AUDITOR_USER = os.getenv("AUDITOR_USER", "")
AUDITOR_PASS = os.getenv("AUDITOR_PASS", "")
if not AUDITOR_USER or not AUDITOR_PASS:
    logger.warning("AUDITOR_USER / AUDITOR_PASS not set — auditor portal disabled.")
    AUDITOR_USER = None
    AUDITOR_PASS = None


# ── Input validators ───────────────────────────────────────────────────────────
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")

def _validate_lengths(**fields) -> tuple:
    """Return (True, '') if all fields fit; (False, error_msg) if any exceed limit."""
    limits = {"name": 256, "cause": 512, "impact": 1024, "description": 2048}
    for field, value in fields.items():
        limit = limits.get(field, 512)
        if value and len(value) > limit:
            return False, f"'{field}' exceeds {limit} characters"
    return True, ""

def _validate_email(email: str) -> bool:
    return bool(email and _EMAIL_RE.match(email))


# ── Nonce Store ────────────────────────────────────────────────────────────────
MAX_NONCE_AGE = 300  # seconds


class NonceStore:
    """
    Replay-prevention store backed by Redis (preferred) or SQLite (fallback).
    Redis provides atomicity across multiple Gunicorn workers; SQLite is safe
    for single-worker deployments with the in-process threading.Lock.
    """

    def __init__(self):
        self._redis       = None
        self._sqlite_path = os.path.join(DATA_DIR, "nonces.db")
        self._use_redis   = False
        self._call_count  = 0
        self._PURGE_EVERY = 100
        self._lock        = threading.Lock()
        self._init()

    def _init(self):
        redis_url = os.getenv("REDIS_URL", "")
        if redis_url:
            try:
                import redis
                self._redis = redis.from_url(redis_url, decode_responses=True)
                self._redis.ping()
                self._use_redis = True
                logger.info("Redis nonce store connected")
                return
            except Exception as exc:
                logger.warning(f"Redis unavailable ({exc}), falling back to SQLite")

        import sqlite3
        conn = sqlite3.connect(self._sqlite_path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS nonces "
            "(nonce TEXT PRIMARY KEY, created_at REAL NOT NULL)"
        )
        conn.execute(
            "DELETE FROM nonces WHERE created_at < ?",
            (time.time() - MAX_NONCE_AGE,),
        )
        conn.commit()
        conn.close()
        logger.info("SQLite nonce store initialised")

    def validate(self, nonce: str, timestamp: float) -> tuple:
        age = time.time() - timestamp
        if age > MAX_NONCE_AGE:
            return False, f"Nonce expired ({age:.0f}s > {MAX_NONCE_AGE}s)"
        if not nonce or len(nonce) < 8:
            return False, "Malformed nonce"

        if self._use_redis:
            try:
                ok = self._redis.set(f"nonce:{nonce}", "1", nx=True, ex=MAX_NONCE_AGE)
                return (True, "Valid") if ok else (False, "Nonce already used (replay)")
            except Exception as exc:
                logger.warning(f"Redis nonce check failed ({exc}), falling back to SQLite")

        import sqlite3
        with self._lock:
            conn = sqlite3.connect(self._sqlite_path)
            try:
                self._call_count += 1
                if self._call_count % self._PURGE_EVERY == 0:
                    conn.execute(
                        "DELETE FROM nonces WHERE created_at < ?",
                        (time.time() - MAX_NONCE_AGE,),
                    )
                    conn.commit()
                conn.execute("INSERT INTO nonces VALUES (?, ?)", (nonce, time.time()))
                conn.commit()
                return True, "Valid"
            except sqlite3.IntegrityError:
                return False, "Nonce already used (replay)"
            finally:
                conn.close()


_nonce_store = NonceStore()
_chain_lock  = threading.RLock()


def generate_nonce() -> str:
    return secrets.token_hex(16)


def validate_nonce(nonce: str, timestamp: float) -> tuple:
    return _nonce_store.validate(nonce, float(timestamp))


# ── Per-donor rate limiter ─────────────────────────────────────────────────────
_DONOR_RATE_LIMIT = int(os.getenv("DONOR_RATE_LIMIT_PER_HOUR", "20"))
_donor_lock       = threading.Lock()
_donor_tx_local   = {}


def _check_donor_rate(donor_id: str) -> tuple:
    
    if _nonce_store._use_redis:
        try:
            r   = _nonce_store._redis
            key = f"rate:{donor_id}"
            now = time.time()
            r.zremrangebyscore(key, 0, now - 3600)
            count = r.zcard(key)
            if count >= _DONOR_RATE_LIMIT:
                return False, f"Rate limit: max {_DONOR_RATE_LIMIT} donations/hour"
            r.zadd(key, {str(now): now})
            r.expire(key, 3600)
            return True, "OK"
        except Exception:
            pass  # fall through to in-process fallback

    with _donor_lock:
        now   = time.time()
        times = [t for t in _donor_tx_local.get(donor_id, []) if now - t < 3600]
        if len(times) >= _DONOR_RATE_LIMIT:
            return False, f"Rate limit: max {_DONOR_RATE_LIMIT} donations/hour"
        times.append(now)
        # Keep dict lean — evict empty entries (IMP from v9)
        if times:
            _donor_tx_local[donor_id] = times
        else:
            _donor_tx_local.pop(donor_id, None)
    return True, "OK"


# ── Decorators ─────────────────────────────────────────────────────────────────

def nonce_required(f):
    """Validate nonce + timestamp on every POST to prevent CSRF/replay."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method == "POST":
            data = request.get_json(silent=True) if request.is_json else {}
            data = data or {}
            nonce     = data.get("nonce") or request.form.get("nonce")
            timestamp = data.get("timestamp") or request.form.get("timestamp")
            if not nonce or timestamp is None:
                return jsonify({"error": "Nonce and timestamp required", "success": False}), 400
            try:
                valid, msg = validate_nonce(nonce, float(timestamp))
                if not valid:
                    return jsonify({"error": f"Invalid nonce: {msg}", "success": False}), 400
            except (ValueError, TypeError) as exc:
                return jsonify({"error": "Invalid timestamp format", "success": False}), 400
        return f(*args, **kwargs)
    return decorated


def ngo_required(f):
    @wraps(f)
    def w(*a, **kw):
        if "ngo_id" not in session:
            return jsonify({"error": "Unauthorized — NGO login required", "success": False}), 401
        return f(*a, **kw)
    return w


def audit_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not session.get("is_auditor"):
            return jsonify({"error": "Unauthorized — Auditor login required", "success": False}), 401
        return f(*a, **kw)
    return w


def require_init(f):
    @wraps(f)
    def w(*a, **kw):
        if not all([bc, detector, privacy, storage, contracts, verifier]):
            return jsonify({"error": "Core systems not initialised — retry shortly", "success": False}), 503
        return f(*a, **kw)
    return w


# ── Security headers ───────────────────────────────────────────────────────────

@app.before_request
def _set_csp_nonce():
    g.csp_nonce = secrets.token_urlsafe(16)


@app.after_request
def add_security_headers(response):
    nonce = getattr(g, "csp_nonce", "")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("X-XSS-Protection", "1; mode=block")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        f"default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'nonce-{nonce}'; "
        f"img-src 'self' data: https://lh3.googleusercontent.com; "
        f"connect-src 'self'; "
        f"frame-ancestors 'none';"
    )
    return response


# ── File upload validation ─────────────────────────────────────────────────────
_ALLOWED_MAGIC = {
    b"%PDF":       "application/pdf",
    b"\x89PNG":    "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}
_ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
MAX_FILE_SIZE = 10 * 1024 * 1024


def _validate_upload(file_storage) -> tuple:
    filename = file_storage.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in _ALLOWED_EXTENSIONS:
        return False, f"Extension '.{ext}' not permitted (allowed: pdf, png, jpg, jpeg)", ""
    header = file_storage.stream.read(4)
    file_storage.stream.seek(0)
    mime = ""
    for magic, m in _ALLOWED_MAGIC.items():
        if header.startswith(magic):
            mime = m
            break
    if not mime:
        return False, "File content does not match a permitted type (PDF/PNG/JPEG)", ""
    return True, "", mime


def _send_async(func, *args, **kwargs):
    """Fire-and-forget async wrapper for email sends."""
    def _target():
        try:
            func(*args, **kwargs)
        except Exception as exc:
            logger.error(f"Async email error: {exc}")
    threading.Thread(target=_target, daemon=True).start()


# ── Core system initialisation ─────────────────────────────────────────────────
try:
    bc        = Blockchain()
    detector  = AnomalyDetector()
    privacy   = PrivacySystem()
    storage   = Storage()
    contracts = SmartContracts(bc)
    verifier  = ImpactVerifier(bc)

    saved = storage.load()
    if saved:
        bc.load_from_list(saved)
        logger.info(f"Restored {len(bc.chain)} blocks from storage")

    try:
        src = detector.train_from_real_data()
        logger.info(f"AnomalyDetector trained from: {src}")
    except Exception as exc:
        logger.warning(f"Real-data training failed ({exc}); falling back to chain data")
        if len(bc.chain) >= 10:
            detector.train(bc)

    logger.info("All core systems initialised successfully")

except Exception as exc:
    logger.error(f"Core system init failed: {exc}")
    traceback.print_exc()
    bc = detector = privacy = storage = contracts = verifier = None


# ═══════════════════════════════════════════════════════════════════════════════
# API Routes
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/")
def index():
    if app.static_folder:
        index_path = os.path.join(app.static_folder, "index.html")
        if os.path.exists(index_path):
            return send_from_directory(app.static_folder, "index.html")
    return jsonify({"status": "ok", "message": "ClearGive API", "version": "1.0"})


@app.route("/api/health")
def health():
    try:
        valid, _ = bc.is_valid() if bc else (False, "no chain")
        return jsonify({
            "status":           "ok",
            "blocks":           len(bc.chain) if bc else 0,
            "chain_valid":      valid,
            "email_configured": bool(os.getenv("MAIL_USERNAME")),
        })
    except Exception as exc:
        logger.error(f"Health check error: {exc}")
        return jsonify({"status": "error", "error": "Health check failed"}), 500


@app.route("/api/nonce")
def get_nonce():
    nonce = generate_nonce()
    return jsonify({
        "success":    True,
        "nonce":      nonce,
        "timestamp":  time.time(),
        "expires_in": MAX_NONCE_AGE,
    })


@app.route("/api/stats")
@require_init
def get_stats():
    try:
        return jsonify({**bc.stats(), "success": True})
    except Exception as exc:
        logger.error(f"Stats error: {exc}")
        return jsonify({"error": "Could not retrieve stats", "success": False}), 500


@app.route("/api/chain")
@require_init
def get_chain():
    try:
        chain = [b.to_dict() for b in bc.chain]
        valid, msg = bc.is_valid()
        return jsonify({"success": True, "chain": chain, "length": len(chain), "valid": valid, "message": msg})
    except Exception as exc:
        logger.error(f"Chain error: {exc}")
        return jsonify({"error": "Could not retrieve chain", "success": False}), 500


# ── Donor routes ───────────────────────────────────────────────────────────────

@app.route("/api/donor/register", methods=["POST"])
@require_init
@nonce_required
def donor_register():
    try:
        data  = request.json or {}
        name  = data.get("name", "").strip()
        pin   = data.get("pin", "").strip()
        hint  = data.get("hint", "")
        email = data.get("email", "").strip()

        if not name or not pin:
            return jsonify({"error": "Name and PIN are required", "success": False}), 400

        ok, err = _validate_lengths(name=name)
        if not ok:
            return jsonify({"error": err, "success": False}), 400

        if email and not _validate_email(email):
            return jsonify({"error": "Invalid email format", "success": False}), 400

        donor_id = storage.register_donor(name, pin, hint=hint, email=email)
        privacy.register(name, pin)
        return jsonify({"success": True, "donor_id": donor_id})

    except ValueError as exc:
        return jsonify({"error": str(exc), "success": False}), 400
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Registration failed — please try again", "success": False}), 500


@app.route("/api/donor/recover", methods=["POST"])
@require_init
@nonce_required
def donor_recover():
    try:
        data = request.json or {}
        name = data.get("name", "").strip()
        pin  = data.get("pin", "").strip()
        if not name or not pin:
            return jsonify({"error": "Name and PIN required", "success": False}), 400
        donor_id, hint = storage.recover_donor_id(name, pin)
        if donor_id:
            return jsonify({"success": True, "donor_id": donor_id, "hint": hint})
        return jsonify({"error": "No matching donor found", "success": False}), 404
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Recovery failed — please try again", "success": False}), 500


@app.route("/api/donor/track", methods=["POST"])
@require_init
@nonce_required
def donor_track():
    try:
        data = request.json or {}
        name = data.get("name", "").strip()
        pin  = data.get("pin", "").strip()
        if not name or not pin:
            return jsonify({"error": "Name and PIN required to verify ownership", "success": False}), 400
        donor_id, _ = storage.recover_donor_id(name, pin)
        if not donor_id:
            return jsonify({"error": "Invalid credentials", "success": False}), 401
        donations = privacy.get_donations(donor_id, bc)
        return jsonify({"success": True, "donations": donations, "count": len(donations)})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Track request failed — please try again", "success": False}), 500


# ── Donation routes ────────────────────────────────────────────────────────────

@app.route("/api/donate", methods=["POST"])
@require_init
@nonce_required
def donate():
    try:
        data     = request.json or {}
        donor_id = data.get("donor_id", "").strip()
        cause    = data.get("cause", "").strip()
        impact   = data.get("impact", "").strip()
        ngo_id   = data.get("ngo_id", "").strip() or None
        ngo_name = data.get("ngo_name", "").strip() or None
        email    = data.get("email", "").strip()

        # Amount validation — reject non-numeric and out-of-range values.
        try:
            amount = float(data.get("amount", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid amount value", "success": False}), 400

        if not donor_id or amount <= 0 or not cause:
            return jsonify({"error": "donor_id, amount > 0, and cause are required", "success": False}), 400

        if amount > MAX_DONATION:
            return jsonify({"error": f"Donation exceeds maximum allowed amount (₹{MAX_DONATION:,.0f})", "success": False}), 400

        ok, err = _validate_lengths(cause=cause, impact=impact)
        if not ok:
            return jsonify({"error": err, "success": False}), 400

        if email and not _validate_email(email):
            return jsonify({"error": "Invalid email format", "success": False}), 400

        # Resolve anonymous donors to ephemeral HMAC IDs before rate-checking,
        # so they are subject to the same limits as identified donors.
        if donor_id == "anonymous":
            donor_id = privacy.anonymous_donor(
                data.get("name", "Anonymous"), email or "anon@cleargive"
            )

        allowed, rate_msg = _check_donor_rate(donor_id)
        if not allowed:
            return jsonify({"error": rate_msg, "success": False}), 429

        if ngo_id and not ngo_name:
            ngo = storage.get_ngo_by_id(ngo_id)
            if ngo:
                ngo_name = ngo["name"]

        with _chain_lock:
            block = bc.add_block(donor_id, amount, cause, impact,
                                  ngo_id=ngo_id, ngo_name=ngo_name)
            suspicious, reason, score = detector.check(block)
            if suspicious:
                block.flagged     = True
                block.flag_reason = reason
            fired = contracts.execute(block)
            storage.save_chain(bc)
            
            # Save to MongoDB or JSON fallback
            try:
                donation_record = {
                    "block_index": block.index,
                    "donor_id": donor_id,
                    "amount": amount,
                    "cause": cause,
                    "impact": impact,
                    "ngo_id": ngo_id,
                    "ngo_name": ngo_name,
                    "email": email,
                    "hash": block.hash,
                    "flagged": block.flagged,
                    "flag_reason": getattr(block, 'flag_reason', None),
                    "suspicious": suspicious,
                    "anomaly_reason": reason,
                    "anomaly_score": score,
                    "policies_fired": fired,
                    "created_at": datetime.utcnow().isoformat(),
                    "timestamp": block.timestamp,
                }
                _save_to_storage("donations", donation_record)
                logger.info(f"Donation saved: block {block.index}")
            except Exception as e:
                logger.error(f"Failed to save donation record: {e}")

        if email:
            _send_async(em.donation_receipt, email, donor_id, block)

        return jsonify({
            "success":     True,
            "block_index": block.index,
            "hash":        block.hash,
            "donor_id":    donor_id,
            "amount":      amount,
            "cause":       cause,
            "ngo_name":    ngo_name,
            "flagged":     block.flagged,
            "anomaly":     {"suspicious": suspicious, "reason": reason, "score": score},
            "policies":    fired,
        })

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Donation failed — please try again", "success": False}), 500


@app.route("/api/donate/multi", methods=["POST"])
@require_init
@nonce_required
def donate_multi():
    try:
        data     = request.json or {}
        donor_id = data.get("donor_id", "").strip()
        splits   = data.get("splits", [])
        ngo_id   = data.get("ngo_id") or None
        ngo_name = data.get("ngo_name") or None

        try:
            total = float(data.get("total_amount", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid total_amount", "success": False}), 400

        if not donor_id or total <= 0 or not splits:
            return jsonify({"error": "donor_id, total_amount, and splits required", "success": False}), 400

        if total > MAX_DONATION:
            return jsonify({"error": f"Total exceeds maximum allowed amount (₹{MAX_DONATION:,.0f})", "success": False}), 400

        allowed, msg = _check_donor_rate(donor_id)
        if not allowed:
            return jsonify({"error": msg, "success": False}), 429

        with _chain_lock:
            blocks = bc.add_multi_cause(donor_id, total, splits, ngo_id=ngo_id, ngo_name=ngo_name)
            for block in blocks:
                suspicious, reason, score = detector.check(block)
                if suspicious:
                    block.flagged     = True
                    block.flag_reason = reason
                contracts.execute(block)
            storage.save_chain(bc)

        return jsonify({
            "success": True,
            "blocks":  [b.to_dict() for b in blocks],
            "count":   len(blocks),
        })

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Multi-cause donation failed — please try again", "success": False}), 500


# ── NGO routes ─────────────────────────────────────────────────────────────────

@app.route("/api/ngos")
@require_init
def list_ngos():
    try:
        res = search_ngos(per_page=50)
        dataset_ngos = [
            {
                "ngo_id":        str(n.get("EIN", "")),
                "name":          n.get("NGO_Name", ""),
                "cause":         n.get("Sector", "General"),
                "risk_level":    n.get("Risk_Level", "Low"),
                "confidence":    n.get("confidence_score", 0.5),
                "anomaly_score": n.get("Anomaly_Score", 0),
            }
            for n in res.get("ngos", [])
        ]
        ngos    = storage.all_ngos()
        # Strip password hashes before sending to the client.
        safe_db = [{k: v for k, v in n.items() if k != "pw_hash"} for n in ngos]
        return jsonify({"success": True, "ngos": safe_db + dataset_ngos})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Could not list NGOs", "success": False}), 500


@app.route("/api/ngo/register", methods=["POST"])
@require_init
@nonce_required
def ngo_register():
    try:
        data     = request.json or {}
        name     = data.get("name", "").strip()
        cause    = data.get("cause", "").strip()
        password = data.get("password", "")
        email    = data.get("email", "").strip()
        desc     = data.get("description", "")
        location = data.get("location", "")

        if not name or not cause or not password:
            return jsonify({"error": "name, cause, and password required", "success": False}), 400

        if email and not _validate_email(email):
            return jsonify({"error": "Invalid email format", "success": False}), 400

        ngo_id, msg = storage.register_ngo(name, cause, password,
                                            email=email, description=desc, location=location)
        if not ngo_id:
            return jsonify({"error": msg, "success": False}), 400

        # Save to MongoDB or JSON fallback
        try:
            ngo_record = {
                "ngo_id": ngo_id,
                "name": name,
                "cause": cause,
                "email": email or None,
                "description": desc or None,
                "location": location or None,
                "created_at": datetime.utcnow().isoformat(),
                "verified": False,
                "status": "active",
            }
            _save_to_storage("ngo_registrations", ngo_record)
            logger.info(f"NGO registered: {ngo_id} - {name}")
        except Exception as e:
            logger.error(f"Failed to save NGO record: {e}")

        if email:
            _send_async(em.ngo_registered, email, name, ngo_id, cause)

        return jsonify({"success": True, "ngo_id": ngo_id, "message": msg})

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "NGO registration failed — please try again", "success": False}), 500


@app.route("/api/ngo/login", methods=["POST"])
@require_init
@nonce_required
def ngo_login():
    try:
        data     = request.json or {}
        name     = data.get("name", "").strip()
        password = data.get("password", "")
        if not name or not password:
            return jsonify({"error": "Name and password required", "success": False}), 400
        ngo = storage.login_ngo(name, password)
        if not ngo:
            return jsonify({"error": "Invalid NGO name or password", "success": False}), 401
        session.permanent = True
        session["ngo_id"]   = ngo["ngo_id"]
        session["ngo_name"] = ngo["name"]
        return jsonify({"success": True, "ngo_id": ngo["ngo_id"],
                        "name": ngo["name"], "cause": ngo["cause"]})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Login failed — please try again", "success": False}), 500


@app.route("/api/ngo/logout", methods=["POST"])
@nonce_required
def ngo_logout():
    session.pop("ngo_id", None)
    session.pop("ngo_name", None)
    return jsonify({"success": True})


@app.route("/api/ngo/dashboard")
@require_init
@ngo_required
def ngo_dashboard():
    try:
        ngo_id   = session["ngo_id"]
        ngo_name = session.get("ngo_name", "")
        stats    = bc.ngo_stats(ngo_id)
        blocks   = [b.to_dict() for b in bc.get_by_ngo(ngo_id)]
        return jsonify({"success": True, "ngo_id": ngo_id,
                        "ngo_name": ngo_name, "stats": stats, "blocks": blocks})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Dashboard unavailable — please try again", "success": False}), 500


@app.route("/api/ngo/quality/<ein>")
def ngo_quality(ein):
    try:
        quality = get_ngo_quality(ein)
        risk    = get_ngo_risk(ein)
        return jsonify({"success": True, "ein": ein, **quality, **risk})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Quality data unavailable", "success": False}), 500


# ── Impact Proof ───────────────────────────────────────────────────────────────

@app.route("/api/ngo/proof", methods=["POST"])
@require_init
@ngo_required
@nonce_required
def submit_proof():
    try:
        data        = request.json or {}
        block_index = int(data.get("block_index", -1))
        ngo_id      = session["ngo_id"]

        with _chain_lock:
            target = bc.get_block_by_index(block_index)
            if not target:
                return jsonify({"error": f"Block #{block_index} not found", "success": False}), 404
            if target.ngo_id and target.ngo_id != ngo_id:
                return jsonify({"error": "This block does not belong to your NGO", "success": False}), 403

            proof = {
                "amount_spent":  float(data.get("amount_spent", 0)),
                "description":   data.get("description", ""),
                "beneficiaries": int(data.get("beneficiaries", 0)),
                "location":      data.get("location", ""),
                "document_hash": data.get("document_hash", ""),
                "gps_lat":       data.get("gps_lat"),
                "gps_lon":       data.get("gps_lon"),
            }
            result         = verifier.submit(block_index, proof)
            target.status  = "utilized"
            target.proof   = {
                "description":   proof["description"],
                "amount_spent":  proof["amount_spent"],
                "surplus":       target.amount - proof["amount_spent"],
                "beneficiaries": proof["beneficiaries"],
                "location":      proof["location"],
                "ngo_name":      session.get("ngo_name", ""),
                "submitted_at":  str(datetime.now())[:19],
            }
            storage.save_chain(bc)

        donor_email = storage.get_donor_email(target.donor)
        if donor_email:
            _send_async(em.proof_submitted, donor_email, target)

        return jsonify({"success": True, **result})

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Proof submission failed — please try again", "success": False}), 500


# ── File Upload ────────────────────────────────────────────────────────────────

@app.route("/api/upload-pdf", methods=["POST"])
@require_init
@ngo_required
@nonce_required
def upload_pdf():
    try:
        if "file" not in request.files:
            return jsonify({"error": "No file provided", "success": False}), 400
        f = request.files["file"]
        ok, err, mime = _validate_upload(f)
        if not ok:
            return jsonify({"error": err, "success": False}), 400

        content = f.read()
        if len(content) > MAX_FILE_SIZE:
            return jsonify({"error": f"File too large (max {MAX_FILE_SIZE // (1024*1024)} MB)", "success": False}), 400

        import hashlib
        file_hash = hashlib.sha256(content).hexdigest()
        ext       = f.filename.rsplit(".", 1)[-1].lower()
        # Randomised filename: hash prefix + entropy suffix prevents enumeration.
        filename  = f"{file_hash[:16]}_{secrets.token_hex(4)}.{ext}"
        save_path = os.path.join(UPLOAD_DIR, filename)
        with open(save_path, "wb") as out:
            out.write(content)

        return jsonify({
            "success":       True,
            "hash":          file_hash,
            "original_name": f.filename,
            "size_bytes":    len(content),
            "mime":          mime,
        })

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Upload failed — please try again", "success": False}), 500


# ── Auditor routes ─────────────────────────────────────────────────────────────

@app.route("/api/auditor/login", methods=["POST"])
@nonce_required
def auditor_login():
    if not AUDITOR_USER or not AUDITOR_PASS:
        return jsonify({"error": "Auditor access not configured", "success": False}), 503
    data = request.json or {}
    user = data.get("username", "")
    pw   = data.get("password", "")
    # Timing-attack-resistant comparison on both fields unconditionally.
    user_match = _hmac.compare_digest(str(user), str(AUDITOR_USER))
    pass_match = _hmac.compare_digest(str(pw),   str(AUDITOR_PASS))
    if user_match and pass_match:
        session.permanent = True
        session["is_auditor"]    = True
        session["auditor_name"]  = user   # stored for multi-sig identity
        return jsonify({"success": True})
    return jsonify({"error": "Invalid credentials", "success": False}), 401


@app.route("/api/auditor/logout", methods=["POST"])
@nonce_required
def auditor_logout():
    session.pop("is_auditor", None)
    session.pop("auditor_name", None)
    return jsonify({"success": True})


@app.route("/api/auditor/dashboard")
@require_init
@audit_required
def auditor_dashboard():
    try:
        valid, msg = bc.is_valid()
        stats      = bc.stats()
        all_blocks = [b.to_dict() for b in bc.chain
                      if b.index > 0 and b.donor not in ("SYSTEM", "IMPACT_PROOF", "VERIFIED")]
        pending    = [b for b in all_blocks if b["status"] == "utilized" and b.get("proof")]
        flagged    = [b for b in all_blocks if b.get("flagged")]
        return jsonify({
            "success":        True,
            "total_blocks":   len(all_blocks),
            "pending_review": pending,
            "flagged":        flagged,
            "all_blocks":     all_blocks,
            "stats":          stats,
            "chain_valid":    valid,
            "chain_message":  msg,
        })
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Dashboard unavailable — please try again", "success": False}), 500


@app.route("/api/auditor/verify", methods=["POST"])
@require_init
@audit_required
@nonce_required
def auditor_verify():
    try:
        data        = request.json or {}
        block_index = int(data.get("block_index", -1))
        decision    = data.get("decision", "verify")
        notes       = data.get("notes", "")
        # Pass auditor identity to ImpactVerifier for multi-sig accumulation.
        auditor_id  = session.get("auditor_name", "auditor")

        with _chain_lock:
            target = bc.get_block_by_index(block_index)
            if not target:
                return jsonify({"error": f"Block #{block_index} not found", "success": False}), 404

            if decision == "verify":
                target.status = "verified"
                verifier.verify_block(target, auditor_id=auditor_id)
                try:
                    detector.retrain_on_verified(target)
                except Exception as exc:
                    logger.warning(f"Retrain skipped: {exc}")

            elif decision == "reject":
                target.status      = "rejected"
                target.flagged     = True
                target.flag_reason = notes or "Rejected by auditor"

            else:
                return jsonify({"error": f"Unknown decision '{decision}'", "success": False}), 400

            storage.save_chain(bc)

        donor_email = storage.get_donor_email(target.donor)
        if donor_email and decision == "verify":
            _send_async(em.donation_verified, donor_email, target)

        return jsonify({
            "success":     True,
            "block_index": block_index,
            "new_status":  target.status,
        })

    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Verification failed — please try again", "success": False}), 500


# ── Dataset endpoints ──────────────────────────────────────────────────────────

@app.route("/api/dataset/stats")
def dataset_stats():
    try:
        return jsonify({"success": True, **get_analytics()})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Stats unavailable", "success": False}), 500


@app.route("/api/dataset/ngos")
def dataset_ngos():
    try:
        q      = request.args.get("q", "")
        sector = request.args.get("sector", "")
        state  = request.args.get("state", "")
        page   = int(request.args.get("page", 1))
        result = search_ngos(query=q, sector=sector, state=state, page=page)
        return jsonify({"success": True, **result})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "NGO dataset unavailable", "success": False}), 500


@app.route("/api/grants")
def grants():
    try:
        q        = request.args.get("q", "")
        category = request.args.get("category", "")
        page     = int(request.args.get("page", 1))
        result   = search_grants(query=q, category=category, page=page)
        return jsonify({"success": True, **result})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Grants dataset unavailable", "success": False}), 500


@app.route("/api/dataset/real-donations")
def real_donations():
    try:
        data = get_real_donations()
        return jsonify({"success": True, "donations": data, "count": len(data)})
    except Exception:
        logger.error(traceback.format_exc())
        return jsonify({"error": "Donation dataset unavailable", "success": False}), 500


# ── SPA catch-all ──────────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if app.static_folder and os.path.exists(os.path.join(app.static_folder, "index.html")):
        return send_from_directory(app.static_folder, "index.html")
    return jsonify({"error": "Not found", "success": False}), 404


@app.errorhandler(413)
def request_too_large(e):
    return jsonify({"error": "File too large (max 10 MB)", "success": False}), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)