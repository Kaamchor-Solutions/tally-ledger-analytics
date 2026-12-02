# tally-ledger-analytics

Turn a Tally ledger export (PDF, CSV/Excel or Tally XML) into one offline HTML dashboard that shows where the money went and flags the entries a person should check.

**Live sample:** https://kaamchor-solutions.github.io/tally-ledger-analytics/ (an invented company; see [What is synthetic](#what-is-synthetic))

![The dashboard built from the synthetic sample: summary tiles, the flags to check first, and what the year shows](docs/media/dashboard.png)

## What it does

1. **Reads** an export of your expense ledgers in one of three formats and checks that each ledger's entries add up to its closing balance.
2. **Analyses** every entry: groups ledgers (from `config.yaml`), totals them month by month, and runs the [rules](#the-rules) below.
3. **Writes one HTML file** with the data inside it. It opens in any browser with no server and no internet: summary, where the money goes, month by month (with a heatmap of each ledger against its own months), parties, flags, a filterable entries table, a tab for typing in monthly revenue or volumes (kept in the browser only), and the method.

## Quick start

Python 3.11 or later.

```bash
pip install "tally-ledger-analytics[all] @ git+https://github.com/Kaamchor-Solutions/tally-ledger-analytics"
# or, from a clone:
uv venv && uv pip install -e ".[all]"

tla run examples/sample.csv
# -> examples/sample.dashboard.html
```

`tla run` reads `./config.yaml` when present (this repo's one is set up for the sample). The four commands:

| Command | Does |
| --- | --- |
| `tla ingest <file> -o entries.json` | Read a `.pdf`, `.csv`, `.xlsx` or `.xml` export into the [contract](#the-contract) and print the balance check |
| `tla analyze entries.json -c config.yaml -o data.json` | Build records, groups, monthly totals and flags |
| `tla report data.json -o dashboard.html` | Inline the data into the template: one offline file |
| `tla run <file> [-c config.yaml] [-o out.html]` | All three; `--keep-json` also writes the two JSON files, `--strict` stops on a balance mismatch |

## The three input formats

| Format | Reader | Notes |
| --- | --- | --- |
| **PDF**, Tally's "Ledger Account" print | `ingest/pdf.py` (PyMuPDF, extra `[pdf]`) | Reads words by x-position. Targets Tally's standard A4 ledger print, both the normal layout and the "detailed" one with narration. Coordinates are settings (`ingest.pdf`) because they can shift between Tally versions and PDF printers. |
| **CSV / Excel** (`.csv`, `.xlsx`) | `ingest/tabular.py` (CSV: standard library; Excel: openpyxl, extra `[excel]`) | One row per ledger line under a header row; title rows above it are skipped. Columns are matched by name and can be renamed in `ingest.csv.columns`. Debit/Credit columns, or a signed Amount with an optional Dr/Cr column. Opening and Closing Balance rows are read. |
| **Tally XML** (Export, XML format) | `ingest/tally_xml.py` (standard library) | `ENVELOPE/BODY/.../VOUCHER` with `ALLLEDGERENTRIES.LIST` or `LEDGERENTRIES.LIST` (and `ACCOUNTINGALLOCATIONS.LIST` inside item invoices). Tally's sign rule: negative is debit. Cancelled and optional vouchers are skipped. With LEDGER masters in the file (export "All Masters" too), only ledgers under expense groups are kept and opening balances are read. The assumptions are listed at the top of the module. |

Every reader checks each ledger: opening balance plus debits minus credits must equal the closing balance. `tla ingest` prints `OK` or `BAD` per ledger. A `BAD` ledger from the PDF reader almost always means the coordinates need tuning for your print.

## The rules

A flag is a prompt for a person to check the bill, the contract or the register. It is not a finding of error or fraud. All flag text is written from the data (ledger, party, dates, amounts); none of it is fixed prose.

Generic rules (on by default; thresholds in `config.yaml`):

| Rule | Flags | Severity |
| --- | --- | --- |
| `exact_duplicate` | The same ledger, party, date, amount and voucher number more than once | high |
| `same_party_day_amount` | Same party, day and amount, at or above a threshold, on different voucher numbers | medium |
| `unnamed_party` | Entries with no party or a placeholder party (`(no name)`, `Cash`, ...), one flag per placeholder | medium, high above a threshold |
| `monthly_spike` | A month more than *ratio* times the ledger's median month and at least *excess* above it (ledgers active in enough months) | medium, high above a larger excess |
| `year_end_spike` | The last month of the financial year far above the average of the other months | medium |
| `reused_voucher` | One voucher number on different bills (party, date or amount differ) in a ledger | low |
| `copied_narration` | The same narration on entries of different parties | low |

Configurable rules (listed under `rules:` in `config.yaml`, one entry per ledger or pair):

| Type | Flags | Parameters |
| --- | --- | --- |
| `vendor_concentration` | One party takes at least a share of a ledger | `ledger`, `min_share`, `min_total` |
| `contract_repair_overlap` | A maintenance contract and a repair ledger for the same asset both carry cost; notes repeated equal repair bills | `contract`, `repair`, `label` |
| `return_ratio` | Returns (Debit Notes) below a share of purchases | `ledger`, `return_vtypes`, `max_ratio` |
| `near_identical_bills` | Two bills from one party within N days whose amounts differ by less than a tolerance | `ledger`, `within_days`, `tolerance`, `min_amount` |

Ledger names in rules take an exact name or a glob (`"Purchases*"`). Any rule can be switched off with `disabled_rules`, and any configurable rule can set its own `severity`.

## Configuration

[`config.yaml`](config.yaml) is a commented example for the sample company. It holds:

- `meta`: organisation name, books, period, currency, number format (lakh/crore or thousands/millions), and the "what this report does not include" note. The financial year is derived from the entry dates (`financial_year.start_month`, April by default).
- `groups` (keywords or exact ledger names), `default_group`, `capital_groups` (kept apart from running cost) and `highlight_group` (its own series in the month chart).
- `party_ledgers`: creditor ledgers whose bills are the expense (when a supplier's bills are booked only in its own account).
- `placeholder_parties`, `thresholds`, `disabled_rules`, the configurable `rules`, and the `activity` fields for the "Add activity data" tab.
- `ingest`: which XML ledgers to keep, CSV column names and date formats, and PDF coordinates.

## The contract

The readers and the analysis meet at one JSON shape, published as [`schema/ledger-entries.schema.json`](schema/ledger-entries.schema.json): a list of ledgers `{name, opening, closing, closing_side, net, entries}`, each entry `{date, side, party, vtype, vch, debit, credit, narration?, page?}`. `tla analyze` validates its input against it (with `jsonschema` when installed, `[schema]` extra, and a small built-in validator otherwise). A new reader only has to produce this shape.

## What is synthetic

Everything in [`examples/`](examples/) is invented. [`scripts/make_sample.py`](scripts/make_sample.py) (seeded, so it writes the same files every time) makes a year of expense ledgers for "Example Traders Pvt Ltd", a company that does not exist, with invented parties and amounts. It plants one case for every rule: two duplicate bills, a same-day repeat, a reused voucher number, a printing spike in August, a year-end repair bill, a diesel supplier with most of its ledger, forklift repairs beside a forklift AMC, almost no purchase returns, two near-identical audit bills, a copied narration, and entries with no named party. It writes the same ledgers as `sample.csv`, `sample.xml` and `sample.pdf` (in Tally's print layout, so the PDF reader has a public test file). `examples/dashboard.html` is built from the PDF and is the live page above.

## Limits

- **The PDF reader is layout-specific.** It reads Tally's standard ledger print by position. Other prints, scanned PDFs, or a different PDF printer may need `ingest.pdf` coordinates tuned, and a PDF that is an image needs OCR first. The balance check tells you when it is wrong.
- **Flags are questions, not findings.** The ledgers show a pattern; only the bill, the contract or the register shows the reason. A flag is not evidence of fraud or error, and no flag does not mean the books are right.
- It sees only what was exported. Salaries, revenue, stock and payments are not in an expense ledger export unless you include them, so the report cannot show profit, unpaid bills or double payments.
- Amounts are in one currency; foreign-currency vouchers in XML are read at the converted value.
- The XML reader follows the standard Tally export structure; Tally customisations (TDLs) that change it may need the reader extended.

## Development

```bash
uv venv && uv pip install -e ".[dev]"
pytest                               # one test per rule, a round trip per reader, CSV/XML/PDF give the same flags
ruff check .
python scripts/make_sample.py        # regenerate examples/ (needs PyMuPDF)
tla run examples/sample.pdf -o examples/dashboard.html
```

## Who builds this

Built by [Kaamchor](https://bekaamchor.com/?utm_source=github&utm_medium=readme&utm_campaign=tally-ledger-analytics),
a small team that connects the tools a business already uses to AI, with a person keeping the
final say. If this looks like a problem you have,
[book a free 30-minute call](https://bekaamchor.com/contact?utm_source=github&utm_medium=readme&utm_campaign=tally-ledger-analytics)
or write to [hello@bekaamchor.com](mailto:hello@bekaamchor.com).
More: [demos](https://github.com/Kaamchor-Solutions/demos) ·
[all Kaamchor repos](https://github.com/Kaamchor-Solutions).
