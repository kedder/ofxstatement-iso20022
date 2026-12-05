import os
import datetime
from decimal import Decimal

import pytest

from ofxstatement import exceptions
from ofxstatement.ui import UI
from ofxstatement.plugins.iso20022 import Iso20022Plugin

HERE = os.path.dirname(__file__)
SAMPLES_DIR = os.path.join(HERE, "samples")


def test_parse_transaction_types() -> None:
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "transaction_types.xml"))

    stmt = parser.parse()

    assert [line.trntype for line in stmt.lines] == [
        "POS",
        "SRVCHG",
        "ATM",
        "ATM",
        "XFER",
        "PAYMENT",
        "SRVCHG",
        "CASH",
        "CREDIT",
        "DIRECTDEP",
        "DIRECTDEBIT",
        "DEBIT",
        "CREDIT",
        "OTHER",
    ]
    ids = [line.id for line in stmt.lines]
    assert len(set(ids)) == len(ids)


def test_parse_simple() -> None:
    # GIVEN
    plugin = Iso20022Plugin(UI(), {})

    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "simple.xml"))

    # WHEN
    stmt = parser.parse()

    # THEN
    assert stmt is not None

    assert stmt.account_id == "LT000000000000000000"
    assert stmt.currency == "EUR"
    assert stmt.bank_id == "AGBLLT2XXXX"
    assert stmt.end_balance == Decimal("125.52")
    assert stmt.end_date == datetime.datetime(
        2015, 12, 31, tzinfo=datetime.timezone.utc
    )
    assert stmt.start_balance == Decimal("306.53")
    assert stmt.start_date == datetime.datetime(
        2015, 12, 1, tzinfo=datetime.timezone.utc
    )

    assert len(stmt.lines) == 4

    assert all(l.amount for l in stmt.lines)

    line0 = stmt.lines[0]

    assert line0.amount == Decimal("-0.29")
    assert line0.memo == "Sąskaitos aptarnavimo mokestis"
    assert line0.date_user == datetime.datetime(
        2016, 1, 1, tzinfo=datetime.timezone.utc
    )
    assert line0.date == datetime.datetime(2015, 12, 31, 0, 0)
    assert line0.payee == "AB DNB Bankas"
    assert line0.refnum == "FC1261858984"
    assert line0.id == "FC1261858984"
    assert line0.trntype == "DEBIT"


def test_parse_unconfigured_currency() -> None:
    # GIVEN
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "gcamp6.xml"))

    # WHEN
    with pytest.raises(exceptions.ParseError):
        stmt = parser.parse()


def test_parse_original_currency_real() -> None:
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(
        os.path.join(SAMPLES_DIR, "camt053_pruned_anonymized.xml")
    )

    stmt = parser.parse()

    assert len(stmt.lines) == 13
    assert [
        (line.trntype, line.id, line.payee) for line in stmt.lines
    ] == [
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0002", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0004", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0006", None),
        ("CREDIT", "SAMPLE-ACCTSVCRREF-0008", "Sample entity 002"),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0010", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0012", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0014", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0016", None),
        ("PAYMENT", "SAMPLE-ACCTSVCRREF-0018", "Sample entity 004"),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0020", None),
        ("PAYMENT", "SAMPLE-ACCTSVCRREF-0022", "Sample entity 005"),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0024", None),
        ("DEBIT", "SAMPLE-ACCTSVCRREF-0026", None),
    ]
    foreign_currency_lines = [
        line for line in stmt.lines if line.orig_currency is not None
    ]
    assert len(foreign_currency_lines) == 1

    line = foreign_currency_lines[0]
    assert line.orig_currency is not None
    assert line.orig_currency.symbol == "EUR"
    assert line.orig_currency.rate == Decimal("0.9272")
    assert line.amount == Decimal("357.10")
    assert line.date == datetime.datetime(2025, 2, 6, tzinfo=datetime.timezone.utc)
    assert line.date_user == datetime.datetime(
        2025, 2, 6, tzinfo=datetime.timezone.utc
    )
    assert line.memo == "Sample transaction detail 004"
    assert line.payee == "Sample entity 002"
    assert line.refnum == "SAMPLE-ACCTSVCRREF-0008"
    assert line.check_no is None
    assert line.trntype == "CREDIT"
    assert line.id == "SAMPLE-ACCTSVCRREF-0008"


def test_parse_original_currency_fake() -> None:
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "foreign_currency.xml"))

    stmt = parser.parse()

    assert len(stmt.lines) == 2
    for line, expected_id in zip(
        stmt.lines, ("txamt-ref", "1a25ae8bb93c6ace604d70cc4a00d8726497dfc4")
    ):
        assert line.orig_currency is not None
        assert line.orig_currency.symbol == "EUR"
        assert line.orig_currency.rate == Decimal("0.9272")
        assert line.id == expected_id


def test_parse_date_and_datetime_formats() -> None:
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "date_formats.xml"))

    stmt = parser.parse()

    expected_dates = [
        datetime.datetime(2025, 2, 1, tzinfo=datetime.timezone.utc),
        datetime.datetime(2025, 2, 2, tzinfo=datetime.timezone.utc),
        datetime.datetime(
            2025,
            2,
            3,
            tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30)),
        ),
        datetime.datetime(2025, 2, 4, 12, 34, 56),
        datetime.datetime(2025, 2, 5, 12, 34, 56, tzinfo=datetime.timezone.utc),
        datetime.datetime(
            2025,
            2,
            6,
            12,
            34,
            56,
            123456,
            tzinfo=datetime.timezone(datetime.timedelta(hours=-4)),
        ),
    ]
    assert [line.date for line in stmt.lines] == expected_dates
    assert [line.date_user for line in stmt.lines] == expected_dates


@pytest.mark.parametrize(
    "filename",
    [
        "date_missing.xml",
        "date_invalid_text.xml",
        "date_invalid_calendar_date.xml",
        "datetime_invalid_offset.xml",
        "datetime_leap_second.xml",
    ],
)
def test_parse_invalid_dates(filename: str) -> None:
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, filename))

    with pytest.raises(exceptions.ParseError):
        parser.parse()


def test_parse_gcamp6() -> None:
    # GIVEN
    config = {"currency": "XXX"}
    plugin = Iso20022Plugin(UI(), config)

    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "gcamp6.xml"))

    # WHEN
    stmt = parser.parse()

    # THEN
    assert stmt is not None

    assert stmt.account_id == "CH2609000000924238861"
    assert stmt.currency is "XXX"

    assert stmt.bank_id is None
    assert stmt.end_balance == Decimal("10000.0")
    assert stmt.end_date == datetime.datetime(2017, 1, 31, tzinfo=datetime.timezone.utc)
    assert stmt.start_balance == Decimal("0.0")
    assert stmt.start_date == datetime.datetime(
        2015, 12, 31, tzinfo=datetime.timezone.utc
    )

    assert len(stmt.lines) == 5

    assert all(l.amount for l in stmt.lines)

    line0 = stmt.lines[0]

    assert line0.amount == Decimal("10000.0")
    assert line0.memo == "Account Transfer"
    assert line0.date == datetime.datetime(2016, 4, 23, tzinfo=datetime.timezone.utc)
    assert line0.date_user == datetime.datetime(
        2016, 4, 23, tzinfo=datetime.timezone.utc
    )
    assert line0.payee is None
    assert line0.refnum == "20160423000805545979476000000012"
    assert line0.id == "20160423000805545979476000000012"
    assert line0.trntype == "XFER"


def test_parse_davider80() -> None:
    # GIVEN
    config = {"currency": "CHF"}
    plugin = Iso20022Plugin(UI(), config)

    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "davider80.xml"))

    # WHEN
    stmt = parser.parse()

    # THEN
    assert stmt is not None

    assert stmt.account_id == "CHxxxxxxxxxxxxxxxxxxx"
    assert stmt.currency is "CHF"

    assert stmt.bank_id == "Raiffeisen"
    assert stmt.end_balance == Decimal("5753.46")
    assert stmt.end_date == datetime.datetime(
        2017,
        4,
        11,
        tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
    )
    assert stmt.start_balance == Decimal("9433.31")
    assert stmt.start_date == datetime.datetime(
        2017,
        4,
        1,
        tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
    )

    assert len(stmt.lines) == 16

    assert all(l.amount for l in stmt.lines)

    line0 = stmt.lines[0]

    assert line0.amount == Decimal("-905.3")
    assert line0.memo == "Sistema di addebitamento diretto xxxxxxxxxxxxxxxxxxxxxx AG"
    assert line0.date_user == datetime.datetime(
        2017,
        4,
        3,
        tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
    )
    assert line0.date == datetime.datetime(
        2017,
        4,
        1,
        tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
    )
    assert line0.payee is None
    assert line0.refnum == "210564431020000000024556150000"
    assert line0.id == "210564431020000000024556150000"
    assert line0.trntype == "DIRECTDEBIT"


def test_parse_camt052() -> None:
    # GIVEN
    config = {"currency": "CHF"}
    plugin = Iso20022Plugin(UI(), config)

    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "camt052.xml"))

    # WHEN
    stmt = parser.parse()

    # THEN
    assert stmt is not None

    assert stmt.account_type == "CHECKING"
    assert stmt.bank_id == "PZHSDE66XXX"
    assert stmt.currency == "EUR"
    assert stmt.end_balance == Decimal("16.95")
    assert stmt.end_date == datetime.datetime(2021, 2, 5, tzinfo=datetime.timezone.utc)
    assert stmt.start_balance == Decimal("268.35")
    assert stmt.start_date == datetime.datetime(
        2021, 2, 4, tzinfo=datetime.timezone.utc
    )

    assert len(stmt.lines) == 5
    ids = [line.id for line in stmt.lines]
    assert all(id not in (None, "NONREF", "NOTPROVIDED") for id in ids)
    assert len(set(ids)) == len(ids)
    assert "12345678" not in ids
    line0 = stmt.lines[0]

    assert line0.check_no is None
    assert line0.date == datetime.datetime(2021, 2, 5, tzinfo=datetime.timezone.utc)
    assert line0.date_user == datetime.datetime(
        2021, 2, 5, tzinfo=datetime.timezone.utc
    )
    assert line0.memo == "BELASTUNG"
    assert line0.payee == "SPARKASSE PFORZHEIM CALW"
    assert line0.refnum == None
    assert line0.trntype == "DEBIT"


def test_unsupported() -> None:
    # GIVEN
    config = {"currency": "CHF"}
    plugin = Iso20022Plugin(UI(), config)

    # WHEN
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "unsupported.xml"))

    # THEN
    with pytest.raises(exceptions.ParseError):
        parser.parse()


def test_parse_camt053() -> None:
    # GIVEN
    config = {"iban": "CHxxxxxxxxxxxxxxxxxxx"}
    plugin = Iso20022Plugin(UI(), config)

    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "camt053.xml"))

    # WHEN
    stmt = parser.parse()

    # THEN
    assert stmt is not None

    assert stmt.account_id == "CHxxxxxxxxxxxxxxxxxxx"
    assert stmt.currency == "CHF"
    assert stmt.bank_id == "SAMPLEBANK222"
    assert stmt.end_balance == Decimal("2116.31")
    assert stmt.end_date == datetime.datetime(2023, 1, 25, tzinfo=datetime.timezone.utc)
    assert stmt.start_balance == Decimal("832.01")
    assert stmt.start_date == datetime.datetime(
        2023, 1, 25, tzinfo=datetime.timezone.utc
    )

    assert len(stmt.lines) == 1

    assert all(l.amount for l in stmt.lines)

    line0 = stmt.lines[0]

    assert line0.amount == Decimal("1284.30")
    assert line0.memo == "PAYMENT INFO"
    assert line0.date == datetime.datetime(2023, 1, 25, tzinfo=datetime.timezone.utc)
    assert line0.date_user == datetime.datetime(
        2023, 1, 25, tzinfo=datetime.timezone.utc
    )
    assert line0.payee == "PAYEE"
    assert line0.refnum == "A032-J30K20-03-JF021"
    assert line0.id == "A032-J30K20-03-JF021"
    assert line0.trntype == "CREDIT"
