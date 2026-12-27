"""Services from which exchange rates can be downloaded. Each can be replaced by another one.

A request contains only currencies and dates, never anything about the user or their data. It is sent only when the
user asks for it. Everything else in the application works without the internet.
"""

import csv
import datetime
import logging
import urllib.error
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from pfm import online
from pfm.errors import Problem
from pfm.fields import EARLIEST, LATEST
from pfm.money import RATE_PLACES, AmountError, parse_scaled

log = logging.getLogger("pfm.currencies")
_LARGEST_ANSWER = 30_000_000  # 40 years of daily rates need a tenth of it


@dataclass(frozen=True)
class DownloadedRate:
    from_currency: str
    to_currency: str
    date: datetime.date
    scaled: int


class Provider(Protocol):
    source: str  # stored with every rate
    currency: str  # in which it quotes all others

    def download(self, currencies: Sequence[str], first: datetime.date, last: datetime.date) -> list[DownloadedRate]:
        """All rates of these days. Days without a rate, such as holidays, are left out."""
        ...


class BankOfIsrael:
    """The representative rates of the central bank, in shekels for one unit of a currency."""

    source = "bank_of_israel"
    currency = "ILS"
    address = "https://edge.boi.gov.il/FusionEdgeServer/sdmx/v2/data/dataflow/BOI.STATISTICS/EXR/1.0/"

    def download(self, currencies: Sequence[str], first: datetime.date, last: datetime.date) -> list[DownloadedRate]:
        series = ",".join(f"RER_{currency}_{self.currency}" for currency in currencies)
        query = f"startperiod={first.isoformat()}&endperiod={last.isoformat()}&format=csv"
        answer = self._ask(f"{self.address}{series}?{query}")
        return [] if answer is None else self._read(answer, set(currencies))

    def _ask(self, url: str) -> str | None:
        try:
            content = online.fetch(url, largest=_LARGEST_ANSWER)
        except urllib.error.HTTPError as error:
            if error.code == 404:  # there is no rate in the whole period, for example on a weekend
                return None
            log.warning("the rate service answered with status %s", error.code)
            raise self._problem("The Bank of Israel did not send any rates.") from None
        except (OSError, ValueError) as error:
            log.warning("the rate service could not be reached: %s", type(error).__name__)
            raise self._problem("The Bank of Israel could not be reached.") from None
        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise self._problem("The answer of the Bank of Israel was not understood.") from None

    def _read(self, answer: str, wanted: set[str]) -> list[DownloadedRate]:
        rates = []
        try:
            for row in csv.DictReader(answer.splitlines(), strict=True):
                currency, day = row["BASE_CURRENCY"], datetime.date.fromisoformat(row["TIME_PERIOD"])
                if currency not in wanted or row["COUNTER_CURRENCY"] != self.currency or not row["OBS_VALUE"]:
                    continue
                # Some currencies are quoted for 100 units, which this field says as a power of ten. Ours are not.
                scaled = parse_scaled(row["OBS_VALUE"], RATE_PLACES)
                if row["UNIT_MULT"] != "0" or scaled <= 0 or not EARLIEST <= day <= LATEST:
                    raise ValueError("an unexpected rate")
                rates.append(DownloadedRate(currency, self.currency, day, scaled))
        except (KeyError, TypeError, ValueError, AmountError, csv.Error) as error:
            log.warning("the answer of the rate service was not understood: %s", type(error).__name__)
            raise self._problem("The answer of the Bank of Israel was not understood.") from None
        return rates

    @staticmethod
    def _problem(title: str) -> Problem:
        advice = "Nothing was changed. Try again later, or type the rates yourself."
        return Problem("rates_unavailable", title, advice, status=502)


PROVIDER: Provider = BankOfIsrael()
