import logging

from fastapi import FastAPI, File, UploadFile, HTTPException

from app.models import OCRResult
from app.ocr import InvalidPDF, process_file

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="OCR Endpoint")


# A plain function, so FastAPI runs the slow OCR in a thread pool
@app.post("/ocr", response_model=OCRResult)
def ocr_endpoint(file: UploadFile = File(...)):
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="file_missing")

    try:
        doc_type, _, fields, elapsed = process_file(file.file.read())
    except InvalidPDF:
        raise HTTPException(status_code=400, detail="invalid_pdf")

    # Never log the text or fields: they hold personal and medical data
    logger.info("Processed document: type=%s time=%.2fs", doc_type, elapsed)

    if not doc_type:
        raise HTTPException(status_code=422, detail="unsupported_document_type")

    return OCRResult(document_type=doc_type, finalJson=fields, total_time=elapsed)
