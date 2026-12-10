"""MCP protocol tests: the real server and the real MCP client, in-process and over stdio.

Docling runs for real on a small generated PDF. The model is a local fake (conftest.py), and OLS4 is
patched in-process, so no tokens are spent and the tests need no network. Set MAYA_LIVE_OLS=1 to
run the stdio end-to-end test against the real OLS4 as well.
"""
from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path

import anyio
import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from maya_mcp import core, server

MCP_DIR = Path(__file__).resolve().parent.parent


def fake_ols(session, phrase, *, ontologies=(), limit=5):
    if phrase == "chloroplast":
        return []
    return [{
        "iri": f"http://purl.obolibrary.org/obo/{phrase}",
        "id": f"GO:{abs(hash(phrase)) % 10_000_000:07d}",
        "label": phrase,
        "ontology": ontologies[0] if ontologies else "go",
        "descriptions": [f"Definition of {phrase}."],
    }]


@pytest.fixture()
def env(monkeypatch, fake_model, tmp_path):
    monkeypatch.setenv("MAYA_API_KEY", "test-key")
    monkeypatch.setenv("MAYA_BASE_URL", fake_model["base_url"])
    monkeypatch.setenv("MAYA_MODEL", "fake-model")
    monkeypatch.setenv("MAYA_OCR", "false")
    monkeypatch.setenv("MAYA_OUTPUT_DIR", str(tmp_path / "out-root"))
    monkeypatch.setattr(core, "search_ols4", fake_ols)
    return fake_model


def call(name, arguments, progress=None):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, arguments, progress_callback=progress)
    return anyio.run(go)


def test_lists_two_tools_with_schemas_and_hints():
    async def go():
        async with Client(server.mcp) as client:
            return await client.list_tools()
    tools = {tool.name: tool for tool in anyio.run(go).tools}
    assert set(tools) == {"convert", "glossary"}
    assert tools["glossary"].annotations.read_only_hint is True
    assert tools["convert"].annotations.read_only_hint is False
    assert tools["convert"].annotations.destructive_hint is False
    assert tools["glossary"].input_schema["required"] == ["pdf_path"]
    assert {"pdf_path", "output_dir", "max_terms", "ontologies", "make_zip"} <= set(tools["convert"].input_schema["properties"])
    assert "ctx" not in tools["convert"].input_schema["properties"]
    assert tools["glossary"].output_schema is not None and tools["convert"].output_schema is not None


def test_glossary_returns_the_table_and_writes_nothing(env, sample_pdf, tmp_path):
    updates = []

    async def progress(value, total, message):
        updates.append((value, total, message))

    result = call("glossary", {"pdf_path": str(sample_pdf), "ontologies": ["go"]}, progress)
    assert not result.is_error, result.content
    data = result.structured_content
    terms = {entry["term"]: entry for entry in data["terms"]}
    assert set(terms) == {"mitochondria", "ribosome"}
    assert terms["mitochondria"]["definition"] == "Definition of mitochondria."
    assert terms["mitochondria"]["ontology"] == "go"
    assert data["table"].startswith("| # | Term | Definition | Source |")
    assert "| mitochondria | Definition of mitochondria. |" in data["table"]
    assert not (tmp_path / "out-root").exists()

    # progress: starts at the PDF, ends at 100%, never goes backwards
    values = [value for value, _, _ in updates]
    assert updates[0][2] == "Reading the PDF with Docling"
    assert values == sorted(values) and updates[-1][0] == updates[-1][1]
    assert any("Choosing definitions" in message for _, _, message in updates)
    assert env["calls"].count("extract") >= 1 and "decide" in env["calls"]


def test_convert_writes_the_website_outputs(env, sample_pdf, tmp_path):
    out = tmp_path / "result"
    result = call("convert", {"pdf_path": str(sample_pdf), "output_dir": str(out)})
    assert not result.is_error, result.content
    data = result.structured_content
    assert data["output_dir"] == str(out) and data["terms_annotated"] == 2

    document = (out / "document.md").read_text()
    assert "mitochondria {Definition of mitochondria.}" in document
    assert "ribosome {Definition of ribosome.}" in document
    footnotes = (out / "document-glossary.md").read_text()
    assert "mitochondria **[1]**" in footnotes and "## Ontology glossary" in footnotes
    glossary = json.loads((out / "glossary.json").read_text())
    assert {item["mention"] for item in glossary} == {"mitochondria", "ribosome"}

    with zipfile.ZipFile(out / "maya-results.zip") as archive:
        assert {"document.md", "document-glossary.md", "glossary.json"} <= set(archive.namelist())
    assert set(data["files"]) >= {"document", "glossary_view", "glossary_json", "zip"}


def test_convert_defaults_to_a_new_folder_under_the_output_root(env, sample_pdf, tmp_path):
    result = call("convert", {"pdf_path": str(sample_pdf), "make_zip": False})
    assert not result.is_error, result.content
    out = Path(result.structured_content["output_dir"])
    assert out.parent == tmp_path / "out-root" and out.name.startswith("cell biology notes-")
    assert (out / "document.md").is_file() and not (out / "maya-results.zip").exists()


@pytest.mark.parametrize("arguments, message", [
    ({"pdf_path": "paper.pdf"}, "absolute path"),
    ({"pdf_path": "/nowhere/paper.pdf"}, "No file"),
    ({"pdf_path": "SAMPLE", "max_terms": 0}, "max_terms must be between 1 and 40"),
    ({"pdf_path": "SAMPLE", "output_dir": "relative/out"}, "output_dir must be an absolute path"),
])
def test_bad_arguments_come_back_as_readable_tool_errors(env, sample_pdf, arguments, message):
    arguments = {key: (str(sample_pdf) if value == "SAMPLE" else value) for key, value in arguments.items()}
    name = "convert" if "output_dir" in arguments else "glossary"
    result = call(name, arguments)
    assert result.is_error and message in result.content[0].text
    assert env["calls"] == []  # rejected before any model call


def test_a_rejected_key_is_reported_plainly(env, sample_pdf, monkeypatch):
    monkeypatch.setenv("MAYA_API_KEY", "wrong-key")
    result = call("glossary", {"pdf_path": str(sample_pdf)})
    assert result.is_error and "rejected MAYA_API_KEY" in result.content[0].text
    assert "wrong-key" not in result.content[0].text


def test_missing_key_is_reported_before_any_work(env, sample_pdf, monkeypatch):
    monkeypatch.delenv("MAYA_API_KEY")
    result = call("convert", {"pdf_path": str(sample_pdf)})
    assert result.is_error and "MAYA_API_KEY is not set" in result.content[0].text


# ---------------------------------------------------------------- over stdio, as an agent would run it


def stdio_params(extra_env):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("MAYA_")}
    environment.update(extra_env)
    return StdioServerParameters(command=sys.executable, args=["-m", "maya_mcp.server"], env=environment, cwd=str(MCP_DIR))


def test_stdio_server_starts_and_lists_tools_without_a_key():
    async def go():
        async with Client(stdio_params({})) as client:
            tools = await client.list_tools()
            missing = await client.call_tool("glossary", {"pdf_path": "/tmp/x.pdf"})
            return [tool.name for tool in tools.tools], missing
    names, missing = anyio.run(go)
    assert sorted(names) == ["convert", "glossary"]
    assert missing.is_error and "MAYA_API_KEY is not set" in missing.content[0].text


@pytest.mark.skipif(os.environ.get("MAYA_LIVE_OLS") != "1", reason="set MAYA_LIVE_OLS=1 to call the real OLS4")
def test_stdio_end_to_end_with_real_docling_and_ols(fake_model, sample_pdf, tmp_path):
    out = tmp_path / "live"
    updates = []

    async def progress(value, total, message):
        updates.append((value, total, message))

    async def go():
        params = stdio_params({
            "MAYA_API_KEY": "test-key", "MAYA_BASE_URL": fake_model["base_url"],
            "MAYA_MODEL": "fake-model", "MAYA_OCR": "false",
        })
        async with Client(params) as client:
            return await client.call_tool(
                "convert", {"pdf_path": str(sample_pdf), "output_dir": str(out)}, progress_callback=progress,
            )

    result = anyio.run(go)
    assert not result.is_error, result.content
    assert result.structured_content["terms_annotated"] >= 1
    assert "{" in (out / "document.md").read_text()
    assert updates and updates[-1][0] == updates[-1][1]
