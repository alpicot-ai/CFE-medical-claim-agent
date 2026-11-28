"""Mapping from an extracted :class:`Invoice` to a structured CMS-1500-style claim."""

from __future__ import annotations

import hashlib
from datetime import date

from .models import (
    BillingProvider,
    ClaimForm,
    Diagnosis,
    Invoice,
    PlaceOfService,
    ServiceLine,
)

DESCRIPTION_TO_POS = {
    "telehealth": PlaceOfService.TELEHEALTH,
    "telemedicine": PlaceOfService.TELEHEALTH,
    "video visit": PlaceOfService.TELEHEALTH,
    "emergency": PlaceOfService.EMERGENCY_ROOM,
    "er ": PlaceOfService.EMERGENCY_ROOM,
    "hospital": PlaceOfService.HOSPITAL_OUTPATIENT,
    "laboratory": PlaceOfService.LAB,
    "lab": PlaceOfService.LAB,
}


class InvoiceToClaimMapper:
    def map(self, invoice: Invoice) -> ClaimForm:
        claim = ClaimForm()
        claim.source_invoice = invoice.source_file
        claim.claim_id = self._claim_id(invoice)

        claim.patient = invoice.patient
        claim.payer = {
            "name": invoice.payer_name,
            "policy_number": invoice.policy_number or invoice.patient.member_id,
            "group_number": invoice.patient.group_number,
        }
        claim.billing_provider = invoice.provider
        claim.service_facility = BillingProvider(
            name=invoice.provider.name,
            npi=invoice.provider.npi,
            address=invoice.provider.address,
        )

        claim.diagnoses = self._diagnoses(invoice)
        claim.service_lines = self._service_lines(invoice, claim.diagnoses)
        claim.totals = self._totals(invoice)
        return claim

    @staticmethod
    def _claim_id(invoice: Invoice) -> str:
        if invoice.invoice_number:
            return f"CLM-{invoice.invoice_number}"
        digest = hashlib.sha1((invoice.source_file + invoice.raw_text[:256]).encode()).hexdigest()[:10]
        return f"CLM-AUTO-{digest.upper()}"

    @staticmethod
    def _diagnoses(invoice: Invoice) -> list[Diagnosis]:
        seen: dict[str, Diagnosis] = {}
        for line in invoice.lines:
            for code in line.icd10_codes:
                if code.upper() not in seen:
                    seen[code.upper()] = Diagnosis(code=code.upper())
        ordered = sorted(seen.values(), key=lambda d: d.code)
        return ordered

    def _service_lines(self, invoice: Invoice, diagnoses: list[Diagnosis]) -> list[ServiceLine]:
        diagnosis_index = {d.code: i + 1 for i, d in enumerate(diagnoses)}
        result: list[ServiceLine] = []
        for idx, item in enumerate(invoice.lines, start=1):
            pointers = sorted(
                filter(None, (diagnosis_index.get(c.upper()) for c in item.icd10_codes))
            ) or ([1] if diagnoses else [])
            result.append(
                ServiceLine(
                    line_number=idx,
                    service_date=item.service_date or invoice.invoice_date or date.today(),
                    place_of_service=self._pos_for(item.description),
                    cpt_code=item.cpt_code,
                    modifiers=item.modifiers,
                    diagnosis_pointers=pointers,
                    units=item.units,
                    charge=item.total,
                )
            )
        return result

    @staticmethod
    def _pos_for(description: str) -> PlaceOfService:
        desc = (description or "").lower()
        for needle, pos in DESCRIPTION_TO_POS.items():
            if needle in desc:
                return pos
        return PlaceOfService.OFFICE

    @staticmethod
    def _totals(invoice: Invoice) -> dict:
        total = invoice.total_charges or invoice.compute_total()
        return {
            "total_charge": round(total, 2),
            "insurance_paid": round(invoice.insurance_paid, 2),
            "patient_paid": round(invoice.patient_paid, 2),
            "amount_due": round(invoice.amount_due, 2),
        }
