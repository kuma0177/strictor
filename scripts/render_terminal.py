"""Render real `strictor` terminal output (with ANSI colors) into SVG screenshots for the README.

    python scripts/render_terminal.py

Runs the commands against examples/saas-api and writes docs/assets/term-*.svg.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "examples" / "saas-api"
SESSION = ROOT / "examples" / "agent-session"
ASSETS = ROOT / "docs" / "assets"

BG, FG, DIM, BAR = "#0d1117", "#e6edf3", "#8b949e", "#161b22"
COLORS = {"31": "#ff7b72", "32": "#3fb950", "33": "#d29922", "34": "#58a6ff", "35": "#d2a8ff",
          "36": "#79c0ff", "90": "#8b949e"}
CHAR_W, LINE_H, FONT = 8.4, 20, 14
ANSI = re.compile(r"\x1b\[([\d;]*)m")


def spans(line: str) -> str:
    out, pos, fg, bold, dim = [], 0, None, False, False
    for m in ANSI.finditer(line + "\x1b[0m"):
        text = line[pos:m.start()] if m.start() <= len(line) else ""
        if text:
            style = []
            color = fg or (DIM if dim else FG)
            style.append(f'fill="{color}"')
            if bold:
                style.append('font-weight="700"')
            if dim and not fg:
                style.append('opacity="0.85"')
            out.append(f"<tspan {' '.join(style)}>{html.escape(text)}</tspan>")
        for code in (m.group(1) or "0").split(";"):
            if code in ("0", ""):
                fg, bold, dim = None, False, False
            elif code == "1":
                bold = True
            elif code == "2":
                dim = True
            elif code in COLORS:
                fg = COLORS[code]
        pos = m.end()
    return "".join(out)


def render(prompt: str, output: str, title: str) -> str:
    lines = [f"\x1b[32m❯\x1b[0m \x1b[1m{prompt}\x1b[0m", *output.rstrip("\n").split("\n")]
    plain = [ANSI.sub("", ln) for ln in lines]
    width = int(max(len(p) for p in plain) * CHAR_W + 48)
    width = max(width, 560)
    height = 44 + len(lines) * LINE_H + 20
    rows = [
        f'<text x="24" y="{60 + i * LINE_H}" xml:space="preserve">{spans(ln)}</text>'
        for i, ln in enumerate(lines)
    ]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">
<title>{html.escape(title)}</title>
<rect width="{width}" height="{height}" rx="10" fill="{BG}"/>
<rect width="{width}" height="32" rx="10" fill="{BAR}"/><rect y="22" width="{width}" height="10" fill="{BAR}"/>
<circle cx="20" cy="16" r="6" fill="#ff5f57"/><circle cx="40" cy="16" r="6" fill="#febc2e"/><circle cx="60" cy="16" r="6" fill="#28c840"/>
<text x="{width / 2}" y="20" text-anchor="middle" fill="{DIM}" font-family="ui-sans-serif, -apple-system, Segoe UI, sans-serif" font-size="12">{html.escape(title)}</text>
<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="{FONT}">
{chr(10).join(rows)}
</g>
</svg>
"""


def run(args: list[str], stdin: str | None = None, stderr: bool = False, cwd: Path = DEMO) -> str:
    env = {**os.environ, "FORCE_COLOR": "1"}
    env.pop("NO_COLOR", None)
    res = subprocess.run(["strictor", *args], cwd=cwd, input=stdin, capture_output=True, text=True, env=env)
    return res.stderr if stderr else res.stdout


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    shots = {
        "term-check.svg": ("strictor check", run(["check"]), "strictor check: the demo repo"),
        "term-scan.svg": ("strictor scan-agents", run(["scan-agents"]), "strictor scan-agents: security pack"),
    }
    # The hook reports only what an edit introduces, so replay an edit in a throwaway git copy of the demo.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "saas-api"
        shutil.copytree(DEMO, work)
        git = ["git", "-c", "user.email=d@d", "-c", "user.name=d"]
        subprocess.run([*git, "init", "-q"], cwd=work, check=True)
        subprocess.run([*git, "add", "-A"], cwd=work, check=True)
        subprocess.run([*git, "commit", "-qm", "init", "--no-verify"], cwd=work, check=True)
        target = work / "src/billing/invoices.ts"
        target.write_text(target.read_text() + '\nexport async function listInvoices() {\n'
                          '  return db.query("SELECT * FROM invoices ORDER BY created_at DESC");\n}\n')
        event = json.dumps({"cwd": str(work), "tool_name": "Edit", "tool_input": {"file_path": str(target)}})
        agent = run(["hook", "post-edit"], stdin=event, stderr=True, cwd=work)
        shots["term-agent.svg"] = ("# Claude adds listInvoices() to src/billing/invoices.ts, then reads:", agent,
                                   "What the agent reads after its edit")
        demo_dir = Path(tmp) / "strictor-demo"
        demo = run(["demo", "--dir", str(demo_dir)], cwd=Path(tmp))
        shots["term-demo.svg"] = ("strictor demo", demo.replace(str(demo_dir), "/tmp/strictor-demo"),
                                  "strictor demo")
    shots["term-shortcuts.svg"] = ("strictor check", run(["check"], cwd=SESSION),
                                   "strictor check: code from an agent session")
    mig = SESSION / "db/migrations/0003_create_invoices.sql"
    deny = run(["hook", "pre-tool"], cwd=SESSION, stdin=json.dumps(
        {"cwd": str(SESSION), "tool_name": "Edit", "tool_input": {"file_path": str(mig)}}))
    reason = json.loads(deny)["hookSpecificOutput"]["permissionDecisionReason"]
    shots["term-lock.svg"] = ("# Claude tries to edit db/migrations/0003_create_invoices.sql",
                              "\x1b[31mEdit denied by PreToolUse hook\x1b[0m\n" + reason.replace(". ", ".\n", 1),
                              "What the agent sees when it edits a locked file")
    for name, (prompt, output, title) in shots.items():
        (ASSETS / name).write_text(render(prompt, output, title), encoding="utf-8")
        print("wrote", ASSETS / name)


if __name__ == "__main__":
    main()
