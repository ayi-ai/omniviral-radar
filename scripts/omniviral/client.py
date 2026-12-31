"""Resilient Monid CLI client with physical pre-exec guard, timeouts, retries, circuit breaker, and real cost parsing.

100% Python stdlib — zero external dependencies.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .guard import (
    ProApprovalToken,
    ProQuote,
    ZeroCostViolationError,
    _ProExecutionLease,
    assert_zero_cost_endpoint,
    consume_pro_approval_token,
    get_pro_endpoint_catalog,
    redact_sensitive,
    release_pro_execution_lease,
    resolve_contained_path,
    sanitize_tag,
    validate_monid_argv,
)

MONID_SIGNUP_URL = "https://monid.ai?fpr=yi-c1be53"
_USD_RE = re.compile(
    r"(?<![A-Za-z0-9$.-])(?:(?P<neg1>-)\$(?!-)|\$(?P<neg2>-)?(?!-))(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)"
)
_STRICT_SINGLE_PRICE_RE = re.compile(
    r"^(?:(?P<neg1>-)\$|\$(?P<neg2>-)?|(?P<neg3>-)?)(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)"
    r"(?:\s*usd)?(?:\s*/\s*call)?$",
    re.IGNORECASE,
)
_BALANCE_RE = re.compile(r"(?<![A-Za-z0-9$.-])(?:-\$|\$-?)[0-9][0-9,]*(?:\.[0-9]+)?\s*USD", re.IGNORECASE)
_LABELED_COST_LINE_RE = re.compile(
    r"(?im)^\s*(?:unit\s*)?(?:price|cost)(?:\s*\(usd\))?\s*[:=]\s*"
    r"(?P<val>(?:-\$|\$-?|-?)[0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:usd)?(?:/call)?\s*$"
)
_STDOUT_COST_RE = re.compile(
    r"(?i)\b(?:cost|price|charged)\s*[:=]\s*"
    r"(?P<val>(?:-\$|\$-?)[0-9][0-9,]*(?:\.[0-9]+)?)"
    r"(?![0-9.]|,[0-9])"
    r"(?!\s*(?:usd\s*)?(?:[-–—~]|\bto\b)\s*(?:-\$|\$-?|\$?)[0-9])"
)


def safe_json_loads(raw: str | bytes | None) -> Any | None:
    """Parse JSON safely, returning ``None`` on empty, truncated, or invalid input."""
    if raw is None:
        return None
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8", errors="replace")
        except Exception:
            return None
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def safe_int(value: object, default: int = 0) -> int:
    """Convert heterogeneous numeric API values (int, float, '1,234', '1.2K') safely."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) else default
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return default
        mult = 1.0
        suffix = cleaned[-1].upper()
        if suffix in ("K", "M", "B") and len(cleaned) > 1:
            mult = {"K": 1_000.0, "M": 1_000_000.0, "B": 1_000_000_000.0}[suffix]
            cleaned = cleaned[:-1].strip()
        try:
            parsed = float(cleaned) * mult
            return int(parsed) if math.isfinite(parsed) else default
        except ValueError:
            return default
    return default


# Compatibility aliases
_safe_json_loads = safe_json_loads
_safe_int = safe_int


def safe_float(value: object, default: float | None = None) -> float | None:
    """Extract a finite float from numeric or USD-formatted strings (preserving leading minus sign)."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        fval = float(value)
        return fval if math.isfinite(fval) else default
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return default
        m = _USD_RE.search(cleaned)
        if m:
            sign = -1.0 if (m.group("neg1") or m.group("neg2")) else 1.0
            try:
                fval = sign * float(m.group("num").replace(",", ""))
                return fval if math.isfinite(fval) else default
            except ValueError:
                return default
        token = cleaned.replace(",", "").replace("USD", "").replace("usd", "").strip()
        try:
            fval = float(token)
            return fval if math.isfinite(fval) else default
        except ValueError:
            return default
    return default


def _parse_strict_price(value: object) -> float | None:
    """Strictly parse a single finite numeric or USD price value (rejects ranges, prose, and double signs)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        return fval if math.isfinite(fval) else None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        m = _STRICT_SINGLE_PRICE_RE.fullmatch(cleaned)
        if not m:
            return None
        sign = -1.0 if (m.group("neg1") or m.group("neg2") or m.group("neg3")) else 1.0
        try:
            fval = sign * float(m.group("num").replace(",", ""))
            return fval if math.isfinite(fval) else None
        except ValueError:
            return None
    return None


def parse_balance_usd(balance_str: str | None) -> float | None:
    """Parse a USD float from a wallet balance string such as ``'$5.00 USD'`` or ``'-$5.00 USD'``."""
    if not isinstance(balance_str, str) or not balance_str.strip() or balance_str.strip().upper() == "N/A":
        return None
    m = _USD_RE.search(balance_str)
    if not m:
        return None
    sign = -1.0 if (m.group("neg1") or m.group("neg2")) else 1.0
    try:
        fval = sign * float(m.group("num").replace(",", ""))
        return fval if math.isfinite(fval) else None
    except ValueError:
        return None


def format_cost_usd(cost: float | None) -> str:
    """Format a numeric USD cost honestly (negative values formatted as ``-$0.0500``)."""
    if cost is None or isinstance(cost, bool) or not math.isfinite(cost):
        return "UNKNOWN"
    if cost == 0.0:
        return "$0.0000"
    prefix = "-$" if cost < 0.0 else "$"
    mag = abs(cost)
    if mag < 0.0001:
        return f"{prefix}{mag:.6f}"
    return f"{prefix}{mag:.4f}"


@dataclass(frozen=True)
class PreflightResult:
    """Structured result for Step 0 ``monid whoami`` preflight checks."""

    ok: bool
    binary_found: bool
    authenticated: bool
    identity: str = ""
    message: str = ""
    guidance: str = ""


@dataclass
class MonidCallResult:
    """Normalized outcome of a single Monid CLI endpoint call."""

    provider: str
    endpoint: str
    status: str
    run_id: str = ""
    cost_usd: float | None = None
    cost_display: str = "UNKNOWN"
    meta: dict[str, Any] = field(default_factory=dict)
    payload: Any = None
    error: str = ""
    attempts: int = 1
    cost_anomaly: bool = False

    def to_ledger_entry(self) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "runId": self.run_id or "n/a",
            "endpoint": f"{self.provider} {self.endpoint}",
            "cost": self.cost_display,
            "status": self.status,
        }
        if self.cost_usd is not None:
            entry["cost_usd"] = round(self.cost_usd, 6)
        if self.error:
            entry["error"] = redact_sensitive(self.error)[:240]
        if self.cost_anomaly:
            entry["cost_anomaly"] = True
        return entry


def _default_subprocess_runner(
    cmd: Sequence[str],
    *,
    timeout: float,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(cmd),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def _extract_structured_price(data: dict[str, Any]) -> tuple[bool, float | None]:
    """Extract a strict single numeric price from known pricing fields (never parsing ranges or prose).

    Returns ``(field_found, parsed_float_or_none)``.
    """
    top_keys = ("priceUsd", "costUsd", "unitPriceUsd", "actualCostUsd", "price_usd", "cost_usd", "price", "cost")
    for key in top_keys:
        if key in data and data[key] is not None:
            if isinstance(data[key], bool):
                return True, None
            return True, _parse_strict_price(data[key])
    for container_key in ("pricing", "billing", "quote"):
        sub = data.get(container_key)
        if isinstance(sub, dict):
            for key in ("priceUsd", "costUsd", "unitPriceUsd", "totalUsd", "amount", "price", "cost"):
                if key in sub and sub[key] is not None:
                    if isinstance(sub[key], bool):
                        return True, None
                    return True, _parse_strict_price(sub[key])
    return False, None


def _extract_cost_from_meta(meta: dict[str, Any], stdout: str) -> float | None:
    """Extract real numeric USD cost from ``run.json`` metadata or explicitly labeled stdout."""
    found, parsed = _extract_structured_price(meta)
    if found and parsed is not None:
        return parsed
    if stdout:
        m = _STDOUT_COST_RE.search(stdout)
        if m:
            return _parse_strict_price(m.group("val"))
    return None


def _extract_verified_quote_cost(inspect_data: Any, stdout: str, provider: str, endpoint: str) -> float:
    """Fail-closed quote price extractor for ``monid inspect`` (rejects missing, corrupt, range, or negative prices)."""
    parsed: float | None = None
    if isinstance(inspect_data, dict):
        found, candidate = _extract_structured_price(inspect_data)
        if found:
            if candidate is None or not math.isfinite(candidate):
                raise ZeroCostViolationError(
                    f"[Pro Gate] Unparseable live price in monid inspect response for {provider}:{endpoint}."
                )
            parsed = candidate
    else:
        m = _LABELED_COST_LINE_RE.search(stdout or "")
        if m:
            parsed = _parse_strict_price(m.group("val"))

    if parsed is None or not math.isfinite(parsed):
        raise ZeroCostViolationError(
            f"[Pro Gate] Could not verify live unit price from monid inspect for {provider}:{endpoint}; "
            f"refusing paid execution (fail-closed)."
        )
    if parsed < 0.0:
        raise ZeroCostViolationError(
            f"[Pro Gate] Negative live quote price ({format_cost_usd(parsed)}) rejected for {provider}:{endpoint}."
        )
    return parsed


def _extract_status_code(meta: dict[str, Any], payload: Any) -> int | None:
    for container in (meta, payload if isinstance(payload, dict) else {}):
        for key in ("statusCode", "httpStatus", "http_status", "code"):
            val = container.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
            if isinstance(val, str) and val.isascii() and val.isdigit():
                return int(val)
    return None


def _stringify_error_field(val: Any) -> str:
    if val is None or val is False or val == "":
        return ""
    if isinstance(val, dict):
        return json.dumps(val, ensure_ascii=False)
    return str(val).strip()


def _classify_call(
    *,
    rc: int,
    exec_err: str | None,
    meta: dict[str, Any],
    payload: Any,
    stdout: str,
    stderr: str,
) -> tuple[str, str]:
    """Classify a Monid call into deterministic status categories with redacted diagnostics."""
    if exec_err == "TIMEOUT":
        return "TIMEOUT", redact_sensitive(stderr or "monid command timed out")
    if exec_err in ("MISSING_BINARY", "OS_ERROR"):
        return "ERROR", redact_sensitive(stderr or exec_err)

    meta_status = str(meta.get("status") or "").strip().upper()
    http_code = _extract_status_code(meta, payload)
    meta_err_explicit = _stringify_error_field(meta.get("error"))
    payload_err_explicit = (
        _stringify_error_field(payload.get("error")) if isinstance(payload, dict) else ""
    )

    is_explicit_failure_status = meta_status in (
        "FAILED",
        "ERROR",
        "CANCELLED",
        "RATE_LIMITED",
        "TOO_MANY_REQUESTS",
        "NOT_FOUND",
        "NOT_FOUND_404",
        "TIMEOUT",
        "TIMED_OUT",
    )

    # Fast-path genuine success BEFORE checking benign "message" keys or scanning text for error codes
    if (
        rc == 0
        and meta_status in ("COMPLETED", "SUCCEEDED", "SUCCESS")
        and http_code in (None, 200, 201)
        and not meta_err_explicit
        and not payload_err_explicit
        and not stderr.strip()
    ):
        return "COMPLETED", ""

    # Only inspect "message" as an error diagnostic when another signal already indicates an error/non-200
    should_inspect_message = (
        rc != 0
        or (http_code is not None and http_code not in (200, 201))
        or is_explicit_failure_status
        or bool(meta_err_explicit)
        or bool(payload_err_explicit)
        or bool(stderr.strip())
    )
    meta_msg = _stringify_error_field(meta.get("message")) if should_inspect_message else ""
    payload_msg = (
        _stringify_error_field(payload.get("message"))
        if (should_inspect_message and isinstance(payload, dict))
        else ""
    )
    meta_err = meta_err_explicit or meta_msg
    payload_err = payload_err_explicit or payload_msg

    # Only include stdout in diagnostic matching when rc != 0 or meta is not explicitly COMPLETED
    diag_stdout = stdout[:400] if (rc != 0 or meta_status not in ("COMPLETED", "SUCCEEDED", "SUCCESS")) else ""
    combined = " ".join(part for part in (meta_status, meta_err, payload_err, stderr, diag_stdout) if part)
    lower = combined.lower()

    # 1. Authentication failures
    if (
        http_code == 401
        or any(
            kw in lower
            for kw in (
                "no active api key",
                "invalid api key",
                "unauthorized",
                "authentication failed",
                "not authenticated",
                "missing api key",
            )
        )
    ):
        return "AUTH_ERROR", redact_sensitive(meta_err or stderr or "Monid authentication error")

    # 2. Hard quota exhaustion (trips circuit breaker)
    if any(
        kw in lower
        for kw in (
            "quota exceeded",
            "quota_exceeded",
            "daily limit",
            "hourly limit",
            "free limit reached",
            "out of quota",
            "insufficient quota",
            "200/day",
            "50/hour",
        )
    ):
        return "QUOTA_EXCEEDED", redact_sensitive(meta_err or stderr or "Monid free quota exceeded")

    # 3. Transient rate limit (eligible for bounded retry)
    if (
        http_code == 429
        or meta_status in ("RATE_LIMITED", "TOO_MANY_REQUESTS")
        or bool(re.search(r"\b(?:http\s*|status\s*|code\s*|error\s*)?429\b", lower))
        or any(kw in lower for kw in ("too many requests", "rate limit", "rate_limited", "throttl"))
    ):
        return "RATE_LIMITED", redact_sensitive(meta_err or stderr or "HTTP 429 rate limited")

    # 4. Not found / deleted / private video
    if (
        http_code == 404
        or meta_status in ("NOT_FOUND", "NOT_FOUND_404")
        or (
            should_inspect_message
            and (
                bool(re.search(r"\b(?:http\s*|status\s*|code\s*|error\s*)?404\b", lower))
                or any(
                    kw in lower
                    for kw in (
                        "not found",
                        "not_found",
                        "video unavailable",
                        "private video",
                        "deleted",
                        "does not exist",
                    )
                )
            )
        )
    ):
        return "NOT_FOUND_404", redact_sensitive(meta_err or payload_err or stderr or "Resource not found (404)")

    # 5. Explicit timeout reported inside run metadata
    if meta_status in ("TIMEOUT", "TIMED_OUT"):
        return "TIMEOUT", redact_sensitive(meta_err or stderr or "Upstream run timed out")

    # 6. Explicit error or non-zero exit code
    if (
        rc != 0
        or is_explicit_failure_status
        or bool(meta_err_explicit)
        or bool(payload_err_explicit)
        or (http_code is not None and http_code not in (200, 201))
    ):
        diag = meta_err or payload_err or stderr or f"monid exited with code {rc}"
        return "ERROR", redact_sensitive(diag)

    # 7. Completed only when exit code is 0 AND we have genuine completion signal or dict payload
    if meta_status in ("COMPLETED", "SUCCEEDED", "SUCCESS") or isinstance(payload, dict):
        return "COMPLETED", ""

    # Never fabricate COMPLETED on empty/unparseable/non-dict output
    return "ERROR", redact_sensitive(stderr or "Empty or unparseable response from monid run")


class MonidClient:
    """Thread-safe, resilient wrapper around the ``monid`` CLI with physical pre-exec guard."""

    def __init__(
        self,
        *,
        runner_fn: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        which_fn: Callable[[str], str | None] | None = None,
        max_retries: int = 2,
        base_backoff_sec: float = 0.5,
        max_backoff_sec: float = 2.0,
        short_timeout_sec: float = 15.0,
        run_timeout_sec: float = 65.0,
    ) -> None:
        self._runner_fn = runner_fn or _default_subprocess_runner
        self._sleep_fn = sleep_fn or time.sleep
        self._which_fn = which_fn or shutil.which
        self._max_retries = max(0, int(max_retries))
        self._base_backoff_sec = max(0.0, float(base_backoff_sec))
        self._max_backoff_sec = max(0.0, float(max_backoff_sec))
        self._short_timeout_sec = float(short_timeout_sec)
        self._run_timeout_sec = float(run_timeout_sec)

        self._lock = threading.Lock()
        self._quota_tripped = False
        self._warnings: list[str] = []
        self._failures: list[dict[str, Any]] = []
        self._ledger: list[dict[str, Any]] = []

    @property
    def quota_tripped(self) -> bool:
        with self._lock:
            return self._quota_tripped

    def get_warnings(self) -> list[str]:
        with self._lock:
            return list(self._warnings)

    def get_failures(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._failures)

    def get_ledger(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._ledger)

    def add_warning(self, message: str) -> None:
        cleaned = redact_sensitive(message).strip()
        if not cleaned:
            return
        with self._lock:
            if cleaned not in self._warnings:
                self._warnings.append(cleaned)

    def record_failure(self, *, endpoint: str, status: str, detail: str, run_id: str = "") -> None:
        with self._lock:
            self._failures.append(
                {
                    "endpoint": endpoint,
                    "status": status,
                    "run_id": run_id,
                    "detail": redact_sensitive(detail)[:240],
                }
            )

    def _append_ledger(self, result: MonidCallResult) -> None:
        with self._lock:
            self._ledger.append(result.to_ledger_entry())

    def record_cache_hit(
        self,
        *,
        provider: str = "sft",
        endpoint: str,
        run_id: str = "cache-hit",
    ) -> dict[str, Any]:
        """Record a $0.0000 local SQLite cache hit in the run ledger without invoking monid CLI."""
        entry: dict[str, Any] = {
            "runId": str(run_id or "cache-hit"),
            "endpoint": f"{provider} {endpoint}",
            "cost": "$0.0000",
            "cost_usd": 0.0,
            "status": "CACHE_HIT",
            "cache_hit": True,
        }
        with self._lock:
            self._ledger.append(entry)
        return dict(entry)

    def _exec_monid(
        self,
        args: Sequence[str],
        *,
        timeout: float,
        allow_paid: bool = False,
        approval_token: ProApprovalToken | _ProExecutionLease | None = None,
    ) -> tuple[int, str, str, str | None]:
        """Physical pre-exec chokepoint — EVERY subprocess execution passes through here."""
        # Snapshot immutable tuple BEFORE validation to eliminate TOCTOU mutation races
        if not isinstance(args, (list, tuple)):
            raise ZeroCostViolationError("[Zero-Cost Hard Lock] monid args must be a list or tuple.")
        args_snap = tuple(args)
        validate_monid_argv(
            args_snap,
            allow_paid=allow_paid,
            approval_token=approval_token,
        )
        env = os.environ.copy()
        env["NO_COLOR"] = "1"
        cmd = ["monid", *args_snap]
        try:
            proc = self._runner_fn(cmd, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return -1, "", f"monid command timed out after {timeout:.0f}s", "TIMEOUT"
        except FileNotFoundError:
            return -2, "", "monid CLI binary not found on PATH", "MISSING_BINARY"
        except OSError as exc:
            return -3, "", redact_sensitive(f"OS error executing monid: {exc}"), "OS_ERROR"

        if isinstance(proc, tuple) and len(proc) == 3:
            rc, out, err = proc
            return int(rc), str(out or ""), str(err or ""), None
        return (
            int(getattr(proc, "returncode", 1)),
            str(getattr(proc, "stdout", "") or ""),
            str(getattr(proc, "stderr", "") or ""),
            None,
        )

    def preflight_check(self) -> PreflightResult:
        """Verify ``monid`` binary installation and active API key via ``NO_COLOR=1 monid whoami``."""
        binary = self._which_fn("monid")
        if not binary:
            return PreflightResult(
                ok=False,
                binary_found=False,
                authenticated=False,
                message="monid CLI is not installed or not found on PATH.",
                guidance=(
                    "Install Monid CLI via `npm install -g @monid-ai/cli@latest` "
                    "(or run `set up https://monid.ai/SKILL.md`), then activate a free key from "
                    f"{MONID_SIGNUP_URL} using `monid keys add -l main`."
                ),
            )

        rc, out, err, exec_err = self._exec_monid(["whoami"], timeout=self._short_timeout_sec)
        if exec_err == "MISSING_BINARY":
            return PreflightResult(
                ok=False,
                binary_found=False,
                authenticated=False,
                message="monid CLI binary could not be executed (FileNotFoundError).",
                guidance="Install Monid CLI via `npm install -g @monid-ai/cli@latest`.",
            )
        if exec_err == "TIMEOUT":
            return PreflightResult(
                ok=False,
                binary_found=True,
                authenticated=False,
                message=f"monid whoami timed out after {self._short_timeout_sec:.0f}s.",
                guidance="Check network connectivity and retry `NO_COLOR=1 monid whoami`.",
            )

        combined_lower = f"{out}\n{err}".lower()
        if rc != 0 or any(
            kw in combined_lower
            for kw in ("no active api key", "not authenticated", "unauthorized", "invalid api key", "login")
        ):
            return PreflightResult(
                ok=False,
                binary_found=True,
                authenticated=False,
                message=redact_sensitive((err or out or "No active Monid API key").strip())[:200],
                guidance=(
                    f"Register for a free $0.00 Monid API key at {MONID_SIGNUP_URL} "
                    "and run `monid keys add -l main`."
                ),
            )

        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        identity = redact_sensitive(lines[0]) if lines else "authenticated"
        return PreflightResult(
            ok=True,
            binary_found=True,
            authenticated=True,
            identity=identity,
            message="Monid CLI ready and authenticated.",
            guidance="",
        )

    def get_balance(self) -> str:
        """Query wallet balance safely without crashing on empty output or timeouts."""
        rc, out, err, exec_err = self._exec_monid(["balance"], timeout=self._short_timeout_sec)
        if exec_err or rc != 0:
            if exec_err == "TIMEOUT":
                self.add_warning("Wallet balance check timed out; balance marked N/A.")
            return "N/A"
        m = _BALANCE_RE.search(out)
        if m:
            return m.group(0)
        m_usd = _USD_RE.search(out)
        if m_usd:
            prefix = "-$" if (m_usd.group("neg1") or m_usd.group("neg2")) else "$"
            return f"{prefix}{m_usd.group('num')} USD"
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        return redact_sensitive(lines[-1]) if lines else "N/A"

    def _unlink_stale(self, *paths: Path) -> None:
        for p in paths:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def _execute_run(
        self,
        *,
        provider: str,
        endpoint: str,
        body: dict[str, Any],
        out_dir: Path,
        tag: str,
        allow_paid: bool,
        approval_token: ProApprovalToken | _ProExecutionLease | None,
    ) -> MonidCallResult:
        if not isinstance(body, dict):
            raise TypeError(f"Endpoint body must be a JSON object (dict), got {type(body).__name__}.")

        safe_tag = sanitize_tag(tag)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = resolve_contained_path(out_dir, f"{safe_tag}.out.json")
        run_file = resolve_contained_path(out_dir, f"{safe_tag}.run.json")

        argv = (
            "run",
            "-p",
            provider,
            "-e",
            endpoint,
            "-i",
            json.dumps(body, ensure_ascii=False),
            "-w",
            "45",
            "-o",
            str(out_file),
            "--save",
            str(run_file),
            "-j",
        )

        last_result: MonidCallResult | None = None
        for attempt in range(self._max_retries + 1):
            # Re-check circuit breaker at the start of EVERY attempt (including after retry sleep)
            if not allow_paid and self.quota_tripped:
                res = MonidCallResult(
                    provider=provider,
                    endpoint=endpoint,
                    status="CIRCUIT_OPEN",
                    run_id="skipped-quota",
                    cost_usd=0.0,
                    cost_display="$0.0000",
                    error="Skipped: free quota circuit breaker tripped earlier in sweep.",
                    attempts=attempt,
                )
                self._append_ledger(res)
                return res

            # Always clean stale output files BEFORE each attempt
            self._unlink_stale(out_file, run_file)

            rc, out, err, exec_err = self._exec_monid(
                argv,
                timeout=self._run_timeout_sec,
                allow_paid=allow_paid,
                approval_token=approval_token,
            )

            # Parse run metadata safely
            raw_meta = None
            if run_file.exists():
                try:
                    raw_meta = safe_json_loads(run_file.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    raw_meta = None
            if isinstance(raw_meta, dict):
                meta: dict[str, Any] = raw_meta
            else:
                stdout_parsed = safe_json_loads(out)
                meta = stdout_parsed if isinstance(stdout_parsed, dict) else {}
                if run_file.exists() and raw_meta is None:
                    self.add_warning(
                        f"Malformed run.json for {provider} {endpoint} ({safe_tag}); fell back to safe diagnostics."
                    )

            # Parse payload safely
            payload: Any = None
            if out_file.exists():
                try:
                    raw_payload_txt = out_file.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    raw_payload_txt = ""
                parsed_payload = safe_json_loads(raw_payload_txt)
                if raw_payload_txt.strip() and parsed_payload is None:
                    self.add_warning(
                        f"Corrupt out.json for {provider} {endpoint} ({safe_tag}); payload ignored."
                    )
                elif parsed_payload is not None and not isinstance(parsed_payload, dict):
                    self.add_warning(
                        f"Non-object JSON payload ({type(parsed_payload).__name__}) for {provider} {endpoint} ({safe_tag})."
                    )
                    payload = parsed_payload
                else:
                    payload = parsed_payload

            status, error_msg = _classify_call(
                rc=rc,
                exec_err=exec_err,
                meta=meta,
                payload=payload,
                stdout=out,
                stderr=err,
            )

            parsed_cost = _extract_cost_from_meta(meta, out)
            cost_anomaly = False
            if parsed_cost is not None:
                cost_usd: float | None = parsed_cost
            elif status == "NOT_FOUND_404" and not allow_paid:
                cost_usd = 0.0
            elif status == "COMPLETED" and not allow_paid:
                cost_usd = 0.0
            elif status == "COMPLETED" and allow_paid and approval_token is not None:
                cost_usd = approval_token.estimated_cost_usd
            else:
                cost_usd = None

            if cost_usd is not None and cost_usd < 0.0:
                cost_anomaly = True
                self.add_warning(
                    f"COST_ANOMALY: Negative spend {format_cost_usd(cost_usd)} reported on {provider} {endpoint}."
                )
            elif not allow_paid and cost_usd is not None and cost_usd > 0.0:
                cost_anomaly = True
                self.add_warning(
                    f"COST_ANOMALY: Zero-Cost mode detected non-zero spend {format_cost_usd(cost_usd)} "
                    f"on {provider} {endpoint}."
                )
            elif (
                allow_paid
                and approval_token is not None
                and cost_usd is not None
                and cost_usd > approval_token.max_cost_usd + 1e-9
            ):
                cost_anomaly = True
                self.add_warning(
                    f"COST_ANOMALY: Pro call spend {format_cost_usd(cost_usd)} exceeded approved budget "
                    f"${approval_token.max_cost_usd:.4f} on {provider} {endpoint}."
                )

            run_id = str(meta.get("runId") or meta.get("run_id") or "").strip()
            if not run_id:
                run_id = "n/a" if status != "COMPLETED" else "live"

            last_result = MonidCallResult(
                provider=provider,
                endpoint=endpoint,
                status=status,
                run_id=run_id,
                cost_usd=cost_usd,
                cost_display=format_cost_usd(cost_usd),
                meta=meta,
                payload=payload,
                error=redact_sensitive(error_msg),
                attempts=attempt + 1,
                cost_anomaly=cost_anomaly,
            )

            if status == "RATE_LIMITED" and attempt < self._max_retries:
                backoff = min(self._base_backoff_sec * (2**attempt), self._max_backoff_sec)
                retry_after = safe_float(meta.get("retryAfter"))
                if retry_after is not None and 0.0 <= retry_after <= self._max_backoff_sec:
                    backoff = retry_after
                self._sleep_fn(backoff)
                continue

            if status == "QUOTA_EXCEEDED" and not allow_paid:
                with self._lock:
                    self._quota_tripped = True
                self.add_warning(
                    f"Free quota exhausted on {provider} {endpoint}; circuit breaker tripped to preserve partial results."
                )

            if status not in ("COMPLETED",):
                self.record_failure(
                    endpoint=f"{provider} {endpoint}",
                    status=status,
                    detail=error_msg or status,
                    run_id=run_id,
                )
                if status == "TIMEOUT":
                    self.add_warning(f"Request timed out on {provider} {endpoint} ({safe_tag}).")
                elif status == "RATE_LIMITED":
                    self.add_warning(f"Rate limit (429) persisted on {provider} {endpoint} after retries.")
                elif status == "AUTH_ERROR":
                    self.add_warning(
                        f"Authentication failed on {provider} {endpoint}; run `monid keys add -l main`."
                    )

            self._append_ledger(last_result)
            return last_result

        assert last_result is not None
        self._append_ledger(last_result)
        return last_result

    def call_free_endpoint(
        self,
        endpoint: str,
        body: dict[str, Any],
        out_dir: Path,
        tag: str,
    ) -> MonidCallResult:
        """Execute a strictly verified $0.00 ``sft`` free endpoint."""
        assert_zero_cost_endpoint("sft", endpoint, allow_paid=False)
        return self._execute_run(
            provider="sft",
            endpoint=endpoint,
            body=body,
            out_dir=out_dir,
            tag=tag,
            allow_paid=False,
            approval_token=None,
        )

    def quote_pro_endpoint(
        self,
        provider: str,
        endpoint: str,
        *,
        max_cost_usd: float,
    ) -> ProQuote:
        """Phase 1 of ``--pro``: run read-only ``monid inspect`` and return a fail-closed ``ProQuote``."""
        if (
            not isinstance(max_cost_usd, (int, float))
            or isinstance(max_cost_usd, bool)
            or not math.isfinite(max_cost_usd)
            or max_cost_usd <= 0.0
        ):
            raise ZeroCostViolationError("[Pro Gate] max_cost_usd must be a positive finite number.")

        catalog = get_pro_endpoint_catalog()
        parsed_cmd = validate_monid_argv(("inspect", "-p", provider, "-e", endpoint, "-j"))
        norm_p = parsed_cmd["provider"]
        norm_e = parsed_cmd["endpoint"]
        if (norm_p, norm_e) not in catalog:
            raise ZeroCostViolationError(
                f"[Pro Gate] Endpoint {norm_p}:{norm_e} is not in PRO_ENDPOINT_CATALOG."
            )

        rc, out, err, exec_err = self._exec_monid(
            ("inspect", "-p", norm_p, "-e", norm_e, "-j"),
            timeout=self._short_timeout_sec,
            allow_paid=False,
        )
        if exec_err or rc != 0:
            diag = redact_sensitive(err or out or exec_err or f"monid inspect failed (rc={rc})")
            raise RuntimeError(f"[Pro Gate] Pre-flight quote failed for {norm_p}:{norm_e}: {diag}")

        inspect_data = safe_json_loads(out)
        est_cost = _extract_verified_quote_cost(inspect_data, out, norm_p, norm_e)

        catalog_meta = catalog[(norm_p, norm_e)]
        summary = f"{catalog_meta['platform']} · {catalog_meta['description']}"
        return ProQuote(
            provider=norm_p,
            endpoint=norm_e,
            estimated_cost_usd=est_cost,
            max_cost_usd=float(max_cost_usd),
            currency="USD",
            quote_source="monid inspect",
            raw_summary=summary,
        )

    def call_pro_endpoint(
        self,
        provider: str,
        endpoint: str,
        body: dict[str, Any],
        out_dir: Path,
        tag: str,
        *,
        approval_token: ProApprovalToken,
    ) -> MonidCallResult:
        """Phase 2 of ``--pro``: atomically consume a single-use ``ProApprovalToken`` and execute once."""
        lease = consume_pro_approval_token(approval_token, provider, endpoint)
        try:
            return self._execute_run(
                provider=lease.provider,
                endpoint=lease.endpoint,
                body=body,
                out_dir=out_dir,
                tag=tag,
                allow_paid=True,
                approval_token=lease,
            )
        finally:
            release_pro_execution_lease(lease)
