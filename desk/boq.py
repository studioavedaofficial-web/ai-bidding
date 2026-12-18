import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError


@dataclass(frozen=True)
class Item:
    description: str
    unit: str
    quantity: int
    cost: Decimal
    price: Decimal

    @property
    def revenue(self):
        return self.quantity * self.price


def parse(raw: str) -> list[Item]:
    items: list[Item] = []
    try:
        for row in csv.reader(io.StringIO(raw), strict=True):
            if not row:
                continue
            name, unit, qty, cost, price = [x.strip() for x in row]
            if (
                not name
                or not unit
                or len(items) >= 500
                or len(name) > 180
                or len(unit) > 25
            ):
                raise ValueError
            if not re.fullmatch(r"[1-9][0-9]{0,7}", qty):
                raise ValueError
            for amount in (cost, price):
                if not re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,2})?", amount):
                    raise ValueError
            if Decimal(price) == 0:
                raise ValueError
            items.append(Item(name, unit, int(qty), Decimal(cost), Decimal(price)))
    except (ValueError, csv.Error) as exc:
        raise ValidationError(
            "Check each BOQ line. Include description, unit, positive whole quantity, cost and positive offer. Up to 500 rows."
        ) from exc
    return items


def validate(raw: str) -> None:
    parse(raw)
