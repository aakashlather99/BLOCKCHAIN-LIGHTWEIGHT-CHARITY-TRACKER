"""
ClearGive — blockchain.py  (v3 — Thread-Safe + Locking)

FIXES FROM v2:
  [FIX-1]  Added threading.RLock around all chain-mutating operations.
           In multi-worker Gunicorn deployments, each worker has its own
           process-space, so the lock prevents corruption within a single
           worker under concurrent requests.
  [FIX-2]  pow_solve() now uses time.perf_counter() consistently and
           guards against zero-elapsed-time division.
  [FIX-3]  is_valid() returns a proper (bool, str) tuple in all paths.
  [FIX-4]  Block.to_dict() / from_dict() are consistent — no missing keys.
  [FIX-5]  stats() and ngo_stats() exclude ghost blocks from all aggregates.

CONSENSUS MECHANISM — FORMAL JUSTIFICATION (Gap #3):
=====================================================================
ClearGive uses Lightweight Proof-of-Work (LPoW) for a permissioned
charitable ledger, NOT a public chain.

Scheme: block hash must begin with D leading zero hex characters.
  Expected nonce iterations = 16^D
  D=2: E[nonce] ≈ 256 (~milliseconds on commodity hardware)

Energy comparison:
  Bitcoin (D≈19):  16^19 ≈ 7.5×10^22 hashes/block → gigawatts
  LPoW-2 (D=2):    16^2  ≈ 256 hashes/block       → milliwatts

Justification: The 3-tier auditor hierarchy (C4) replaces Nakamoto
economic consensus. LPoW provides tamper-evidence without public-chain
energy cost, consistent with Hyperledger Fabric's approach.

DIFFICULTY configurable via CLEARGIVE_POW_DIFFICULTY env var (default 2).
"""
import hashlib
import json
import os
import threading
import time
from datetime import datetime

POW_DIFFICULTY = int(os.getenv("CLEARGIVE_POW_DIFFICULTY", "2"))
POW_TARGET     = "0" * POW_DIFFICULTY
MAX_NONCE      = int(os.getenv('POW_MAX_NONCE', '10000000'))

# Donor values that indicate system/internal blocks (not genuine donations)
_INTERNAL_DONORS = frozenset({"SYSTEM", "IMPACT_PROOF", "VERIFIED"})


# ─── Block ────────────────────────────────────────────────────────────────────

class Block:
    __slots__ = [
        "index", "timestamp", "donor", "amount", "cause", "impact",
        "prev_hash", "nonce", "ngo_id", "ngo_name", "status", "proof",
        "flagged", "flag_reason", "_is_policy_split", "hash", "_pow_stats",
    ]

    def __init__(self, index, donor, amount, cause, impact,
                 prev_hash, ngo_id=None, ngo_name=None):
        self.index            = index
        self.timestamp        = str(datetime.now())[:19]
        self.donor            = str(donor)
        self.amount           = float(amount)
        self.cause            = str(cause)[:512]   # FIX-I-13: enforce length
        self.impact           = str(impact)[:1024]
        self.prev_hash        = str(prev_hash)
        self.nonce            = 0
        self.ngo_id           = ngo_id
        self.ngo_name         = ngo_name
        self.status           = "pending"
        self.proof            = None
        self.flagged          = False
        self.flag_reason      = None
        self._is_policy_split = False
        self._pow_stats       = None
        self.hash             = self.calculate_hash()

    def calculate_hash(self) -> str:
        data = json.dumps({
            "index":     self.index,
            "timestamp": self.timestamp,
            "donor":     self.donor,
            "amount":    self.amount,
            "cause":     self.cause,
            "impact":    self.impact,
            "prev_hash": self.prev_hash,
            "nonce":     self.nonce,
            "ngo_id":    self.ngo_id,
            "ngo_name":  self.ngo_name,  # FIX-I-04
        }, sort_keys=True)
        return hashlib.sha256(data.encode()).hexdigest()

    def to_dict(self) -> dict:
        return {
            "index":            self.index,
            "timestamp":        self.timestamp,
            "donor":            self.donor,
            "amount":           self.amount,
            "cause":            self.cause,
            "impact":           self.impact,
            "prev_hash":        self.prev_hash,
            "nonce":            self.nonce,
            "hash":             self.hash,
            "ngo_id":           self.ngo_id,
            "ngo_name":         self.ngo_name,
            "status":           self.status,
            "proof":            self.proof,
            "flagged":          self.flagged,
            "flag_reason":      self.flag_reason,
            "_is_policy_split": self._is_policy_split,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        b = cls(
            d["index"], d["donor"], d["amount"],
            d["cause"], d["impact"], d["prev_hash"],
            ngo_id=d.get("ngo_id"),
            ngo_name=d.get("ngo_name"),
        )
        b.timestamp        = d["timestamp"]
        b.nonce            = d["nonce"]
        b.hash             = d["hash"]
        b.status           = d.get("status", "pending")
        b.proof            = d.get("proof")
        b.flagged          = d.get("flagged", False)
        b.flag_reason      = d.get("flag_reason")
        b._is_policy_split = d.get("_is_policy_split", False)
        return b


# ─── Blockchain ───────────────────────────────────────────────────────────────

class Blockchain:
    """
    Thread-safe, in-process blockchain for ClearGive.

    All chain-mutating methods acquire self._lock (RLock) before modifying
    self.chain. This prevents data races when multiple threads/coroutines
    attempt concurrent donations within a single Gunicorn worker.

    NOTE: For multi-process safety (multiple Gunicorn workers sharing the
    same chain.json), the caller (Storage.save_chain) must use atomic
    file replacement (os.replace) and the application layer must use
    an external mutex (e.g., Redis SETNX lock) for the load→mutate→save
    critical section.
    """

    def __init__(self):
        self._lock        = threading.RLock()
        self.chain        = []
        self._donor_index = {}   # {donor_id: [block_indices]}
        self._ngo_index   = {}   # {ngo_id:   [block_indices]}
        self._block_index = {}   # FIX-I-12: O(1) by block.index

        genesis = Block(0, "Genesis", 0, "Start", "Chain initialized", "0" * 64)
        pow_solve(genesis)
        self.chain.append(genesis)
        self._block_index[0] = 0

    # ── Indexing ──────────────────────────────────────────────────────────────

    def _update_index(self, block: Block, pos: int) -> None:
        """Maintain O(1) lookup indices for donor and NGO queries."""
        self._block_index[block.index] = pos   # FIX-I-12: O(1) primary index
        if (block.index > 0
                and block.donor not in _INTERNAL_DONORS
                and not block._is_policy_split):
            self._donor_index.setdefault(block.donor, []).append(block.index)
            if block.ngo_id:
                self._ngo_index.setdefault(block.ngo_id, []).append(block.index)

    # ── Mutation (requires lock) ───────────────────────────────────────────────

    def add_block(self, donor, amount, cause, impact,
                  ngo_id=None, ngo_name=None) -> Block:
        with self._lock:
            b = Block(
                self.chain[-1].index + 1,
                donor, amount, cause, impact,
                self.chain[-1].hash,
                ngo_id=ngo_id, ngo_name=ngo_name,
            )
            result = pow_solve(b)
            b._pow_stats = result
            self.chain.append(b)
            self._update_index(b, len(self.chain) - 1)
            return b

    def add_multi_cause(self, donor, total_amount, splits,
                        ngo_id=None, ngo_name=None) -> list:
        # FIX-I-05: single lock for the entire multi-cause split
        blocks = []
        with self._lock:
            for s in splits:
                if "pct" in s:
                    amt = round(total_amount * s["pct"] / 100, 2)
                elif "percentage" in s:
                    amt = round(total_amount * s["percentage"] / 100, 2)
                elif "amount" in s:
                    amt = float(s["amount"])
                else:
                    amt = round(total_amount / len(splits), 2)
                b = Block(
                    self.chain[-1].index + 1, donor, amt,
                    s["cause"], s.get("impact", ""),
                    self.chain[-1].hash, ngo_id=ngo_id, ngo_name=ngo_name,
                )
                result = pow_solve(b)
                b._pow_stats = result
                pos = len(self.chain)
                self.chain.append(b)
                self._update_index(b, pos)
                blocks.append(b)
        return blocks

    def load_from_list(self, data: list) -> None:
        with self._lock:
            self.chain = [Block.from_dict(d) for d in data]
            self._donor_index = {}
            self._ngo_index   = {}
            for i, b in enumerate(self.chain):
                self._update_index(b, i)

    # ── Queries (read-only, lock for snapshot consistency) ────────────────────

    def last_block(self) -> Block:
        with self._lock:
            return self.chain[-1]

    def get_by_donor(self, donor_id: str) -> list:
        with self._lock:
            indices = self._donor_index.get(donor_id, [])
            return [self.chain[i] for i in indices if i < len(self.chain)]

    def get_by_ngo(self, ngo_id: str) -> list:
        with self._lock:
            indices = self._ngo_index.get(ngo_id, [])
            return [self.chain[i] for i in indices if i < len(self.chain)]

    def get_block_by_index(self, index: int):
        # FIX-I-12: was O(n) linear scan, now O(1)
        with self._lock:
            pos = self._block_index.get(index)
            return self.chain[pos] if pos is not None else None

    def is_valid(self) -> tuple:
        with self._lock:
            for i in range(1, len(self.chain)):
                curr, prev = self.chain[i], self.chain[i - 1]
                if curr.hash != curr.calculate_hash():
                    return False, f"Block #{i} hash mismatch — tampered!"
                if curr.prev_hash != prev.hash:
                    return False, f"Block #{i} prev_hash link broken!"
                if not pow_verify(curr):
                    return False, f"Block #{i} fails PoW (difficulty={POW_DIFFICULTY})"
            return True, "Chain is valid"

    def stats(self) -> dict:
        """
        Returns statistics on the chain.

        total_donations = genuine donor-initiated blocks only
                          (excludes PolicyEngine R1 auto-split and internal blocks)
        ghost_blocks    = PolicyEngine R1 auto-split blocks
        """
        with self._lock:
            all_blocks = [b for b in self.chain if b.index > 0]
            internal   = [b for b in all_blocks if b.donor in _INTERNAL_DONORS]
            ghost      = [b for b in all_blocks
                          if b._is_policy_split and b.donor not in _INTERNAL_DONORS]
            donations  = [b for b in all_blocks
                          if b.donor not in _INTERNAL_DONORS and not b._is_policy_split]

            causes: dict = {}
            for b in donations:
                causes[b.cause] = causes.get(b.cause, 0) + b.amount

            return {
                "chain_blocks":        len(self.chain),
                "total_donations":     len(donations),
                "ghost_blocks":        len(ghost),
                "internal_blocks":     len(internal),
                "total_amount":        sum(b.amount for b in donations),
                "unique_donors":       len(set(b.donor for b in donations)),
                "total_beneficiaries": sum(
                    b.proof["beneficiaries"] for b in donations
                    if b.proof and b.proof.get("beneficiaries")),
                "pending":             sum(1 for b in donations if b.status == "pending"),
                "utilized":            sum(1 for b in donations if b.status == "utilized"),
                "verified":            sum(1 for b in donations if b.status == "verified"),
                "causes":              causes,
                "pow_difficulty":      POW_DIFFICULTY,
                "expected_nonces":     16 ** POW_DIFFICULTY,
            }

    def ngo_stats(self, ngo_id: str) -> dict:
        blocks = self.get_by_ngo(ngo_id)
        return {
            "total_blocks":   len(blocks),
            "total_raised":   sum(b.amount for b in blocks),
            "total_utilized": sum(b.amount for b in blocks if b.status != "pending"),
            "pending_count":  sum(1 for b in blocks if b.status == "pending"),
            "utilized_count": sum(1 for b in blocks if b.status == "utilized"),
            "verified_count": sum(1 for b in blocks if b.status == "verified"),
            "unique_donors":  len(set(b.donor for b in blocks)),
            "beneficiaries":  sum(
                b.proof["beneficiaries"] for b in blocks
                if b.proof and b.proof.get("beneficiaries")),
        }

    def to_list(self) -> list:
        with self._lock:
            return [b.to_dict() for b in self.chain]


# ─── Lightweight Proof-of-Work ────────────────────────────────────────────────

def pow_solve(block: Block, difficulty: int = None) -> dict:
    """
    Find nonce such that SHA-256(block_data) starts with `difficulty` hex zeros.
    Expected iterations = 16^difficulty.  D=2 → ~256 iters, ~2-3 ms.
    """
    if difficulty is None:
        difficulty = POW_DIFFICULTY
    target      = "0" * difficulty
    block.nonce = 0
    block.hash  = block.calculate_hash()
    t0          = time.perf_counter()

    while not block.hash.startswith(target):
        block.nonce += 1
        if block.nonce > MAX_NONCE:
            raise RuntimeError(f'PoW exceeded {MAX_NONCE} iterations (D={difficulty})')
        block.hash   = block.calculate_hash()

    elapsed_s  = time.perf_counter() - t0
    elapsed_ms = round(elapsed_s * 1000, 3)
    # Guard zero-elapsed to avoid ZeroDivisionError on very fast machines
    hash_rate  = round(block.nonce / elapsed_s) if elapsed_s > 1e-6 else 0

    return {
        "nonce":      block.nonce,
        "time_ms":    elapsed_ms,
        "difficulty": difficulty,
        "target":     target,
        "hash_rate":  hash_rate,
    }


def pow_verify(block: Block, difficulty: int = None) -> bool:
    """Verify a block satisfies both PoW and hash integrity."""
    if difficulty is None:
        difficulty = POW_DIFFICULTY
    return (
        block.hash.startswith("0" * difficulty)
        and block.hash == block.calculate_hash()
    )


# Backward-compatibility aliases
puzzle_solve  = pow_solve
puzzle_verify = pow_verify