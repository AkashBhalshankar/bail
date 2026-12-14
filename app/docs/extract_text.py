"""Read text from an uploaded file, locally. PDF text layer first, OCR for scanned pages and images."""
import io
from dataclasses import dataclass, field

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MIN_PAGE_CHARS = 30  # fewer characters than this: treat the page as a scan
_ocr = None


@dataclass
class Extracted:
    text: str
    method: str  # text | ocr | mixed | docx | plain
    pages: int = 1
    warnings: list[str] = field(default_factory=list)


def ocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _ocr_image(png_or_bytes: bytes) -> str:
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    result, _ = _ocr(png_or_bytes)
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


def _pdf(data: bytes) -> Extracted:
    import pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    parts, used_ocr, used_text, warn = [], False, False, []
    for i, page in enumerate(doc, 1):
        t = page.get_text().strip()
        if len(t) >= MIN_PAGE_CHARS:
            used_text = True
            parts.append(t)
            continue
        if not ocr_available():
            warn.append(f"page {i} looks scanned and OCR is not installed")
            parts.append(t)
            continue
        pix = page.get_pixmap(dpi=200)
        parts.append(_ocr_image(pix.tobytes("png")))
        used_ocr = True
    method = "mixed" if used_ocr and used_text else "ocr" if used_ocr else "text"
    return Extracted("\n\n".join(parts).strip(), method, len(doc), warn)


def extract_text(filename: str, data: bytes) -> Extracted:
    name = filename.lower()
    ext = name[name.rfind("."):] if "." in name else ""
    if ext == ".pdf":
        return _pdf(data)
    if ext in IMAGE_EXT:
        if not ocr_available():
            raise ValueError("OCR is not installed (pip install rapidocr-onnxruntime)")
        return Extracted(_ocr_image(data).strip(), "ocr")
    if ext == ".docx":
        from docx import Document
        d = Document(io.BytesIO(data))
        return Extracted("\n".join(p.text for p in d.paragraphs).strip(), "docx")
    if ext in {".txt", ".md", ""}:
        return Extracted(data.decode("utf-8", errors="replace").strip(), "plain")
    raise ValueError(f"unsupported file type: {ext}")
