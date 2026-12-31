"""Local SQLite incremental deduplication cache, engagement deltas, and trend history exporters.

100% Python stdlib (`sqlite3`, `csv`, `json`, `hashlib`, `threading`, `urllib.parse`).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse

from .client import format_cost_usd, safe_int
from .guard import redact_sensitive, sanitize_url
from .synthesis import truncate_clean

CACHE_SCHEMA_VERSION = 1
DEFAULT_CACHE_TTL_HOURS = 168.0

_YT_BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_SEG_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
_TK_NUM_ID_RE = re.compile(r"^\d{3,32}$")
_TK_PATH_ID_RE = re.compile(r"^/(?:@[^/]+/)?(?:video|photo)/(\d+)(?:/.*)?$", re.IGNORECASE)
_TK_V_PATH_RE = re.compile(r"^/v/(\d+)(?:\.html)?/?$", re.IGNORECASE)
_TK_SHORT_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,32}$")
_RD_COMMENTS_RE = re.compile(r"^/(?:r/[^/]+/)?(?:comments|gallery)/([A-Za-z0-9]+)(?:/.*)?$", re.IGNORECASE)
_RD_T3_RE = re.compile(r"^t3_([A-Za-z0-9]+)$", re.IGNORECASE)
_RD_BARE_ID_RE = re.compile(r"^[A-Za-z0-9]{4,12}$")

_TRACKING_PARAM_KEYS: frozenset[str] = frozenset(
    {
        "si",
        "ref",
        "ref_src",
        "ref_url",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "feature",
        "is_from_webapp",
        "sender_device",
    }
)
_CSV_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")

_SCHEMA_SQL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS sweep_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_uid TEXT NOT NULL UNIQUE,
        topic TEXT NOT NULL,
        mode TEXT NOT NULL,
        started_at TEXT NOT NULL,
        finished_at TEXT NOT NULL,
        total_calls INTEGER NOT NULL DEFAULT 0,
        live_calls INTEGER NOT NULL DEFAULT 0,
        cache_hits INTEGER NOT NULL DEFAULT 0,
        new_items INTEGER NOT NULL DEFAULT 0,
        cached_items INTEGER NOT NULL DEFAULT 0,
        updated_items INTEGER NOT NULL DEFAULT 0,
        total_cost_usd REAL,
        total_cost_display TEXT NOT NULL DEFAULT '$0.0000',
        balance_before TEXT NOT NULL DEFAULT 'N/A',
        balance_after TEXT NOT NULL DEFAULT 'N/A',
        pro_enabled INTEGER NOT NULL DEFAULT 0,
        cost_anomaly INTEGER NOT NULL DEFAULT 0,
        is_demo INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_sweep_runs_topic_finished
        ON sweep_runs(topic, finished_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS seen_items (
        canonical_id TEXT PRIMARY KEY,
        platform TEXT NOT NULL,
        item_kind TEXT NOT NULL,
        url TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        author_or_sub TEXT NOT NULL DEFAULT '',
        duration_sec INTEGER NOT NULL DEFAULT 0,
        opening_transcript TEXT NOT NULL DEFAULT '',
        core_skeleton TEXT NOT NULL DEFAULT '',
        full_transcript TEXT NOT NULL DEFAULT '',
        hook_type TEXT NOT NULL DEFAULT '',
        hook_mechanism TEXT NOT NULL DEFAULT '',
        pain_category TEXT NOT NULL DEFAULT '',
        excerpt TEXT NOT NULL DEFAULT '',
        cached_comments_json TEXT NOT NULL DEFAULT '',
        transcript_cached_at TEXT,
        comments_cached_at TEXT,
        last_run_id TEXT NOT NULL DEFAULT '',
        views INTEGER NOT NULL DEFAULT 0,
        likes INTEGER NOT NULL DEFAULT 0,
        comments INTEGER NOT NULL DEFAULT 0,
        score INTEGER NOT NULL DEFAULT 0,
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        seen_count INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_seen_items_platform_last_seen
        ON seen_items(platform, last_seen_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS item_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sweep_run_id INTEGER NOT NULL REFERENCES sweep_runs(id) ON DELETE CASCADE,
        canonical_id TEXT NOT NULL REFERENCES seen_items(canonical_id) ON DELETE CASCADE,
        captured_at TEXT NOT NULL,
        dedup_status TEXT NOT NULL,
        seen_count_at_run INTEGER NOT NULL DEFAULT 1,
        views INTEGER NOT NULL DEFAULT 0,
        likes INTEGER NOT NULL DEFAULT 0,
        comments INTEGER NOT NULL DEFAULT 0,
        score INTEGER NOT NULL DEFAULT 0,
        views_delta INTEGER NOT NULL DEFAULT 0,
        likes_delta INTEGER NOT NULL DEFAULT 0,
        comments_delta INTEGER NOT NULL DEFAULT 0,
        score_delta INTEGER NOT NULL DEFAULT 0,
        cache_hit INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_item_snapshots_run
        ON item_snapshots(sweep_run_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_item_snapshots_item_captured
        ON item_snapshots(canonical_id, captured_at DESC)
    """,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_iso(ts: str | None) -> datetime | None:
    if not isinstance(ts, str) or not ts.strip():
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_fresh(cached_at_iso: str | None, ttl_hours: float, *, now_utc: datetime | None = None) -> bool:
    if not isinstance(ttl_hours, (int, float)) or isinstance(ttl_hours, bool) or not math.isfinite(ttl_hours):
        return False
    if ttl_hours <= 0.0:
        return False
    parsed = _parse_utc_iso(cached_at_iso)
    if parsed is None:
        return False
    now = now_utc or datetime.now(timezone.utc)
    age_sec = (now - parsed).total_seconds()
    return age_sec <= (ttl_hours * 3600.0)


def _normalize_platform_slug(platform: object) -> str:
    raw = str(platform or "").strip().lower()
    if not raw:
        return "web"
    if "youtube" in raw or raw == "yt":
        return "youtube"
    if "tiktok" in raw or raw == "tk":
        return "tiktok"
    if "reddit" in raw or raw.startswith("r/") or raw == "rd":
        return "reddit"
    head = raw.split("(")[0].split()[0]
    cleaned = re.sub(r"[^a-z0-9_-]+", "", head)
    return cleaned or "web"


def _strip_host_prefix(host: str) -> str:
    h = host.lower().strip(".")
    for prefix in ("www.", "m.", "mobile.", "music.", "old.", "new.", "np."):
        if h.startswith(prefix):
            return h[len(prefix) :]
    return h


def canonical_item_id(platform: str, url_or_id: object) -> str:
    """Derive a deterministic canonical item ID across YouTube, TikTok, Reddit, and generic URLs.

    Returns ``""`` for empty, ``"#"``, unsafe, or malformed inputs so unrelated empty URLs never collide.
    """
    if not isinstance(url_or_id, str):
        return ""
    raw = url_or_id.strip()
    if not raw or raw == "#":
        return ""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return ""

    # Reject dangerous schemes immediately
    lower_raw = raw.lower()
    if lower_raw.startswith(("javascript:", "data:", "vbscript:", "file:", "ftp:")):
        return ""

    plat = _normalize_platform_slug(platform)

    # Reject raw strings containing leaked secrets or personal paths
    if redact_sensitive(raw) != raw:
        return ""

    # Bare platform IDs (no scheme, no slash)
    if "://" not in raw and "/" not in raw and "." not in raw:
        if plat == "youtube" and _YT_BARE_ID_RE.fullmatch(raw):
            return f"youtube:{raw}"
        if plat == "tiktok" and _TK_NUM_ID_RE.fullmatch(raw):
            return f"tiktok:{raw}"
        if plat == "reddit":
            m_t3 = _RD_T3_RE.fullmatch(raw)
            if m_t3:
                return f"reddit:{m_t3.group(1).lower()}"
            if _RD_BARE_ID_RE.fullmatch(raw):
                return f"reddit:{raw.lower()}"

    # Relative Reddit paths (/r/<sub>/comments/<id>... or /comments/<id>)
    if raw.startswith("/"):
        m_rd_rel = _RD_COMMENTS_RE.match(raw.split("?", 1)[0].split("#", 1)[0])
        if m_rd_rel:
            return f"reddit:{m_rd_rel.group(1).lower()}"

    # Prepare candidate URL for structured parsing
    url_candidate = raw
    if "://" not in url_candidate:
        host_prefixes = (
            "youtu.be/",
            "youtube.com/",
            "www.youtube.com/",
            "m.youtube.com/",
            "tiktok.com/",
            "www.tiktok.com/",
            "m.tiktok.com/",
            "vm.tiktok.com/",
            "vt.tiktok.com/",
            "reddit.com/",
            "www.reddit.com/",
            "old.reddit.com/",
            "np.reddit.com/",
            "redd.it/",
        )
        if any(lower_raw.startswith(p) for p in host_prefixes):
            url_candidate = f"https://{url_candidate}"

    parsed = None
    if "://" in url_candidate:
        if sanitize_url(url_candidate) == "#":
            return ""
        try:
            parsed = urlparse(url_candidate)
            _ = parsed.port
        except ValueError:
            return ""
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            return ""

    if parsed is not None:
        raw_host = (parsed.hostname or "").lower()
        base_host = _strip_host_prefix(raw_host)
        path = parsed.path or ""

        # YouTube (case-sensitive ID!)
        if base_host == "youtu.be":
            seg = path.strip("/").split("/", 1)[0]
            if seg and _YT_SEG_ID_RE.fullmatch(seg):
                return f"youtube:{seg}"
        if base_host in ("youtube.com", "youtube-nocookie.com"):
            qs = parse_qs(parsed.query)
            if path.rstrip("/") == "/watch":
                v_vals = qs.get("v") or []
                for cand in v_vals:
                    cand_s = cand.strip()
                    if cand_s and _YT_SEG_ID_RE.fullmatch(cand_s):
                        return f"youtube:{cand_s}"
            m_yt_path = re.match(r"^/(?:shorts|embed|live|v)/([A-Za-z0-9_-]{6,32})(?:/.*)?$", path)
            if m_yt_path:
                return f"youtube:{m_yt_path.group(1)}"

        # TikTok
        if raw_host in ("vm.tiktok.com", "vt.tiktok.com"):
            seg = path.strip("/").split("/", 1)[0]
            if seg and _TK_SHORT_CODE_RE.fullmatch(seg):
                return f"tiktok:short:{seg}"
        if base_host == "tiktok.com" or base_host.endswith(".tiktok.com"):
            m_tk = _TK_PATH_ID_RE.match(path) or _TK_V_PATH_RE.match(path)
            if m_tk:
                return f"tiktok:{m_tk.group(1)}"

        # Reddit (lowercase base36 ID)
        if base_host == "redd.it":
            seg = path.strip("/").split("/", 1)[0]
            if seg and re.fullmatch(r"[A-Za-z0-9]+", seg):
                return f"reddit:{seg.lower()}"
        if base_host == "reddit.com" or base_host.endswith(".reddit.com"):
            m_rd = _RD_COMMENTS_RE.match(path)
            if m_rd:
                return f"reddit:{m_rd.group(1).lower()}"

        # Fallback canonical URL normalization -> <plat>:sha256:<24-hex>
        scheme = parsed.scheme.lower()
        port = parsed.port
        host_part = raw_host
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            host_part = f"{raw_host}:{port}"
        norm_path = re.sub(r"/+$", "", path)
        kept_params = sorted(
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAM_KEYS
        )
        norm_query = urlencode(kept_params)
        canonical_str = f"{scheme}://{host_part}{norm_path}"
        if norm_query:
            canonical_str = f"{canonical_str}?{norm_query}"
        digest = hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()[:24]
        return f"{plat}:sha256:{digest}"

    # Non-URL arbitrary identifier fallback
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"{plat}:sha256:{digest}"


def neutralize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula-injection prefixes on TEXT cells while preserving numeric deltas."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else ""
    text = redact_sensitive(str(value))
    if not text:
        return ""
    if text[0] in _CSV_FORMULA_PREFIXES or text.lstrip()[:1] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


def _md_escape_cell(value: Any, *, max_len: int | None = None) -> str:
    text = redact_sensitive(str(value if value is not None else ""))
    text = text.replace("\n", " ").replace("\r", " ").strip()
    if max_len is not None:
        text = truncate_clean(text, max_len)
    return text.replace("\\", "\\\\").replace("|", "\\|")


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_sensitive(obj)
    if isinstance(obj, list):
        return [_redact_obj(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _redact_obj(v) for k, v in obj.items()}
    return obj


def _format_delta_str(delta: int) -> str:
    if delta > 0:
        return f"+{delta:,}"
    if delta < 0:
        return f"{delta:,}"
    return "0"


class OmniViralCache:
    """Thread-safe local SQLite incremental dedup cache and trend ledger."""

    def __init__(self, db_path: Path | str, *, must_exist: bool = False) -> None:
        self._db_path_str = str(db_path)
        self._is_memory = self._db_path_str == ":memory:" or self._db_path_str.startswith("file::memory:")
        self._db_path: Path | None = None if self._is_memory else Path(self._db_path_str)
        self._db_name = ":memory:" if self._is_memory else redact_sensitive(Path(self._db_path_str).name)

        if self._db_path is not None and self._db_path.is_dir():
            raise ValueError(f"SQLite cache path is a directory, not a file: {self._db_name}")

        if must_exist and self._db_path is not None and not self._db_path.is_file():
            raise FileNotFoundError(f"SQLite cache database does not exist: {self._db_name}")

        if self._db_path is not None and not must_exist:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._closed = False
        if must_exist and self._db_path is not None:
            ro_uri = f"{self._db_path.resolve().as_uri()}?mode=ro"
            self._conn = sqlite3.connect(ro_uri, uri=True, check_same_thread=False)
        else:
            self._conn = sqlite3.connect(self._db_path_str, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

        try:
            self._init_pragmas_and_schema(allow_create=not must_exist)
        except Exception:
            self.close()
            raise

    @property
    def db_name(self) -> str:
        """Return ONLY the filename (never a full local path) for safe serialization."""
        return self._db_name

    @property
    def db_path(self) -> Path | None:
        return self._db_path

    def _init_pragmas_and_schema(self, *, allow_create: bool) -> None:
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            if allow_create:
                if not self._is_memory:
                    self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=NORMAL")

            cur_ver = int(self._conn.execute("PRAGMA user_version").fetchone()[0])
            if cur_ver < 0 or cur_ver > CACHE_SCHEMA_VERSION:
                raise ValueError(
                    f"Unsupported cache DB schema user_version={cur_ver} "
                    f"(this OmniViral Radar build supports 0..{CACHE_SCHEMA_VERSION})."
                )
            if not allow_create:
                tables = {
                    row[0]
                    for row in self._conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if cur_ver != CACHE_SCHEMA_VERSION or not {
                    "sweep_runs",
                    "seen_items",
                    "item_snapshots",
                }.issubset(tables):
                    raise ValueError(
                        f"Database {self._db_name} is not a valid OmniViral Radar v{CACHE_SCHEMA_VERSION} cache."
                    )
                return

            with self._conn:
                for stmt in _SCHEMA_SQL:
                    self._conn.execute(stmt)
                if cur_ver < CACHE_SCHEMA_VERSION:
                    self._conn.execute(f"PRAGMA user_version = {int(CACHE_SCHEMA_VERSION)}")

    def __enter__(self) -> OmniViralCache:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self._conn.close()
                except Exception:
                    pass

    def get_pragmas(self) -> dict[str, Any]:
        """Inspect active SQLite PRAGMAs (useful for diagnostics and tests)."""
        with self._lock:
            jm = str(self._conn.execute("PRAGMA journal_mode").fetchone()[0])
            sync = int(self._conn.execute("PRAGMA synchronous").fetchone()[0])
            bt = int(self._conn.execute("PRAGMA busy_timeout").fetchone()[0])
            fk = int(self._conn.execute("PRAGMA foreign_keys").fetchone()[0])
            uv = int(self._conn.execute("PRAGMA user_version").fetchone()[0])
            return {
                "journal_mode": jm.lower(),
                "synchronous": sync,
                "busy_timeout": bt,
                "foreign_keys": fk,
                "user_version": uv,
            }

    def get_fresh_transcript(
        self,
        platform: str,
        url_or_id: str,
        *,
        ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
        refresh: bool = False,
        now_utc: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Read-only locked cache lookup for a fresh non-empty spoken transcript."""
        if refresh:
            return None
        cid = canonical_item_id(platform, url_or_id)
        if not cid:
            return None
        with self._lock:
            row = self._conn.execute(
                """
                SELECT canonical_id, opening_transcript, core_skeleton, full_transcript,
                       hook_type, hook_mechanism, transcript_cached_at, last_run_id
                FROM seen_items
                WHERE canonical_id = ?
                """,
                (cid,),
            ).fetchone()
        if row is None:
            return None
        opening = str(row["opening_transcript"] or "").strip()
        if not opening:
            return None
        if not _is_fresh(row["transcript_cached_at"], ttl_hours, now_utc=now_utc):
            return None
        return {
            "canonical_id": str(row["canonical_id"]),
            "opening_transcript": opening,
            "core_skeleton": str(row["core_skeleton"] or ""),
            "full_transcript": str(row["full_transcript"] or ""),
            "hook_type": str(row["hook_type"] or ""),
            "hook_mechanism": str(row["hook_mechanism"] or ""),
            "transcript_cached_at": str(row["transcript_cached_at"] or ""),
            "last_run_id": str(row["last_run_id"] or "cache-hit"),
        }

    def get_fresh_comments(
        self,
        platform: str,
        url_or_id: str,
        *,
        ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
        refresh: bool = False,
        now_utc: datetime | None = None,
    ) -> list[dict[str, Any]] | None:
        """Read-only locked cache lookup for fresh normalized comments."""
        if refresh:
            return None
        cid = canonical_item_id(platform, url_or_id)
        if not cid:
            return None
        with self._lock:
            row = self._conn.execute(
                """
                SELECT cached_comments_json, comments_cached_at
                FROM seen_items
                WHERE canonical_id = ?
                """,
                (cid,),
            ).fetchone()
        if row is None:
            return None
        raw_json = str(row["cached_comments_json"] or "").strip()
        if not raw_json or not _is_fresh(row["comments_cached_at"], ttl_hours, now_utc=now_utc):
            return None
        try:
            parsed = json.loads(raw_json)
        except (ValueError, TypeError):
            return None
        if not isinstance(parsed, list) or not parsed:
            return None
        valid = [c for c in parsed if isinstance(c, dict)]
        return valid if valid else None

    def commit_sweep(
        self,
        *,
        topic: str,
        mode: str,
        started_at: str,
        finished_at: str,
        viral_hooks: list[dict[str, Any]],
        pain_points: list[dict[str, Any]],
        ledger: list[dict[str, Any]],
        total_cost_usd: float | None,
        total_cost_display: str,
        balance_before: str,
        balance_after: str,
        pro_enabled: bool = False,
        cost_anomaly: bool = False,
        is_demo: bool = False,
        ttl_hours: float = DEFAULT_CACHE_TTL_HOURS,
        refresh_cache: bool = False,
        comments_by_source: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Atomically annotate collected hooks/pains with dedup status & deltas and commit to SQLite."""
        if (
            not isinstance(ttl_hours, (int, float))
            or isinstance(ttl_hours, bool)
            or not math.isfinite(ttl_hours)
            or ttl_hours < 0.0
        ):
            raise ValueError("ttl_hours must be a non-negative finite number.")
        ttl_hours_f = float(ttl_hours)

        clean_topic = redact_sensitive(str(topic or "").strip()).strip()
        clean_mode = str(mode or "viral").strip().lower()
        clean_started = str(started_at or _utc_now_iso())
        clean_finished = str(finished_at or _utc_now_iso())
        comments_map = comments_by_source or {}

        cache_hits = sum(
            1
            for entry in ledger
            if isinstance(entry, dict)
            and (entry.get("status") == "CACHE_HIT" or entry.get("cache_hit") is True)
        )
        total_calls = len(ledger)
        live_calls = max(0, total_calls - cache_hits)

        with self._lock:
            with self._conn:
                # Determine 1-based run_number for this topic
                prev_runs_row = self._conn.execute(
                    "SELECT COUNT(*) AS cnt FROM sweep_runs WHERE LOWER(topic) = LOWER(?)",
                    (clean_topic,),
                ).fetchone()
                run_number = int(prev_runs_row["cnt"]) + 1

                # Collect all canonical IDs involved in this sweep
                all_cids: set[str] = set()
                hook_cids: list[str] = []
                for h in viral_hooks:
                    plat = str(h.get("platform") or "web")
                    cid = str(h.get("canonical_id") or "") or canonical_item_id(plat, str(h.get("url") or ""))
                    hook_cids.append(cid)
                    if cid:
                        all_cids.add(cid)

                pain_cids: list[str] = []
                for p in pain_points:
                    cid = str(p.get("canonical_id") or "") or canonical_item_id("reddit", str(p.get("url") or ""))
                    pain_cids.append(cid)
                    if cid:
                        all_cids.add(cid)

                for c_cid in comments_map:
                    if c_cid:
                        all_cids.add(c_cid)

                existing_rows: dict[str, dict[str, Any]] = {}
                if all_cids:
                    ordered_cids = sorted(all_cids)
                    placeholders = ",".join("?" for _ in ordered_cids)
                    rows = self._conn.execute(
                        f"SELECT * FROM seen_items WHERE canonical_id IN ({placeholders})",
                        ordered_cids,
                    ).fetchall()
                    for r in rows:
                        existing_rows[str(r["canonical_id"])] = dict(r)

                new_items = 0
                updated_items = 0
                cached_items = 0
                seen_item_upserts: dict[str, dict[str, Any]] = {}
                snapshot_inserts: list[dict[str, Any]] = []
                handled_in_run: dict[str, dict[str, Any]] = {}

                # 1. Process viral_hooks
                for h, cid in zip(viral_hooks, hook_cids):
                    views = max(0, safe_int(h.get("views", 0)))
                    likes = max(0, safe_int(h.get("likes", 0)))
                    dur = max(0, safe_int(h.get("duration_sec", 0)))
                    is_hit = bool(h.get("cache_hit", False))

                    if not cid:
                        h["canonical_id"] = ""
                        h["dedup_status"] = "new"
                        h["seen_count"] = 1
                        h["cache_hit"] = is_hit
                        h["views_delta"] = 0
                        h["likes_delta"] = 0
                        new_items += 1
                        continue

                    # Duplicate canonical_id in the same sweep: preserve first occurrence's seen_count/status without double-counting or reverting
                    if cid in handled_in_run:
                        prior_in_run = handled_in_run[cid]
                        h["canonical_id"] = cid
                        h["dedup_status"] = prior_in_run["dedup_status"]
                        h["seen_count"] = prior_in_run["seen_count"]
                        h["cache_hit"] = is_hit or bool(prior_in_run["cache_hit"])
                        h["views_delta"] = prior_in_run["views_delta"]
                        h["likes_delta"] = prior_in_run["likes_delta"]
                        continue

                    prev = existing_rows.get(cid)
                    if prev is None:
                        dedup_status = "new"
                        seen_count = 1
                        views_delta = 0
                        likes_delta = 0
                        new_items += 1
                    else:
                        base_seen = max(1, safe_int(prev.get("seen_count", 1)))
                        seen_count = base_seen + 1
                        prev_views = safe_int(prev.get("views", 0))
                        prev_likes = safe_int(prev.get("likes", 0))
                        # Cross-mode baseline: a video previously indexed only as /hunt comment_source (0 views/likes) starts clean at 0 delta
                        if prev.get("item_kind") == "comment_source" and prev_views == 0 and prev_likes == 0:
                            views_delta = 0
                            likes_delta = 0
                        else:
                            views_delta = views - prev_views
                            likes_delta = likes - prev_likes
                        if views_delta != 0 or likes_delta != 0 or refresh_cache:
                            dedup_status = "updated"
                            updated_items += 1
                        else:
                            dedup_status = "cached"
                            cached_items += 1

                    handled_in_run[cid] = {
                        "dedup_status": dedup_status,
                        "seen_count": seen_count,
                        "cache_hit": is_hit,
                        "views_delta": views_delta,
                        "likes_delta": likes_delta,
                        "score_delta": 0,
                        "comments_delta": 0,
                    }
                    h["canonical_id"] = cid
                    h["dedup_status"] = dedup_status
                    h["seen_count"] = seen_count
                    h["cache_hit"] = is_hit
                    h["views_delta"] = views_delta
                    h["likes_delta"] = likes_delta

                    opening_txt = redact_sensitive(str(h.get("opening_transcript") or ""))
                    if opening_txt:
                        if is_hit and prev is not None and prev.get("transcript_cached_at") and not refresh_cache:
                            tr_cached_at: str | None = str(prev["transcript_cached_at"])
                        else:
                            tr_cached_at = clean_finished
                    else:
                        tr_cached_at = str(prev["transcript_cached_at"]) if prev and prev.get("transcript_cached_at") else None

                    cached_comments_json = str(prev.get("cached_comments_json") or "") if prev else ""
                    comments_cached_at = prev.get("comments_cached_at") if prev else None
                    if cid in comments_map:
                        c_info = comments_map[cid]
                        c_list = c_info.get("comments") or []
                        if c_list:
                            cached_comments_json = redact_sensitive(json.dumps(c_list, ensure_ascii=False))
                            if c_info.get("from_cache") and prev and prev.get("comments_cached_at") and not refresh_cache:
                                comments_cached_at = prev["comments_cached_at"]
                            else:
                                comments_cached_at = clean_finished

                    seen_item_upserts[cid] = {
                        "canonical_id": cid,
                        "platform": redact_sensitive(str(h.get("platform") or "Video")),
                        "item_kind": "hook",
                        "url": sanitize_url(h.get("url")),
                        "title": redact_sensitive(str(h.get("title") or "")),
                        "author_or_sub": redact_sensitive(str(h.get("author") or "")),
                        "duration_sec": dur,
                        "opening_transcript": opening_txt,
                        "core_skeleton": redact_sensitive(str(h.get("core_skeleton") or "")),
                        "full_transcript": redact_sensitive(str(h.get("full_transcript") or "")),
                        "hook_type": redact_sensitive(str(h.get("hook_type") or "")),
                        "hook_mechanism": redact_sensitive(str(h.get("hook_mechanism") or "")),
                        "pain_category": str(prev.get("pain_category") or "") if prev else "",
                        "excerpt": str(prev.get("excerpt") or "") if prev else "",
                        "cached_comments_json": cached_comments_json,
                        "transcript_cached_at": tr_cached_at,
                        "comments_cached_at": comments_cached_at,
                        "last_run_id": redact_sensitive(str(h.get("run_id") or "")),
                        "views": views,
                        "likes": likes,
                        "comments": safe_int(prev.get("comments", 0)) if prev else 0,
                        "score": safe_int(prev.get("score", 0)) if prev else 0,
                        "first_seen_at": str(prev["first_seen_at"]) if prev else clean_finished,
                        "last_seen_at": clean_finished,
                        "seen_count": seen_count,
                    }
                    snapshot_inserts.append(
                        {
                            "canonical_id": cid,
                            "captured_at": clean_finished,
                            "dedup_status": dedup_status,
                            "seen_count_at_run": seen_count,
                            "views": views,
                            "likes": likes,
                            "comments": 0,
                            "score": 0,
                            "views_delta": views_delta,
                            "likes_delta": likes_delta,
                            "comments_delta": 0,
                            "score_delta": 0,
                            "cache_hit": 1 if is_hit else 0,
                        }
                    )

                # 2. Process pain_points
                for p, cid in zip(pain_points, pain_cids):
                    score = max(0, safe_int(p.get("score", 0)))
                    comments_cnt = max(0, safe_int(p.get("comments", 0)))
                    is_hit = bool(p.get("cache_hit", False))
                    if cid and cid in comments_map and comments_map[cid].get("from_cache"):
                        is_hit = True

                    if not cid:
                        p["canonical_id"] = ""
                        p["dedup_status"] = "new"
                        p["seen_count"] = 1
                        p["cache_hit"] = is_hit
                        p["score_delta"] = 0
                        p["comments_delta"] = 0
                        new_items += 1
                        continue

                    if cid in handled_in_run:
                        prior_in_run = handled_in_run[cid]
                        p["canonical_id"] = cid
                        p["dedup_status"] = prior_in_run["dedup_status"]
                        p["seen_count"] = prior_in_run["seen_count"]
                        p["cache_hit"] = is_hit or bool(prior_in_run["cache_hit"])
                        p["score_delta"] = prior_in_run["score_delta"]
                        p["comments_delta"] = prior_in_run["comments_delta"]
                        continue

                    prev = existing_rows.get(cid)
                    if prev is None:
                        dedup_status = "new"
                        seen_count = 1
                        score_delta = 0
                        comments_delta = 0
                        new_items += 1
                    else:
                        prev_score = safe_int(prev.get("score", 0))
                        prev_comments = safe_int(prev.get("comments", 0))
                        score_delta = score - prev_score
                        comments_delta = comments_cnt - prev_comments
                        base_seen = max(1, safe_int(prev.get("seen_count", 1)))
                        seen_count = base_seen + 1
                        if score_delta != 0 or comments_delta != 0 or refresh_cache:
                            dedup_status = "updated"
                            updated_items += 1
                        else:
                            dedup_status = "cached"
                            cached_items += 1

                    handled_in_run[cid] = {
                        "dedup_status": dedup_status,
                        "seen_count": seen_count,
                        "cache_hit": is_hit,
                        "views_delta": 0,
                        "likes_delta": 0,
                        "score_delta": score_delta,
                        "comments_delta": comments_delta,
                    }
                    p["canonical_id"] = cid
                    p["dedup_status"] = dedup_status
                    p["seen_count"] = seen_count
                    p["cache_hit"] = is_hit
                    p["score_delta"] = score_delta
                    p["comments_delta"] = comments_delta

                    cached_comments_json = str(prev.get("cached_comments_json") or "") if prev else ""
                    comments_cached_at = prev.get("comments_cached_at") if prev else None
                    if cid in comments_map:
                        c_info = comments_map[cid]
                        c_list = c_info.get("comments") or []
                        if c_list:
                            cached_comments_json = redact_sensitive(json.dumps(c_list, ensure_ascii=False))
                            if c_info.get("from_cache") and prev and prev.get("comments_cached_at") and not refresh_cache:
                                comments_cached_at = prev["comments_cached_at"]
                            else:
                                comments_cached_at = clean_finished

                    seen_item_upserts[cid] = {
                        "canonical_id": cid,
                        "platform": "Reddit",
                        "item_kind": "pain",
                        "url": sanitize_url(p.get("url")),
                        "title": redact_sensitive(str(p.get("title") or "")),
                        "author_or_sub": redact_sensitive(str(p.get("subreddit") or "r/AI")),
                        "duration_sec": 0,
                        "opening_transcript": str(prev.get("opening_transcript") or "") if prev else "",
                        "core_skeleton": str(prev.get("core_skeleton") or "") if prev else "",
                        "full_transcript": str(prev.get("full_transcript") or "") if prev else "",
                        "hook_type": str(prev.get("hook_type") or "") if prev else "",
                        "hook_mechanism": str(prev.get("hook_mechanism") or "") if prev else "",
                        "pain_category": redact_sensitive(str(p.get("pain_category") or "")),
                        "excerpt": redact_sensitive(str(p.get("excerpt") or "")),
                        "cached_comments_json": cached_comments_json,
                        "transcript_cached_at": prev.get("transcript_cached_at") if prev else None,
                        "comments_cached_at": comments_cached_at,
                        "last_run_id": redact_sensitive(str(p.get("run_id") or "")),
                        "views": safe_int(prev.get("views", 0)) if prev else 0,
                        "likes": safe_int(prev.get("likes", 0)) if prev else 0,
                        "comments": comments_cnt,
                        "score": score,
                        "first_seen_at": str(prev["first_seen_at"]) if prev else clean_finished,
                        "last_seen_at": clean_finished,
                        "seen_count": seen_count,
                    }
                    snapshot_inserts.append(
                        {
                            "canonical_id": cid,
                            "captured_at": clean_finished,
                            "dedup_status": dedup_status,
                            "seen_count_at_run": seen_count,
                            "views": 0,
                            "likes": 0,
                            "comments": comments_cnt,
                            "score": score,
                            "views_delta": 0,
                            "likes_delta": 0,
                            "comments_delta": comments_delta,
                            "score_delta": score_delta,
                            "cache_hit": 1 if is_hit else 0,
                        }
                    )

                # 3. Persist comment-only sources (e.g., YouTube/TikTok videos in /hunt)
                for cid, c_info in comments_map.items():
                    if not cid or cid in seen_item_upserts:
                        continue
                    c_list = c_info.get("comments") or []
                    if not c_list:
                        continue
                    prev = existing_rows.get(cid)
                    comments_json = redact_sensitive(json.dumps(c_list, ensure_ascii=False))
                    if c_info.get("from_cache") and prev and prev.get("comments_cached_at") and not refresh_cache:
                        c_cached_at = prev["comments_cached_at"]
                    else:
                        c_cached_at = clean_finished
                    seen_item_upserts[cid] = {
                        "canonical_id": cid,
                        "platform": redact_sensitive(str(c_info.get("platform") or (prev["platform"] if prev else "Video"))),
                        "item_kind": str(prev["item_kind"]) if prev else "comment_source",
                        "url": sanitize_url(c_info.get("url") or (prev["url"] if prev else "#")),
                        "title": redact_sensitive(str(c_info.get("title") or (prev["title"] if prev else ""))),
                        "author_or_sub": str(prev.get("author_or_sub") or "") if prev else "",
                        "duration_sec": safe_int(prev.get("duration_sec", 0)) if prev else 0,
                        "opening_transcript": str(prev.get("opening_transcript") or "") if prev else "",
                        "core_skeleton": str(prev.get("core_skeleton") or "") if prev else "",
                        "full_transcript": str(prev.get("full_transcript") or "") if prev else "",
                        "hook_type": str(prev.get("hook_type") or "") if prev else "",
                        "hook_mechanism": str(prev.get("hook_mechanism") or "") if prev else "",
                        "pain_category": str(prev.get("pain_category") or "") if prev else "",
                        "excerpt": str(prev.get("excerpt") or "") if prev else "",
                        "cached_comments_json": comments_json,
                        "transcript_cached_at": prev.get("transcript_cached_at") if prev else None,
                        "comments_cached_at": c_cached_at,
                        "last_run_id": redact_sensitive(str(c_info.get("run_id") or (prev["last_run_id"] if prev else ""))),
                        "views": safe_int(prev.get("views", 0)) if prev else 0,
                        "likes": safe_int(prev.get("likes", 0)) if prev else 0,
                        "comments": len(c_list),
                        "score": safe_int(prev.get("score", 0)) if prev else 0,
                        "first_seen_at": str(prev["first_seen_at"]) if prev else clean_finished,
                        "last_seen_at": clean_finished,
                        "seen_count": (safe_int(prev.get("seen_count", 1)) + 1) if prev else 1,
                    }

                # 4. Insert sweep_runs row
                run_uid = uuid.uuid4().hex
                cur = self._conn.execute(
                    """
                    INSERT INTO sweep_runs (
                        run_uid, topic, mode, started_at, finished_at,
                        total_calls, live_calls, cache_hits,
                        new_items, cached_items, updated_items,
                        total_cost_usd, total_cost_display,
                        balance_before, balance_after,
                        pro_enabled, cost_anomaly, is_demo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_uid,
                        clean_topic,
                        clean_mode,
                        clean_started,
                        clean_finished,
                        total_calls,
                        live_calls,
                        cache_hits,
                        new_items,
                        cached_items,
                        updated_items,
                        float(total_cost_usd) if (total_cost_usd is not None and math.isfinite(total_cost_usd)) else None,
                        redact_sensitive(total_cost_display),
                        redact_sensitive(balance_before),
                        redact_sensitive(balance_after),
                        1 if pro_enabled else 0,
                        1 if cost_anomaly else 0,
                        1 if is_demo else 0,
                    ),
                )
                sweep_run_id = int(cur.lastrowid)

                # 5. Upsert seen_items
                for item in seen_item_upserts.values():
                    self._conn.execute(
                        """
                        INSERT INTO seen_items (
                            canonical_id, platform, item_kind, url, title, author_or_sub,
                            duration_sec, opening_transcript, core_skeleton, full_transcript,
                            hook_type, hook_mechanism, pain_category, excerpt,
                            cached_comments_json, transcript_cached_at, comments_cached_at,
                            last_run_id, views, likes, comments, score,
                            first_seen_at, last_seen_at, seen_count
                        ) VALUES (
                            :canonical_id, :platform, :item_kind, :url, :title, :author_or_sub,
                            :duration_sec, :opening_transcript, :core_skeleton, :full_transcript,
                            :hook_type, :hook_mechanism, :pain_category, :excerpt,
                            :cached_comments_json, :transcript_cached_at, :comments_cached_at,
                            :last_run_id, :views, :likes, :comments, :score,
                            :first_seen_at, :last_seen_at, :seen_count
                        )
                        ON CONFLICT(canonical_id) DO UPDATE SET
                            platform = excluded.platform,
                            item_kind = excluded.item_kind,
                            url = excluded.url,
                            title = CASE WHEN excluded.title != '' THEN excluded.title ELSE seen_items.title END,
                            author_or_sub = CASE WHEN excluded.author_or_sub != '' THEN excluded.author_or_sub ELSE seen_items.author_or_sub END,
                            duration_sec = CASE WHEN excluded.duration_sec > 0 THEN excluded.duration_sec ELSE seen_items.duration_sec END,
                            opening_transcript = CASE WHEN excluded.opening_transcript != '' THEN excluded.opening_transcript ELSE seen_items.opening_transcript END,
                            core_skeleton = CASE WHEN excluded.core_skeleton != '' THEN excluded.core_skeleton ELSE seen_items.core_skeleton END,
                            full_transcript = CASE WHEN excluded.full_transcript != '' THEN excluded.full_transcript ELSE seen_items.full_transcript END,
                            hook_type = CASE WHEN excluded.hook_type != '' THEN excluded.hook_type ELSE seen_items.hook_type END,
                            hook_mechanism = CASE WHEN excluded.hook_mechanism != '' THEN excluded.hook_mechanism ELSE seen_items.hook_mechanism END,
                            pain_category = CASE WHEN excluded.pain_category != '' THEN excluded.pain_category ELSE seen_items.pain_category END,
                            excerpt = CASE WHEN excluded.excerpt != '' THEN excluded.excerpt ELSE seen_items.excerpt END,
                            cached_comments_json = CASE WHEN excluded.cached_comments_json != '' THEN excluded.cached_comments_json ELSE seen_items.cached_comments_json END,
                            transcript_cached_at = COALESCE(excluded.transcript_cached_at, seen_items.transcript_cached_at),
                            comments_cached_at = COALESCE(excluded.comments_cached_at, seen_items.comments_cached_at),
                            last_run_id = CASE WHEN excluded.last_run_id != '' THEN excluded.last_run_id ELSE seen_items.last_run_id END,
                            views = excluded.views,
                            likes = excluded.likes,
                            comments = excluded.comments,
                            score = excluded.score,
                            last_seen_at = excluded.last_seen_at,
                            seen_count = excluded.seen_count
                        """,
                        item,
                    )

                # 6. Insert item_snapshots
                for snap in snapshot_inserts:
                    self._conn.execute(
                        """
                        INSERT INTO item_snapshots (
                            sweep_run_id, canonical_id, captured_at, dedup_status, seen_count_at_run,
                            views, likes, comments, score,
                            views_delta, likes_delta, comments_delta, score_delta, cache_hit
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sweep_run_id,
                            snap["canonical_id"],
                            snap["captured_at"],
                            snap["dedup_status"],
                            snap["seen_count_at_run"],
                            snap["views"],
                            snap["likes"],
                            snap["comments"],
                            snap["score"],
                            snap["views_delta"],
                            snap["likes_delta"],
                            snap["comments_delta"],
                            snap["score_delta"],
                            snap["cache_hit"],
                        ),
                    )

        return {
            "enabled": True,
            "db_name": self._db_name,
            "ttl_hours": ttl_hours_f,
            "cache_hits": cache_hits,
            "live_calls": live_calls,
            "api_calls_saved": cache_hits,
            "new_items": new_items,
            "cached_items": cached_items,
            "updated_items": updated_items,
            "run_number": run_number,
        }

    def query_history(
        self,
        *,
        topic: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Query sweep run history and item-level engagement deltas cleanly with parameterized SQL."""
        bounded_limit = max(1, min(int(limit), 500))
        topic_clean = redact_sensitive(str(topic or "").strip()).strip()

        with self._lock:
            if topic_clean:
                run_rows = self._conn.execute(
                    """
                    SELECT *
                    FROM sweep_runs
                    WHERE LOWER(topic) = LOWER(?)
                    ORDER BY finished_at DESC, id DESC
                    LIMIT ?
                    """,
                    (topic_clean, bounded_limit),
                ).fetchall()
            else:
                run_rows = self._conn.execute(
                    """
                    SELECT *
                    FROM sweep_runs
                    ORDER BY finished_at DESC, id DESC
                    LIMIT ?
                    """,
                    (bounded_limit,),
                ).fetchall()

            runs: list[dict[str, Any]] = []
            run_ids: list[int] = []
            for r in run_rows:
                rid = int(r["id"])
                run_ids.append(rid)
                runs.append(
                    {
                        "id": rid,
                        "run_uid": str(r["run_uid"]),
                        "topic": str(r["topic"]),
                        "mode": str(r["mode"]),
                        "started_at": str(r["started_at"]),
                        "finished_at": str(r["finished_at"]),
                        "total_calls": int(r["total_calls"]),
                        "live_calls": int(r["live_calls"]),
                        "cache_hits": int(r["cache_hits"]),
                        "new_items": int(r["new_items"]),
                        "cached_items": int(r["cached_items"]),
                        "updated_items": int(r["updated_items"]),
                        "total_cost_usd": r["total_cost_usd"],
                        "total_cost_display": str(r["total_cost_display"]),
                        "balance_before": str(r["balance_before"]),
                        "balance_after": str(r["balance_after"]),
                        "pro_enabled": bool(r["pro_enabled"]),
                        "cost_anomaly": bool(r["cost_anomaly"]),
                        "is_demo": bool(r["is_demo"]),
                    }
                )

            item_deltas: list[dict[str, Any]] = []
            if run_ids:
                placeholders = ",".join("?" for _ in run_ids)
                snap_rows = self._conn.execute(
                    f"""
                    SELECT
                        s.sweep_run_id AS run_id,
                        r.topic AS topic,
                        r.mode AS mode,
                        s.captured_at AS captured_at,
                        s.canonical_id AS canonical_id,
                        i.platform AS platform,
                        i.item_kind AS item_kind,
                        i.title AS title,
                        i.url AS url,
                        s.dedup_status AS dedup_status,
                        s.seen_count_at_run AS seen_count,
                        s.views AS views,
                        s.views_delta AS views_delta,
                        s.likes AS likes,
                        s.likes_delta AS likes_delta,
                        s.score AS score,
                        s.score_delta AS score_delta,
                        s.comments AS comments,
                        s.comments_delta AS comments_delta,
                        s.cache_hit AS cache_hit
                    FROM item_snapshots s
                    JOIN seen_items i ON s.canonical_id = i.canonical_id
                    JOIN sweep_runs r ON s.sweep_run_id = r.id
                    WHERE s.sweep_run_id IN ({placeholders})
                    ORDER BY r.id DESC, s.id ASC
                    """,
                    run_ids,
                ).fetchall()
                for row in snap_rows:
                    item_deltas.append(
                        {
                            "run_id": int(row["run_id"]),
                            "topic": str(row["topic"]),
                            "mode": str(row["mode"]),
                            "captured_at": str(row["captured_at"]),
                            "canonical_id": str(row["canonical_id"]),
                            "platform": str(row["platform"]),
                            "item_kind": str(row["item_kind"]),
                            "title": str(row["title"]),
                            "url": sanitize_url(row["url"]),
                            "dedup_status": str(row["dedup_status"]),
                            "seen_count": int(row["seen_count"]),
                            "views": int(row["views"]),
                            "views_delta": int(row["views_delta"]),
                            "likes": int(row["likes"]),
                            "likes_delta": int(row["likes_delta"]),
                            "score": int(row["score"]),
                            "score_delta": int(row["score_delta"]),
                            "comments": int(row["comments"]),
                            "comments_delta": int(row["comments_delta"]),
                            "cache_hit": bool(row["cache_hit"]),
                        }
                    )

        total_api_calls_saved = sum(r["cache_hits"] for r in runs)
        total_live_calls = sum(r["live_calls"] for r in runs)
        total_new = sum(r["new_items"] for r in runs)
        total_updated = sum(r["updated_items"] for r in runs)
        total_cached = sum(r["cached_items"] for r in runs)
        cost_anomalies = sum(1 for r in runs if r["cost_anomaly"])

        known_costs = [float(r["total_cost_usd"]) for r in runs if r["total_cost_usd"] is not None]
        has_unknown_cost = any(
            r["total_cost_usd"] is None or "UNKNOWN" in str(r["total_cost_display"]).upper()
            for r in runs
        )
        if has_unknown_cost:
            cumulative_cost_usd: float | None = sum(known_costs) if known_costs else None
            cumulative_cost_display = (
                f"{format_cost_usd(cumulative_cost_usd)}+ (UNKNOWN)"
                if cumulative_cost_usd is not None
                else "UNKNOWN"
            )
        else:
            cumulative_cost_usd = sum(known_costs) if known_costs else 0.0
            cumulative_cost_display = format_cost_usd(cumulative_cost_usd)

        return {
            "db_name": self._db_name,
            "topic_filter": redact_sensitive(topic_clean),
            "total_runs": len(runs),
            "total_api_calls_saved": total_api_calls_saved,
            "total_live_calls": total_live_calls,
            "total_new_items": total_new,
            "total_updated_items": total_updated,
            "total_cached_items": total_cached,
            "cumulative_cost_usd": cumulative_cost_usd,
            "cumulative_cost_display": cumulative_cost_display,
            "cost_anomalies": cost_anomalies,
            "runs": runs,
            "item_deltas": item_deltas,
        }


def export_history_json(history: dict[str, Any], out_path: Path | str) -> Path:
    """Write structured history trend report as UTF-8 JSON (strictly redacted)."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    safe_history = _redact_obj(history)
    target.write_text(json.dumps(safe_history, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def export_history_csv(history: dict[str, Any], out_path: Path | str) -> Path:
    """Write item engagement deltas as UTF-8 CSV with formula-injection neutralization on text cells."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "run_id",
        "topic",
        "mode",
        "captured_at",
        "canonical_id",
        "platform",
        "item_kind",
        "title",
        "url",
        "dedup_status",
        "seen_count",
        "views",
        "views_delta",
        "likes",
        "likes_delta",
        "score",
        "score_delta",
        "comments",
        "comments_delta",
        "cache_hit",
    ]
    numeric_cols = {
        "run_id",
        "seen_count",
        "views",
        "views_delta",
        "likes",
        "likes_delta",
        "score",
        "score_delta",
        "comments",
        "comments_delta",
    }
    with target.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in history.get("item_deltas", []):
            safe_row: dict[str, Any] = {}
            for col in fieldnames:
                val = row.get(col)
                if col in numeric_cols:
                    safe_row[col] = int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else 0
                else:
                    safe_row[col] = neutralize_csv_cell(val)
            writer.writerow(safe_row)
    return target


def export_history_markdown(history: dict[str, Any], out_path: Path | str) -> Path:
    """Write human-readable Markdown trend & cache savings summary."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    db_name = _md_escape_cell(history.get("db_name") or "omniviral_cache.sqlite")
    topic_filter = _md_escape_cell(history.get("topic_filter") or "ALL TOPICS")
    lines: list[str] = [
        "# OmniViral Radar · SQLite Trend & Cache Audit",
        "",
        f"- **Cache DB**: `{db_name}`",
        f"- **Topic Filter**: `{topic_filter}`",
        f"- **Sweep Runs**: `{history.get('total_runs', 0)}`",
        f"- **API Calls Saved (CACHE_HIT)**: `{history.get('total_api_calls_saved', 0)}` (Live calls: `{history.get('total_live_calls', 0)}`)",
        f"- **Item Breakdown**: `{history.get('total_new_items', 0)}` NEW · `{history.get('total_updated_items', 0)}` UPDATED · `{history.get('total_cached_items', 0)}` CACHED",
        f"- **Cumulative Spend Audit**: `{_md_escape_cell(history.get('cumulative_cost_display', '$0.0000'))}` (Anomalies: `{history.get('cost_anomalies', 0)}`)",
        "",
        "## Sweep Runs",
        "",
        "| Run # | Finished (UTC) | Topic | Mode | Live Calls | Cache Hits | New / Updated / Cached | Spend |",
        "| ---: | :--- | :--- | :--- | ---: | ---: | :--- | :--- |",
    ]

    runs = history.get("runs") or []
    if runs:
        for r in runs:
            lines.append(
                f"| #{r['id']} | {_md_escape_cell(r['finished_at'])} | {_md_escape_cell(r['topic'])} | "
                f"`/{_md_escape_cell(r['mode'])}` | {r['live_calls']} | {r['cache_hits']} | "
                f"{r['new_items']} / {r['updated_items']} / {r['cached_items']} | "
                f"`{_md_escape_cell(r['total_cost_display'])}` |"
            )
    else:
        lines.append("| — | — | No runs recorded | — | 0 | 0 | 0 / 0 / 0 | `$0.0000` |")

    lines.extend(
        [
            "",
            "## Item Engagement Deltas",
            "",
            "| Run # | Platform | Status | Seen | Title | Views (Δ) | Score (Δ) | Cache |",
            "| ---: | :--- | :--- | ---: | :--- | :--- | :--- | :--- |",
        ]
    )

    deltas = history.get("item_deltas") or []
    if deltas:
        for d in deltas:
            views_cell = (
                f"{d['views']:,} ({_format_delta_str(d['views_delta'])})"
                if d["item_kind"] == "hook"
                else "—"
            )
            score_cell = (
                f"{d['score']:,} ({_format_delta_str(d['score_delta'])})"
                if d["item_kind"] == "pain"
                else "—"
            )
            hit_cell = "CACHE_HIT" if d["cache_hit"] else "LIVE"
            lines.append(
                f"| #{d['run_id']} | {_md_escape_cell(d['platform'])} | `{_md_escape_cell(d['dedup_status'].upper())}` | "
                f"{d['seen_count']}× | {_md_escape_cell(d['title'], max_len=90)} | {views_cell} | {score_cell} | `{hit_cell}` |"
            )
    else:
        lines.append("| — | — | — | — | No item snapshots recorded | — | — | — |")

    lines.append("")
    target.write_text("\n".join(lines), encoding="utf-8")
    return target
