# Contributing

Issues and pull requests are welcome.

- Set up with `uv venv && uv pip install -e ".[dev]"`, then run `pytest` and `ruff check .` before opening a pull request.
- A new reader should emit the contract in `schema/ledger-entries.schema.json` and come with a round-trip test.
- A new rule should write its flag text from the data (no fixed names or amounts) and come with a planted case in `scripts/make_sample.py` and a test.
- Never attach real ledgers, exports or dashboards built from them to an issue or pull request. Reproduce problems with the synthetic sample or invented data.
