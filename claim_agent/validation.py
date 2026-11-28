"""Business-rule validation of a filled claim form (pre-submission checks)."""

from __future__ import annotations

from datetime import date

from .models import ClaimForm, ValidationIssue, ValidationResult

ICD10_RE = r"^[A-TV-Z][0-9][0-9AB](?:\.?[0-9A-TV-Z]{1,4})?$"
CPT_RE = r"^\d{4,5}$"
MODIFIER_RE = r"^(?:[A-Z0-9]{2})$"


def _npi_valid(npi: str) -> bool:
    if not npi.isdigit() or len(npi) != 10:
        return False
    base = "80840" + npi[:9]
    total, double = 0, True
    for ch in reversed(base):
        d = int(ch)
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    check = (10 - (total % 10)) % 10
    return check == int(npi[9])


def validate_claim(claim: ClaimForm) -> ValidationResult:
    import re

    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    def err(field: str, message: str) -> None:
        errors.append(ValidationIssue(field=field, message=message, severity="error"))

    def warn(field: str, message: str) -> None:
        warnings.append(ValidationIssue(field=field, message=message, severity="warning"))

    p = claim.patient
    if not p.first_name or not p.last_name:
        err("patient.name", "Patient first and last name are required.")
    if p.date_of_birth is None:
        err("patient.date_of_birth", "Patient date of birth is required.")
    elif p.date_of_birth > date.today():
        err("patient.date_of_birth", "Patient date of birth is in the future.")
    if p.sex == "U":
        warn("patient.sex", "Patient sex not indicated; payer may reject the claim.")
    if not claim.payer.get("name"):
        warn("payer.name", "Payer name missing; claim cannot be routed.")
    if not (claim.payer.get("policy_number") or p.member_id):
        err("payer.policy_number", "Insured policy/member ID is required.")

    bp = claim.billing_provider
    if not bp.name:
        err("billing_provider.name", "Billing provider name is required.")
    if not bp.npi:
        err("billing_provider.npi", "Billing provider NPI is required.")
    elif not _npi_valid(bp.npi):
        err("billing_provider.npi", f"NPI {bp.npi} fails the Luhn checksum.")

    if not claim.diagnoses:
        err("diagnoses", "At least one ICD-10 diagnosis code is required.")
    for d in claim.diagnoses:
        if not re.match(ICD10_RE, d.code):
            warn(f"diagnoses[{d.code}]", f"'{d.code}' does not look like a valid ICD-10-CM code.")

    today = date.today()
    line_charge_sum = 0.0
    for line in claim.service_lines:
        label = f"service_lines[{line.line_number}]"
        if not line.cpt_code:
            err(f"{label}.cpt_code", "CPT/HCPCS code is required on every service line.")
        elif not re.match(CPT_RE, line.cpt_code):
            warn(f"{label}.cpt_code", f"'{line.cpt_code}' is not a standard 5-digit CPT/HCPCS code.")
        for mod in line.modifiers:
            if not re.match(MODIFIER_RE, mod):
                warn(f"{label}.modifiers", f"Modifier '{mod}' must be two characters.")
        if line.service_date is None:
            err(f"{label}.service_date", "Date of service is required.")
        else:
            if line.service_date > today:
                err(f"{label}.service_date", f"Service date {line.service_date} is in the future.")
            dob = claim.patient.date_of_birth
            if dob and line.service_date < dob:
                err(f"{label}.service_date", "Service date precedes the patient's date of birth.")
        if line.place_of_service.value not in {"11", "02", "21", "22", "23", "81"}:
            warn(f"{label}.place_of_service", f"Uncommon place of service '{line.place_of_service}'.")
        for pointer in line.diagnosis_pointers:
            if pointer < 1 or pointer > len(claim.diagnoses):
                err(
                    f"{label}.diagnosis_pointers",
                    f"Pointer {pointer} has no matching diagnosis (have {len(claim.diagnoses)}).",
                )
        if line.units <= 0:
            err(f"{label}.units", "Units must be positive.")
        line_charge_sum += line.charge

    total = claim.totals.get("total_charge", 0)
    if line_charge_sum and abs(line_charge_sum - total) > 0.01:
        err(
            "totals.total_charge",
            f"Sum of service lines ({line_charge_sum:.2f}) does not match total charge ({total:.2f}).",
        )
    if total <= 0:
        err("totals.total_charge", "Total charge must be greater than zero.")

    return ValidationResult(ok=not errors, errors=errors, warnings=warnings)
