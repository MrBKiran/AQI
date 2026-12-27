# Contributing

Issues and pull requests are welcome.

1. Install with `pip install -e ".[dev]"`.
2. Run `ruff check .` and `pytest` before opening a pull request. Tests use synthetic data and need no account.
3. Never commit data, credentials or `config.json`. Several sources forbid redistribution (see [docs/data_sources.md](docs/data_sources.md)).
4. Report real results together with the config, period, data versions and commit that produced them. Never present synthetic results as findings.
5. Do not tune on the temporal hold-out period.
6. A new data source needs an entry in `docs/data_sources.md` with its licence, access steps and citation.
