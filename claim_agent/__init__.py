"""Medical claim agent: reads invoices and produces structured medical claim forms."""

from typing import TYPE_CHECKING

__version__ = "0.1.0"

if TYPE_CHECKING:
    from .agent import ClaimAgent
    from .models import (
        Address,
        BillingProvider,
        ClaimForm,
        Diagnosis,
        Invoice,
        InvoiceLineItem,
        Patient,
        ServiceLine,
        ValidationResult,
    )

    __all__ = [
        "ClaimAgent",
        "ClaimForm",
        "Invoice",
        "InvoiceLineItem",
        "Patient",
        "BillingProvider",
        "Address",
        "Diagnosis",
        "ServiceLine",
        "ValidationResult",
    ]


def __getattr__(name: str):
    if name == "ClaimAgent":
        from .agent import ClaimAgent

        return ClaimAgent
    from . import models

    try:
        return getattr(models, name)
    except AttributeError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
