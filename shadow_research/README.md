# Shadow event and paper research

An offline subset of the prior cloud paper prototype, sanitized to accept only explicitly synthetic quote packets. It uses local SQLite; there is no market feed connection, webhook, email delivery, AI wake service, or broker order path. Tests demonstrate duplicate protection, actual sampling gaps in fixtures, one-shot crossings, stale quote handling, immutable decisions, and ambiguous virtual fills. Default database paths are local to this directory; run with a fresh copy. The old live credentials and historical archives are not included. Do not feed real quotes to this synthetic-only example or treat its results as performance.

```
python -B -m unittest -q
```
