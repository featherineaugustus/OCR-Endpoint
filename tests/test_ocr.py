import fitz
import pytest
from fastapi.testclient import TestClient

from app import ocr
from app.main import app

client = TestClient(app)


def make_pdf():
    doc = fitz.open()
    doc.new_page()
    return doc.tobytes()


def post(content, content_type="application/pdf"):
    return client.post("/ocr", files={"file": ("a.pdf", content, content_type)})


def test_no_file():
    assert client.post("/ocr").status_code == 422


def test_invalid_type():
    resp = post(b"hello", "text/plain")
    assert resp.status_code == 400
    assert resp.json()["detail"] == "file_missing"


@pytest.mark.parametrize("content", [b"", b"not a pdf"])
def test_broken_pdf(content):
    resp = post(content)
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_pdf"


def test_unsupported_document(monkeypatch):
    monkeypatch.setattr(ocr, "ocr_page_with_paddleocr", lambda pix: ["hello"])
    resp = post(make_pdf())
    assert resp.status_code == 422
    assert resp.json()["detail"] == "unsupported_document_type"


def test_medical_certificate(monkeypatch):
    # Made-up sample data
    lines = ["NAME: JOHN DOE", "1 days", "from 30-Nov-2022",
             "TYPEOFMEDICALCERTIFICATE", "NAME/DESIGNATION/MCRNO"]
    monkeypatch.setattr(ocr, "ocr_page_with_paddleocr", lambda pix: lines)
    body = post(make_pdf()).json()
    assert body["document_type"] == "medical_certificate"
    assert body["finalJson"]["claimant_name"] == "john doe"
    assert body["finalJson"]["mc_days"] == "1 days"
    assert body["finalJson"]["date_of_mc"] == "from 30-nov-2022"


@pytest.mark.parametrize("line, expected", [
    ("Kind regards,", "referral_letter"),
    ("TYPE OF MEDICAL CERTIFICATE", "medical_certificate"),
    ("TAX INVOICE", "receipt"),
    ("Shopping list", None),
])
def test_classify(line, expected):
    assert ocr.classify_document([line]) == expected


def test_receipt():
    fields = ocr.extract_fields_receipt(["Self", "Jane Doe", "Total Amount Paid", "SGD", "$1,234.50"])
    assert fields["claimant_name"] == "jane doe"
    assert fields["total_amount_paid"] == "$1,234.50"


def test_receipt_with_missing_values():
    fields = ocr.extract_fields_receipt(["Total Amount Paid", "n.a.", "Self"])
    assert fields["total_amount_paid"] is None
    assert fields["claimant_name"] is None


def test_referral():
    fields = ocr.extract_fields_referral(
        ["Visit ID: 1", "12 Jan 2026: 10am", "Thank you for seeing", "this patient.",
         "Kind regards,", "Thank you"])
    assert fields["referral_no"] == "visit id: 1"
    assert fields["appointment_date_and_time"] == "12 jan 2026: 10am"
    assert fields["referral_details"] == "thank you for seeing this patient."
