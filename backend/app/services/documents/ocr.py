import io
from PIL import Image
import pytesseract

from app.core.config import get_settings


def run_ocr_on_image_bytes(image_bytes: bytes) -> tuple[str, str | None]:
    """Run Tesseract OCR on PNG/JPEG bytes, returning (text, error_or_none)."""
    settings = get_settings()
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            text = pytesseract.image_to_string(img)
        return text.strip(), None
    except pytesseract.TesseractNotFoundError:
        return (
            "",
            "Tesseract OCR binary is not installed or not configured on PATH; scanned pages could not be OCR-processed.",
        )
    except Exception as exc:
        return "", f"OCR failed on scanned page: {exc}"
