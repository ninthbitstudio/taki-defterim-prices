# Data license and attribution

This file covers the published data under `public/` (the JSON files served at `/v1/`). The scripts and workflows are
licensed separately under the MIT license (see `LICENSE`).

## What the data is

| Series | How it is made | Underlying source |
|---|---|---|
| `eur_try` | TRY per euro, the ECB euro foreign exchange reference rate, republished unchanged apart from the old-lira conversion below | European Central Bank |
| `usd_try` | **Calculated**: `eur_try / (USD per euro)`, both ECB reference rates | European Central Bank |
| `gold_gram_24k` | **Calculated**: `XAU/USD x usd_try / 31.1034768`, rounded to 2 decimals | XAU/USD from `fawazahmed0/exchange-api` (CC0) and the ECB rates above |

Before 2005 the ECB published the Turkish lira as `TRL` (old lira). These values are divided by 1,000,000 to obtain new
lira (TRY). This conversion is a modification of the source data.

## ECB data

Source: European Central Bank, euro foreign exchange reference rates,
<https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html>.

The ECB makes these statistics available free of charge for any later use, commercial or not, on the condition that the
source is quoted and that the statistics are not modified; changed or derived information must be clearly marked as
such. `usd_try`, `gold_gram_24k` and the TRL conversion are derived or modified values, calculated by this project; they
are not published by the ECB and carry no endorsement by it. The ECB reference rates are free of charge at
<https://www.ecb.europa.eu> . Required attribution: **Source: ECB statistics.**

## Ounce gold price

Source: `fawazahmed0/exchange-api`, <https://github.com/fawazahmed0/exchange-api>, released under CC0 1.0 (public domain
dedication). No attribution is required; it is given here for transparency.

## This project's own contribution

The file format, the selection and the derivation method are dedicated to the public domain under CC0 1.0 to the
extent that they are protectable. This does not change the terms of the source data above.

## Disclaimer

For information purposes only. The values are approximate reference values, not offers, and not investment advice.
Jewellers, banks and exchanges quote different prices. Use at your own risk.
