# Généré depuis contracts/openapi/orders.v1.yaml par 'make gen'. Ne pas modifier à la main.

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field


class OrderStatus(StrEnum):
    pending = 'pending'
    paid = 'paid'
    preparing = 'preparing'
    shipped = 'shipped'
    delivered = 'delivered'
    payment_failed = 'payment_failed'
    cancelled = 'cancelled'


class Line(BaseModel):
    product_id: Annotated[str, Field(pattern='^WS-[0-9]{6}$')]
    quantity: Annotated[int, Field(ge=1, le=10)]


class Method(StrEnum):
    card = 'card'
    paypal = 'paypal'
    transfer = 'transfer'


class Payment(BaseModel):
    method: Method
    card_last4: Annotated[str | None, Field(pattern='^[0-9]{4}$')] = None
    card_fingerprint: Annotated[
        str | None,
        Field(
            description='Empreinte SHA-256 de la carte (calculée par la boutique), transmise au Paiement pour la détection de fraude',
            pattern='^[0-9a-f]{64}$',
        ),
    ] = None
    stripe_payment_method: Annotated[
        str | None,
        Field(
            description='Payment method Stripe (mode test) créé par la boutique ; sans lui, paiement simulé',
            pattern='^pm_[A-Za-z0-9_]{1,250}$',
        ),
    ] = None


class CreateOrderRequest(BaseModel):
    customer_id: UUID
    lines: Annotated[list[Line], Field(max_length=20, min_length=1)]
    payment: Payment


class ToStatus(StrEnum):
    preparing = 'preparing'
    shipped = 'shipped'
    delivered = 'delivered'
    cancelled = 'cancelled'


class StatusChangeRequest(BaseModel):
    to_status: ToStatus
    reason: Annotated[
        str | None,
        Field(description='Motif libre, obligatoire pour cancelled', max_length=500),
    ] = None


class Customer(BaseModel):
    customer_id: UUID
    email: Annotated[str, Field(description='En minuscules')]
    first_name: str | None = None
    last_name: str | None = None
    country_code: Annotated[str | None, Field(max_length=2, min_length=2)] = None
    created_at: AwareDatetime | None = None


class OrderLine(BaseModel):
    product_id: str | None = None
    product_name: str | None = None
    unit_price_cents: int | None = None
    quantity: int | None = None
    line_total_cents: int | None = None


class StatusChange(BaseModel):
    from_status: str | None = None
    to_status: str | None = None
    reason: str | None = None
    changed_at: AwareDatetime | None = None


class OrderSummary(BaseModel):
    order_id: UUID
    order_ref: Annotated[str, Field(examples=['WS-2026-000123'])]
    customer_name: str | None = None
    status: OrderStatus
    total_cents: int
    currency: Annotated[str | None, Field(examples=['EUR'])] = None
    created_at: AwareDatetime


class Order(OrderSummary):
    lines: list[OrderLine] | None = None
    history: list[StatusChange] | None = None
    reservation_id: UUID | None = None
    payment_id: UUID | None = None


class Error(BaseModel):
    code: Annotated[str, Field(examples=['INSUFFICIENT_STOCK'])]
    message: str
    trace_id: Annotated[
        str,
        Field(
            description="Identifiant OpenTelemetry pour retrouver l'appel dans Jaeger"
        ),
    ]
