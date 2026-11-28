# Medical Claim Agent

Reads an invoice and fills a structured, CMS-1500-style medical claim form as
JSON, with pre-submission validation.

## How it works

1. **Read** (`claim_agent/extraction.py`) — loads `.txt` / `.md` / `.json`
   invoices directly. `.pdf` and image invoices (`.png`, `.jpg`, `.webp`) go
   through Mistral OCR; set `MISTRAL_API_KEY` to enable that path. When a key
   is present, field extraction is also LLM-assisted (schema-constrained JSON),
   which handles messy or unusual invoice layouts; otherwise a rule-based
   regex extractor runs fully offline.
2. **Map** (`claim_agent/mapping.py`) — converts the extracted invoice into a
   structured claim: patient, payer, billing provider, ICD-10 diagnoses,
   numbered service lines with CPT codes, diagnosis pointers, and place of
   service (inferred from the service description), plus charge totals.
3. **Validate** (`claim_agent/validation.py`) — business rules: required
   fields, NPI Luhn checksum, ICD-10 / CPT / modifier formats, dates (not in
   the future, not before the patient's DOB), diagnosis pointers resolving to
   a diagnosis, positive units, and service-line sums matching the total.
4. **Output** — one JSON document containing the filled claim and the
   validation result (errors vs. warnings).

## Usage

```bash
python -m claim_agent path/to/invoice.txt -o claim.json     # write to file
python -m claim_agent path/to/invoice.pdf                    # print to stdout
python -m claim_agent invoice.txt --no-llm                   # force regex mode
```

Exit code is always 0; check `validation.ok` in the output.

Programmatic use:

```python
from claim_agent import ClaimAgent

result = ClaimAgent(use_llm=False).process("samples/invoice_clinic.txt")
print(result["claim"]["patient"]["last_name"])
print(result["validation"]["ok"])
```

## Tests

```bash
python -m unittest discover -s tests
```

## Layout

```
claim_agent/
  models.py       # pydantic schemas: invoice, claim form, validation result
  extraction.py   # file reading (OCR optional) + regex/LLM extraction
  mapping.py      # invoice -> CMS-1500-style claim
  validation.py   # claim business rules
  agent.py        # ClaimAgent orchestration + CLI
  __main__.py     # python -m claim_agent
samples/          # two demo invoices
tests/            # unittest suite
output/           # demo results (claim JSON per invoice)
```

No third-party dependencies beyond `pydantic` (and `mistralai`, only when the
OCR/LLM path is used).
