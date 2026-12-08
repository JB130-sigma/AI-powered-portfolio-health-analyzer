from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, model_validator


class PortfolioCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    benchmark_code: str = Field(default="NIFTY_50_PROXY", max_length=50)


class PortfolioUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    benchmark_code: str | None = Field(default=None, max_length=50)


class PortfolioResponse(BaseModel):
    id: int
    user_id: int
    name: str
    description: str | None
    benchmark_code: str
    created_at: datetime
    updated_at: datetime


class TransactionCreateRequest(BaseModel):
    scheme_code: int = Field(..., gt=0)
    transaction_type: Literal["PURCHASE", "REDEMPTION", "SIP", "DIVIDEND"]
    transaction_date: date
    nav: Decimal = Field(..., gt=0)
    units: Decimal | None = Field(default=None, gt=0)
    amount: Decimal | None = Field(default=None, gt=0)
    charges: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_units_and_amount(self):
        if self.transaction_date > date.today():
            raise ValueError("transaction_date cannot be in the future")
        if self.units is None and self.amount is None:
            raise ValueError("Either units or amount (or both) must be provided")
        if self.units is None and self.amount is not None:
            self.units = (self.amount / self.nav).quantize(Decimal("0.000001"))
        if self.amount is None and self.units is not None:
            self.amount = (self.units * self.nav).quantize(Decimal("0.01"))
        if self.units <= 0 or self.amount <= 0:
            raise ValueError("units and amount must be strictly positive")
        return self


class TransactionResponse(BaseModel):
    id: int
    portfolio_id: int
    scheme_code: int
    scheme_name: str | None = None
    amc: str | None = None
    scheme_category: str | None = None
    transaction_type: str
    transaction_date: date
    nav: Decimal
    units: Decimal
    amount: Decimal
    charges: Decimal
    notes: str | None
    created_at: datetime
