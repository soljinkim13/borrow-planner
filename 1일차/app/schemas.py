from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import Field


KST = timezone(timedelta(hours=9), "KST")
ItemType = Literal["manual_wheelchair", "electric_drill"]
District = Literal["서초구", "관악구"]
Text = Annotated[str, Field(min_length=1, max_length=200)]


def now() -> datetime:
    return datetime.now(KST)
