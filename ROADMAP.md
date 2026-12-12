# Roadmap

Strictor is pre-alpha. This is what's done, what's next, and what's deliberately out of scope. Suggestions and pushback are welcome in [issues](https://github.com/kuma0177/strictor/issues).

## Done (v0.2)

- Rule files, regex and ast-grep checks, examples that `strictor test` runs
- Rule packs: `agent-shortcuts`, `secrets`, `boundaries`
- Lock rules for files agents may not change
- Claude Code hooks and plugin, git pre-commit hook, GitHub Action
- Reporting only problems a change introduces
- `strictor demo`, `import`, `doctor`, `explain`, `report`, `scan-agents`

## Next

1. **Confirm in real use.** Run the plugin in live Claude Code sessions and the Action on real pull requests, and fix whatever the simulated tests missed.
2. **PyPI release**, so `uvx strictor demo` and `pipx install strictor` work.
3. **Packs for common stacks**: Prisma and multi-tenant SQL, Stripe webhooks, Next.js auth, Django. Contributions especially welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
4. **Benchmark**: the same agent tasks run with rules only in `CLAUDE.md` and with Strictor, published with the method so anyone can rerun it.
5. **Better `import`**: fewer misclassified lines, and drafting checks for more of the "custom" ones.
6. **Hooks for other agents**: Codex and Cursor, once the Claude Code path is solid.

## Not planned

- Calling a model at check time. Checks stay deterministic, local and fast.
- Replacing security scanners or code review. Strictor enforces your own rules; use Semgrep, Snyk or your reviewer of choice alongside it.
- A hosted service in this repository.
