"""Document processing services.

Split into focused modules so each responsibility (validation, storage, PDF
extraction, OCR, classification, field extraction) stays small and testable:

- :mod:`validation`      - untrusted upload validation (type/size/content)
- :mod:`storage`         - safe local file storage
- :mod:`pdf_extractor`   - text extraction from PDFs (PyMuPDF)
- :mod:`image_ocr`       - Tesseract OCR for images (Pillow preprocessing)
- :mod:`pdf_ocr`         - OCR fallback for scanned PDF pages
- :mod:`classification`  - rule-based document classification
- :mod:`field_extraction`- rule-based structured field extraction
- :mod:`processor`       - pipeline orchestration
"""
