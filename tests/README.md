# End-to-end tests

The suite uses the canonical fixtures under `data/fixture/` and has two layers:

- Playwright tests exercise the real Vite UI, FastAPI upload/preflight endpoints,
  and task persistence.
- Python acceptance tests exercise T47 document workflows and reopen every
  generated artifact.

## Run locally

```powershell
uv sync
pnpm --dir frontend install
pnpm --dir tests install
pnpm --dir tests exec playwright install chromium
pnpm --dir tests test
uv run pytest tests/e2e
```

Playwright starts both services on isolated ports (`18000` for FastAPI and
`15173` for Vite) and creates its own migrated SQLite database under
`tests/.artifacts/`.
