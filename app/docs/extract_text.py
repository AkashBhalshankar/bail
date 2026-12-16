"""Read text from an uploaded file, locally. PDF text layer first, OCR for scanned pages and images."""
import io
import os
from dataclasses import dataclass, field

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MIN_PAGE_CHARS = 30  # fewer characters than this: treat the page as a scan
_ocr = None
_lp = None


@dataclass
class Extracted:
    text: str
    method: str  # text | ocr | mixed | docx | plain
    pages: int = 1
    engine: str = ""  # ocria | rapidocr, when OCR was used
    warnings: list[str] = field(default_factory=list)


def _ocria_ready() -> bool:
    try:
        from liteparse import models
        return any("ocria" in str(m).lower() for m in models.list())
    except Exception:
        return False


def _rapid_ready() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def ocr_engine() -> str:
    """BAIL_OCR = ocria | rapidocr | auto. OCRia reads Telugu; RapidOCR (Chinese/English models) does not."""
    want = os.environ.get("BAIL_OCR", "auto").lower()
    if want in ("ocria", "auto") and _ocria_ready():
        return "ocria"
    if want in ("rapidocr", "auto") and _rapid_ready():
        return "rapidocr"
    return ""


def ocr_available() -> bool:
    return bool(ocr_engine())


def _ocr_ocria(data: bytes) -> str:
    global _lp
    if _lp is None:
        from liteparse import LiteParse
        _lp = LiteParse(ocr_backend="ocria-nano", output_format="text", quiet=True)
    return _lp.parse(data).text  # bytes are parsed in memory, nothing is written to disk


def _ocr_rapid(data: bytes) -> str:
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    result, _ = _ocr(data)
    if not result:
        return ""
    # keep reading order: top to bottom, then left to right, grouped into lines
    boxes = sorted(result, key=lambda r: (r[0][0][1], r[0][0][0]))
    lines: list[list] = []
    for box, txt, _ in boxes:
        y, h = box[0][1], max(1.0, box[2][1] - box[0][1])
        if lines and abs(lines[-1][0] - y) < h * 0.6:
            lines[-1][1].append((box[0][0], txt))
        else:
            lines.append([y, [(box[0][0], txt)]])
    return "\n".join(" ".join(t for _, t in sorted(ln[1])) for ln in lines)


def _ocr_image(data: bytes) -> str:
    return _ocr_ocria(data) if ocr_engine() == "ocria" else _ocr_rapid(data)


def _pdf(data: bytes) -> Extracted:
    import pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    parts, used_ocr, used_text, warn = [], False, False, []
    for i, page in enumerate(doc, 1):
        t = page.get_text().strip()
        if len(t) >= MIN_PAGE_CHARS:
            used_text = True
            parts.append(f"[DOCUMENT_PAGE_{i}]\n{t}")
            continue
        if not ocr_available():
            warn.append(f"page {i} looks scanned and OCR is not installed")
            parts.append(f"[DOCUMENT_PAGE_{i}]\n{t}")
            continue
        pix = page.get_pixmap(dpi=200)
        parts.append(f"[DOCUMENT_PAGE_{i}]\n{_ocr_image(pix.tobytes('png'))}")
        used_ocr = True
    method = "mixed" if used_ocr and used_text else "ocr" if used_ocr else "text"
    return Extracted(
        "\n\n".join(parts).strip(),
        method,
        pages=len(doc),
        engine=ocr_engine() if used_ocr else "",
        warnings=warn,
    )


def extract_text(filename: str, data: bytes) -> Extracted:
    name = filename.lower()
    ext = name[name.rfind("."):] if "." in name else ""
    if ext == ".pdf":
        return _pdf(data)
    if ext in IMAGE_EXT:
        if not ocr_available():
            raise ValueError("OCR is not installed (pip install rapidocr-onnxruntime)")
        return Extracted(f"[DOCUMENT_PAGE_1]\n{_ocr_image(data).strip()}", "ocr", engine=ocr_engine())
    if ext == ".docx":
        from docx import Document
        d = Document(io.BytesIO(data))
        return Extracted("\n".join(p.text for p in d.paragraphs).strip(), "docx")
    if ext in {".txt", ".md", ""}:
        return Extracted(data.decode("utf-8", errors="replace").strip(), "plain")
    raise ValueError(f"unsupported file type: {ext}")
