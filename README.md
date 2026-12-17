# taki-defterim-prices

Static price data for the Android app **Takı Defterim** (jewellery and gift ledger, Turkey). A scheduled GitHub Actions
workflow reads public reference data, derives a few numbers, checks them and publishes small JSON files on GitHub Pages.
The app downloads these files; nothing is sent back. **There is no server, no account, no API key and no user data in
this repository.**

For information purposes only. The values are approximate reference values, **not investment advice**, not offers, and
not the prices a jeweller or bank will quote.

## Published files

| File | Content |
|---|---|
| `https://<owner>.github.io/taki-defterim-prices/v1/latest.json` | newest value of each series, the last 31 business days, and a pointer to the archive |
| `https://<owner>.github.io/taki-defterim-prices/v1/history/daily.json` | all ECB business days since 1999-01-04 in one compact table |

Fallback address (jsDelivr, purged after every publication):
`https://cdn.jsdelivr.net/gh/<owner>/taki-defterim-prices@main/public/v1/latest.json`.

### Format (version 1)

UTF-8 JSON. Numbers are **decimal strings** with a dot and at most 6 decimals; dates are `YYYY-MM-DD` (ECB business
day); times are ISO-8601 UTC. `schemaVersion` is `1`; clients ignore unknown fields; a breaking change would use `/v2/`.
JSON Schemas: [`schema/v1`](schema/v1).

`latest.json`: `schemaVersion`, `updatedAt` (when the sources were read), `quotes[]` (`instrument`, `date`, `value`,
`source`; each series with its own date), `recent` (`columns` + `rows`, last 31 business days), `archive` (`path`,
`revision`, `firstDate`, `lastDate`, `goldFirstDate`, `sha256`, `sizeBytes`).

`history/daily.json`: `schemaVersion`, `updatedAt`, `revision`, `columns` (`date`, `eur_try`, `usd_try`,
`gold_gram_24k`), `rows` (one array per business day, `null` = no value). `revision` changes only when past data is
corrected, not when a day is appended.

| Series | Meaning |
|---|---|
| `eur_try` | TRY per 1 EUR |
| `usd_try` | TRY per 1 USD, calculated as `eur_try / (USD per EUR)` |
| `gold_gram_24k` | TRY per gram of 24 karat gold, calculated as `XAU/USD x usd_try / 31.1034768` (2 decimals) |

There is one reference value per series (no buy/sell spread).

## Sources and attribution

| Data | Source | Terms |
|---|---|---|
| Euro foreign exchange reference rates (USD, TRY) | **European Central Bank (ECB)**, <https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html>; files `eurofxref-hist-90d.xml`, `eurofxref-daily.xml`, `eurofxref-hist.zip` | Free of charge, source must be quoted, changed or derived data must be marked. **Source: ECB statistics.** `usd_try`, `gold_gram_24k` and the old-lira conversion are calculated by this project and not published by the ECB. The ECB data is free at <https://www.ecb.europa.eu>. |
| Ounce gold price (XAU/USD) and a USD/TRY value used only for a cross check | **fawazahmed0/exchange-api**, <https://github.com/fawazahmed0/exchange-api> | CC0 1.0 |

Before 2005 the ECB published the Turkish lira as `TRL` (old lira); these values are divided by 1,000,000. Gold exists
from 2024-03-04 only (the exchange-api archive starts on 2024-03-02). See [`DATA_LICENSE.md`](DATA_LICENSE.md).

## How a run works

1. Read the ECB rates (`eurofxref-hist-90d.xml`, so a missed run catches up; `eurofxref-daily.xml` as fallback).
2. For each new ECB day read the exchange-api files (CDN, then the `pages.dev` mirror) and derive the numbers.
3. Checks (all in [`price_service/validate.py`](price_service/validate.py)):
   * **C1** exchange-api USD/TRY differs from the ECB cross rate by more than 2 %: that day's gold is not published
     (rates are; a warning is shown; the next runs retry the last 7 days).
   * **C2** any value moved more than 15 % against the previous published day: **nothing is published**, the job fails.
   * **C3** a value is missing, not positive or implausible (rates 0.1 - 1000, XAU/USD 500 - 20,000): nothing is
     published, the job fails.
4. Only if everything passed, the files are written (atomically), committed to `main` (only `public/`), deployed to
   Pages and the jsDelivr cache is purged. A failed job sends the repository owner an e-mail from GitHub.

## Recovery after a real market move (check C2 stuck)

A real move of more than 15 % in one day makes check C2 fail on every run, so nothing new is published. The service does
not heal itself on purpose: a person has to confirm the move.

1. Open the failed `update-prices` run and read the `C2: ... on YYYY-MM-DD` line. Note the date.
2. Confirm that the move is real (for example on the ECB website or in the news). If it is a data error, do nothing:
   the source usually corrects itself, and the next scheduled run publishes.
3. Actions, `update-prices`, **Run workflow**, enter that date as `accept_change_on` (format `YYYY-MM-DD`).
   Check C2 is skipped for that single day (rates and gold); C3 and all other days are still checked. The value is
   passed through an environment variable and validated twice (shell and Python).
4. If the gold value of that day was empty in that run (a warning says so), run the workflow again with the same date,
   otherwise the next gold check compares it with the old level and stops again.
5. Leave the input empty again for normal runs. The run prints a warning that C2 was skipped.

Locally: `python -m price_service update --public public --accept-change-on YYYY-MM-DD`.

## Run it yourself

Python 3.11+, standard library only (no `pip install`).

```sh
python -I -m unittest discover -s tests -t .      # offline tests, no network
python -m price_service backfill --public public  # network: rebuild the archive
python -m price_service update --public public    # network: append new days
python -m price_service check --public public     # offline: validate published files
python -m price_service backtest                  # network: exchange-api date alignment measurement
```

## Workflows

| Workflow | Trigger | Purpose |
|---|---|---|
| `update-prices` | cron (UTC) `23 6 * * 1-6`, `37 15 * * 1-5`, `13 19 * * 1-5` (= 09:23, 18:37, 22:13 Turkey time) and manual | update, check, commit `public/`, deploy Pages, purge jsDelivr |
| `backfill` | manual | rebuild the whole archive (run once after creating the repository) |
| `ci` | pull requests | offline tests and schema check |
| `backtest-alignment` | manual | measure whether the exchange-api file of day D or D+1 matches the ECB rate |

All third-party actions are pinned to commit SHAs (kept current by Dependabot). No secrets are used; the workflows use
the built-in `GITHUB_TOKEN` with the least permissions each job needs. The only direct pushes to `main` are the bot's
`data: ...` commits, which touch `public/` only; code changes go through pull requests.

## One-time setup (repository owner)

1. Create the public repository, copy this folder's contents to its root, push to `main`.
2. Settings, Pages, Source: **GitHub Actions**. If `main` is protected, allow the bot's data commits.
3. Run the `backfill` workflow, then check that `https://<owner>.github.io/taki-defterim-prices/v1/latest.json` loads.
4. From then on `update-prices` runs on its own.

## Privacy

The repository contains scripts, workflows and public market data only. The app sends the same two plain HTTPS GET
requests whoever the user is (no identifier, cookie or query). GitHub Pages and jsDelivr can see the IP address of
requests, like any website.

## License

Scripts and workflows: MIT ([`LICENSE`](LICENSE)). Data: see [`DATA_LICENSE.md`](DATA_LICENSE.md).
