"""Pydantic models for invoices, the CMS-1500-style claim form, and validation results."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Sex(str, Enum):
    MALE = "M"
    FEMALE = "F"
    UNKNOWN = "U"


class Address(BaseModel):
    line1: str = ""
    city: str = ""
    state: str = ""
    postal_code: str = ""
    country: str = "US"


class Patient(BaseModel):
    first_name: str = ""
    last_name: str = ""
    date_of_birth: Optional[date] = None
    sex: Sex = Sex.UNKNOWN
    member_id: str = ""
    group_number: str = ""
    relationship_to_insured: str = "Self"
    address: Address = Field(default_factory=Address)

    @property
    def full_name(self) -> str:
        return f"{self.last_name}, {self.first_name}".strip(", ")


class BillingProvider(BaseModel):
    name: str = ""
    npi: str = ""
    tax_id: str = ""
    phone: str = ""
    address: Address = Field(default_factory=Address)


class Diagnosis(BaseModel):
    code: str
    description: str = ""

    @field_validator("code")
    @classmethod
    def code_upper(cls, v: str) -> str:
        return v.strip().upper()


class InvoiceLineItem(BaseModel):
    service_date: Optional[date] = None
    description: str = ""
    cpt_code: str = ""
    modifiers: list[str] = Field(default_factory=list)
    icd10_codes: list[str] = Field(default_factory=list)
    units: float = 1
    unit_price: float = 0
    total: float = 0


class Invoice(BaseModel):
    invoice_number: str = ""
    invoice_date: Optional[date] = None
    patient: Patient = Field(default_factory=Patient)
    provider: BillingProvider = Field(default_factory=BillingProvider)
    payer_name: str = ""
    policy_number: str = ""
    lines: list[InvoiceLineItem] = Field(default_factory=list)
    total_charges: float = 0
    insurance_paid: float = 0
    patient_paid: float = 0
    amount_due: float = 0
    raw_text: str = ""
    source_file: str = ""

    def compute_total(self) -> float:
        return round(sum(l.total for l in self.lines), 2)


class PlaceOfService(str, Enum):
    OFFICE = "11"
    HOSPITAL_INPATIENT = "21"
    HOSPITAL_OUTPATIENT = "22"
    EMERGENCY_ROOM = "23"
    TELEHEALTH = "02"
    LAB = "81"


class ServiceLine(BaseModel):
    line_number: int
    service_date: Optional[date] = None
    place_of_service: PlaceOfService = PlaceOfService.OFFICE
    cpt_code: str = ""
    modifiers: list[str] = Field(default_factory=list)
    diagnosis_pointers: list[int] = Field(default_factory=list)
    units: float = 1
    charge: float = 0


class ClaimForm(BaseModel):
    """Structured CMS-1500-style medical claim form."""

    form_type: str = "CMS-1500"
    claim_id: str = ""
    patient: Patient = Field(default_factory=Patient)
    payer: dict = Field(default_factory=dict)
    billing_provider: BillingProvider = Field(default_factory=BillingProvider)
    service_facility: BillingProvider = Field(default_factory=BillingProvider)
    diagnoses: list[Diagnosis] = Field(default_factory=list)
    service_lines: list[ServiceLine] = Field(default_factory=list)
    totals: dict = Field(default_factory=dict)
    remarks: str = ""
    source_invoice: str = ""


class ValidationIssue(BaseModel):
    field: str
    message: str
    severity: str  # "error" | "warning"


class ValidationResult(BaseModel):
    ok: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
