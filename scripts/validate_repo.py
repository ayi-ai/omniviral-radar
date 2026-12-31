#!/usr/bin/env python3
"""OmniViral Radar v1.3.0 Structural Release Validator (7-Gate Offline Gate, 100% Python stdlib).

Run `python3 scripts/validate_repo.py` before tagging or publishing a release.
Exits 0 ONLY when all 7 gates pass.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

_SCRIPTS_DIR = Path(__file__).resolve().parent
_DEFAULT_REPO_ROOT = _SCRIPTS_DIR.parent
if str(_DEFAULT_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_DEFAULT_REPO_ROOT))

_BINARY_EXTS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".pdf",
        ".pyc",
        ".pyo",
        ".sqlite",
        ".sqlite-wal",
        ".sqlite-shm",
        ".zip",
        ".gz",
        ".tar",
    }
)

_FORBIDDEN_HEXES: tuple[str, ...] = (
    "#2f4bd8",
    "#c44a2d",
    "#7a92ff",
    "#e57c60",
    "#5b37c7",
    "#2563eb",
    "#5e6ad2",
    "#c2410c",
    "#e04f16",
    "#3e56d8",
    "#1f4a75",
    "#a87b28",
    "#c2654a",
    "#6d7b68",
    "#0016d7",
)

_FORBIDDEN_DOM_SINKS: tuple[str, ...] = (
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "document.writeln",
    "eval(",
    "new Function",
)

_HYGIENE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("monid_key", re.compile(r"(?<![A-Za-z0-9])monid_[A-Za-z0-9._-]{8,}")),
    ("sk_key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9._-]{8,}")),
    ("ghp_token", re.compile(r"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9]{20,}")),
    ("private_key", re.compile(r"-----BEGIN " + r"[A-Z ]*PRIVATE KEY-----")),
    (
        "bearer_token",
        re.compile(
            r"Bearer\s+(?:[A-Za-z0-9._~+/=-]{12,}|(?=[A-Za-z0-9._~+/=-]*[0-9._+/=-])[A-Za-z0-9._~+/=-]{8,})"
        ),
    ),
    ("mac_user_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("linux_user_path", re.compile(r"/home/[A-Za-z0-9._-]+/")),
    ("win_user_path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\")),
)

_FREE_ENDPOINT_EXTRACT_RE = re.compile(r"/free/[a-z]+/[a-z-]+")
_DATA_ISLAND_RE = re.compile(
    r'<script id="omniviral-data" type="application/json">(.*?)</script>',
    flags=re.DOTALL,
)
_INLINE_EVENT_RE = re.compile(r"<[a-zA-Z][^>]*[\s/]on[a-zA-Z]+\s*=", re.IGNORECASE)
_EXT_LINK_RE = re.compile(r'<link[^>]+href=["\'](?:https?:)?//', re.IGNORECASE)
_EXT_SCRIPT_RE = re.compile(r'<script[^>]+src=["\'](?:https?:)?//', re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"@import\s+url\(", re.IGNORECASE)
_BTN_PRIMARY_RE = re.compile(r'class="[^"]*\bbtn-primary\b[^"]*"')


@dataclass
class GateResult:
    """Outcome of one structural validation gate."""

    gate_id: int
    name: str
    passed: bool
    summary: str
    details: list[str] = field(default_factory=list)


def list_repo_text_files(repo_root: Path) -> list[Path]:
    """List tracked + non-ignored text files via `git ls-files --cached --others --exclude-standard`."""
    files: list[Path] = []
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            capture_output=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0:
            raw_entries = proc.stdout.decode("utf-8", errors="replace").split("\x00")
            for rel in raw_entries:
                if not rel:
                    continue
                p = repo_root / rel
                if p.is_file() and p.suffix.lower() not in _BINARY_EXTS:
                    files.append(p)
            return sorted(set(files))
    except (OSError, subprocess.SubprocessError):
        pass

    # Fallback when git is unavailable (e.g. exported tarball)
    skip_dirs = {".git", "__pycache__", "omniviral_output", "omniviral_demo", ".monid-config"}
    for p in repo_root.rglob("*"):
        if any(part in skip_dirs for part in p.relative_to(repo_root).parts):
            continue
        if p.is_file() and p.suffix.lower() not in _BINARY_EXTS:
            files.append(p)
    return sorted(set(files))


def scan_text_for_hygiene(text: str, label: str) -> list[str]:
    """Scan a single text payload for leaked secrets or personal local paths."""
    findings: list[str] = []
    for pat_name, pat in _HYGIENE_PATTERNS:
        m = pat.search(text)
        if m:
            findings.append(f"{label}: matched {pat_name} ({m.group(0)[:40]})")
    home_str = str(Path.home())
    if len(home_str) > 5 and home_str in text:
        findings.append(f"{label}: contains resolved local home path")
    return findings


def gate_hygiene(repo_root: Path) -> GateResult:
    """Gate 1: Zero secrets and zero personal paths across all tracked/non-ignored text files."""
    files = list_repo_text_files(repo_root)
    violations: list[str] = []
    for fpath in files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            violations.append(f"{fpath.name}: unreadable ({exc})")
            continue
        rel = str(fpath.relative_to(repo_root))
        violations.extend(scan_text_for_hygiene(text, rel))

    if violations:
        return GateResult(
            gate_id=1,
            name="Hygiene (Zero Secrets & Personal Paths)",
            passed=False,
            summary=f"{len(violations)} hygiene violation(s) across {len(files)} files",
            details=violations[:20],
        )
    return GateResult(
        gate_id=1,
        name="Hygiene (Zero Secrets & Personal Paths)",
        passed=True,
        summary=f"Clean across {len(files)} tracked/non-ignored text files",
    )


def gate_endpoint_parity(repo_root: Path) -> GateResult:
    """Gate 2: Exact 17-endpoint set match across guard.py, SKILL.md, README.md, and README_EN.md."""
    from scripts.omniviral.guard import get_zero_cost_allowlist

    allowlist = get_zero_cost_allowlist()
    details: list[str] = []
    if len(allowlist) != 17:
        details.append(f"guard.get_zero_cost_allowlist() returned {len(allowlist)} entries (expected 17)")
    non_sft = [pair for pair in allowlist if pair[0] != "sft"]
    if non_sft:
        details.append(f"Non-sft entries in allowlist: {non_sft}")
    expected = {ep for _, ep in allowlist}

    for doc_name in ("SKILL.md", "README.md", "README_EN.md"):
        doc_path = repo_root / doc_name
        if not doc_path.is_file():
            details.append(f"Missing required doc: {doc_name}")
            continue
        found = set(_FREE_ENDPOINT_EXTRACT_RE.findall(doc_path.read_text(encoding="utf-8")))
        missing = sorted(expected - found)
        extra = sorted(found - expected)
        if missing:
            details.append(f"{doc_name}: missing {len(missing)} endpoint(s): {', '.join(missing)}")
        if extra:
            details.append(f"{doc_name}: unexpected extra endpoint(s): {', '.join(extra)}")

    if details:
        return GateResult(
            gate_id=2,
            name="17-Endpoint $0.00 Allowlist Parity",
            passed=False,
            summary="Endpoint mismatch detected between guard.py and docs",
            details=details,
        )
    return GateResult(
        gate_id=2,
        name="17-Endpoint $0.00 Allowlist Parity",
        passed=True,
        summary="Exact 17/17 sft endpoint match across guard.py, SKILL.md, README.md, README_EN.md",
    )


def gate_version_parity(repo_root: Path) -> GateResult:
    """Gate 3: Exact version parity across code & docs plus mutual CN/EN switcher links."""
    from scripts.omniviral import __version__ as pkg_version
    from scripts.omniviral.modes import SCHEMA_VERSION

    details: list[str] = []
    target_ver = pkg_version

    if SCHEMA_VERSION != target_ver:
        details.append(f"modes.SCHEMA_VERSION={SCHEMA_VERSION!r} != __version__={target_ver!r}")

    # Check SKILL.md frontmatter version
    skill_path = repo_root / "SKILL.md"
    if not skill_path.is_file():
        details.append("Missing SKILL.md")
    else:
        skill_txt = skill_path.read_text(encoding="utf-8")
        m_skill = re.search(r'(?m)^\s*version:\s*"([^"]+)"', skill_txt)
        if not m_skill:
            details.append('SKILL.md missing metadata version: "x.y.z"')
        elif m_skill.group(1) != target_ver:
            details.append(f"SKILL.md version={m_skill.group(1)!r} != {target_ver!r}")

    # Check README.md & README_EN.md version + mutual switcher links
    readme_cn = repo_root / "README.md"
    readme_en = repo_root / "README_EN.md"
    if not readme_cn.is_file():
        details.append("Missing README.md")
    else:
        cn_txt = readme_cn.read_text(encoding="utf-8")
        if target_ver not in cn_txt:
            details.append(f"README.md missing version string {target_ver!r}")
        if "(README_EN.md)" not in cn_txt:
            details.append("README.md missing switcher link to (README_EN.md)")

    if not readme_en.is_file():
        details.append("Missing README_EN.md")
    else:
        en_txt = readme_en.read_text(encoding="utf-8")
        if target_ver not in en_txt:
            details.append(f"README_EN.md missing version string {target_ver!r}")
        if "(README.md)" not in en_txt:
            details.append("README_EN.md missing switcher link to (README.md)")

    if details:
        return GateResult(
            gate_id=3,
            name="Version Parity & Bilingual Switchers",
            passed=False,
            summary="Version or switcher link mismatch detected",
            details=details,
        )
    return GateResult(
        gate_id=3,
        name="Version Parity & Bilingual Switchers",
        passed=True,
        summary=f"Exact v{target_ver} parity across code/docs + mutual README.md <-> README_EN.md links",
    )


def _create_poisoned_monid_env(tmp_dir: Path) -> dict[str, str]:
    """Create a temp bin dir with a poisoned `monid` shim prepended to PATH to prove 0 real `monid` calls."""
    shim_dir = tmp_dir / "poison_bin"
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim_path = shim_dir / "monid"
    shim_path.write_text(
        "#!/bin/sh\necho 'POISON_MONID_INVOKED' >&2\nexit 99\n",
        encoding="utf-8",
    )
    shim_path.chmod(shim_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    env = os.environ.copy()
    env["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def gate_offline_cli_flows(repo_root: Path) -> tuple[GateResult, dict[str, str]]:
    """Gate 4: Run all offline CLI flows under a poisoned `monid` shim and collect freshly rendered HTMLs."""
    cli_path = repo_root / "scripts" / "omniviral_cli.py"
    example_json = repo_root / "examples" / "claude_code_live_demo.json"
    details: list[str] = []
    rendered_htmls: dict[str, str] = {}

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        env = _create_poisoned_monid_env(tmp)

        def _run_cli(label: str, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
            proc = subprocess.run(
                [sys.executable, str(cli_path), *args],
                cwd=str(repo_root),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            combined = f"{proc.stdout}\n{proc.stderr}"
            if "POISON_MONID_INVOKED" in combined:
                details.append(f"{label}: poisoned monid shim was invoked!")
            if proc.returncode != 0:
                details.append(f"{label}: exited {proc.returncode} ({proc.stderr.strip()[:160]})")
            return proc

        # 1. self-test
        _run_cli("self-test", ["self-test"])

        # 2. demo across all 3 modes
        for mode in ("viral", "truth", "hunt"):
            mode_dir = tmp / f"demo_{mode}"
            _run_cli(f"demo --mode {mode}", ["demo", "--mode", mode, "--out", str(mode_dir)])
            for fname in ("omniviral_bundle.json", "report.html", "omniviral_cache.sqlite", "history_trend.md"):
                fp = mode_dir / fname
                if not fp.is_file():
                    details.append(f"demo --mode {mode}: missing expected artifact {fname}")
            bundle_p = mode_dir / "omniviral_bundle.json"
            if bundle_p.is_file():
                bdata = json.loads(bundle_p.read_text(encoding="utf-8"))
                cs = bdata.get("cache_summary") or {}
                if cs.get("run_number") != 2 or int(cs.get("cache_hits", 0)) < 1:
                    details.append(f"demo --mode {mode}: expected run_number=2 and cache_hits>=1 (got {cs})")
                if (bdata.get("billing_audit") or {}).get("total_cost_usd") != "$0.0000":
                    details.append(f"demo --mode {mode}: expected $0.0000 billing")
                details.extend(scan_text_for_hygiene(bundle_p.read_text(encoding="utf-8"), f"demo_{mode}/bundle.json"))
            html_p = mode_dir / "report.html"
            if html_p.is_file():
                rendered_htmls[f"demo_{mode}/report.html"] = html_p.read_text(encoding="utf-8")

        # 3. sweep --demo
        sw_dir = tmp / "sweep_demo"
        _run_cli("sweep --demo", ["sweep", "--demo", "--out", str(sw_dir)])
        sw_html = sw_dir / "report.html"
        if sw_html.is_file():
            rendered_htmls["sweep_demo/report.html"] = sw_html.read_text(encoding="utf-8")
        else:
            details.append("sweep --demo: missing report.html")

        # 4. render-report
        rr_html = tmp / "rendered_example.html"
        if example_json.is_file():
            _run_cli("render-report", ["render-report", "--data", str(example_json), "--out", str(rr_html)])
            if rr_html.is_file():
                rendered_htmls["rendered_example.html"] = rr_html.read_text(encoding="utf-8")
            else:
                details.append("render-report: missing output HTML")
        else:
            details.append("Missing examples/claude_code_live_demo.json")

        # 5. history --export-json/--export-csv/--export-md
        demo_db = tmp / "demo_viral" / "omniviral_cache.sqlite"
        if demo_db.is_file():
            hist_j = tmp / "hist.json"
            hist_c = tmp / "hist.csv"
            hist_m = tmp / "hist.md"
            _run_cli(
                "history exports",
                [
                    "history",
                    "--db",
                    str(demo_db),
                    "--export-json",
                    str(hist_j),
                    "--export-csv",
                    str(hist_c),
                    "--export-md",
                    str(hist_m),
                ],
            )
            if hist_j.is_file():
                hdata = json.loads(hist_j.read_text(encoding="utf-8"))
                if int(hdata.get("total_runs", 0)) != 2:
                    details.append(f"history JSON: expected total_runs=2, got {hdata.get('total_runs')}")
                details.extend(scan_text_for_hygiene(hist_j.read_text(encoding="utf-8"), "hist.json"))
            else:
                details.append("history: missing hist.json")

            if hist_c.is_file():
                with hist_c.open("r", encoding="utf-8", newline="") as fh:
                    rows = list(csv.DictReader(fh))
                if not rows:
                    details.append("history CSV: zero rows exported")
                details.extend(scan_text_for_hygiene(hist_c.read_text(encoding="utf-8"), "hist.csv"))
            else:
                details.append("history: missing hist.csv")

            if hist_m.is_file():
                md_txt = hist_m.read_text(encoding="utf-8")
                if "# OmniViral Radar" not in md_txt:
                    details.append("history MD: missing expected header")
                details.extend(scan_text_for_hygiene(md_txt, "hist.md"))
            else:
                details.append("history: missing hist.md")

    if details:
        return (
            GateResult(
                gate_id=4,
                name="Offline CLI Flows (Poisoned monid Shim)",
                passed=False,
                summary=f"{len(details)} failure(s) in offline CLI flow verification",
                details=details[:20],
            ),
            rendered_htmls,
        )
    return (
        GateResult(
            gate_id=4,
            name="Offline CLI Flows (Poisoned monid Shim)",
            passed=True,
            summary="self-test, demo (3 modes), sweep --demo, render-report, history JSON/CSV/MD all PASS (0 monid calls)",
        ),
        rendered_htmls,
    )


def gate_unittest_suite(repo_root: Path) -> GateResult:
    """Gate 5: Full unittest suite passes 100% under a poisoned `monid` shim."""
    with tempfile.TemporaryDirectory() as tmp_s:
        env = _create_poisoned_monid_env(Path(tmp_s))
        env["OMNIVIRAL_VALIDATOR_ACTIVE"] = "1"
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        combined = f"{proc.stdout}\n{proc.stderr}"
        details: list[str] = []
        if "POISON_MONID_INVOKED" in combined:
            details.append("Poisoned monid shim was invoked during unittest suite!")
        if proc.returncode != 0:
            tail = [ln for ln in combined.splitlines() if ln.strip()][-15:]
            details.extend(tail)
            return GateResult(
                gate_id=5,
                name="Full Offline Unittest Suite",
                passed=False,
                summary=f"unittest exited with code {proc.returncode}",
                details=details,
            )

        m_ran = re.search(r"Ran (\d+) tests? in ([0-9.]+s)", combined)
        ran_summary = f"Ran {m_ran.group(1)} tests in {m_ran.group(2)}" if m_ran else "All tests OK"
        if details:
            return GateResult(
                gate_id=5,
                name="Full Offline Unittest Suite",
                passed=False,
                summary="Poisoned monid invocation detected",
                details=details,
            )
        return GateResult(
            gate_id=5,
            name="Full Offline Unittest Suite",
            passed=True,
            summary=f"{ran_summary} (0 real monid calls)",
        )


def check_html_static_security(html_text: str, label: str) -> list[str]:
    """Static Zero-XSS, zero-CDN, palette, single-.btn-primary, JSON island, and hygiene checks for HTML."""
    issues: list[str] = []

    for sink in _FORBIDDEN_DOM_SINKS:
        if sink in html_text:
            issues.append(f"{label}: forbidden DOM/JS sink {sink!r}")

    m_inline = _INLINE_EVENT_RE.search(html_text)
    if m_inline:
        issues.append(f"{label}: inline event handler found ({m_inline.group(0)[:50]})")

    if _EXT_LINK_RE.search(html_text):
        issues.append(f"{label}: external http(s) <link> found")
    if _EXT_SCRIPT_RE.search(html_text):
        issues.append(f"{label}: external http(s) <script src> found")
    if _CSS_IMPORT_RE.search(html_text):
        issues.append(f"{label}: external CSS @import url(...) found")

    lower_html = html_text.lower()
    for bad_hex in _FORBIDDEN_HEXES:
        if bad_hex in lower_html:
            issues.append(f"{label}: forbidden hex color {bad_hex}")

    body_only = html_text.split("</style>", 1)[-1].split("<script", 1)[0]
    primary_btns = _BTN_PRIMARY_RE.findall(body_only)
    if len(primary_btns) != 1:
        issues.append(f"{label}: expected exactly 1 .btn-primary CTA, found {len(primary_btns)}")

    m_island = _DATA_ISLAND_RE.search(html_text)
    if m_island is None:
        issues.append(f"{label}: missing #omniviral-data JSON script island")
    else:
        island_raw = m_island.group(1)
        for bad_ch, ch_name in (("<", "<"), (">", ">"), ("\u2028", "U+2028"), ("\u2029", "U+2029")):
            if bad_ch in island_raw:
                issues.append(f"{label}: unsafe raw {ch_name} inside #omniviral-data JSON island")
        try:
            parsed = json.loads(island_raw)
            if not isinstance(parsed, dict):
                issues.append(f"{label}: #omniviral-data JSON island did not parse to dict")
        except ValueError as exc:
            issues.append(f"{label}: invalid #omniviral-data JSON ({exc})")

    issues.extend(scan_text_for_hygiene(html_text, label))
    return issues


def gate_html_static_security(repo_root: Path, extra_htmls: dict[str, str] | None = None) -> GateResult:
    """Gate 6: Static Zero-XSS, palette, single CTA, and JSON island checks on example + freshly rendered HTMLs."""
    targets: dict[str, str] = {}
    example_html = repo_root / "examples" / "claude_code_live_report.html"
    details: list[str] = []
    if example_html.is_file():
        targets["examples/claude_code_live_report.html"] = example_html.read_text(encoding="utf-8")
    else:
        details.append("Missing examples/claude_code_live_report.html")

    if extra_htmls:
        targets.update(extra_htmls)

    for label, content in sorted(targets.items()):
        details.extend(check_html_static_security(content, label))

    if details:
        return GateResult(
            gate_id=6,
            name="HTML Static Security, Palette & JSON Island",
            passed=False,
            summary=f"{len(details)} issue(s) across {len(targets)} HTML artifact(s)",
            details=details[:20],
        )
    return GateResult(
        gate_id=6,
        name="HTML Static Security, Palette & JSON Island",
        passed=True,
        summary=f"Zero-XSS, zero-CDN, palette & single-CTA verified across {len(targets)} HTML artifact(s)",
    )


def gate_stdlib_only(repo_root: Path) -> GateResult:
    """Gate 7: AST inspection verifying 100% Python stdlib-only imports across scripts/ and tests/."""
    allowed_roots: frozenset[str] = (
        frozenset(sys.stdlib_module_names)
        | frozenset(sys.builtin_module_names)
        | frozenset({"scripts", "omniviral", "tests"})
    )
    py_files: list[Path] = []
    for sub in ("scripts", "tests"):
        sub_dir = repo_root / sub
        if sub_dir.is_dir():
            for fp in sorted(sub_dir.rglob("*.py")):
                if "__pycache__" not in fp.parts:
                    py_files.append(fp)

    violations: list[str] = []
    for fp in py_files:
        rel = str(fp.relative_to(repo_root))
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError as exc:
            violations.append(f"{rel}: syntax error ({exc})")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top not in allowed_roots:
                        violations.append(f"{rel}:{node.lineno}: non-stdlib import '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    continue  # relative package import
                if node.module:
                    top = node.module.split(".", 1)[0]
                    if top not in allowed_roots:
                        violations.append(f"{rel}:{node.lineno}: non-stdlib import from '{node.module}'")

    if violations:
        return GateResult(
            gate_id=7,
            name="AST Zero Non-Stdlib Imports",
            passed=False,
            summary=f"{len(violations)} non-stdlib import(s) across {len(py_files)} Python files",
            details=violations[:20],
        )
    return GateResult(
        gate_id=7,
        name="AST Zero Non-Stdlib Imports",
        passed=True,
        summary=f"100% stdlib-only verified across {len(py_files)} Python files",
    )


def run_all_gates(repo_root: Path, *, skip_unittest_gate: bool = False) -> list[GateResult]:
    """Execute all 7 structural release gates in sequence."""
    r1 = gate_hygiene(repo_root)
    r2 = gate_endpoint_parity(repo_root)
    r3 = gate_version_parity(repo_root)
    r4, demo_htmls = gate_offline_cli_flows(repo_root)
    if skip_unittest_gate:
        r5 = GateResult(
            gate_id=5,
            name="Full Offline Unittest Suite",
            passed=True,
            summary="Skipped (invoked from inside active unittest runner)",
        )
    else:
        r5 = gate_unittest_suite(repo_root)
    r6 = gate_html_static_security(repo_root, extra_htmls=demo_htmls)
    r7 = gate_stdlib_only(repo_root)
    return [r1, r2, r3, r4, r5, r6, r7]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OmniViral Radar 7-Gate Structural Release Validator (100% stdlib)")
    ap.add_argument("--root", default=str(_DEFAULT_REPO_ROOT), help="Repository root directory")
    ap.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip Gate 5 unittest subprocess (used only to avoid recursion inside unit tests)",
    )
    args = ap.parse_args(argv)

    repo_root = Path(args.root).resolve()
    skip_tests = bool(args.skip_tests) or os.environ.get("OMNIVIRAL_VALIDATOR_ACTIVE") == "1"
    results = run_all_gates(repo_root, skip_unittest_gate=skip_tests)

    print("OmniViral Radar Structural Release Validator (7 Gates)")
    print("=" * 68)
    for res in results:
        tag = "PASS" if res.passed else "FAIL"
        print(f"  [{tag}] Gate {res.gate_id}/7 · {res.name}")
        print(f"         {res.summary}")
        for line in res.details:
            print(f"           - {line}")
    print("=" * 68)
    passed_count = sum(1 for r in results if r.passed)
    all_passed = passed_count == len(results)
    print(f"Result: {passed_count}/{len(results)} gates passed -> {'RELEASE READY' if all_passed else 'BLOCKED'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
