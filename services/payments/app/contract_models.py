# Généré depuis contracts/openapi/payments.v1.yaml par 'make gen'. Ne pas modifier à la main.

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field


class Error(BaseModel):
    code: Annotated[str, Field(examples=['NOT_FOUND'])]
    message: str
    trace_id: str


class Method(StrEnum):
    card = 'card'
    paypal = 'paypal'
    transfer = 'transfer'


class Status(StrEnum):
    authorized = 'authorized'
    captured = 'captured'
    refused = 'refused'
    refunded = 'refunded'


class Payment(BaseModel):
    payment_id: UUID | None = None
    order_id: UUID | None = None
    amount_cents: int | None = None
    currency: Annotated[str | None, Field(examples=['EUR'])] = None
    method: Method | None = None
    status: Status | None = None
    refusal_reason: Annotated[str | None, Field(examples=['AMOUNT_OVER_LIMIT'])] = None
    created_at: AwareDatetime | None = None
