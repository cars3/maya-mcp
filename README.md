# maya-mcp

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-2.x-black)](https://modelcontextprotocol.io)
[![Definitions](https://img.shields.io/badge/definitions-OLS4-0a7d5a)](https://www.ebi.ac.uk/ols4/)
[![Parsing](https://img.shields.io/badge/parsing-Docling-5b4bdb)](https://github.com/docling-project/docling)
[![OCR](https://img.shields.io/badge/OCR-GLM--OCR-111111)](https://huggingface.co/zai-org/GLM-OCR)
[![Transport](https://img.shields.io/badge/transport-stdio-lightgrey)](#configuration)
[![License](https://img.shields.io/badge/license-MIT-green)](#license)

**Give your agent the ability to read life sciences papers.**

Maya finds the technical terms in a paper, looks each one up in [OLS4](https://www.ebi.ac.uk/ols4/), the
Ontology Lookup Service at EMBL-EBI, and picks the definition that fits how the paper uses it. This MCP
server gives that ability to any MCP-capable agent (Claude Code, Claude Desktop, Codex, Antigravity,
Cursor, OpenCode and more): point it at a PDF and get back a glossary with ontology IDs, or the whole
paper with each definition written in beside its term.

It is the same pipeline as the [Maya website](https://github.com/cars3/maya), packaged for agents. It runs on your machine
with your own model key.

## Quick start

### 1. Get a model key

Maya calls a language model to find a paper's terms and to choose between OLS4 definitions. Any
OpenAI-compatible API that supports JSON-schema structured output works; the defaults are set for
[Luminal](https://luminal.cloud) (`MAYA_BASE_URL=https://flash.luminal.cloud/v1`). Each paper's text is
sent to that provider, and the cost is on your key.

### 2. Run it

```bash
MAYA_API_KEY=your-key uvx --from "git+https://github.com/cars3/maya-mcp" maya-mcp
```

`uvx` fetches and runs the server on demand. Python 3.10+, verified on 3.11 with the `mcp` 2.3 SDK.

**The first run is a large download.** Docling, the PDF parser, depends on PyTorch: about 3.3 GB to
download and 6 GB on disk on Linux x86_64, less on macOS. Later runs start from the cache. Docling also
fetches its layout models the first time it reads a PDF. The first image-only page downloads the
GLM-OCR weights, about 2.7 GB, into the Hugging Face cache. Run the command above once in a terminal before
connecting an agent, so the agent is not left waiting on the install.

Or run it from a checkout:

```bash
git clone https://github.com/cars3/maya.git
cd maya-mcp
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install .
cp .env.example .env                 # then set MAYA_API_KEY in .env
maya-mcp
```

### 3. Connect your agent

Maya registers as a standard stdio MCP server. Most clients accept:

```json
{
  "mcpServers": {
    "maya": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/cars3/maya-mcp", "maya-mcp"],
      "env": { "MAYA_API_KEY": "your-key" }
    }
  }
}
```

Claude Code one-liner:

```bash
claude mcp add maya -e MAYA_API_KEY=your-key -- uvx --from "git+https://github.com/cars3/maya-mcp" maya-mcp
```

One-page guides with each agent's config file and snippet live in
[agent-instructions/agents/](agent-instructions/agents/): Claude Code, Claude Desktop, Codex, Antigravity,
Cursor, OpenCode, Windsurf, Hermes, and a [generic guide](agent-instructions/agents/generic.md) for any
other MCP client.

**Codex needs a longer timeout.** It stops a tool call after 60 seconds by default and a paper takes
longer; its guide sets `tool_timeout_sec`.

### 4. Ask

> "Use Maya to build a glossary of the key terms in ~/papers/scott-1994.pdf."

> "Annotate ~/papers/scott-1994.pdf with Maya and save it to ~/papers/scott-annotated."

## What it exposes

| Tool | What it does | Writes files |
|---|---|---|
| `glossary(pdf_path, max_terms?, ontologies?)` | The glossary table: each key term, its OLS4 definition, ontology ID and link | No |
| `convert(pdf_path, output_dir?, max_terms?, ontologies?, make_zip?)` | What the Maya website produces: the paper with definitions inline, the glossary, the figures and a ZIP | Yes |

Both report progress while they work (reading the PDF, then each model round and each OLS4 lookup),
so clients that show MCP progress show how far a paper has got.

<details>
<summary><b>Arguments, in full</b></summary>

**`glossary`**

| Argument | Type | Meaning |
|---|---|---|
| `pdf_path` | `str` | Absolute path to the PDF on the machine running the server |
| `max_terms` | `int` | Most terms to look up, 1 to 40. Default `15`, the same as the website |
| `ontologies` | `list[str]` | Limit OLS4 to these ontologies, e.g. `["go", "chebi", "ncbitaxon"]`. Default: all |

**`convert`**

| Argument | Type | Meaning |
|---|---|---|
| `pdf_path` | `str` | Absolute path to the PDF |
| `output_dir` | `str` | Absolute folder to write into; created if missing, same-named files replaced. Default: a new folder under `~/maya-output` |
| `max_terms` | `int` | As above |
| `ontologies` | `list[str]` | As above |
| `make_zip` | `bool` | Also write `maya-results.zip`. Default `true` |

</details>

<details>
<summary><b>What a result looks like</b> (from Maya's test run on a developmental biology review)</summary>

`glossary` returns structured content: a `terms` list, the same as a Markdown `table`, and the
`unresolved` terms that found no fitting definition.

```json
{
  "terms": [
    {
      "number": 1,
      "term": "metamorphosis",
      "definition": "A biological process in which an animal physically develops after birth or hatching, involving a conspicuous and relatively abrupt change in the animal's form or structure. ...",
      "ontology_id": "GO:0007552",
      "ontology": "go",
      "label": "metamorphosis",
      "iri": "http://purl.obolibrary.org/obo/GO_0007552"
    }
  ],
  "table": "| # | Term | Definition | Source |\n|---|---|---|---|\n| 1 | metamorphosis | A biological process ... | [GO:0007552](<http://purl.obolibrary.org/obo/GO_0007552>) |\n",
  "unresolved": [],
  "seconds": 10.8
}
```

`seconds` is the wall time of the call; that run used a stand-in model, so a real one takes longer.

`convert` writes these files and returns their paths, the table and the unresolved terms:

| File | Contents |
|---|---|
| `document.md` | The paper as Markdown, each term's definition in braces after its first use: `metamorphosis {A biological process ...}` |
| `document-glossary.md` | The paper with numbered footnotes, `metamorphosis **[1]**`, and the glossary table at the end |
| `glossary.json` | Each annotation: term, position, definition and the full OLS4 candidate |
| `images/` | The paper's figures, linked from both Markdown files |
| `maya-results.zip` | All of the above |

</details>

## How it works

```
PDF
 │  Docling reads the text and structure; figures are saved, tables left out
 │  pages with no text layer are rendered and read by GLM-OCR instead
 ▼
Markdown, split into paragraphs under their section headings
 │  the model reads ~1,200-word chunks and copies out up to 12 field-specific terms per chunk
 ▼
up to max_terms terms, two from each section first, then the most widespread
 │  each term is searched in OLS4 (labels and synonyms first); only hits with a definition are kept
 ▼
candidate ontology terms per mention
 │  per paragraph, the model picks the candidate and definition that fit that paragraph
 ▼
definitions attached to each term's first use; the glossary lists one row per ontology term
```

Time depends on the paper's length and the model's speed: one model round per chunk, then one per
paragraph that holds a chosen term. The 14-page review in Maya's tests took 16 extraction rounds and 47
decision rounds, so at a few seconds a round, a paper takes minutes.

Only terms copied verbatim from the paper are kept, every definition is OLS4's own text with its
source ID, and a term with no fitting OLS4 definition is reported as unresolved rather than guessed.

## For AI agents

This folder carries native instructions for coding agents:

- `agent-instructions/AGENTS.md`: the canonical guide; point your agent at it
- `agent-instructions/SKILL.md`: the skill, with when to use each tool and how to report the results
- `agent-instructions/agents/`: per-agent connection guides

## Configuration

Set these in the `env` block of your MCP client config, or in a `.env` file inside `mcp/` (see
[`.env.example`](.env.example)). Real environment variables win over the file.

| Var | Default | Purpose |
|---|---|---|
| `MAYA_API_KEY` | *(required)* | Key for the model API |
| `MAYA_BASE_URL` | `https://flash.luminal.cloud/v1` | Any OpenAI-compatible endpoint with JSON-schema output |
| `MAYA_MODEL` | `deepseek-ai/DeepSeek-V4.1-Flash-1017` | Model that finds the terms |
| `MAYA_DECISION_MODEL` | same as `MAYA_MODEL` | Model that chooses among OLS4 definitions |
| `MAYA_TIMEOUT` | `120` | Seconds to wait for one model reply |
| `MAYA_OCR` | `glm` | Read image-only pages with GLM-OCR. `false` skips OCR entirely (faster for born-digital PDFs) |
| `MAYA_MAX_PDF_MB` | `50` | Largest PDF accepted |
| `MAYA_OUTPUT_DIR` | `~/maya-output` | Where `convert` writes when no `output_dir` is given |

Variable names must match exactly; a misspelled one is ignored and its default applies.

## GPU

GLM-OCR runs on CUDA when this machine exposes a GPU to the process, and falls back to CPU when it
does not - correct either way, but CPU OCR of a scanned page is slow. In Docker that means the host
needs the NVIDIA container toolkit and the container has to be started with `--gpus all` (or the
`deploy.resources.reservations.devices` block in a Compose file). Check with:

```bash
docker run --rm --gpus all --entrypoint python maya-paper \
  -c "import torch; print(torch.cuda.is_available())"
```

## Privacy

The paper's text goes to the model provider at `MAYA_BASE_URL`, and the search terms go to OLS4. The
PDF itself stays on your machine. `glossary` writes nothing; `convert` writes only to the folder it
reports, and its working files are deleted when it finishes.

## Troubleshooting

- **The agent doesn't show Maya.** Check your agent's guide in
  [agent-instructions/agents/](agent-instructions/agents/). Most clients read their config only at
  launch, so restart the agent after editing it, and some need the absolute path to `uvx` (`which uvx`).
- **The first call times out.** The first run installs Docling and PyTorch and then downloads Docling's
  models. Run `uvx --from "git+https://github.com/cars3/maya-mcp" maya-mcp` once in a
  terminal, stop it with Ctrl+C, and try again. In Codex, raise `tool_timeout_sec` as its guide shows.
- **`MAYA_API_KEY is not set`.** Add it to the `env` block of the client config and restart the client.
- **`The model provider rejected MAYA_API_KEY`.** The key is wrong for `MAYA_BASE_URL`, or the two
  belong to different providers.
- **`Pass an absolute path to the PDF`.** The server does not share the agent's working directory.
  Give the full path, e.g. `/home/you/papers/paper.pdf`.
- **Few or no terms.** Check `unresolved` in the result: those terms were found but OLS4 had no fitting
  definition. A scanned PDF with `MAYA_OCR=false` reads as empty; turn OCR back on.

## Tests

```bash
pip install '.[test]'
pytest                       # fake model, patched OLS4: no tokens, no network
MAYA_LIVE_OLS=1 pytest       # also runs one stdio session against the real OLS4
```

Docling runs for real on a generated PDF in both modes; no model tokens are spent in either.

## Layout

| Path | Description |
|---|---|
| `maya_mcp/server.py` | The MCP server and its two tools |
| `maya_mcp/pipeline.py` | PDF reading, output files and the glossary table |
| `maya_mcp/core.py` | The annotation pipeline, copied from the website's `core.py` |
| `maya_mcp/config.py` | Settings and `.env` loading |
| `agent-instructions/` | Agent guide, skill and per-agent setup |
| `tests/` | Unit and MCP protocol tests |

## License

MIT. See [LICENSE](LICENSE).

## Credits

- Definitions come from [OLS4](https://www.ebi.ac.uk/ols4/), the Ontology Lookup Service at EMBL-EBI, and
  the ontologies it indexes. Cite the ontologies you rely on.
- PDFs are parsed with [Docling](https://github.com/docling-project/docling).
- Built on the [Model Context Protocol](https://modelcontextprotocol.io) Python SDK.
