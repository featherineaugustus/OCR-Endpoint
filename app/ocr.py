import io
import re
import threading
import time

import fitz
import numpy as np
from PIL import Image

SUPPORTED_TYPES = ["referral_letter", "medical_certificate", "receipt"]

AMOUNT = re.compile(r"^\$?\s*\d[\d,]*(\.\d+)?$")


class InvalidPDF(ValueError):
    """The upload could not be opened as a readable PDF."""


##################################################################################
# Load OCR Engine
##################################################################################
_engine = None
# The engine is shared and is not assumed to be thread-safe
_engine_lock = threading.Lock()


def get_engine():
    """Load PaddleOCR once, on first use."""
    global _engine
    if _engine is None:
        from paddleocr import PaddleOCR
        _engine = PaddleOCR(use_textline_orientation=True, lang='en')
    return _engine


##################################################################################
# Perform OCR on page
##################################################################################
def ocr_page_with_paddleocr(pix):
    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")

    with _engine_lock:
        result = get_engine().predict(np.array(image))

    lines = []
    for page in result:
        lines.extend(page['rec_texts'])
    return lines


##################################################################################
# Classify documents
##################################################################################
def squash(line: str) -> str:
    """Lower case without spaces or punctuation, as OCR spacing varies."""
    return re.sub(r'[^a-z0-9]', '', line.lower())


def classify_document(lines: list):
    squashed = [squash(x) for x in lines]
    rules = [
        ("referral_letter", "kindregards"),
        ("medical_certificate", "typeofmedicalcertificate"),
        ("receipt", "taxinvoice"),
    ]
    for doc_type, phrase in rules:
        if any(phrase in x for x in squashed):
            return doc_type
    return None


##################################################################################
# Extract fields - MC
##################################################################################
def extract_fields_mc(lines):
    output = {
        "claimant_name": None,
        "claimant_address": None,
        "claimant_date_of_birth": None,
        "discharge_date_time": None,
        "icd_code": None,
        "provider_name": None,
        "submission_date_time": None,
        "date_of_mc": None,
        "mc_days": None,
        }

    for item in (x.lower() for x in lines):
        if 'name:' in item:
            output['claimant_name'] = item.replace('name:', '').strip()
        elif item.endswith('days'):
            output['mc_days'] = item
        elif item.startswith('from'):
            output['date_of_mc'] = item

    return output


##################################################################################
# Extract fields - Receipt
##################################################################################
def extract_fields_receipt(lines):
    output = {
        "claimant_name": None,
        "provider_name": None,
        "signature_presence": None,
        "total_amount_paid": None,
        "total_approved_amount": None,
        "total_requested_amount": None
        }

    text = [x.lower() for x in lines]
    for i, item in enumerate(text):
        if 'self' in item and i + 1 < len(text):
            output['claimant_name'] = text[i + 1]
        elif 'total amount paid' in item:
            # The first amount after the label
            output['total_amount_paid'] = next(
                (x for x in text[i + 1:] if AMOUNT.match(x.strip())), None)

    return output


##################################################################################
# Extract fields - Referral
##################################################################################
def extract_fields_referral(lines):
    output = {
        "date_of_birth": None,
        "gender": None,
        "location": None,
        "referral_no": None,
        "visit_date": None,
        "hospital": None,
        "department": None,
        "referral_type": None,
        "appointment_date_and_time": None,
        "appointment_centre_tel": None,
        "clinic": None,
        "block": None,
        "level": None,
        "allergies": None,
        "adverse_reaction": None,
        "indication_of_referral": None,
        "referral_details": None,
        "provisional_diagnosis": None
        }

    text = [x.lower() for x in lines]
    for i, item in enumerate(text):
        if 'id:' in item:
            output['referral_no'] = item
        if re.search(r'20\d{2}:', item):
            output['appointment_date_and_time'] = item
        if 'thank' in item:
            end = next((j for j in range(i + 1, len(text))
                        if 'kindregards' in squash(text[j])), None)
            # Keep the first match, not a later "thank you"
            if end is not None and output['referral_details'] is None:
                output['referral_details'] = ' '.join(text[i:end])

    return output


##################################################################################
# Extract fields
##################################################################################
def extract_fields(doc_type: str, lines: list):
    extractors = {
        "receipt": extract_fields_receipt,
        "referral_letter": extract_fields_referral,
        "medical_certificate": extract_fields_mc,
    }
    return extractors[doc_type](lines) if doc_type in extractors else {}


##################################################################################
# Process file
##################################################################################
def process_file(pdf_bytes: bytes):
    start = time.time()

    try:
        doc = fitz.open(stream=pdf_bytes, filetype='pdf')
    except Exception as e:
        raise InvalidPDF(str(e)) from e

    with doc:
        if doc.needs_pass or doc.page_count == 0:
            raise InvalidPDF("PDF is encrypted or has no pages")

        lines = []
        for page in doc:
            lines.extend(ocr_page_with_paddleocr(page.get_pixmap(dpi=300)))

    doc_type = classify_document(lines)
    fields = extract_fields(doc_type, lines) if doc_type else {}

    return doc_type, lines, fields, time.time() - start
