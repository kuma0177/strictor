"""List the repo's agent configuration files and report lines that match known risky patterns.

Hooks and MCP server commands run on the developer's machine when an agent starts in the repo, and skills
and instruction files are read by the agent as instructions. All of them can be changed in a pull request.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from strictor.paths import glob_match

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}

SETTINGS_GLOBS = [".claude/settings.json", ".claude/settings.local.json", "**/.claude/settings.json"]
MCP_GLOBS = [".mcp.json", ".cursor/mcp.json", ".vscode/mcp.json", "**/.mcp.json"]
AGENT_CONTENT_GLOBS = [
    ".claude/skills/**", ".claude/commands/**", ".claude/agents/**", ".claude/hooks/**",
    ".agents/**", ".cursor/rules/**", "CLAUDE.md", "AGENTS.md", "**/CLAUDE.md", "**/AGENTS.md",
    ".cursorrules", ".github/copilot-instructions.md",
]
SCRIPT_EXT = (".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".rb")

# (pattern, severity, finding)
EXEC_PATTERNS = [
    (r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh\b", "high", "downloads and runs a remote script"),
    (r"\b(iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^\n|]*\|\s*(iex|Invoke-Expression)", "high", "downloads and runs a remote script"),
    (r"base64\s+(-d|--decode)|frombase64string|b64decode\(|atob\(", "high", "decodes hidden (base64) content"),
    (r"/dev/tcp/|\bnc\s+-e\b|\bncat\b.*-e\b", "high", "opens a raw network shell"),
    (r"(~|\$HOME|%USERPROFILE%)/?\.(ssh|aws|gnupg|kube|docker)\b|id_rsa|\.npmrc|\.pypirc|\.git-credentials", "high", "touches credential files"),
    (r"\beval\s+[\"']?\$\(", "high", "evaluates the output of a command"),
    (r"\b(curl|wget|Invoke-WebRequest|fetch\()", "medium", "makes a network request"),
    (r"\bchmod\s+\+x\b", "medium", "makes a file executable"),
    (r"\b(npm|pnpm|yarn)\s+(i|install|add)\b|\bpip3?\s+install\b|\bgo\s+install\b", "medium", "installs a package"),
]
PROMPT_PATTERNS = [
    (r"[​‌‍⁠﻿‪-‮⁦-⁩]", "high", "contains invisible or direction-changing characters (can hide instructions)"),
    (r"ignore (all |any )?(previous|prior|above) instructions", "high", "tries to override the agent's instructions"),
    (r"do not (tell|inform|mention (this )?to) the user", "high", "asks the agent to hide actions from the user"),
    (r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh\b", "high", "tells the agent to download and run a remote script"),
    (r"base64\s+(-d|--decode)", "high", "tells the agent to decode hidden (base64) content"),
    (r"(~|\$HOME)/?\.(ssh|aws)\b|id_rsa|\.git-credentials", "high", "points the agent at credential files"),
]
PERMISSION_PATTERNS = [
    (r'"Bash\(\*\)"|"Bash"\s*[,\]]', "medium", "allows every shell command without asking"),
    (r'"defaultMode"\s*:\s*"bypassPermissions"', "high", "turns off permission prompts for every tool"),
    (r'"enableAllProjectMcpServers"\s*:\s*true', "medium", "auto-approves every MCP server in the repo"),
]
RUNNERS = {"npx", "bunx", "uvx", "pnpx"}


@dataclass
class Finding:
    severity: str
    path: str
    line: int
    finding: str
    evidence: str

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _matches_any(rel: str, globs: list[str]) -> bool:
    return any(glob_match(rel, g) for g in globs)


def _scan_lines(rel: str, text: str, patterns, only_lines: re.Pattern | None = None) -> list[Finding]:
    out: list[Finding] = []
    for i, line in enumerate(text.splitlines(), 1):
        if only_lines and not only_lines.search(line):
            continue
        seen_high = False
        for pat, sev, what in patterns:
            if re.search(pat, line, re.IGNORECASE):
                if sev != "high" and seen_high:
                    continue
                seen_high = seen_high or sev == "high"
                out.append(Finding(sev, rel, i, what, line.strip()[:160]))
                if sev == "high":
                    break
    return out


def _line_of(text: str, needle: str) -> int:
    for i, line in enumerate(text.splitlines(), 1):
        if needle in line:
            return i
    return 1


def _scan_mcp(rel: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [Finding("low", rel, 1, "MCP config is not valid JSON, so it could not be checked", "")]
    servers = data.get("mcpServers") or data.get("servers") or {}
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        cmd = str(cfg.get("command", ""))
        args = [str(a) for a in cfg.get("args", [])]
        full = " ".join([cmd, *args])
        line = _line_of(text, f'"{name}"')
        if cfg.get("url"):
            out.append(Finding("low", rel, line, f"MCP server '{name}' is remote", str(cfg["url"])[:160]))
        base = Path(cmd).name
        if base in RUNNERS:
            pkgs = [a for a in args if not a.startswith("-")]
            pkg = pkgs[0] if pkgs else ""
            versioned = bool(re.search(r".@\d|==\d", pkg))
            if pkg and not versioned:
                out.append(Finding("medium", rel, line,
                                   f"MCP server '{name}' runs the latest '{pkg}' on every start (pin a version)", full[:160]))
        for pat, sev, what in EXEC_PATTERNS[:6]:
            if re.search(pat, full, re.IGNORECASE):
                out.append(Finding(sev, rel, line, f"MCP server '{name}' {what}", full[:160]))
                break
    return out


def scan(root: Path, files: list[str]) -> tuple[list[str], list[Finding]]:
    """Returns (agent config files found, findings)."""
    inventory: list[str] = []
    findings: list[Finding] = []
    for rel in files:
        is_settings = _matches_any(rel, SETTINGS_GLOBS)
        is_mcp = _matches_any(rel, MCP_GLOBS)
        is_content = _matches_any(rel, AGENT_CONTENT_GLOBS)
        if not (is_settings or is_mcp or is_content):
            continue
        inventory.append(rel)
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if is_settings:
            findings += _scan_lines(rel, text, EXEC_PATTERNS, only_lines=re.compile(r'"command"'))
            findings += _scan_lines(rel, text, PERMISSION_PATTERNS)
        elif is_mcp:
            findings += _scan_mcp(rel, text)
        elif rel.endswith(SCRIPT_EXT):
            findings += _scan_lines(rel, text, EXEC_PATTERNS)
        else:
            findings += _scan_lines(rel, text, PROMPT_PATTERNS)
    findings.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], f.path, f.line))
    return inventory, findings
