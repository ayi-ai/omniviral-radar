"""Zero-Cost Hard Lock, canonical validators, pre-exec argv chokepoint, Pro quote/approval tokens, and redaction.

100% Python stdlib — zero external dependencies.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import unquote, urlparse

DEFAULT_APPROVAL_TTL_SEC = 300.0


def _monotonic_now() -> float:
    """Return monotonic clock seconds for internal TTL enforcement (immune to wall-clock jumps)."""
    return time.monotonic()


class ZeroCostViolationError(PermissionError):
    """Raised whenever a call violates the $0.00 Zero-Cost Hard Lock or Pro approval gate."""


def _build_immutable_security_vault() -> tuple[
    Callable[[], frozenset[tuple[str, str]]],
    Callable[[str, str], bool],
    Callable[[], Mapping[tuple[str, str], Mapping[str, Any]]],
    Callable[[str, str, str, float, float, float], str],
    Callable[[str, str, str, float, float, float, str], bool],
    Callable[[str, str, str, float, float, float, str], tuple[str, str] | None],
    Callable[[str, str, str, float, float, float, str], bool],
    Callable[[str], None],
]:
    """Closure-isolated vault holding the 17-endpoint $0.00 allowlist, Pro catalog, HMAC secret, and replay nonces.

    Because the allowlist, Pro catalog, HMAC key, and active nonce/lease registries live exclusively
    inside closure cells protected by a lock, rebinding or mutating module globals cannot weaken
    or bypass enforcement.
    """
    _vault_endpoints: frozenset[tuple[str, str]] = frozenset(
        {
            # YouTube (6)
            ("sft", "/free/youtube/search"),
            ("sft", "/free/youtube/video"),
            ("sft", "/free/youtube/transcript"),
            ("sft", "/free/youtube/comments"),
            ("sft", "/free/youtube/channel"),
            ("sft", "/free/youtube/channel-videos"),
            # TikTok (6)
            ("sft", "/free/tiktok/search"),
            ("sft", "/free/tiktok/profile"),
            ("sft", "/free/tiktok/videos"),
            ("sft", "/free/tiktok/video"),
            ("sft", "/free/tiktok/transcript"),
            ("sft", "/free/tiktok/comments"),
            # Reddit (5)
            ("sft", "/free/reddit/search"),
            ("sft", "/free/reddit/subreddit-posts"),
            ("sft", "/free/reddit/post"),
            ("sft", "/free/reddit/comments"),
            ("sft", "/free/reddit/user"),
        }
    )

    _vault_pro_catalog: Mapping[tuple[str, str], Mapping[str, Any]] = MappingProxyType(
        {
            ("anyapi", "/twitter.search"): MappingProxyType(
                {
                    "platform": "X (Twitter)",
                    "description": "X 高级搜索（支持 min_faves/since/from）",
                    "reference_cost_usd": 0.0007,
                    "aliases": ("x", "twitter", "twitter-search"),
                }
            ),
            ("everyinfra", "/douyin/billboard_low_fan_explosion"): MappingProxyType(
                {
                    "platform": "Douyin",
                    "description": "抖音低粉爆款榜",
                    "reference_cost_usd": 0.000806,
                    "aliases": ("douyin", "douyin-board", "douyin-explosion"),
                }
            ),
            ("everyinfra", "/douyin/transcript"): MappingProxyType(
                {
                    "platform": "Douyin",
                    "description": "抖音视频逐字稿",
                    "reference_cost_usd": 0.000556,
                    "aliases": ("douyin-transcript",),
                }
            ),
            ("everyinfra", "/xiaohongshu/search"): MappingProxyType(
                {
                    "platform": "Xiaohongshu",
                    "description": "小红书高赞笔记搜索（20 篇/页）",
                    "reference_cost_usd": 0.005556,
                    "aliases": ("xhs", "xhs-search", "xiaohongshu"),
                }
            ),
            ("everyinfra", "/xiaohongshu/note"): MappingProxyType(
                {
                    "platform": "Xiaohongshu",
                    "description": "小红书笔记全文",
                    "reference_cost_usd": 0.005556,
                    "aliases": ("xhs-note", "xiaohongshu-note"),
                }
            ),
            ("everyinfra", "/bilibili/popular"): MappingProxyType(
                {
                    "platform": "Bilibili",
                    "description": "B站热门榜",
                    "reference_cost_usd": 0.000806,
                    "aliases": ("bilibili", "bili"),
                }
            ),
            ("everyinfra", "/wechat_oa/article_search"): MappingProxyType(
                {
                    "platform": "WeChat OA",
                    "description": "微信公众号文章搜索",
                    "reference_cost_usd": 0.005556,
                    "aliases": ("wechat", "wechat-search", "wechat-oa"),
                }
            ),
            ("everyinfra", "/wechat_oa/article_detail"): MappingProxyType(
                {
                    "platform": "WeChat OA",
                    "description": "微信公众号文章详情",
                    "reference_cost_usd": 0.0080,
                    "aliases": ("wechat-detail",),
                }
            ),
        }
    )

    _hmac_secret: bytes = secrets.token_bytes(32)
    _vault_lock = threading.Lock()
    _active_nonces: set[str] = set()
    _active_leases: set[str] = set()

    def _snapshot() -> frozenset[tuple[str, str]]:
        return _vault_endpoints

    def _contains(provider: str, endpoint: str) -> bool:
        return (provider, endpoint) in _vault_endpoints

    def _pro_catalog_snapshot() -> Mapping[tuple[str, str], Mapping[str, Any]]:
        return _vault_pro_catalog

    def _mac(kind: str, ident: str, provider: str, endpoint: str, est: float, cap: float, exp: float) -> str:
        msg = f"omniviral:v1.1:{kind}:{ident}|{provider}|{endpoint}|{est:.8f}|{cap:.8f}|{exp:.6f}"
        return hmac.new(_hmac_secret, msg.encode("utf-8"), hashlib.sha256).hexdigest()

    def _sign_token(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
        expires_at: float,
    ) -> str:
        sig = _mac("token", nonce, provider, endpoint, estimated_cost_usd, max_cost_usd, expires_at)
        with _vault_lock:
            _active_nonces.add(nonce)
        return sig

    def _verify_token(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
        expires_at: float,
        signature: str,
    ) -> bool:
        if not isinstance(nonce, str) or not isinstance(signature, str):
            return False
        if _monotonic_now() > expires_at:
            with _vault_lock:
                _active_nonces.discard(nonce)
            return False
        with _vault_lock:
            if nonce not in _active_nonces:
                return False
        expected = _mac("token", nonce, provider, endpoint, estimated_cost_usd, max_cost_usd, expires_at)
        return hmac.compare_digest(expected, signature)

    def _consume_token_to_lease(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
        expires_at: float,
        signature: str,
    ) -> tuple[str, str] | None:
        if not isinstance(nonce, str) or not isinstance(signature, str):
            return None
        if _monotonic_now() > expires_at:
            with _vault_lock:
                _active_nonces.discard(nonce)
            return None
        expected = _mac("token", nonce, provider, endpoint, estimated_cost_usd, max_cost_usd, expires_at)
        if not hmac.compare_digest(expected, signature):
            return None
        with _vault_lock:
            if nonce not in _active_nonces:
                return None
            # Single-use atomic consumption
            _active_nonces.remove(nonce)
            lease_id = secrets.token_hex(16)
            _active_leases.add(lease_id)
        lease_sig = _mac("lease", lease_id, provider, endpoint, estimated_cost_usd, max_cost_usd, expires_at)
        return lease_id, lease_sig

    def _verify_lease(
        lease_id: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
        expires_at: float,
        signature: str,
    ) -> bool:
        if not isinstance(lease_id, str) or not isinstance(signature, str):
            return False
        if _monotonic_now() > expires_at:
            with _vault_lock:
                _active_leases.discard(lease_id)
            return False
        with _vault_lock:
            if lease_id not in _active_leases:
                return False
        expected = _mac("lease", lease_id, provider, endpoint, estimated_cost_usd, max_cost_usd, expires_at)
        return hmac.compare_digest(expected, signature)

    def _release_lease(lease_id: str) -> None:
        if isinstance(lease_id, str):
            with _vault_lock:
                _active_leases.discard(lease_id)

    return (
        _snapshot,
        _contains,
        _pro_catalog_snapshot,
        _sign_token,
        _verify_token,
        _consume_token_to_lease,
        _verify_lease,
        _release_lease,
    )


(
    _vault_snapshot,
    _vault_contains,
    _vault_pro_catalog,
    _vault_sign_token,
    _vault_verify_token,
    _vault_consume_token,
    _vault_verify_lease,
    _vault_release_lease,
) = _build_immutable_security_vault()


class _ReadOnlyAllowlistDescriptor:
    """Descriptor exposing the immutable 17-endpoint allowlist without allowing reassignment."""

    def __get__(self, obj: Any, objtype: Any = None) -> frozenset[tuple[str, str]]:
        return _vault_snapshot()

    def __set__(self, obj: Any, value: Any) -> None:
        raise AttributeError("ZERO_COST_ALLOWLIST is immutable and cannot be modified.")


class ZeroCostGuard:
    """Namespace holding read-only descriptor access to the immutable allowlist."""

    allowlist = _ReadOnlyAllowlistDescriptor()


def get_zero_cost_allowlist() -> frozenset[tuple[str, str]]:
    """Return the immutable 17-endpoint $0.00 allowlist from the private vault."""
    return _vault_snapshot()


def get_pro_endpoint_catalog() -> Mapping[tuple[str, str], Mapping[str, Any]]:
    """Return the immutable read-only Pro endpoint catalog from the private vault."""
    return _vault_pro_catalog()


# Backwards-compatible read-only aliases (rebinding globals has zero effect on vault enforcement).
ZERO_COST_ALLOWLIST: frozenset[tuple[str, str]] = get_zero_cost_allowlist()
PRO_ENDPOINT_CATALOG: Mapping[tuple[str, str], Mapping[str, Any]] = get_pro_endpoint_catalog()

_PROVIDER_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_FREE_ENDPOINT_RE = re.compile(r"^/free/(youtube|tiktok|reddit)/[a-z-]+$")
_PRO_ENDPOINT_RE = re.compile(r"^/[a-z0-9._/-]+$")
_SAFE_TAG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_ALLOWED_SUBCOMMANDS: frozenset[str] = frozenset({"whoami", "balance", "inspect", "run"})
_BOOL_FLAGS_RUN: frozenset[str] = frozenset({"-j", "--json"})


def _validate_finite_float(
    value: object,
    label: str,
    *,
    strictly_positive: bool = False,
    non_negative: bool = False,
) -> float:
    """Reject bool, non-numeric, NaN, inf, and out-of-range numeric values before any comparison."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ZeroCostViolationError(f"[Pro Gate] {label} must be a finite number (got {type(value).__name__}).")
    fval = float(value)
    if not math.isfinite(fval):
        raise ZeroCostViolationError(f"[Pro Gate] {label} must be finite (NaN/inf rejected).")
    if strictly_positive and fval <= 0.0:
        raise ZeroCostViolationError(f"[Pro Gate] {label} must be > 0.0 (got {fval}).")
    if non_negative and fval < 0.0:
        raise ZeroCostViolationError(f"[Pro Gate] {label} must be >= 0.0 (got {fval}).")
    return fval


@dataclass(frozen=True)
class ProQuote:
    """Immutable pre-flight quote obtained from read-only ``monid inspect``."""

    provider: str
    endpoint: str
    estimated_cost_usd: float
    max_cost_usd: float
    currency: str = "USD"
    quote_source: str = "monid inspect"
    raw_summary: str = ""

    @property
    def within_budget(self) -> bool:
        if (
            not isinstance(self.estimated_cost_usd, (int, float))
            or isinstance(self.estimated_cost_usd, bool)
            or not isinstance(self.max_cost_usd, (int, float))
            or isinstance(self.max_cost_usd, bool)
        ):
            return False
        est = float(self.estimated_cost_usd)
        cap = float(self.max_cost_usd)
        return math.isfinite(est) and math.isfinite(cap) and cap > 0.0 and 0.0 <= est <= cap


@dataclass(frozen=True)
class ProApprovalToken:
    """HMAC-sealed, single-use, TTL-bound approval token minted only by ``approve_pro_quote``."""

    provider: str
    endpoint: str
    estimated_cost_usd: float
    max_cost_usd: float
    nonce: str
    signature: str
    expires_at: float = 0.0


@dataclass(frozen=True)
class _ProExecutionLease:
    """Internal single-call execution lease minted when consuming a ``ProApprovalToken``."""

    provider: str
    endpoint: str
    estimated_cost_usd: float
    max_cost_usd: float
    lease_id: str
    signature: str
    expires_at: float


def _validate_canonical_token_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Invalid {field_name}: expected non-empty str."
        )
    if not value.isascii():
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected non-ASCII characters in {field_name}."
        )
    if value != value.lower():
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected non-lowercase {field_name}: {value!r}."
        )
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127 or ch.isspace():
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Rejected whitespace/control byte in {field_name}."
            )
    for forbidden in ("?", "#", "%", "\\"):
        if forbidden in value:
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Rejected smuggling character {forbidden!r} in {field_name}."
            )
    return value


def _validate_canonical_provider(provider: object) -> str:
    cleaned = _validate_canonical_token_str(provider, "provider")
    if not _PROVIDER_RE.fullmatch(cleaned):
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected malformed provider: {cleaned!r}."
        )
    return cleaned


def _validate_canonical_endpoint(endpoint: object) -> str:
    cleaned = _validate_canonical_token_str(endpoint, "endpoint")
    if not cleaned.startswith("/"):
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Endpoint must start with '/': {cleaned!r}."
        )
    if cleaned.endswith("/"):
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected trailing slash in endpoint: {cleaned!r}."
        )
    if "//" in cleaned:
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected duplicate slash '//' in endpoint: {cleaned!r}."
        )
    if ".." in cleaned:
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected path traversal '..' in endpoint: {cleaned!r}."
        )
    segments = cleaned.split("/")[1:]
    if not segments or any(seg in ("", ".", "..") for seg in segments):
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected dot/empty path segment in endpoint: {cleaned!r}."
        )
    return cleaned


def resolve_pro_endpoint(spec: str) -> tuple[str, str]:
    """Resolve a Pro endpoint specification against the closure-isolated Pro catalog (fail-closed)."""
    if not isinstance(spec, str) or not spec.strip():
        raise ZeroCostViolationError(
            "[Pro Gate] --pro-endpoint is required and must match PRO_ENDPOINT_CATALOG."
        )
    catalog = _vault_pro_catalog()
    raw = spec.strip().lower()
    if ":" in raw:
        prov, ep = raw.split(":", 1)
        pair = (_validate_canonical_provider(prov), _validate_canonical_endpoint(ep))
        if pair in catalog:
            return pair
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {pair[0]}:{pair[1]} is not in PRO_ENDPOINT_CATALOG."
        )
    if " " in raw:
        parts = raw.split()
        if len(parts) == 2:
            pair = (_validate_canonical_provider(parts[0]), _validate_canonical_endpoint(parts[1]))
            if pair in catalog:
                return pair
        raise ZeroCostViolationError(f"[Pro Gate] Invalid pro endpoint specification: {spec!r}.")
    for (prov, ep), meta in catalog.items():
        if raw == ep or raw in meta.get("aliases", ()):
            return prov, ep
    raise ZeroCostViolationError(
        f"[Pro Gate] Unknown pro endpoint {spec!r}. Allowed catalog: "
        + ", ".join(f"{p}:{e}" for p, e in catalog)
    )


def approve_pro_quote(
    quote: ProQuote,
    *,
    confirmed: bool,
    max_cost_usd: float | None = None,
    ttl_seconds: float = DEFAULT_APPROVAL_TTL_SEC,
) -> ProApprovalToken:
    """Mint an unforgeable, single-use, TTL-bound ``ProApprovalToken`` after explicit confirmation."""
    if not isinstance(quote, ProQuote):
        raise ZeroCostViolationError("[Pro Gate] Approval requires a valid ProQuote instance.")
    if confirmed is not True:
        raise ZeroCostViolationError(
            "[Pro Gate] Paid execution refused: explicit user confirmation (confirmed=True) required."
        )
    provider = _validate_canonical_provider(quote.provider)
    endpoint = _validate_canonical_endpoint(quote.endpoint)
    if (provider, endpoint) not in _vault_pro_catalog():
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {provider}:{endpoint} is not approved in PRO_ENDPOINT_CATALOG."
        )
    if not _PRO_ENDPOINT_RE.fullmatch(endpoint):
        raise ZeroCostViolationError(f"[Pro Gate] Endpoint {endpoint!r} failed canonical pattern.")

    # Validate EVERY numeric input BEFORE min() or comparison (eliminates NaN/inf/bool bypasses)
    est_f = _validate_finite_float(quote.estimated_cost_usd, "estimated_cost_usd", non_negative=True)
    quote_cap_f = _validate_finite_float(quote.max_cost_usd, "quote.max_cost_usd", strictly_positive=True)
    if max_cost_usd is not None:
        override_cap_f = _validate_finite_float(max_cost_usd, "max_cost_usd", strictly_positive=True)
        cap_f = min(quote_cap_f, override_cap_f)
    else:
        cap_f = quote_cap_f

    ttl_f = _validate_finite_float(ttl_seconds, "ttl_seconds", strictly_positive=True)
    if est_f > cap_f:
        raise ZeroCostViolationError(
            f"[Pro Gate] Budget exceeded: estimated ${est_f:.6f} > max_cost_usd ${cap_f:.6f}."
        )

    expires_at = _monotonic_now() + ttl_f
    nonce = secrets.token_hex(16)
    sig = _vault_sign_token(nonce, provider, endpoint, est_f, cap_f, expires_at)
    return ProApprovalToken(
        provider=provider,
        endpoint=endpoint,
        estimated_cost_usd=est_f,
        max_cost_usd=cap_f,
        nonce=nonce,
        signature=sig,
        expires_at=expires_at,
    )


def _validate_approval_common(
    token: ProApprovalToken | _ProExecutionLease,
    provider: str,
    endpoint: str,
    *,
    max_cost_usd: float | None = None,
) -> tuple[str, str, float, float, float]:
    norm_provider = _validate_canonical_provider(provider)
    norm_endpoint = _validate_canonical_endpoint(endpoint)
    if token.provider != norm_provider or token.endpoint != norm_endpoint:
        raise ZeroCostViolationError(
            f"[Pro Gate] Approval token mismatch: minted for {token.provider}:{token.endpoint}, "
            f"attempted {norm_provider}:{norm_endpoint}."
        )
    if (norm_provider, norm_endpoint) not in _vault_pro_catalog():
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {norm_provider}:{norm_endpoint} is outside PRO_ENDPOINT_CATALOG."
        )
    est_f = _validate_finite_float(token.estimated_cost_usd, "token.estimated_cost_usd", non_negative=True)
    cap_f = _validate_finite_float(token.max_cost_usd, "token.max_cost_usd", strictly_positive=True)
    exp_f = _validate_finite_float(token.expires_at, "token.expires_at", strictly_positive=True)
    if est_f > cap_f:
        raise ZeroCostViolationError("[Pro Gate] Approval token estimated cost exceeds token budget cap.")
    if max_cost_usd is not None:
        override_cap_f = _validate_finite_float(max_cost_usd, "max_cost_usd", strictly_positive=True)
        if est_f > override_cap_f:
            raise ZeroCostViolationError(
                f"[Pro Gate] Token estimated cost ${est_f:.6f} exceeds cap ${override_cap_f:.6f}."
            )
    if _monotonic_now() > exp_f:
        raise ZeroCostViolationError("[Pro Gate] Approval token has expired.")
    return norm_provider, norm_endpoint, est_f, cap_f, exp_f


def verify_pro_approval_token(
    token: object,
    provider: str,
    endpoint: str,
    *,
    max_cost_usd: float | None = None,
) -> ProApprovalToken | _ProExecutionLease:
    """Verify that ``token`` is a genuine, unexpired, unconsumed approval token (or active execution lease)."""
    if isinstance(token, _ProExecutionLease):
        norm_p, norm_e, est_f, cap_f, exp_f = _validate_approval_common(
            token, provider, endpoint, max_cost_usd=max_cost_usd
        )
        if not _vault_verify_lease(token.lease_id, norm_p, norm_e, est_f, cap_f, exp_f, token.signature):
            raise ZeroCostViolationError("[Pro Gate] Expired, released, or forged Pro execution lease rejected.")
        return token

    if not isinstance(token, ProApprovalToken):
        raise ZeroCostViolationError(
            "[Pro Gate] Paid endpoint blocked: missing or non-ProApprovalToken approval."
        )
    norm_p, norm_e, est_f, cap_f, exp_f = _validate_approval_common(
        token, provider, endpoint, max_cost_usd=max_cost_usd
    )
    if not _vault_verify_token(token.nonce, norm_p, norm_e, est_f, cap_f, exp_f, token.signature):
        raise ZeroCostViolationError(
            "[Pro Gate] Forged, expired, or already-consumed ProApprovalToken rejected."
        )
    return token


def consume_pro_approval_token(
    token: object,
    provider: str,
    endpoint: str,
    *,
    max_cost_usd: float | None = None,
) -> _ProExecutionLease:
    """Atomically consume a single-use ``ProApprovalToken`` into an internal per-call execution lease."""
    if not isinstance(token, ProApprovalToken):
        raise ZeroCostViolationError(
            "[Pro Gate] Paid execution requires an unconsumed ProApprovalToken."
        )
    norm_p, norm_e, est_f, cap_f, exp_f = _validate_approval_common(
        token, provider, endpoint, max_cost_usd=max_cost_usd
    )
    lease_pair = _vault_consume_token(token.nonce, norm_p, norm_e, est_f, cap_f, exp_f, token.signature)
    if lease_pair is None:
        raise ZeroCostViolationError(
            "[Pro Gate] ProApprovalToken is invalid, expired, or already consumed (replay blocked)."
        )
    lease_id, lease_sig = lease_pair
    return _ProExecutionLease(
        provider=norm_p,
        endpoint=norm_e,
        estimated_cost_usd=est_f,
        max_cost_usd=cap_f,
        lease_id=lease_id,
        signature=lease_sig,
        expires_at=exp_f,
    )


def release_pro_execution_lease(lease: object) -> None:
    """Release an internal per-call execution lease once the logical Pro call finishes."""
    if isinstance(lease, _ProExecutionLease):
        _vault_release_lease(lease.lease_id)


def assert_zero_cost_endpoint(
    provider: str,
    endpoint: str,
    allow_paid: bool = False,
    approval_token: ProApprovalToken | _ProExecutionLease | None = None,
) -> None:
    """Fail-closed canonical check enforcing the 17-endpoint $0.00 lock.

    When ``allow_paid=True`` for a non-free endpoint, a valid non-forged, unexpired
    ``ProApprovalToken`` (or active internal execution lease) matching exact ``(provider, endpoint)``
    is strictly required.
    """
    norm_provider = _validate_canonical_provider(provider)
    norm_endpoint = _validate_canonical_endpoint(endpoint)

    is_free = (
        norm_provider == "sft"
        and bool(_FREE_ENDPOINT_RE.fullmatch(norm_endpoint))
        and _vault_contains(norm_provider, norm_endpoint)
    )
    if is_free:
        return

    if allow_paid is True:
        verify_pro_approval_token(approval_token, norm_provider, norm_endpoint)
        return

    raise ZeroCostViolationError(
        f"[Zero-Cost Hard Lock] Blocked non-free endpoint {norm_provider}:{norm_endpoint}. "
        f"Default mode strictly locks onto the 17 $0.00 Reddit/TikTok/YouTube sft endpoints."
    )


def _validate_run_flag_value(group: str, flag_name: str, val: str, seen_groups: set[str]) -> None:
    if group in seen_groups:
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected duplicate {group} flag ({flag_name}) in monid argv."
        )
    seen_groups.add(group)

    if group == "input":
        if not val or val.startswith("-"):
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Rejected flag-like or empty value for {flag_name}."
            )
        try:
            parsed = json.loads(val)
        except (ValueError, TypeError) as exc:
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Value for {flag_name} must be a valid JSON object."
            ) from exc
        if not isinstance(parsed, dict):
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Value for {flag_name} must decode to a JSON object (dict)."
            )
        return

    if group == "wait":
        if not val or not val.isascii() or not val.isdigit() or int(val) <= 0:
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Wait timeout for {flag_name} must be a positive ASCII integer."
            )
        return

    if group in ("output", "save"):
        if not val or val.startswith("-") or any(ord(ch) < 32 or ord(ch) == 127 for ch in val):
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] Output path for {flag_name} must be non-empty, safe, and not start with '-'."
            )


def _extract_provider_endpoint_flags(
    rest: Sequence[str],
    *,
    allow_run_flags: bool,
) -> tuple[str | None, str | None]:
    """Strictly parse CLI flags, catching all flag forms and rejecting duplicates/smuggling."""
    providers: list[str] = []
    endpoints: list[str] = []
    seen_run_groups: set[str] = set()
    i = 0
    n = len(rest)

    flag_group_map = {
        "-i": "input",
        "--input": "input",
        "-w": "wait",
        "--wait": "wait",
        "-o": "output",
        "--output": "output",
        "--save": "save",
    }

    while i < n:
        tok = rest[i]
        if tok == "--":
            raise ZeroCostViolationError(
                "[Zero-Cost Hard Lock] Rejected '--' argument separator smuggling in monid argv."
            )

        # Provider flag forms: -p X, --provider X, --provider=X, -pX
        if tok in ("-p", "--provider"):
            if i + 1 >= n:
                raise ZeroCostViolationError("[Zero-Cost Hard Lock] Missing value for provider flag.")
            providers.append(rest[i + 1])
            i += 2
            continue
        if tok.startswith("--provider="):
            providers.append(tok.split("=", 1)[1])
            i += 1
            continue
        if tok.startswith("-p") and len(tok) > 2:
            providers.append(tok[2:])
            i += 1
            continue

        # Endpoint flag forms: -e X, --endpoint X, --endpoint=X, -eX
        if tok in ("-e", "--endpoint"):
            if i + 1 >= n:
                raise ZeroCostViolationError("[Zero-Cost Hard Lock] Missing value for endpoint flag.")
            endpoints.append(rest[i + 1])
            i += 2
            continue
        if tok.startswith("--endpoint="):
            endpoints.append(tok.split("=", 1)[1])
            i += 1
            continue
        if tok.startswith("-e") and len(tok) > 2:
            endpoints.append(tok[2:])
            i += 1
            continue

        # JSON output flag
        if tok in _BOOL_FLAGS_RUN:
            i += 1
            continue

        if allow_run_flags:
            if tok in flag_group_map:
                if i + 1 >= n:
                    raise ZeroCostViolationError(f"[Zero-Cost Hard Lock] Missing value for {tok}.")
                _validate_run_flag_value(flag_group_map[tok], tok, rest[i + 1], seen_run_groups)
                i += 2
                continue
            for prefix, group in (
                ("--input=", "input"),
                ("--wait=", "wait"),
                ("--output=", "output"),
                ("--save=", "save"),
            ):
                if tok.startswith(prefix):
                    flag_name, val = tok.split("=", 1)
                    _validate_run_flag_value(group, flag_name, val, seen_run_groups)
                    i += 1
                    break
            else:
                raise ZeroCostViolationError(
                    f"[Zero-Cost Hard Lock] Rejected unsupported or smuggled monid CLI token: {tok!r}."
                )
            continue

        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Rejected unsupported or smuggled monid CLI token: {tok!r}."
        )

    if len(providers) > 1:
        raise ZeroCostViolationError(
            "[Zero-Cost Hard Lock] Rejected duplicate provider flag override attempt."
        )
    if len(endpoints) > 1:
        raise ZeroCostViolationError(
            "[Zero-Cost Hard Lock] Rejected duplicate endpoint flag override attempt."
        )
    return (providers[0] if providers else None, endpoints[0] if endpoints else None)


def validate_monid_argv(
    argv: Sequence[str],
    *,
    allow_paid: bool = False,
    approval_token: ProApprovalToken | _ProExecutionLease | None = None,
) -> dict[str, Any]:
    """Pre-exec chokepoint validating every ``monid`` argv before subprocess execution."""
    if not isinstance(argv, (list, tuple)) or not argv:
        raise ZeroCostViolationError("[Zero-Cost Hard Lock] monid argv must be a non-empty list/tuple.")
    # Snapshot upfront to eliminate TOCTOU list-mutation races
    argv_snap = tuple(argv)
    for item in argv_snap:
        if not isinstance(item, str) or "\x00" in item:
            raise ZeroCostViolationError(
                "[Zero-Cost Hard Lock] monid argv contains non-string or NUL byte."
            )

    args = argv_snap[1:] if argv_snap[0] == "monid" else argv_snap
    if not args:
        raise ZeroCostViolationError("[Zero-Cost Hard Lock] Missing monid subcommand.")

    subcmd = args[0]
    if subcmd not in _ALLOWED_SUBCOMMANDS:
        raise ZeroCostViolationError(
            f"[Zero-Cost Hard Lock] Forbidden monid subcommand {subcmd!r}. "
            f"Permitted subcommands: {sorted(_ALLOWED_SUBCOMMANDS)}."
        )

    rest = args[1:]

    if subcmd in ("whoami", "balance"):
        for tok in rest:
            if tok not in ("-j", "--json"):
                raise ZeroCostViolationError(
                    f"[Zero-Cost Hard Lock] Unexpected argument {tok!r} for monid {subcmd}."
                )
        return {"subcommand": subcmd, "provider": None, "endpoint": None, "is_paid": False}

    if subcmd == "inspect":
        provider, endpoint = _extract_provider_endpoint_flags(rest, allow_run_flags=False)
        if not provider or not endpoint:
            raise ZeroCostViolationError(
                "[Zero-Cost Hard Lock] monid inspect requires canonical -p/--provider and -e/--endpoint."
            )
        norm_p = _validate_canonical_provider(provider)
        norm_e = _validate_canonical_endpoint(endpoint)
        in_free = norm_p == "sft" and _vault_contains(norm_p, norm_e)
        in_pro = (norm_p, norm_e) in _vault_pro_catalog()
        if not (in_free or in_pro):
            raise ZeroCostViolationError(
                f"[Zero-Cost Hard Lock] monid inspect target {norm_p}:{norm_e} is not in allowlist or Pro catalog."
            )
        return {"subcommand": "inspect", "provider": norm_p, "endpoint": norm_e, "is_paid": False}

    # subcmd == "run"
    provider, endpoint = _extract_provider_endpoint_flags(rest, allow_run_flags=True)
    if not provider or not endpoint:
        raise ZeroCostViolationError(
            "[Zero-Cost Hard Lock] monid run requires both -p/--provider and -e/--endpoint."
        )
    norm_p = _validate_canonical_provider(provider)
    norm_e = _validate_canonical_endpoint(endpoint)
    is_free = norm_p == "sft" and bool(_FREE_ENDPOINT_RE.fullmatch(norm_e)) and _vault_contains(norm_p, norm_e)
    assert_zero_cost_endpoint(
        norm_p,
        norm_e,
        allow_paid=allow_paid,
        approval_token=approval_token,
    )
    return {"subcommand": "run", "provider": norm_p, "endpoint": norm_e, "is_paid": not is_free}


def sanitize_tag(tag: str) -> str:
    """Validate an artifact filename tag against traversal and CLI flag injection."""
    if not isinstance(tag, str) or not tag or len(tag) > 80:
        raise ValueError(f"Invalid tag {tag!r}: must be a non-empty string (<= 80 chars).")
    if tag.startswith("-") or tag.startswith(".") or ".." in tag:
        raise ValueError(f"Invalid tag {tag!r}: leading '-', '.', or '..' is forbidden.")
    if not _SAFE_TAG_RE.fullmatch(tag):
        raise ValueError(
            f"Invalid tag {tag!r}: only [A-Za-z0-9._-] characters are permitted."
        )
    return tag


def resolve_contained_path(out_dir: Path, filename: str) -> Path:
    """Resolve ``out_dir / filename`` and enforce strict containment inside ``out_dir.resolve()``."""
    base = out_dir.resolve()
    target = (base / filename).resolve()
    if target == base or not target.is_relative_to(base):
        raise ValueError(f"Path containment violation: {filename!r} escapes {base}.")
    if str(target).startswith("-"):
        raise ValueError(f"Resolved path cannot start with '-': {target}.")
    return target


def sanitize_url(url: object) -> str:
    """Allow ONLY ``http``/``https`` URLs with a valid hostname and zero leaked secrets/paths; else ``#``."""
    if not isinstance(url, str):
        return "#"
    cleaned = url.strip()
    if not cleaned:
        return "#"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return "#"
    # Fail closed if the raw or percent-decoded URL leaks an API key, Bearer token, or local home path
    if redact_sensitive(cleaned) != cleaned:
        return "#"
    decoded = unquote(cleaned)
    if redact_sensitive(decoded) != decoded:
        return "#"
    try:
        parsed = urlparse(cleaned)
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        return "#"
    if scheme not in ("http", "https"):
        return "#"
    if not parsed.netloc or not hostname or any(ch.isspace() for ch in parsed.netloc):
        return "#"
    return cleaned


_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<![A-Za-z0-9_])monid_[A-Za-z0-9._-]{8,}"), "[REDACTED_MONID_KEY]"),
    (re.compile(r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9._-]{8,}"), "[REDACTED_API_KEY]"),
    (
        re.compile(r"(?i)\bBearer\s+(?:[A-Za-z0-9._~+/=-]{12,}|(?=[A-Za-z0-9._~+/=-]*[0-9._+/=-])[A-Za-z0-9._~+/=-]{8,})"),
        "Bearer [REDACTED_TOKEN]",
    ),
    (
        re.compile(r"(?i)\b(api[_-]?key|authorization|token|secret)\s*([:=])\s*['\"]?[A-Za-z0-9._~+/=-]{8,}['\"]?"),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"/Users/[^/\s\"'<>|,;:)]+(?:/[^\s\"'<>|,;:)]*)?"), "[REDACTED_PATH]"),
    (re.compile(r"/home/[^/\s\"'<>|,;:)]+(?:/[^\s\"'<>|,;:)]*)?"), "[REDACTED_PATH]"),
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"'<>|,;:)]+(?:\\[^\s\"'<>|,;:)]*)?"), "[REDACTED_PATH]"),
)


def redact_sensitive(text: object) -> str:
    """Redact API keys, Bearer tokens, and local user home paths from persisted strings."""
    if text is None:
        return ""
    result = str(text)
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result
