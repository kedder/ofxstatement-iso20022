import datetime
import enum
import re
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Dict, List, Optional

from ofxstatement import exceptions
from ofxstatement.parser import AbstractStatementParser
from ofxstatement.plugin import Plugin
from ofxstatement.statement import (
    Currency,
    Statement,
    StatementLine,
    generate_unique_transaction_id,
)

# ISO20022_NAMESPACE_ROOT = "urn:iso:std:iso:20022"
CAMT052_NAMESPACE_ROOT = "urn:iso:std:iso:20022:tech:xsd:camt.052"
CAMT053_NAMESPACE_ROOT = "urn:iso:std:iso:20022:tech:xsd:camt.053"


CD_CREDIT = "CRDT"
CD_DEBIT = "DBIT"


class CamtVersion(enum.Enum):
    CAMT052 = "urn:iso:std:iso:20022:tech:xsd:camt.052"
    CAMT053 = "urn:iso:std:iso:20022:tech:xsd:camt.053"


class Iso20022Plugin(Plugin):
    """ISO-20022 plugin"""

    def get_parser(self, filename: str) -> "Iso20022Parser":
        default_ccy = self.settings.get("currency")
        default_iban = self.settings.get("iban")
        parser = Iso20022Parser(filename, currency=default_ccy, iban=default_iban)
        return parser


class Iso20022Parser(AbstractStatementParser):
    version: CamtVersion
    xmlns: Dict[str, str]

    def __init__(
        self, filename: str, currency: Optional[str] = None, iban: Optional[str] = None
    ):
        self.filename = filename
        self.currency = currency
        self.iban = iban

    def parse(self) -> Statement:
        """Main entry point for parsers"""
        self.statement = Statement()
        self.statement.currency = self.currency
        self.statement.account_id = self.iban
        tree = ET.parse(self.filename)

        # Find out XML namespace and make sure we can parse it
        ns = self._get_namespace(tree.getroot())
        self.version = self._recognize_version(ns)
        self.xmlns = {"s": ns}

        self._parse_statement_properties(tree)
        self._parse_lines(tree)

        return self.statement

    def _recognize_version(self, ns: str) -> CamtVersion:
        for ver in CamtVersion:
            if ns.startswith(ver.value):
                return ver

        raise exceptions.ParseError(0, "Cannot recognize ISO20022 XML")

    def _get_namespace(self, elem: ET.Element) -> str:
        m = re.match(r"\{(.*)\}", elem.tag)
        return m.groups()[0] if m else ""

    def _get_statement_el(self, tree: ET.ElementTree) -> ET.Element:
        if self.version == CamtVersion.CAMT053:
            stmt = tree.find("./s:BkToCstmrStmt/s:Stmt", self.xmlns)
        else:
            assert self.version == CamtVersion.CAMT052
            stmt = tree.find("./s:BkToCstmrAcctRpt/s:Rpt", self.xmlns)

        assert stmt is not None
        return stmt

    def _parse_statement_properties(self, tree: ET.ElementTree) -> None:
        stmt = self._get_statement_el(tree)

        bnk = stmt.find("./s:Acct/s:Svcr/s:FinInstnId/s:BIC", self.xmlns)
        if bnk is None:
            bnk = stmt.find("./s:Acct/s:Svcr/s:FinInstnId/s:Nm", self.xmlns)
        ccy = stmt.find("./s:Acct/s:Ccy", self.xmlns)
        bals = stmt.findall("./s:Bal", self.xmlns)
        ibanfind = stmt.find(
            "./s:Acct/s:Id/s:IBAN",
            self.xmlns,
        )
        if ibanfind is None:
            ibanfind = stmt.find(
                "./s:Ntry/s:NtryDtls/s:TxDtls/s:RltdPties/s:CdtrAcct/s:Id/s:IBAN",
                self.xmlns,
            )
        # assert iban is not None

        acctCurrency = ccy.text if ccy is not None else None
        if acctCurrency:
            self.statement.currency = acctCurrency
        else:
            if self.statement.currency is None:
                raise exceptions.ParseError(
                    0,
                    "No account currency provided in statement. Please "
                    "specify one in configuration file (e.g. currency=EUR)",
                )

        acctIban = ibanfind.text if ibanfind is not None else None
        if acctIban:
            self.statement.account_id = acctIban
        else:
            if self.statement.account_id is None:
                raise exceptions.ParseError(
                    0,
                    "No iban found in the statement. Please specify one in the configuration file (e.g. iban=CH...)",
                )

        bal_amts = {}
        bal_dates = {}
        for bal in bals:
            cd = bal.find("./s:Tp/s:CdOrPrtry/s:Cd", self.xmlns)
            amt = bal.find("./s:Amt", self.xmlns)
            dt = bal.find("./s:Dt", self.xmlns)
            assert cd is not None
            assert amt is not None
            amt_ccy = amt.get("Ccy")
            # Amount currency should match with statement currency
            if amt_ccy != self.statement.currency:
                continue

            cdtdbtind = bal.find("./s:CdtDbtInd", self.xmlns)
            credit: bool = cdtdbtind is None or cdtdbtind.text == CD_CREDIT
            bal_amts[cd.text] = (
                self._parse_amount(amt) if credit else -self._parse_amount(amt)
            )
            bal_dates[cd.text] = self._parse_date(dt)

        if not bal_amts:
            raise exceptions.ParseError(
                0,
                "No statement balance found for currency '%s'. Check "
                "currency of statement file." % self.statement.currency,
            )

        self.statement.bank_id = bnk.text if bnk is not None else None

        # This statement is required to avoid overwriting account_id with None
        # when no IBAN can be found in the XML.
        # Instead the configured value for IBAN will be used.
        self.statement.account_id = (
            acctIban if acctIban is not None else self.statement.account_id
        )

        # From ISO 20022 Account Statement Guide:
        #
        # The following balance types are mandatory in the Bank-To-Customer
        # statement:
        #
        # OPBD – Book balance of the account at the beginning of the account
        # reporting period. - PRCD - Closing book balance of the previous day;
        # to be supplied in the material with the OPBD with similar data (see
        # the camt.053 example message), except for the PRCD type balance,
        # which has the same date as the previous day‟s CLBD type balance. The
        # date of OPBD type balance is the date of the reported account
        # statement.
        #
        # CLBD - Closing book balance of the account at the end of the account
        # reporting period.
        self.statement.start_balance = bal_amts.get("OPBD", bal_amts.get("PRCD"))
        self.statement.start_date = bal_dates.get("OPBD", bal_dates.get("PRCD"))
        self.statement.end_balance = bal_amts["CLBD"]
        self.statement.end_date = bal_dates["CLBD"]

    def _parse_lines(self, tree: ET.ElementTree) -> None:
        stmt = self._get_statement_el(tree)
        seen_ids: set[str] = set()

        for ntry in self._findall(stmt, "Ntry"):
            sline = self._parse_line(ntry, seen_ids)
            if sline is not None:
                self.statement.lines.append(sline)

    def _parse_line(
        self, ntry: ET.Element, seen_ids: set[str]
    ) -> Optional[StatementLine]:
        sline = StatementLine()

        crdeb = self._findstrict(ntry, "CdtDbtInd").text

        amtnode = self._findstrict(ntry, "Amt")
        amt_ccy = amtnode.get("Ccy")

        if amt_ccy != self.statement.currency:
            # We can't include amounts with incompatible currencies into the
            # statement.
            return None

        amt = self._parse_amount(amtnode)
        # Only the first TxDtls in an entry is currently processed.
        if crdeb == CD_DEBIT:
            amt = -amt
            payee = self._find(ntry, "NtryDtls/TxDtls/RltdPties/Cdtr/Pty/Nm")
            if payee is None:
                payee = self._find(ntry, "NtryDtls/TxDtls/RltdPties/Cdtr/Nm")
        else:
            payee = self._find(ntry, "NtryDtls/TxDtls/RltdPties/Dbtr/Pty/Nm")
            if payee is None:
                payee = self._find(ntry, "NtryDtls/TxDtls/RltdPties/Dbtr/Nm")

        sline.payee = payee.text if payee is not None else None
        sline.amount = amt

        dt = self._find(ntry, "ValDt")
        sline.date_user = self._parse_date(dt)

        bookdt = self._find(ntry, "BookgDt")
        sline.date = self._parse_date(bookdt)

        svcref = self._find(ntry, "NtryDtls/TxDtls/Refs/AcctSvcrRef")
        if svcref is None:
            svcref = self._find(ntry, "AcctSvcrRef")
        if svcref is not None:
            sline.refnum = (
                svcref.text
                if svcref.text not in ("", "NOTPROVIDED", "NONREF")
                else None
            )

        # Try to find memo from different possible locations
        refinf = self._find(ntry, "NtryDtls/TxDtls/RmtInf/Strd/CdtrRefInf/Ref")
        rmtinf = self._find(ntry, "NtryDtls/TxDtls/RmtInf/Ustrd")
        addinf = self._find(ntry, "AddtlNtryInf")

        if addinf is not None:
            sline.memo = addinf.text
        elif rmtinf is not None:
            sline.memo = rmtinf.text
        if refinf is not None:
            sline.check_no = refinf.text
            sline.memo = sline.memo or refinf.text

        tx_type = self._find(ntry, "BkTxCd/Domn/Fmly/Cd")
        subfamily = self._find(ntry, "BkTxCd/Domn/Fmly/SubFmlyCd")
        domain = self._find(ntry, "BkTxCd/Domn/Cd")
        family = tx_type.text if tx_type is not None else None
        subfamily_code = subfamily.text if subfamily is not None else None
        domain_code = domain.text if domain is not None else None

        sline.trntype = self._map_transaction_type(
            crdeb, domain_code, family, subfamily_code
        )

        # The transaction amount in TxAmt is usually the original currency
        # amount. Some banks instead provide that value in InstdAmt.
        orig_amount = self._find(ntry, "NtryDtls/TxDtls/AmtDtls/TxAmt/Amt")
        exchange_rate = self._find(
            ntry, "NtryDtls/TxDtls/AmtDtls/TxAmt/CcyXchg/XchgRate"
        )
        if orig_amount is None:
            orig_amount = self._find(ntry, "NtryDtls/TxDtls/AmtDtls/InstdAmt/Amt")
            exchange_rate = self._find(
                ntry, "NtryDtls/TxDtls/AmtDtls/InstdAmt/CcyXchg/XchgRate"
            )
        if orig_amount is not None:
            orig_ccy = orig_amount.get("Ccy")
            if orig_ccy and orig_ccy != self.statement.currency:
                rate = (
                    Decimal(exchange_rate.text)
                    if exchange_rate is not None and exchange_rate.text
                    else None
                )
                sline.orig_currency = Currency(orig_ccy, rate)
        if sline.refnum:
            sline.id = sline.refnum
        else:
            try:
                sline.id = generate_unique_transaction_id(sline, seen_ids)
            except AssertionError as exc:
                raise exceptions.ParseError(
                    0, "Transaction date is missing, cannot generate unique ID"
                ) from exc
        if sline.id:
            seen_ids.add(sline.id)
        return sline

    def _map_transaction_type(
        self,
        crdeb: Optional[str],
        domain: Optional[str],
        family: Optional[str],
        subfamily: Optional[str],
    ) -> str:
        if subfamily in ("CHRG", "BKFE", "OVCH") and family in (
            "ADOP",
            "CCRD",
            "MCRD",
            "MDOP",
        ):
            return "SRVCHG"
        if subfamily in ("COMM", "COME", "COMI", "COMT", "TRFE"):
            return "FEE"

        if domain == "PMNT":
            if family in ("CCRD", "MCRD"):
                if subfamily in ("POSC", "POSD", "POSP", "SMRT"):
                    return "POS"
                if subfamily in ("CWDL", "XBCW"):
                    return "ATM"
            if family == "CNTR":
                if subfamily == "CWDL":
                    return "CASH"
                if subfamily in ("CDPT", "DPST"):
                    return "DEP"
            if family in ("ICDT", "IRCT"):
                if subfamily in (
                    "ACCT",
                    "BOOK",
                    "AUTT",
                    "BACT",
                    "ICCT",
                    "OWNI",
                    "OWNE",
                ):
                    return "XFER"
                if subfamily == "STDO":
                    return "REPEATPMT"
                return "PAYMENT" if crdeb == CD_DEBIT else "CREDIT"
            if family in ("RCDT", "RRCT"):
                if subfamily in (
                    "ACCT",
                    "BOOK",
                    "AUTT",
                    "BACT",
                    "ICCT",
                    "OWNI",
                    "OWNE",
                ):
                    return "XFER"
                if subfamily in ("ACDT", "SALA") and crdeb == CD_CREDIT:
                    return "DIRECTDEP"
                return "CREDIT" if crdeb == CD_CREDIT else "DEBIT"
            if family in ("IDDT", "RDDT") and crdeb == CD_DEBIT:
                return "DIRECTDEBIT"
            if family == "ICHQ" and crdeb == CD_DEBIT:
                return "CHECK"
            if family == "RCHQ" and crdeb == CD_CREDIT:
                return "DEP"

        if crdeb == CD_CREDIT:
            return "CREDIT"
        if crdeb == CD_DEBIT:
            return "DEBIT"
        return "OTHER"

    def _parse_date(self, dtnode: Optional[ET.Element]) -> Optional[datetime.datetime]:
        if dtnode is None:
            return None

        dttm = self._find(dtnode, "DtTm")
        if dttm is not None and dttm.text is not None:
            try:
                return datetime.datetime.fromisoformat(dttm.text.strip())
            except ValueError as exc:
                raise exceptions.ParseError(
                    0, f"Invalid ISO 20022 date-time: {dttm.text}"
                ) from exc

        dt = self._find(dtnode, "Dt")
        if dt is not None and dt.text is not None:
            date_match = re.fullmatch(
                r"(?P<date>\d{4}-\d{2}-\d{2})(?P<timezone>Z|[+-]\d{2}:\d{2})?",
                dt.text.strip(),
            )
            if date_match is None:
                raise exceptions.ParseError(0, f"Invalid ISO 20022 date: {dt.text}")
            try:
                return datetime.datetime.fromisoformat(
                    f"{date_match.group('date')}T00:00:00"
                    f"{date_match.group('timezone') or 'Z'}"
                )
            except ValueError as exc:
                raise exceptions.ParseError(
                    0, f"Invalid ISO 20022 date: {dt.text}"
                ) from exc

        raise exceptions.ParseError(0, "No ISO 20022 date or date-time value found")

    def _parse_amount(self, amtnode: ET.Element) -> Decimal:
        assert amtnode.text is not None
        return Decimal(amtnode.text)

    def _find(self, tree: ET.Element, spath: str) -> Optional[ET.Element]:
        return tree.find(_toxpath(spath), self.xmlns)

    def _findstrict(self, tree: ET.Element, spath: str) -> ET.Element:
        found = self._find(tree, spath)
        if found is None:
            raise exceptions.ParseError(0, f"{spath} is not found in {tree}")
        return found

    def _findall(self, tree: ET.Element, spath: str) -> List[ET.Element]:
        return tree.findall(_toxpath(spath), self.xmlns)


def _toxpath(spath: str) -> str:
    tags = spath.split("/")
    path = ["s:%s" % t for t in tags]
    xpath = "./%s" % "/".join(path)
    return xpath
