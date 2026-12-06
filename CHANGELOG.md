# Changelog

## 0.9.1 (unreleased)


- Nothing changed yet.


## 0.9.0 (2026-12-06)

- Python 3.11 or newer is now required (#27)
- Transaction types are derived from ISO 20022 bank transaction codes, so
  card payments, ATM withdrawals, transfers, direct debits, fees and similar
  transactions get a proper OFX type instead of plain CREDIT/DEBIT (#27)
- Original currency and exchange rate of foreign currency transactions are
  read from the statement (#27)
- Transactions without a bank reference get a stable unique ID, and
  placeholder references such as NOTPROVIDED and NONREF are ignored (#27)
- Payee names are also found in the newer `Pty/Nm` location (#27)
- Transaction times and timezones are kept when the bank provides them;
  invalid or missing dates are reported as parse errors (#27)
- Package metadata moved to `pyproject.toml`. The plugin module is now
  `ofxstatement_iso20022.plugin` instead of
  `ofxstatement.plugins.iso20022`; code importing it directly must be
  updated. The plugin is still registered as `iso20022`.
- License metadata fixed: the package is GPL-3.0-only, and the license text
  is now included in the distribution.
- The source distribution now includes the changelog, license, ISO 20022
  schema and test samples, so the tests can be run from it.
- Development status raised from Alpha to Beta.
