# fee-tolerance-check

Compute TRID zero-tolerance and 10 percent tolerance cures from one fee CSV, with the rule behind each line.

[![Checks](https://github.com/bde-labs/fee-tolerance-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/fee-tolerance-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/fee-tolerance-check fee-tolerance-check FEES.csv

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/fee-tolerance-check
fee-tolerance-check FEES.csv

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/fee-tolerance-check.git && cd fee-tolerance-check
python3 -B -m fee_tolerance_check samples/ok.csv
bash check
```

Output of `python3 -B -m fee_tolerance_check samples/ok.csv` (exit code 0):

```text
summary: zero-tolerance excess 0.00, ten-percent excess 0.00, total 0.00 in 7 rows
```

Output of `python3 -B -m fee_tolerance_check samples/cfpb-examples.csv` (exit code 1):

```text
row 4: F-04: zero-tolerance: 2050.00 is above the baseline 2000.00 by 50.00
row 5: F-05: zero-tolerance: credit fell from 750.00 to 500.00 by 250.00
total: ten-percent: actual 1110.00 is above 110 percent of the estimated 1000.00, which is 1100.00, by 10.00
summary: zero-tolerance excess 300.00, ten-percent excess 10.00, total 310.00 in 5 rows
```

## Usage and rules

Use synthetic data only. This is decision support for test data only, not legal advice or a compliance determination. The tool does not decide whether shopping was permitted, whether a changed circumstance occurred, or whether an estimate met the best information reasonably available standard; these are inputs. Timing and business-day rules under 12 CFR 1026.19(e)(4) and state rules are out of scope.

Run from this directory:

```sh
python3 -B -m fee_tolerance_check [--explain] [--stated-excess AMOUNT] FILE
```

Use `-` for standard input. Exit 0 means no findings or excess mismatch, 1 means findings or totals were reported, and 2 means invalid input or command arguments. Enter lender_credit amounts as positive credit amounts. The 10 percent excess is rounded up to the cent. For the 10 percent aggregate, `changed_circumstance` (12 CFR 1026.19(e)(3)(iv)(A)) and `eligibility` (12 CFR 1026.19(e)(3)(iv)(B)) revisions reset baselines only when they increase the aggregate by more than 10 percent; `consumer_request`, `expiration`, and `construction_delay` reset baselines directly. `rate_lock` revisions (12 CFR 1026.19(e)(3)(iv)(D)) apply to lender credits and prepaid interest (unless marked `rate_dependent=N`) and any other charge explicitly marked `rate_dependent=Y` (optional CSV column; `Y`, `N`, or empty). Because the CSV does not record event timing, revisions whose aggregate baseline depends on event order produce a `total: revision-order-unknown:` line showing that the aggregate excess is provisional. A fee paid to government whose kind is neither recording_fee nor transfer_tax is treated as unlimited. A fee paid to the creditor or broker is zero tolerance even when the service is not required (12 CFR 1026.19(e)(3)(i)); an optional service paid to a third party or an affiliate is unlimited (12 CFR 1026.19(e)(3)(iii)(B)). Lender credits are compared in aggregate with the revised total when a revision is valid. A valid revision that lowers a credit always replaces it. A revision that raises a credit replaces it only for `rate_lock`; for other reasons the original credit stays the baseline, because a revision counts only to the extent it increased the charge (comment 19(e)(3)(iv)-2). For rows revised for reasons other than `rate_lock`, this is decided on their aggregate, so a reallocation such as 500+500 revised to 300+700 keeps a 1000 baseline.

See [12 CFR 1026.19(e)(3)](https://www.ecfr.gov/current/title-12/chapter-X/part-1026/section-1026.19) and the [official interpretations](https://www.ecfr.gov/current/title-12/chapter-X/part-1026/appendix-Supplement%20I%20to%20Part%201026), comments 19(e)(3)(i)-1, -5, -7; 19(e)(3)(ii)-1 to -6; and 19(e)(3)(iv)-1, -2.

## Contributing

Bug reports and rule ideas are welcome in [issues](https://github.com/bde-labs/fee-tolerance-check/issues). Questions and usage notes go in [discussions](https://github.com/bde-labs/fee-tolerance-check/discussions). Run `bash check` before you open a pull request; it runs the unit tests and the bundled samples.
