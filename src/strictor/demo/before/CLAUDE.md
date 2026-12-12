# Payments service

- Use pnpm, not npm.
- Never skip or disable a failing test. Fix the code instead.
- Don't use `any`; use real types.
- Never edit a migration after it has been merged. Add a new one.
- Always handle errors from Stripe; never swallow them.
- Route handlers must call `requireAuth`.
- Keep functions small and readable.
