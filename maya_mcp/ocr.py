"""GLM-OCR page reading for the MCP server.

The app and the MCP server both use this module. Docling keeps doing what it is good at -
layout, reading order, figures - from a PDF's own text layer. OCR is handled here instead
of by docling's built-in engines: pages that carry no usable text layer are rendered and
read with zai-org/GLM-OCR, a 0.9B vision model that runs on the GPU when one is visible.

Set MAYA_GLM_OCR_MODEL to use a different checkpoint; MAYA_OCR=off disables OCR entirely.
"""
from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)

MODEL_ID = "zai-org/GLM-OCR"
PROMPT = "Text Recognition:"
# A page with less text than this in its text layer is treated as image-only (scanned).
MIN_TEXT_CHARS = 80
RENDER_SCALE = 2.0  # ~144 dpi; GLM-OCR reads this well and keeps the page under its token cap

_load_lock = threading.Lock()
_run_lock = threading.Lock()
_loaded: tuple | None = None


def device() -> str:
    """cuda when this container can see a GPU, else cpu."""
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def load():
    """Load the processor and model once per process (first call downloads ~2.7 GB)."""
    global _loaded
    if _loaded is not None:
        return _loaded
    with _load_lock:
        if _loaded is not None:
            return _loaded
        import torch
        from transformers import AutoProcessor, GlmOcrForConditionalGeneration

        target = device()
        dtype = torch.float16 if target == "cuda" else torch.float32
        log.info("Loading %s on %s (%s)", MODEL_ID, target, dtype)
        processor = AutoProcessor.from_pretrained(MODEL_ID)
        model = GlmOcrForConditionalGeneration.from_pretrained(
            MODEL_ID, dtype=dtype, device_map=target if target == "cuda" else None,
        )
        model.eval()
        _loaded = (processor, model)
        return _loaded


def ocr_image(image) -> str:
    """Read one PIL image and return its text."""
    import torch

    processor, model = load()
    messages = [{
        "role": "user",
        "content": [{"type": "image", "image": image}, {"type": "text", "text": PROMPT}],
    }]
    inputs = processor.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
    ).to(model.device)
    with _run_lock, torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=2048)
    prompt_len = inputs["input_ids"].shape[-1]
    return processor.decode(output[0][prompt_len:], skip_special_tokens=True).strip()


def page_texts(pdf_path) -> list[str]:
    """The text layer of each page, as PyMuPDF-free pypdfium2 gives it."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return [page.get_textpage().get_text_range() or "" for page in pdf]
    finally:
        pdf.close()


def is_scanned(pdf_path) -> bool:
    """True when the PDF has almost no text layer, i.e. it needs OCR to be readable."""
    texts = page_texts(pdf_path)
    if not texts:
        return True
    average = sum(len(text.strip()) for text in texts) / len(texts)
    return average < MIN_TEXT_CHARS


def render_page(pdf_path, index: int):
    """Render one page to a PIL image for the model."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return pdf[index].render(scale=RENDER_SCALE).to_pil()
    finally:
        pdf.close()


def pdf_to_markdown(pdf_path, progress=None) -> str:
    """OCR every page and return one Markdown document."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        pages = len(pdf)
    finally:
        pdf.close()

    parts: list[str] = []
    for index in range(pages):
        if progress:
            progress("ocr", index, pages)
        text = ocr_image(render_page(pdf_path, index))
        log.info("GLM-OCR page %d/%d: %d chars", index + 1, pages, len(text))
        parts.append(text)
    if progress:
        progress("ocr", pages, pages)
    return "\n\n".join(part for part in parts if part)
