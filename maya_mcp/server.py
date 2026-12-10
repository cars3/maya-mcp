"""Maya MCP server: annotate life sciences papers with ontology definitions.

Two tools:
    convert   the Maya website's output, written to disk: document.md with each term's definition in
              braces, document-glossary.md with numbered footnotes and the table, glossary.json, the
              figures, and a ZIP of all of it
    glossary  only the glossary table, returned to the agent; nothing is written

Run:
    maya-mcp                         # console script (stdio)
    python -m maya_mcp.server        # module form (stdio)
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

# Allow `python maya_mcp/server.py` from a checkout as well as the module and console-script forms.
_PACKAGE_PARENT = Path(__file__).resolve().parent.parent
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

import anyio
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from maya_mcp import pipeline
from maya_mcp.config import Settings

INSTRUCTIONS = """\
Maya reads a life sciences paper (PDF), finds its technical terms with a language model, looks each
one up in OLS4 (the EMBL-EBI Ontology Lookup Service) and picks the definition that fits the paper.

- Use `glossary` when the user wants the terms explained, a reading aid, or ontology IDs. It returns
  the table and writes nothing.
- Use `convert` when the user wants the annotated paper itself: Markdown with definitions inline,
  plus the glossary, figures and a ZIP, written to a folder.

Both take an absolute path to a PDF on this machine. A paper takes minutes: Docling reads the PDF
first, then the model makes one round per section chunk and one per paragraph that needs a
definition. Progress is reported throughout; tell the user it is running rather than retrying. Every definition comes from OLS4 with its source ID; report them as given
and never invent one. Terms Maya could not match are listed separately.
"""

mcp = MCPServer("maya", instructions=INSTRUCTIONS, log_level="WARNING")

MAX_TERMS_LIMIT = 40


# ---------------------------------------------------------------- results


class GlossaryEntry(BaseModel):
    number: int = Field(description="Footnote number, in document order.")
    term: str = Field(description="The term as it first appears in the paper.")
    definition: str = Field(description="The definition chosen from OLS4.")
    ontology_id: str = Field(description="Ontology term ID, e.g. GO:0005739.")
    ontology: str = Field(description="OLS4 ontology name, e.g. go.")
    label: str = Field(description="The ontology term's own label.")
    iri: str = Field(description="Link to the term.")


class GlossaryResult(BaseModel):
    pdf: str
    terms: list[GlossaryEntry]
    table: str = Field(description="The glossary as a Markdown table, ready to show.")
    unresolved: list[str] = Field(description="Terms found in the paper with no fitting OLS4 definition.")
    seconds: float


class ConvertResult(BaseModel):
    pdf: str
    output_dir: str
    files: dict[str, str] = Field(
        description=(
            "document: Markdown with definitions in braces after each term's first use. "
            "glossary_view: Markdown with numbered footnotes and the table. "
            "glossary_json: the annotations as JSON. images: the figures. zip: all of the above."
        )
    )
    terms_annotated: int
    table: str = Field(description="The glossary as a Markdown table.")
    unresolved: list[str]
    seconds: float


# ---------------------------------------------------------------- shared run


class _Progress:
    """Turn the pipeline's per-stage counts into one rising MCP progress value.

    Units: one for reading the PDF, one per extraction round, one per OLS4 lookup and one per decision
    round. The decision count is unknown until the lookups finish, so it is guessed as one per term
    and corrected then; the reported value never goes down.
    """

    LABELS = {
        "extract": "Finding the terms",
        "lookup": "Looking up definitions in OLS4",
        "decide": "Choosing definitions",
    }

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.counts = {"read": [0, 1], "extract": [0, 0], "lookup": [0, 0], "decide": [0, 0]}
        self.reported = 0.0

    def send(self, message: str) -> None:
        done = sum(value[0] for value in self.counts.values())
        total = sum(value[1] for value in self.counts.values())
        if not self.counts["decide"][1]:
            total += self.counts["lookup"][1]  # guess: up to one decision round per term
        self.reported = max(self.reported, float(done))
        total = max(float(total), self.reported)
        anyio.from_thread.run(self.ctx.report_progress, self.reported, total, message)

    def stage(self, stage: str, done: int, total: int) -> None:
        if stage not in self.counts:
            return
        if stage == "read":
            self.counts["read"] = [done, 1]
            self.send("Reading the PDF with Docling" if not done else "PDF read")
            return
        self.counts["read"] = [1, 1]  # any later stage means the PDF has been read
        if total:
            self.counts[stage] = [done, total]
        unit = "round" if stage != "lookup" else "term"
        detail = f", {unit} {done} of {total}" if total else ""
        self.send(self.LABELS[stage] + detail)


def _settings_or_error() -> Settings:
    settings = Settings.from_env()
    if not settings.api_key:
        pipeline.make_client(settings)  # raises the explanatory PipelineError
    return settings


def _check_inputs(pdf_path: str, max_terms: int, settings: Settings) -> Path:
    if not 1 <= max_terms <= MAX_TERMS_LIMIT:
        raise pipeline.PipelineError(f"max_terms must be between 1 and {MAX_TERMS_LIMIT}; got {max_terms}.")
    return pipeline.check_pdf(pdf_path, settings.max_pdf_bytes)


def _explain(error: Exception) -> str:
    """A message the agent can act on, without stack traces or secrets."""
    if isinstance(error, pipeline.PipelineError):
        return str(error)
    name = type(error).__name__
    text = str(error)
    if name == "AuthenticationError":
        return "The model provider rejected MAYA_API_KEY. Check the key and MAYA_BASE_URL."
    if name in ("NotFoundError", "BadRequestError") and "model" in text.lower():
        return f"The model provider did not accept MAYA_MODEL. Details: {text[:300]}"
    if name in ("APIConnectionError", "APITimeoutError"):
        return f"Could not reach the model provider at MAYA_BASE_URL ({name}). Try again in a minute."
    if name == "RateLimitError":
        return "The model provider is rate limiting this key. Wait a minute and try again."
    if "ols4" in text or name in ("ConnectionError", "Timeout", "ReadTimeout", "HTTPError"):
        return f"OLS4 (www.ebi.ac.uk/ols4) did not answer ({name}). Try again shortly."
    return f"{name}: {text[:300]}"


async def _run(ctx: Context, work, *args):
    try:
        return await anyio.to_thread.run_sync(work, *args)
    except Exception as error:  # every failure goes back to the agent as a readable tool error
        raise ToolError(_explain(error)) from error


def _unresolved(result) -> list[str]:
    annotated = {item.mention.casefold() for item in result.annotations}
    names: dict[str, None] = {}
    for mention in result.unresolved:
        if mention.text.casefold() not in annotated:
            names.setdefault(mention.text, None)
    return list(names)


# ---------------------------------------------------------------- tools


@mcp.tool(
    annotations=ToolAnnotations(
        title="Glossary of a paper's terms",
        readOnlyHint=True,
        openWorldHint=True,
    )
)
async def glossary(
    pdf_path: str,
    ctx: Context,
    max_terms: int = 15,
    ontologies: list[str] | None = None,
) -> GlossaryResult:
    """Build the ontology glossary for a paper: each key term with its OLS4 definition and source ID.

    Reads the PDF, finds its field-specific terms, looks each up in OLS4 and picks the definition
    that fits how the paper uses it. Writes nothing; returns the table. Takes minutes, depending
    on the paper's length.

    Args:
        pdf_path:   absolute path to the PDF on this machine.
        max_terms:  most terms to look up, 1 to 40. Default 15, the same as the Maya website.
        ontologies: limit OLS4 to these ontologies, e.g. ["go", "chebi", "ncbitaxon"]. Default: all.

    Returns:
        terms (number, term, definition, ontology_id, ontology, label, iri), the same as a Markdown
        table, and the terms that found no fitting definition.
    """
    started = time.monotonic()
    try:
        settings = _settings_or_error()
        pdf = _check_inputs(pdf_path, max_terms, settings)
    except pipeline.PipelineError as error:
        raise ToolError(str(error)) from error
    progress = _Progress(ctx)

    def work():
        progress.stage("read", 0, 1)
        markdown = pipeline.read_pdf(pdf, None, settings)
        return pipeline.annotate(markdown, settings, max_terms, tuple(ontologies or ()), progress.stage)

    result = await _run(ctx, work)
    rows = pipeline.glossary_rows(result)
    return GlossaryResult(
        pdf=str(pdf),
        terms=[GlossaryEntry(**vars(row)) for row in rows],
        table=pipeline.glossary_table(rows),
        unresolved=_unresolved(result),
        seconds=round(time.monotonic() - started, 1),
    )


@mcp.tool(
    annotations=ToolAnnotations(
        title="Annotate a paper with definitions",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=True,
    )
)
async def convert(
    pdf_path: str,
    ctx: Context,
    output_dir: str | None = None,
    max_terms: int = 15,
    ontologies: list[str] | None = None,
    make_zip: bool = True,
) -> ConvertResult:
    """Annotate a paper the way the Maya website does, and write the results to a folder.

    The first use of each key term gets its OLS4 definition in braces, e.g. "mitochondria {an
    organelle ...}". Writes document.md (definitions inline), document-glossary.md (numbered
    footnotes plus the glossary table), glossary.json, the paper's figures in images/, and
    maya-results.zip with all of it. Takes minutes, depending on the paper's length.

    Args:
        pdf_path:   absolute path to the PDF on this machine.
        output_dir: absolute folder to write into; created if missing, existing files with the same
                    names are replaced. Default: a new folder under ~/maya-output (MAYA_OUTPUT_DIR).
        max_terms:  most terms to look up, 1 to 40. Default 15, the same as the Maya website.
        ontologies: limit OLS4 to these ontologies, e.g. ["go", "chebi"]. Default: all.
        make_zip:   also write maya-results.zip. Default true.

    Returns:
        The output folder, the path of each file written, the glossary table and unmatched terms.
    """
    started = time.monotonic()
    try:
        settings = _settings_or_error()
        pdf = _check_inputs(pdf_path, max_terms, settings)
        if output_dir:
            out = Path(output_dir).expanduser()
            if not out.is_absolute():
                raise pipeline.PipelineError(f"output_dir must be an absolute path; got {output_dir!r}.")
        else:
            out = settings.output_root / f"{pdf.stem}-{time.strftime('%Y%m%d-%H%M%S')}"
    except pipeline.PipelineError as error:
        raise ToolError(str(error)) from error
    progress = _Progress(ctx)

    def work():
        with tempfile.TemporaryDirectory(prefix="maya-") as tmp:
            scratch = Path(tmp)
            progress.stage("read", 0, 1)
            markdown = pipeline.read_pdf(pdf, scratch / "images", settings)
            result = pipeline.annotate(markdown, settings, max_terms, tuple(ontologies or ()), progress.stage)
            files = pipeline.write_outputs(result, scratch, out, make_zip)
        return result, files

    result, files = await _run(ctx, work)
    rows = pipeline.glossary_rows(result)
    return ConvertResult(
        pdf=str(pdf),
        output_dir=str(out),
        files={name: str(path) for name, path in files.items()},
        terms_annotated=len(rows),
        table=pipeline.glossary_table(rows),
        unresolved=_unresolved(result),
        seconds=round(time.monotonic() - started, 1),
    )


def main() -> None:
    """Run the server over stdio."""
    # Docling and the HTTP clients log every request at INFO; on stdio that ends up in the agent's MCP log.
    import logging
    for name in ("httpx", "openai", "docling", "RapidOCR"):
        logging.getLogger(name).setLevel(logging.WARNING)
    mcp.run()


if __name__ == "__main__":
    main()
