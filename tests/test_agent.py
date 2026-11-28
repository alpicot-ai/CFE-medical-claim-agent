"""End-to-end tests for the invoice -> claim pipeline (run: python -m unittest)."""

import unittest

from claim_agent.agent import ClaimAgent
from claim_agent.mapping import InvoiceToClaimMapper
from claim_agent.models import Invoice, InvoiceLineItem, Patient
from claim_agent.validation import _npi_valid, validate_claim


class NpiTests(unittest.TestCase):
    def test_valid_npi_checksum(self):
        self.assertTrue(_npi_valid("1234567893"))
        self.assertTrue(_npi_valid("1982366753"))

    def test_invalid_npi_checksum(self):
        self.assertFalse(_npi_valid("1234567890"))
        self.assertFalse(_npi_valid("12345678934"))


class PipelineTests(unittest.TestCase):
    def test_clinic_invoice_fills_claim(self):
        result = ClaimAgent(use_llm=False).process("samples/invoice_clinic.txt")
        claim = result["claim"]
        self.assertEqual(claim["claim_id"], "CLM-INV-2024-00417")
        self.assertEqual(claim["patient"]["last_name"], "Alvarez")
        self.assertEqual(claim["patient"]["first_name"], "Maria")
        self.assertEqual(claim["patient"]["date_of_birth"], "1986-05-22")
        self.assertEqual(claim["patient"]["sex"], "F")
        self.assertEqual(claim["billing_provider"]["npi"], "1234567893")
        self.assertEqual(claim["payer"]["name"], "Pacific Shield Health")
        self.assertEqual(len(claim["diagnoses"]), 2)
        self.assertEqual(claim["service_lines"][0]["cpt_code"], "99213")
        self.assertEqual(claim["service_lines"][0]["diagnosis_pointers"], [1, 2])
        self.assertEqual(claim["totals"]["total_charge"], 215.00)

    def test_hospital_invoice_fills_claim(self):
        result = ClaimAgent(use_llm=False).process("samples/invoice_hospital.txt")
        claim = result["claim"]
        self.assertEqual(claim["patient"]["last_name"], "Okafor")
        self.assertEqual(len(claim["service_lines"]), 2)
        self.assertEqual(claim["service_lines"][1]["cpt_code"], "99284")
        self.assertEqual(claim["totals"]["amount_due"], 228.00)
        self.assertTrue(result["validation"]["ok"])

    def test_missing_patient_fields_are_errors(self):
        invoice = Invoice(lines=[InvoiceLineItem(total=10)])
        claim = InvoiceToClaimMapper().map(invoice)
        result = validate_claim(claim)
        self.assertFalse(result.ok)
        self.assertTrue(any(i.field == "patient.name" for i in result.errors))


if __name__ == "__main__":
    unittest.main()
