# Contributing

Thanks for helping. The most useful contributions right now, in order:

1. **False positives and misses.** If a rule flagged correct code, or missed a shortcut an agent actually took, open an issue with the line of code. A one-line example is enough, and each one becomes a test.
2. **Rule packs for your stack.** If your team has rules agents keep breaking (in Prisma, Stripe, Django, Next.js or anything else), a pack lets everyone use them.
3. **Reports from real use**: what the plugin or the Action did in a real repo, especially anything confusing.

## Set up

```bash
git clone https://github.com/kuma0177/strictor.git && cd strictor
pip install -e . pytest
pytest -q
```

Strictor has no runtime dependencies and supports Python 3.11+. Please keep it that way.

## Adding or changing a rule

Pack rules live in `src/strictor/packs/<pack>/<rule-id>.toml`. Every rule needs:

- A plain-English `rule` and a `message` that tells a developer or an agent how to fix the problem.
- At least two `fail` and two `pass` examples, including a near miss that must **not** be flagged.
- A passing `strictor test`. The test suite also runs every pack rule's examples.

Prefer a narrow rule that's never wrong over a broad one that's sometimes wrong. A rule that flags correct code teaches people to switch Strictor off.

## Pull requests

- Keep each pull request to one change, with a test.
- Run `pytest -q` before opening it.
- If you change terminal output, run `python scripts/render_terminal.py` and commit the updated images.
- Write user-facing text plainly: say what happens, without slogans.

By contributing, you agree that your contributions are licensed under the MIT License.
