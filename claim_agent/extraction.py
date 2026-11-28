"""Invoice reading and field extraction.

Two strategies:
  1. Regex/heuristic extraction over plain text (default, offline).
  2. Optional LLM-assisted extraction when MISTRAL_API_KEY is set (better on
     messy scans; images/PDFs go through Mistral OCR first).

Supported inputs: .txt / .md / .json text, .pdf, and images (.png/.jpg/.webp).
PDFs and images require the optional LLM path (MISTRAL_API_KEY), because text
extraction of scanned documents needs an OCR model.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Optional

from .models import (
    Address,
    BillingProvider,
    Invoice,
    InvoiceLineItem,
    Patient,
    Sex,
)

TEXT_SUFFIXES = {".txt", ".md", ".json"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

MONTHS = {
    m.lower(): i
    for i, m in enumerate(
        [
            "January", "February", "March", "April", "May", "June", "July",
            "August", "September", "October", "November", "December",
        ],
        start=1,
    )
}


def parse_date(raw: str) -> Optional[date]:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%d %B %Y", "%B %d, %Y"):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    m = re.match(r"(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})", raw)
    if m and m.group(2).lower() in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None


def parse_money(raw: str) -> float:
    cleaned = re.sub(r"[^0-9.]", "", raw)
    try:
        return round(float(cleaned), 2) if cleaned else 0.0
    except ValueError:
        return 0.0


class InvoiceReader:
    """Reads a file into text, then extracts an :class:`Invoice`."""

    def __init__(self, use_llm: Optional[bool] = None, model: str = "mistral-small-latest"):
        self.use_llm = use_llm if use_llm is not None else bool(os.environ.get("MISTRAL_API_KEY"))
        self.model = model

    # ---------- reading ----------

    def read_text(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in TEXT_SUFFIXES:
            return path.read_text(encoding="utf-8", errors="replace")
        if suffix in IMAGE_SUFFIXES or suffix == ".pdf":
            if not self.use_llm:
                raise RuntimeError(
                    f"{suffix} input needs OCR; set MISTRAL_API_KEY to enable the "
                    "Mistral OCR + LLM extraction path, or supply a text invoice."
                )
            return self._mistral_ocr(path)
        raise ValueError(f"Unsupported invoice format: {suffix}")

    def _mistral_ocr(self, path: Path) -> str:
        from mistralai import Mistral

        client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
        with path.open("rb") as fh:
            uploaded = client.files.upload(file={"file_name": path.name, "content": fh})
            signed = client.files.get_signed_url(file_id=uploaded.id)
        ocr = client.ocr.process(
            model="mistral-ocr-latest",
            document={"document_url": signed.url},
            include_image_base64=False,
        )
        return "\n".join(page.markdown for page in ocr.pages)

    # ---------- extraction ----------

    def extract(self, path: Path) -> Invoice:
        text = self.read_text(Path(path))
        invoice = self._llm_extract(text) if self.use_llm else None
        if invoice is None:
            invoice = self._regex_extract(text)
        invoice.raw_text = text
        invoice.source_file = str(path)
        return invoice

    # ----- rule-based extraction -----

    def _regex_extract(self, text: str) -> Invoice:
        flat = "\n".join(line.strip() for line in text.splitlines())

        inv = Invoice()
        inv.invoice_number = self._grab(
            flat, r"Invoice\s*(?:No\.?|Number|#)\s*[:#]?\s*([A-Z0-9\-]+)", ""
        )
        inv.invoice_date = parse_date(
            self._grab(flat, r"(?:Invoice\s*Date|Date(?:\s*of\s*Invoice)?)\s*:?\s*([0-9/\-\sA-Za-z,]+?)\s*$", "")
        )
        inv.payer_name = self._grab(flat, r"(?:Insurance|Payer|Plan)\s*(?:Name)?\s*:?\s*([^\n]+)", "")
        inv.policy_number = self._grab(
            flat, r"(?:Policy|Member\s*ID|Policy\s*Number|Insurance\s*ID)\s*[:#]?\s*([A-Z0-9\-]+)", ""
        )

        inv.patient = self._extract_patient(flat)
        inv.provider = self._extract_provider(flat)
        inv.lines = self._extract_lines(text)

        inv.total_charges = parse_money(
            self._grab(flat, r"Total\s*(?:Charges|Amount)?\s*:?\s*\$?([\d,]+\.\d{2})", "$0.00")
        )
        inv.insurance_paid = parse_money(
            self._grab(flat, r"Insurance\s*(?:Paid|Payment|Adjustment)\s*:?\s*\$?([\d,]+\.\d{2})", "$0.00")
        )
        inv.patient_paid = parse_money(
            self._grab(flat, r"Patient\s*(?:Paid|Payment)\s*:?\s*\$?([\d,]+\.\d{2})", "$0.00")
        )
        inv.amount_due = parse_money(
            self._grab(flat, r"(?:Amount\s*Due|Balance\s*Due|Total\s*Due)\s*:?\s*\$?([\d,]+\.\d{2})", "$0.00")
        )
        if not inv.total_charges:
            inv.total_charges = inv.compute_total()
        return inv

    @staticmethod
    def _grab(text: str, pattern: str, default: str) -> str:
        m = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else default

    def _extract_patient(self, text: str) -> Patient:
        p = Patient()
        name = self._grab(text, r"Patient\s*(?:Name)?\s*:\s*([^\n]+)", "")
        if name:
            p.last_name, _, p.first_name = [seg.strip() for seg in name.partition(",")]
            if not p.first_name:  # no comma: treat whole string as first name
                parts = p.last_name.split()
                p.first_name = parts[-1] if parts else ""
                p.last_name = " ".join(parts[:-1]) if len(parts) > 1 else ""
        p.date_of_birth = parse_date(self._grab(text, r"(?:DOB|Date of Birth)\s*:?\s*([0-9/\-. A-Za-z,]+?)\s*$", ""))
        sex_raw = self._grab(text, r"(?:Sex|Gender)\s*:\s*([A-Za-z])\b", "").upper()
        p.sex = Sex(sex_raw) if sex_raw in Sex._value2member_map_ else Sex.UNKNOWN
        p.member_id = self._grab(text, r"(?:Member\s*ID|Policy\s*Number|Insurance\s*ID)\s*[:#]?\s*([A-Z0-9\-]+)", "")
        p.group_number = self._grab(text, r"Group\s*(?:Number|No\.?|#)\s*[:#]?\s*([A-Z0-9\-]+)", "")
        return p

    def _extract_provider(self, text: str) -> BillingProvider:
        b = BillingProvider()
        b.name = self._grab(text, r"(?:Provider|From|Clinic|Facility|Billing\s*Provider)\s*(?:Name)?\s*:\s*([^\n]+)", "")
        b.npi = self._grab(text, r"NPI\s*[:#]?\s*(\d{10})", "")
        b.tax_id = self._grab(text, r"(?:TIN|Tax\s*ID|EIN)\s*[:#]?\s*(\d{2}-\d{7})", "")
        b.phone = self._grab(
            text,
            r"(?:Phone|Tel(?:ephone)?)\s*:\s*(\+?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4})",
            "",
        )
        addr = self._grab(text, r"Address\s*:\s*([^\n]+)", "")
        cs_match = re.search(r"([A-Za-z .]+),\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)", text)
        if addr or cs_match:
            a = Address(line1=addr)
            if cs_match:
                a.city, a.state, a.postal_code = cs_match.group(1).strip(), cs_match.group(2), cs_match.group(3)
            b.address = a
        return b

    def _extract_lines(self, text: str) -> list[InvoiceLineItem]:
        lines: list[InvoiceLineItem] = []
        cpt_token = r"\d{5}(?:-[A-Z0-9]{2})?"
        icd_token = r"[A-TV-Z][0-9][0-9AB](?:\.[0-9A-TV-Z]{1,4})?"
        pattern = re.compile(
            r"(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\s*"
            r"(?P<desc>[A-Za-z][^\n|]*?)\s*"
            r"(?:CPT[:\s]*(?P<cpt>" + cpt_token + r"))?\s*"
            r"(?:ICD(?:-10)?[:\s]*(?P<icd>" + icd_token + r"(?:[,\s]+" + icd_token + r")*))?\s*"
            r"(?:Qty|Units)?[:\s]*(?P<qty>\d+(?:\.\d+)?)?\s*"
            r"\$?(?P<price>\d+\.\d{2})\s*$",
            re.MULTILINE,
        )
        for m in pattern.finditer(text):
            icd = re.findall(icd_token, m.group("icd") or "")
            lines.append(
                InvoiceLineItem(
                    service_date=parse_date(m.group("date")),
                    description=m.group("desc").strip(" -|"),
                    cpt_code=m.group("cpt") or "",
                    icd10_codes=icd,
                    units=float(m.group("qty") or 1),
                    unit_price=parse_money(m.group("price")),
                    total=parse_money(m.group("price")),
                )
            )
        return lines

    # ----- LLM-assisted extraction -----

    def _llm_extract(self, text: str) -> Optional[Invoice]:
        try:
            from mistralai import Mistral
        except ImportError:
            return None
        client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
        schema = json.dumps(Invoice.model_json_schema(), indent=None)[:6000]
        prompt = (
            "Extract the invoice below into JSON matching this JSON Schema:\n"
            f"{schema}\n\nRules: dates as YYYY-MM-DD, patient name as 'last_name'/'first_name', "
            "money as numbers without currency symbols, unknown fields as empty/omitted. "
            "Return ONLY the JSON object.\n\nINVOICE:\n"
            f"{text[:12000]}"
        )
        resp = client.chat.complete(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        content = resp.choices[0].message.content or ""
        return self._invoice_from_llm_json(content)

    @staticmethod
    def _invoice_from_llm_json(content: str) -> Optional[Invoice]:
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
            data.pop("raw_text", None)
            data.pop("source_file", None)
            return Invoice.model_validate(data)
        except (json.JSONDecodeError, ValueError):
            return None
