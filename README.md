# OCR-Endpoint

A FastAPI service that takes a PDF, reads it with [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), classifies it, and returns a few fields as JSON. It is a prototype with simple keyword rules.

## Setup

Python 3.11 or 3.12 is recommended.

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

PaddleOCR downloads its models on the first request, so that request needs internet access and is slow. Interactive API docs are at http://127.0.0.1:8000/docs.

### Docker

```bash
docker build -t ocr-endpoint .
docker run -p 8000:8000 ocr-endpoint
```

## API

### `POST /ocr`

Multipart form with one field, `file`, of type `application/pdf`.

```bash
curl -F "file=@receipt.pdf;type=application/pdf" http://127.0.0.1:8000/ocr
```

Response:

```json
{
  "document_type": "medical_certificate",
  "finalJson": { "claimant_name": "john doe", "mc_days": "1 days", "date_of_mc": "from 30-nov-2022" },
  "total_time": 4.2
}
```

(`finalJson` is shortened here; every field of the document type is returned, `null` if not found.)

| Status | `detail` | Meaning |
|---|---|---|
| 400 | `file_missing` | The upload is not `application/pdf` |
| 400 | `invalid_pdf` | Empty, damaged or password-protected PDF |
| 422 | `unsupported_document_type` | No classification rule matched |
| 422 | (validation list) | No `file` field was sent |

## What is extracted

A document is classified by a phrase anywhere in its text, checked in this order. Spacing, case and punctuation are ignored.

| Type | Phrase | Fields filled | Returned but always `null` |
|---|---|---|---|
| `referral_letter` | "kind regards" | `referral_no`, `appointment_date_and_time`, `referral_details` | the other 15 |
| `medical_certificate` | "type of medical certificate" | `claimant_name`, `date_of_mc`, `mc_days` | the other 6 |
| `receipt` | "tax invoice" | `claimant_name`, `total_amount_paid` | the other 4 |

Values are returned as lower-case text lines, not parsed into dates or numbers.

## Limitations

- The rules were written around one sample layout per type. Other layouts may be misclassified or give wrong values.
- Any letter containing "kind regards" is treated as a referral.
- Every page is rendered and OCR'd, with no page or file size limit.
- Requests are processed one at a time by the OCR engine.
- There is no authentication or rate limiting. Do not expose it to the internet as it is.
- Document text is not logged, as it may hold personal and medical data.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests replace the OCR step, so they do not need the models.

## Project layout

| Path | Contents |
|---|---|
| `app/main.py` | The endpoint |
| `app/ocr.py` | OCR, classification and field extraction |
| `app/models.py` | Response model |
| `tests/` | Tests |
| `main_run.ipynb`, `main_test.ipynb` | Exploratory notebooks; not needed to run the service, and they contain local file paths |

To add a document type, add a rule in `classify_document`, write an extractor, and register it in `extract_fields`.
