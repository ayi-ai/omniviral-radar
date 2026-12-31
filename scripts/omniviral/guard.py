"""Zero-Cost Hard Lock, canonical validators, pre-exec argv chokepoint, Pro quote/approval tokens, and redaction.

100% Python stdlib — zero external dependencies.
"""
from __future__ import annotations

import hmac
import hashlib
import math
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse


class ZeroCostViolationError(PermissionError):
    """Raised whenever a call violates the $0.00 Zero-Cost Hard Lock or Pro approval gate."""


def _build_immutable_security_vault() -> tuple[
    Callable[[], frozenset[tuple[str, str]]],
    Callable[[str, str], bool],
    Callable[[str, str, str, float, float], str],
    Callable[[str, str, str, float, float, str], bool],
]:
    """Closure-isolated vault holding the 17-endpoint $0.00 allowlist and per-process HMAC secret.

    Because the frozenset and HMAC key live exclusively inside function closure cells,
    rebinding any module global (e.g. ``ZERO_COST_ALLOWLIST = ...``) cannot weaken or
    bypass enforcement.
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
    _hmac_secret: bytes = secrets.token_bytes(32)
    _issued_nonces: set[str] = set()

    def _snapshot() -> frozenset[tuple[str, str]]:
        return _vault_endpoints

    def _contains(provider: str, endpoint: str) -> bool:
        return (provider, endpoint) in _vault_endpoints

    def _payload_bytes(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
    ) -> bytes:
        msg = f"omniviral:v1.1:{nonce}|{provider}|{endpoint}|{estimated_cost_usd:.8f}|{max_cost_usd:.8f}"
        return msg.encode("utf-8")

    def _sign_token(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
    ) -> str:
        _issued_nonces.add(nonce)
        return hmac.new(
            _hmac_secret,
            _payload_bytes(nonce, provider, endpoint, estimated_cost_usd, max_cost_usd),
            hashlib.sha256,
        ).hexdigest()

    def _verify_token(
        nonce: str,
        provider: str,
        endpoint: str,
        estimated_cost_usd: float,
        max_cost_usd: float,
        signature: str,
    ) -> bool:
        if not isinstance(nonce, str) or not isinstance(signature, str):
            return False
        if nonce not in _issued_nonces:
            return False
        expected = hmac.new(
            _hmac_secret,
            _payload_bytes(nonce, provider, endpoint, estimated_cost_usd, max_cost_usd),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    return _snapshot, _contains, _sign_token, _verify_token


_vault_snapshot, _vault_contains, _vault_sign_token, _vault_verify_token = (
    _build_immutable_security_vault()
)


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


# Backwards-compatible read-only alias (rebinding this global has zero effect on enforcement).
ZERO_COST_ALLOWLIST: frozenset[tuple[str, str]] = get_zero_cost_allowlist()


# Explicit pay-per-call Pro catalog aligned with SKILL.md Module 3.
_RAW_PRO_CATALOG: dict[tuple[str, str], Mapping[str, Any]] = {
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
PRO_ENDPOINT_CATALOG: Mapping[tuple[str, str], Mapping[str, Any]] = MappingProxyType(_RAW_PRO_CATALOG)

_PROVIDER_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_FREE_ENDPOINT_RE = re.compile(r"^/free/(youtube|tiktok|reddit)/[a-z-]+$")
_PRO_ENDPOINT_RE = re.compile(r"^/[a-z0-9._/-]+$")
_SAFE_TAG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_ALLOWED_SUBCOMMANDS: frozenset[str] = frozenset({"whoami", "balance", "inspect", "run"})
_VALUE_FLAGS_RUN: frozenset[str] = frozenset(
    {"-p", "--provider", "-e", "--endpoint", "-i", "--input", "-w", "--wait", "-o", "--output", "--save"}
)
_BOOL_FLAGS_RUN: frozenset[str] = frozenset({"-j", "--json"})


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
        return (
            math.isfinite(self.estimated_cost_usd)
            and math.isfinite(self.max_cost_usd)
            and self.max_cost_usd > 0.0
            and 0.0 <= self.estimated_cost_usd <= self.max_cost_usd
        )


@dataclass(frozen=True)
class ProApprovalToken:
    """HMAC-sealed, single-endpoint approval token minted only by ``approve_pro_quote``."""

    provider: str
    endpoint: str
    estimated_cost_usd: float
    max_cost_usd: float
    nonce: str
    signature: str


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
    """Resolve a Pro endpoint specification against ``PRO_ENDPOINT_CATALOG`` (fail-closed)."""
    if not isinstance(spec, str) or not spec.strip():
        raise ZeroCostViolationError(
            "[Pro Gate] --pro-endpoint is required and must match PRO_ENDPOINT_CATALOG."
        )
    raw = spec.strip().lower()
    if ":" in raw:
        prov, ep = raw.split(":", 1)
        pair = (_validate_canonical_provider(prov), _validate_canonical_endpoint(ep))
        if pair in PRO_ENDPOINT_CATALOG:
            return pair
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {pair[0]}:{pair[1]} is not in PRO_ENDPOINT_CATALOG."
        )
    if " " in raw:
        parts = raw.split()
        if len(parts) == 2:
            pair = (_validate_canonical_provider(parts[0]), _validate_canonical_endpoint(parts[1]))
            if pair in PRO_ENDPOINT_CATALOG:
                return pair
        raise ZeroCostViolationError(f"[Pro Gate] Invalid pro endpoint specification: {spec!r}.")
    # Alias or direct endpoint lookup
    for (prov, ep), meta in PRO_ENDPOINT_CATALOG.items():
        if raw == ep or raw in meta.get("aliases", ()):
            return prov, ep
    raise ZeroCostViolationError(
        f"[Pro Gate] Unknown pro endpoint {spec!r}. Allowed catalog: "
        + ", ".join(f"{p}:{e}" for p, e in PRO_ENDPOINT_CATALOG)
    )


def approve_pro_quote(
    quote: ProQuote,
    *,
    confirmed: bool,
    max_cost_usd: float | None = None,
) -> ProApprovalToken:
    """Mint an unforgeable HMAC-bound ``ProApprovalToken`` after explicit confirmation."""
    if not isinstance(quote, ProQuote):
        raise ZeroCostViolationError("[Pro Gate] Approval requires a valid ProQuote instance.")
    if confirmed is not True:
        raise ZeroCostViolationError(
            "[Pro Gate] Paid execution refused: explicit user confirmation (confirmed=True) required."
        )
    provider = _validate_canonical_provider(quote.provider)
    endpoint = _validate_canonical_endpoint(quote.endpoint)
    if (provider, endpoint) not in PRO_ENDPOINT_CATALOG:
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {provider}:{endpoint} is not approved in PRO_ENDPOINT_CATALOG."
        )
    if not _PRO_ENDPOINT_RE.fullmatch(endpoint):
        raise ZeroCostViolationError(f"[Pro Gate] Endpoint {endpoint!r} failed canonical pattern.")

    est = quote.estimated_cost_usd
    cap = quote.max_cost_usd if max_cost_usd is None else min(quote.max_cost_usd, max_cost_usd)
    if (
        not isinstance(est, (int, float))
        or isinstance(est, bool)
        or not isinstance(cap, (int, float))
        or isinstance(cap, bool)
        or not math.isfinite(est)
        or not math.isfinite(cap)
    ):
        raise ZeroCostViolationError("[Pro Gate] Quote cost and max_cost_usd must be finite numbers.")
    est_f = float(est)
    cap_f = float(cap)
    if est_f < 0.0 or cap_f <= 0.0:
        raise ZeroCostViolationError("[Pro Gate] Invalid negative cost or non-positive budget cap.")
    if est_f > cap_f:
        raise ZeroCostViolationError(
            f"[Pro Gate] Budget exceeded: estimated ${est_f:.6f} > max_cost_usd ${cap_f:.6f}."
        )

    nonce = secrets.token_hex(16)
    sig = _vault_sign_token(nonce, provider, endpoint, est_f, cap_f)
    return ProApprovalToken(
        provider=provider,
        endpoint=endpoint,
        estimated_cost_usd=est_f,
        max_cost_usd=cap_f,
        nonce=nonce,
        signature=sig,
    )


def verify_pro_approval_token(
    token: object,
    provider: str,
    endpoint: str,
    *,
    max_cost_usd: float | None = None,
) -> ProApprovalToken:
    """Verify that ``token`` is a genuine, un-forged token matching ``(provider, endpoint)``."""
    if not isinstance(token, ProApprovalToken):
        raise ZeroCostViolationError(
            "[Pro Gate] Paid endpoint blocked: missing or non-ProApprovalToken approval."
        )
    norm_provider = _validate_canonical_provider(provider)
    norm_endpoint = _validate_canonical_endpoint(endpoint)
    if token.provider != norm_provider or token.endpoint != norm_endpoint:
        raise ZeroCostViolationError(
            f"[Pro Gate] Approval token mismatch: minted for {token.provider}:{token.endpoint}, "
            f"attempted {norm_provider}:{norm_endpoint}."
        )
    if (norm_provider, norm_endpoint) not in PRO_ENDPOINT_CATALOG:
        raise ZeroCostViolationError(
            f"[Pro Gate] Endpoint {norm_provider}:{norm_endpoint} is outside PRO_ENDPOINT_CATALOG."
        )
    if (
        not math.isfinite(token.estimated_cost_usd)
        or not math.isfinite(token.max_cost_usd)
        or token.max_cost_usd <= 0.0
        or token.estimated_cost_usd < 0.0
        or token.estimated_cost_usd > token.max_cost_usd
    ):
        raise ZeroCostViolationError("[Pro Gate] Approval token budget bounds are invalid.")
    if max_cost_usd is not None and token.estimated_cost_usd > max_cost_usd:
        raise ZeroCostViolationError(
            f"[Pro Gate] Token estimated cost ${token.estimated_cost_usd:.6f} exceeds cap ${max_cost_usd:.6f}."
        )
    if not _vault_verify_token(
        token.nonce,
        token.provider,
        token.endpoint,
        token.estimated_cost_usd,
        token.max_cost_usd,
        token.signature,
    ):
        raise ZeroCostViolationError(
            "[Pro Gate] Forged or invalid ProApprovalToken signature rejected."
        )
    return token


def assert_zero_cost_endpoint(
    provider: str,
    endpoint: str,
    allow_paid: bool = False,
    approval_token: ProApprovalToken | None = None,
) -> None:
    """Fail-closed canonical check enforcing the 17-endpoint $0.00 lock.

    When ``allow_paid=True`` for a non-free endpoint, a valid non-forged
    ``ProApprovalToken`` matching exact ``(provider, endpoint)`` is still required.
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


def _extract_provider_endpoint_flags(
    rest: Sequence[str],
    *,
    allow_run_flags: bool,
) -> tuple[str | None, str | None]:
    """Strictly parse CLI flags, catching all flag forms and rejecting duplicates/smuggling."""
    providers: list[str] = []
    endpoints: list[str] = []
    i = 0
    n = len(rest)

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
            if tok in ("-i", "--input", "-w", "--wait", "-o", "--output", "--save"):
                if i + 1 >= n:
                    raise ZeroCostViolationError(f"[Zero-Cost Hard Lock] Missing value for {tok}.")
                val = rest[i + 1]
                if tok in ("-o", "--output", "--save") and val.startswith("-"):
                    raise ZeroCostViolationError(
                        f"[Zero-Cost Hard Lock] Output path for {tok} cannot start with '-'."
                    )
                if tok in ("-w", "--wait") and not val.isdigit():
                    raise ZeroCostViolationError(
                        f"[Zero-Cost Hard Lock] Wait timeout for {tok} must be numeric."
                    )
                i += 2
                continue
            if any(tok.startswith(prefix) for prefix in ("--input=", "--wait=", "--output=", "--save=")):
                flag_name, val = tok.split("=", 1)
                if flag_name in ("--output", "--save") and val.startswith("-"):
                    raise ZeroCostViolationError(
                        f"[Zero-Cost Hard Lock] Output path for {flag_name} cannot start with '-'."
                    )
                if flag_name == "--wait" and not val.isdigit():
                    raise ZeroCostViolationError(
                        f"[Zero-Cost Hard Lock] Wait timeout for {flag_name} must be numeric."
                    )
                i += 1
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
    approval_token: ProApprovalToken | None = None,
) -> dict[str, Any]:
    """Pre-exec chokepoint validating every ``monid`` argv before subprocess execution."""
    if not isinstance(argv, (list, tuple)) or not argv:
        raise ZeroCostViolationError("[Zero-Cost Hard Lock] monid argv must be a non-empty sequence.")
    for item in argv:
        if not isinstance(item, str) or "\x00" in item:
            raise ZeroCostViolationError(
                "[Zero-Cost Hard Lock] monid argv contains non-string or NUL byte."
            )

    args = list(argv[1:]) if argv[0] == "monid" else list(argv)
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
        in_pro = (norm_p, norm_e) in PRO_ENDPOINT_CATALOG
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
    """Allow ONLY ``http``/``https`` URLs with a valid host; neutralize everything else to ``#``."""
    if not isinstance(url, str):
        return "#"
    cleaned = url.strip()
    if not cleaned:
        return "#"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return "#"
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        return "#"
    if not parsed.netloc or any(ch.isspace() for ch in parsed.netloc):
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
