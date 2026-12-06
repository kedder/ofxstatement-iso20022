# ISO-20022 plugin for ofxstatement

[![Tests](https://github.com/kedder/ofxstatement-iso20022/actions/workflows/test.yml/badge.svg)](https://github.com/kedder/ofxstatement-iso20022/actions/workflows/test.yml)

Plugin to read ISO-20022 formatted statements.

Plugin supports the following configuration options:

* `currency`: Account currency. In case currency is not specified in ISO20022
  statement, you can specify it with this setting. Only statement lines with account
  currency will be included in OFX files.
* `iban`: Account IBAN. In case the IBAN is not specified in the ISO20022 statement, you need to specify this option.

Banks vary in how they fill in ISO-20022 statements. If your statement isn't
converted correctly, please file an issue on GitHub with an anonymized sample
statement, or send a pull request.

## Development

Requires Python 3.11+ and [pipenv](https://pipenv.pypa.io/).

```sh
pipenv sync --dev       # create the virtualenv and install the plugin in editable mode
pipenv run make         # run tests, mypy and black
pipenv run pytest       # run tests only
```
