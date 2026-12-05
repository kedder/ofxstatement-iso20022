import os
import datetime
from decimal import Decimal
from typing import Optional
from xml.etree import ElementTree as ET

import pytest

from ofxstatement import exceptions
from ofxstatement.ofx import OfxWriter
from ofxstatement.statement import Statement
from ofxstatement.ui import UI
from ofxstatement.plugins.iso20022 import Iso20022Parser, Iso20022Plugin

HERE = os.path.dirname(__file__)
SAMPLES_DIR = os.path.join(HERE, "samples")


@pytest.mark.parametrize(
    ("crdeb", "domain", "family", "subfamily", "expected"),
    [
        ("DBIT", "PMNT", "CCRD", "POSD", "POS"),
        ("DBIT", "PMNT", "CCRD", "CHRG", "SRVCHG"),
        ("DBIT", "PMNT", "CCRD", "CWDL", "ATM"),
        ("DBIT", "PMNT", "CCRD", "XBCW", "ATM"),
        ("DBIT", "PMNT", "ICDT", "BOOK", "XFER"),
        ("DBIT", "PMNT", "ICDT", "DMCT", "PAYMENT"),
        ("DBIT", "ACMT", "ADOP", "CHRG", "SRVCHG"),
        ("DBIT", "PMNT", "CNTR", "CWDL", "CASH"),
        ("CRDT", "PMNT", "RCDT", "ATXN", "CREDIT"),
        ("CRDT", "PMNT", "RCDT", "SALA", "DIRECTDEP"),
        ("DBIT", "PMNT", "RDDT", "ESDD", "DIRECTDEBIT"),
        ("DBIT", None, None, None, "DEBIT"),
        ("CRDT", None, None, None, "CREDIT"),
        (None, None, None, None, "OTHER"),
    ],
)
def test_map_transaction_type(
    crdeb: Optional[str],
    domain: Optional[str],
    family: Optional[str],
    subfamily: Optional[str],
    expected: str,
) -> None:
    parser = Iso20022Parser("")

    assert parser._map_transaction_type(crdeb, domain, family, subfamily) == expected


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


def test_parse_unconfigured_currency() -> None:
    # GIVEN
    plugin = Iso20022Plugin(UI(), {})
    parser = plugin.get_parser(os.path.join(SAMPLES_DIR, "gcamp6.xml"))

    # WHEN
    with pytest.raises(exceptions.ParseError):
        stmt = parser.parse()


@pytest.mark.parametrize("amount_tag", ["TxAmt", "InstdAmt"])
@pytest.mark.parametrize(
    ("end_to_end_id", "expected_fitid"),
    [
        ("end-to-end-ref", "end-to-end-ref"),
        ("NOTPROVIDED", None),
    ],
)
def test_parse_original_currency(
    amount_tag: str, end_to_end_id: str, expected_fitid: Optional[str]
) -> None:
    namespace = "urn:iso:std:iso:20022:tech:xsd:camt.053"
    parser = Iso20022Parser("")
    parser.xmlns = {"s": namespace}
    parser.statement = Statement()
    parser.statement.currency = "CHF"
    ntry = ET.fromstring(f"""<Ntry xmlns="{namespace}">
            <Amt Ccy="CHF">357.10</Amt>
            <CdtDbtInd>CRDT</CdtDbtInd>
            <BookgDt><Dt>2025-02-06</Dt></BookgDt>
            <ValDt><Dt>2025-02-06</Dt></ValDt>
            <NtryDtls><TxDtls>
                <Refs>
                    <AcctSvcrRef>foreign-currency-ref</AcctSvcrRef>
                    <EndToEndId>{end_to_end_id}</EndToEndId>
                </Refs>
                <AmtDtls><{amount_tag}>
                    <Amt Ccy="EUR">385.14</Amt>
                    <CcyXchg>
                        <SrcCcy>EUR</SrcCcy><TrgtCcy>CHF</TrgtCcy>
                        <XchgRate>0.9272</XchgRate>
                    </CcyXchg>
                </{amount_tag}></AmtDtls>
            </TxDtls></NtryDtls>
        </Ntry>""")

    line = parser._parse_line(ntry)
    assert line is not None
    assert line.orig_currency is not None
    assert line.orig_currency.symbol == "EUR"
    assert line.orig_currency.rate == Decimal("0.9272")
    assert line.id == expected_fitid
    assert line.refnum == "foreign-currency-ref"

    parser.statement.lines.append(line)
    ofx = OfxWriter(parser.statement).toxml()
    assert "<ORIG_CURRENCY><CURSYM>EUR</CURSYM>" in ofx
    if expected_fitid is None:
        assert "<FITID>" not in ofx
    else:
        assert f"<FITID>{expected_fitid}</FITID>" in ofx
    assert "<REFNUM>foreign-currency-ref</REFNUM>" in ofx


@pytest.mark.parametrize(
    ("date_value", "expected"),
    [
        (
            "<Dt>2025-02-01</Dt>",
            datetime.datetime(2025, 2, 1, tzinfo=datetime.timezone.utc),
        ),
        (
            "<Dt>2025-02-01Z</Dt>",
            datetime.datetime(2025, 2, 1, tzinfo=datetime.timezone.utc),
        ),
        (
            "<Dt>2025-02-01+05:30</Dt>",
            datetime.datetime(
                2025,
                2,
                1,
                tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30)),
            ),
        ),
        (
            "<DtTm>2025-02-01T12:34:56Z</DtTm>",
            datetime.datetime(2025, 2, 1, 12, 34, 56, tzinfo=datetime.timezone.utc),
        ),
        (
            "<DtTm>2025-02-01T12:34:56.123456789-04:00</DtTm>",
            datetime.datetime(
                2025,
                2,
                1,
                12,
                34,
                56,
                123456,
                tzinfo=datetime.timezone(datetime.timedelta(hours=-4)),
            ),
        ),
    ],
)
def test_parse_iso_date_formats(date_value: str, expected: datetime.datetime) -> None:
    namespace = "urn:iso:std:iso:20022:tech:xsd:camt.053"
    parser = Iso20022Parser("")
    parser.xmlns = {"s": namespace}
    element = ET.fromstring(f'<Date xmlns="{namespace}">{date_value}</Date>')

    assert parser._parse_date(element) == expected


@pytest.mark.parametrize(
    "date_value",
    [
        "2025-02-30T00:00:00",
        "2025-02-01T12:34:56+25:00",
        "2016-12-31T23:59:60Z",
    ],
)
def test_parse_invalid_iso_date_formats(date_value: str) -> None:
    namespace = "urn:iso:std:iso:20022:tech:xsd:camt.053"
    parser = Iso20022Parser("")
    parser.xmlns = {"s": namespace}
    element = ET.fromstring(
        f'<Date xmlns="{namespace}"><DtTm>{date_value}</DtTm></Date>'
    )

    with pytest.raises(ValueError):
        parser._parse_date(element)


def test_parse_invalid_iso_date_text() -> None:
    namespace = "urn:iso:std:iso:20022:tech:xsd:camt.053"
    parser = Iso20022Parser("")
    parser.xmlns = {"s": namespace}
    element = ET.fromstring(f'<Date xmlns="{namespace}"><Dt>not-a-date</Dt></Date>')

    with pytest.raises(exceptions.ParseError):
        parser._parse_date(element)


def test_parse_date_without_value() -> None:
    namespace = "urn:iso:std:iso:20022:tech:xsd:camt.053"
    parser = Iso20022Parser("")
    parser.xmlns = {"s": namespace}
    element = ET.fromstring(f'<Date xmlns="{namespace}"/>')

    with pytest.raises(exceptions.ParseError):
        parser._parse_date(element)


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
    assert stmt.end_date == datetime.datetime(
        2017, 1, 31, tzinfo=datetime.timezone.utc
    )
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
    line0 = stmt.lines[0]

    assert line0.check_no is None
    assert line0.date == datetime.datetime(2021, 2, 5, tzinfo=datetime.timezone.utc)
    assert line0.date_user == datetime.datetime(
        2021, 2, 5, tzinfo=datetime.timezone.utc
    )
    assert line0.id is None
    assert line0.memo == "BELASTUNG"
    assert line0.payee == "SPARKASSE PFORZHEIM CALW"
    assert line0.refnum == "NONREF"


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
    # assert line0.payee == u"PAYEE"
    assert line0.refnum == "A032-J30K20-03-JF021"
