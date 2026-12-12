---
description: Set up Strictor in this repo, starting from the rules already in CLAUDE.md
---
Set up Strictor in the current repository. Use the bundled launcher for every command:
`"${CLAUDE_PLUGIN_ROOT}/scripts/strictor"`.

1. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/strictor" init`. This creates `.strictor/rules/` with a secrets rule.
2. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/strictor" import` to see which instructions in CLAUDE.md, AGENTS.md or
   Cursor rules map to ready-made rules. Show the user the result and ask before running it again with `--add`.
3. Ask the user whether to add the `agent-shortcuts` pack (skipped tests, placeholder code, `@ts-ignore`, empty
   catch blocks) and the `boundaries` pack (locks committed migrations, CI workflows, generated code). Add the
   ones they choose with `"${CLAUDE_PLUGIN_ROOT}/scripts/strictor" add --pack NAME`.
4. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/strictor" install --no-claude` to add the git pre-commit hook (this plugin
   already provides the Claude Code hooks). Mention that the git hook needs `strictor` on PATH
   (`pipx install git+https://github.com/kuma0177/strictor.git`); without it, commits aren't checked.
5. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/strictor" check` and summarize the result in a few lines. Explain that these
   are existing problems: the hooks and the commit check only report problems that a change introduces.
6. Tell the user to commit the `.strictor/` folder so the rules apply to everyone.

Do not edit files in `.strictor/` yourself after setup; Strictor's hooks deny agent edits there.
