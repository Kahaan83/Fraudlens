"""Id prefixes for the generator's internal entity ids (stands in for MuleScope's backend enum).

These ids never reach FraudLens rows: transactions use account numbers and IFSC-style bank ids
(see ``fraudlens.india.build``). The prefixes avoid ``ACC-``, which FraudLens uses for pseudonyms.
"""

from __future__ import annotations

from enum import StrEnum


class IdPrefix(StrEnum):
    CUSTOMER = "INC"
    ACCOUNT = "INA"
    COUNTERPARTY = "INX"
