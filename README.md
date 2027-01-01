# DaDa DoT — public release v0.2

Offline, reproducible research components from the DaDa & Cyrus project. This release contains selected code, not the private operating system, account, agent memories, or the private production dashboard. The core and demonstration are offline; the optional DEMO quote-only reference requires separate user-owned configuration. Nothing executes orders.

## Included and tested
- `memory_core/`: exact MIT-licensed public DaDa Memory Core v0.1 files, including its original copyright and 10 tests.
- `protocol/`: local two-role commit/reveal, immutable decisions, WAIT/no-response separation, market-level joint approval (29 tests). The fixture is **synthetic**, deterministic and not observed market data. Local test keys are generated at runtime. This is not a production authentication service.
- `paper_eval/`: deterministic offline evaluation and reservation ledger (36 tests). Synthetic scenarios are unit tests, not historical or forward trading results.
- `shadow_research/`: offline synthetic event crossing and sampled-paper ledger with no network or order API.
- `metrics/` volatility regime and aligned intermarket metrics extracted from the independent specialist contracts. Their outputs are descriptive, not trade recommendations.
- `specialists/`: PAMS, MSL, VRM and IMA synthetic-only contract templates, new public example cards, and tests for each role. No original knowledge manifests or memories included.
- `gpt/`: proposed configuration and compact knowledge guide for a research-focused custom GPT. No live data or external actions.
- `live_quotes/`: generalized optional read-only DEMO FIX quote collector and owner-private snapshot relay reference; no deployed secrets or account identity.
- Public synthetic dashboard: https://dadadot-public-research-20270101.bluesardine512.chatgpt.site
- Related already-public project: [DaDa Memory Core](https://github.com/haxacyrus83/dada-memory-core).

## Run (Python 3.10+)
```
(cd memory_core && python -B -m unittest -q)
(cd protocol && python -B -m unittest -q)
(cd paper_eval && python -B -m unittest -q)
(cd metrics && python -B -m unittest -q)
(cd shadow_research && python -B -m unittest -q)
(cd dashboard && python -B -m unittest -q)
(cd specialists && python -B -m unittest -q)
```
Uses only the Python standard library. Run offline. Do not treat test prices, risk parameters, correlations or replay results as a validated strategy. Never infer profit or returns from a synthetic fixture.

## Clean-machine recovery
See [RECOVERY.md](RECOVERY.md) for a clean Python/Linux or desktop rebuild, separate from private recovery.

## Scope and future release inventory
The source of the full knowledge collections and operational memory journals is local and is not included in this candidate. The original Market Structure & Price Action (PAMS), Market Microstructure & Liquidity (MSL), Volatility & Regime (VRM), Intermarket Analysis (IMA), aggregate memory, need an independent public export, inspection and licensing review before publishing; the public dashboard is a standalone synthetic version. The private Astra implementations, third-party raw quote archives, live-account identifiers, network endpoints, deployment scripts, logs, SQLite ledgers, access tokens and secret material are intentionally not included. No model is embedded, and no claim is made of persistent or continuously running GPT identity.

License: MIT. Original MIT notice for the vendored Memory Core is retained in its directory.
