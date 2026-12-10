"""Unit tests: inputs, settings, the glossary table and progress, with no network and no Docling."""
from __future__ import annotations

import asyncio

import pytest

from maya_mcp import config, core, pipeline, server


def annotation(term: str, definition: str, iri: str, number_id: str) -> core.Annotation:
    return core.Annotation(
        mention=term, paragraph_id="p1", offset=0, definition=definition,
        candidate={"iri": iri, "id": number_id, "label": term, "ontology": "go", "descriptions": [definition]},
    )


def test_glossary_table_matches_the_web_app_format():
    rows = pipeline.glossary_rows(core.PaperAnnotations(
        annotations=[annotation("mitochondria", "An organelle.\nWith a\tdouble membrane.", "http://x/1", "GO:1")],
        unresolved=[], glossary="", inline="",
    ))
    assert rows[0].number == 1 and rows[0].definition == "An organelle. With a double membrane."
    assert pipeline.glossary_table(rows) == (
        "| # | Term | Definition | Source |\n|---|---|---|---|\n"
        "| 1 | mitochondria | An organelle. With a double membrane. | [GO:1](<http://x/1>) |\n"
    )


def test_glossary_table_escapes_pipes_and_is_empty_without_rows():
    rows = pipeline.glossary_rows(core.PaperAnnotations(
        annotations=[annotation("a|b", "x | y", "http://x/2", "GO:2")], unresolved=[], glossary="", inline="",
    ))
    assert r"a\|b" in pipeline.glossary_table(rows) and r"x \| y" in pipeline.glossary_table(rows)
    assert pipeline.glossary_table([]) == ""


def test_render_annotations_from_core_still_produces_both_views():
    markdown = "# Results\n\nThe mitochondria produce energy."
    found = annotation("mitochondria", "An organelle.", "http://x/1", "GO:1")
    found = core.Annotation(found.mention, "p1", markdown.index("mitochondria"), found.definition, found.candidate)
    result = core.render_annotations(markdown, [found], [])
    assert "mitochondria {An organelle.} produce" in result.inline
    assert "mitochondria **[1]**" in result.glossary and "## Ontology glossary" in result.glossary


@pytest.mark.parametrize("make, message", [
    (lambda tmp: "relative/paper.pdf", "absolute path"),
    (lambda tmp: str(tmp / "missing.pdf"), "No file"),
    (lambda tmp: str((tmp / "notes.pdf").write_text("hello") and tmp / "notes.pdf"), "not a PDF"),
])
def test_check_pdf_rejects_bad_input(tmp_path, make, message):
    with pytest.raises(pipeline.PipelineError, match=message):
        pipeline.check_pdf(make(tmp_path), 10_000_000)


def test_check_pdf_enforces_the_size_limit(sample_pdf):
    with pytest.raises(pipeline.PipelineError, match="limit"):
        pipeline.check_pdf(str(sample_pdf), 100)
    assert pipeline.check_pdf(str(sample_pdf), 10_000_000) == sample_pdf


def test_settings_defaults_and_overrides(monkeypatch, tmp_path):
    for name in ("MAYA_API_KEY", "MAYA_BASE_URL", "MAYA_MODEL", "MAYA_DECISION_MODEL", "MAYA_OCR",
                 "MAYA_MAX_PDF_MB", "MAYA_OUTPUT_DIR", "MAYA_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    settings = config.Settings.from_env()
    assert settings.api_key == "" and settings.base_url == config.DEFAULT_BASE_URL
    assert settings.model == config.DEFAULT_MODEL and settings.decision_model is None
    assert settings.ocr is True and settings.max_pdf_bytes == 50 * 1024 * 1024

    monkeypatch.setenv("MAYA_OCR", "false")
    monkeypatch.setenv("MAYA_MAX_PDF_MB", "5")
    monkeypatch.setenv("MAYA_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("MAYA_TIMEOUT", "not a number")
    settings = config.Settings.from_env()
    assert settings.ocr is False and settings.max_pdf_bytes == 5 * 1024 * 1024
    assert settings.output_root == tmp_path and settings.timeout == 120


def test_missing_key_explains_what_to_do(monkeypatch):
    monkeypatch.delenv("MAYA_API_KEY", raising=False)
    with pytest.raises(pipeline.PipelineError, match="MAYA_API_KEY is not set"):
        pipeline.make_client(config.Settings.from_env())


def test_dotenv_never_overrides_the_real_environment(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("MAYA_MODEL=from-file\nMAYA_TIMEOUT='30'\n# comment\nBROKEN LINE\n")
    monkeypatch.setenv("MAYA_MODEL", "from-env")
    monkeypatch.delenv("MAYA_TIMEOUT", raising=False)
    config._load_dotenv(env_file)
    assert config.os.environ["MAYA_MODEL"] == "from-env"
    assert config.os.environ["MAYA_TIMEOUT"] == "30"


def test_progress_only_moves_forward():
    sent = []

    class Ctx:
        async def report_progress(self, progress, total, message):
            sent.append((progress, total, message))

    progress = server._Progress(Ctx())

    async def drive():
        import anyio

        def stages():
            progress.stage("read", 0, 1)
            progress.stage("extract", 0, 0)
            progress.stage("extract", 1, 2)
            progress.stage("extract", 2, 2)
            progress.stage("lookup", 0, 6)   # six terms: guess six decision rounds
            progress.stage("lookup", 6, 6)
            progress.stage("decide", 0, 2)   # only two paragraphs needed a decision
            progress.stage("decide", 2, 2)
        await anyio.to_thread.run_sync(stages)

    asyncio.run(drive())
    values = [value for value, _, _ in sent]
    assert values == sorted(values), values
    assert all(value <= total for value, total, _ in sent)
    assert sent[-1][0] == sent[-1][1] == 11  # 1 read + 2 extract + 6 lookup + 2 decide
    assert sent[0][2] == "Reading the PDF with Docling"
    assert sent[-1][2] == "Choosing definitions, round 2 of 2"


@pytest.mark.parametrize("name, text, expected", [
    ("AuthenticationError", "401", "rejected MAYA_API_KEY"),
    ("RateLimitError", "429", "rate limiting"),
    ("APIConnectionError", "down", "Could not reach the model provider"),
    ("ConnectionError", "www.ebi.ac.uk/ols4 refused", "OLS4"),
])
def test_errors_are_explained(name, text, expected):
    error = type(name, (Exception,), {})(text)
    assert expected in server._explain(error)


def test_figure_links_point_at_the_images_folder_not_the_scratch_folder(monkeypatch, tmp_path):
    """Docling links figures by absolute path into a scratch folder that is deleted afterwards."""
    images = tmp_path / "scratch" / "images"

    class Document:
        def save_as_markdown(self, filename, artifacts_dir, image_mode, labels):
            artifacts_dir.mkdir(parents=True)
            (artifacts_dir / "fig.png").write_bytes(b"png")
            filename.write_text(f"Text.\n\n![Image]({artifacts_dir}/fig.png)\n")

    class Converter:
        def convert(self, pdf):
            return type("Result", (), {"document": Document()})()

    monkeypatch.setattr(pipeline, "_converter", lambda do_ocr: Converter())
    markdown = pipeline.read_pdf(tmp_path / "paper.pdf", images, config.Settings.from_env())
    assert markdown == "Text.\n\n![Image](images/fig.png)\n"
