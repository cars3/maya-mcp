"""PDF to annotated paper: the same steps as the Maya web app, as plain functions.

The web app (app.py at the repository root) builds a ZIP for download. Here the two MCP tools share
one path instead:

    read_pdf()  -> Docling turns the PDF into Markdown, with figures written to an images folder
    annotate()  -> core.annotate_paper() finds terms, looks them up in OLS4 and picks definitions

`convert` writes the results to disk; `glossary` returns only the table.
"""
from __future__ import annotations

import json
import shutil
import threading
import zipfile
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from . import core, ocr
from .config import Settings

# Docling holds large layout and OCR models in memory; one conversion at a time keeps that bounded.
_conversion_lock = threading.Lock()


class PipelineError(Exception):
    """A failure with a message that is safe and useful to show the calling agent."""


@lru_cache(maxsize=1)
def _converter():
    # Imported here so the server starts, lists its tools and answers quickly. Docling and its
    # models load on the first conversion, which can take a while the first time.
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        generate_picture_images=True,
        do_table_structure=False,  # same as the web app: tables are left out of the Markdown
        do_ocr=False,  # OCR is GLM-OCR's job (maya_mcp/ocr.py)
    )
    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=options),
    })


def check_pdf(path_text: str, max_bytes: int) -> Path:
    """Resolve and validate the PDF path the agent passed in."""
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        raise PipelineError(
            f"Pass an absolute path to the PDF. Got {path_text!r}; the server's working directory "
            "is not the user's, so relative paths are ambiguous."
        )
    if not path.is_file():
        raise PipelineError(f"No file at {path}.")
    size = path.stat().st_size
    if size > max_bytes:
        raise PipelineError(
            f"{path.name} is {size / 1024 / 1024:.1f} MB; the limit is {max_bytes // 1024 // 1024} MB "
            "(MAYA_MAX_PDF_MB)."
        )
    with path.open("rb") as source:
        if source.read(5) != b"%PDF-":
            raise PipelineError(f"{path.name} is not a PDF (it does not start with %PDF-).")
    return path


def read_pdf(pdf: Path, images_dir: Path | None, settings: Settings) -> str:
    """Convert the PDF to Markdown. With images_dir, figures are saved there and linked by path."""
    from docling_core.types.doc import DocItemLabel, ImageRefMode

    # Pages with no usable text layer are read by GLM-OCR; docling handles born-digital PDFs.
    if settings.ocr and ocr.is_scanned(pdf):
        markdown = ocr.pdf_to_markdown(pdf)
        if images_dir is not None:
            images_dir.mkdir(parents=True, exist_ok=True)
        return markdown

    with _conversion_lock:
        document = _converter().convert(pdf).document
    labels = set(DocItemLabel) - {DocItemLabel.TABLE}
    if images_dir is None:
        return document.export_to_markdown(labels=labels, image_mode=ImageRefMode.PLACEHOLDER)

    markdown_path = images_dir.parent / "document.md"
    document.save_as_markdown(
        markdown_path, artifacts_dir=images_dir,
        image_mode=ImageRefMode.REFERENCED, labels=labels,
    )
    # Docling links figures by absolute path into the scratch folder, which is deleted afterwards.
    # Point the links at images/ next to the Markdown, where write_outputs() puts them.
    markdown = markdown_path.read_text(encoding="utf-8")
    return markdown.replace(f"]({images_dir.resolve().as_posix()}/", "](images/").replace(
        f"]({images_dir.as_posix()}/", "](images/"
    )


def make_client(settings: Settings):
    from openai import OpenAI

    if not settings.api_key:
        raise PipelineError(
            "MAYA_API_KEY is not set. Maya calls a language model to find the terms in a paper, and "
            "it uses your own key for that. Add MAYA_API_KEY to the server's environment in your "
            "MCP client config (see .env.example), then restart the client."
        )
    return OpenAI(base_url=settings.base_url, api_key=settings.api_key, timeout=settings.timeout)


def annotate(markdown: str, settings: Settings, max_terms: int, ontologies: tuple[str, ...], progress=None):
    return core.annotate_paper(
        markdown,
        client=make_client(settings),
        model=settings.model,
        decision_model=settings.decision_model,
        max_keywords=max_terms,
        ontologies=ontologies,
        progress=progress,
    )


# ---------------------------------------------------------------- results


@dataclass(frozen=True)
class GlossaryRow:
    number: int
    term: str
    definition: str
    ontology_id: str
    ontology: str
    label: str
    iri: str


def glossary_rows(result: core.PaperAnnotations) -> list[GlossaryRow]:
    return [
        GlossaryRow(
            number=number,
            term=item.mention,
            definition=" ".join(item.definition.split()),
            ontology_id=item.candidate["id"],
            ontology=item.candidate["ontology"],
            label=item.candidate["label"],
            iri=item.candidate["iri"],
        )
        for number, item in enumerate(result.annotations, start=1)
    ]


def glossary_table(rows: list[GlossaryRow]) -> str:
    """The same Markdown table the web app appends to its footnote view."""
    if not rows:
        return ""
    cell = lambda text: text.replace("|", r"\|")
    lines = ["| # | Term | Definition | Source |", "|---|---|---|---|"]
    for row in rows:
        lines.append(
            f"| {row.number} | {cell(row.term)} | {cell(row.definition)} | [{row.ontology_id}](<{row.iri}>) |"
        )
    return "\n".join(lines) + "\n"


def write_outputs(result: core.PaperAnnotations, work: Path, out_dir: Path, make_zip: bool) -> dict[str, Path]:
    """Write the web app's ZIP contents to out_dir: document.md, glossary.json and images/.

    Also writes document-glossary.md (the footnote view with the table), which the web app keeps in
    memory but never ships. With make_zip, the same files go into maya-results.zip as well.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    files["document"] = out_dir / "document.md"
    files["document"].write_text(result.inline, encoding="utf-8")
    files["glossary_view"] = out_dir / "document-glossary.md"
    files["glossary_view"].write_text(result.glossary, encoding="utf-8")
    files["glossary_json"] = out_dir / "glossary.json"
    files["glossary_json"].write_text(
        json.dumps([asdict(item) for item in result.annotations], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    images_src = work / "images"
    if images_src.is_dir() and any(images_src.iterdir()):
        images_dst = out_dir / "images"
        shutil.copytree(images_src, images_dst, dirs_exist_ok=True)
        files["images"] = images_dst

    if make_zip:
        files["zip"] = out_dir / "maya-results.zip"
        with zipfile.ZipFile(files["zip"], "w", zipfile.ZIP_DEFLATED) as archive:
            for key in ("document", "glossary_view", "glossary_json"):
                archive.write(files[key], files[key].name)
            if "images" in files:
                for image in sorted(files["images"].rglob("*")):
                    if image.is_file():
                        archive.write(image, image.relative_to(out_dir))
    return files
