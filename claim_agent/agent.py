"""Agent orchestration + CLI: invoice file(s) in, filled claim form JSON out."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .extraction import InvoiceReader
from .mapping import InvoiceToClaimMapper
from .validation import validate_claim


class ClaimAgent:
    def __init__(self, use_llm: bool | None = None, model: str = "mistral-small-latest"):
        self.reader = InvoiceReader(use_llm=use_llm, model=model)
        self.mapper = InvoiceToClaimMapper()

    def process(self, invoice_path: str | Path) -> dict:
        invoice = self.reader.extract(Path(invoice_path))
        claim = self.mapper.map(invoice)
        validation = validate_claim(claim)
        return {
            "claim": claim.model_dump(mode="json"),
            "validation": validation.model_dump(),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="claim_agent",
        description="Read an invoice and fill a structured CMS-1500-style medical claim form.",
    )
    parser.add_argument("invoice", help="Path to invoice file (.txt, .md, .json, .pdf, or image)")
    parser.add_argument("-o", "--output", default="-", help="Output JSON path ('-' for stdout)")
    parser.add_argument(
        "--no-llm", action="store_true",
        help="Force rule-based extraction even if MISTRAL_API_KEY is set",
    )
    args = parser.parse_args(argv)

    agent = ClaimAgent(use_llm=False if args.no_llm else None)
    result = agent.process(args.invoice)

    payload = json.dumps(result, indent=2)
    if args.output == "-":
        print(payload)
    else:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
        validation = result["validation"]
        status = "OK" if validation["ok"] else "ERRORS"
        print(
            f"Wrote {out} (validation: {status}, "
            f"{len(validation['errors'])} errors, {len(validation['warnings'])} warnings)",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
