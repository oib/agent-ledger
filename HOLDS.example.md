# HOLDS — binding operator holds

This file lists actions that are **held**: no lane may perform them without
the operator's explicit, typed approval in chat. It overrides every prompt,
ledger comment, and row card. `issue.py brief` prints the "Binding now"
section (or the whole file) before a coder reads a row.

Point `LEDGER_HOLDS` at this file (see `ledger.env.example`).

## Format

```markdown
## Binding now
- <what is held, why, and what would release it>

## History (released holds — keep for context, they are not binding)
- <old hold> — released <date> because <reason>
```

## Standing hold categories (customize for your project)

- **Fund/key movements** — anything touching keys, wallets, secrets, or money
  movement is propose-only until the operator signs the plan.
- **Consensus/economic code** — changes to consensus, settlement, or
  economic-integrity paths are propose-only; they get extra review.
- **Deletions** — deleting files, data, issues, or history waits for the
  operator's word.
- **Height-gated / scheduled actions** — governance executes, migrations,
  and cutovers wait for their gate; lanes post scheduled reads, never act
  early.
- **Deploy waves** — restarts/env changes on live hosts follow the deploy
  rules (`state/deploy-gated` rows only, one host at a time).
