# maya-mcp: agent guide

**Maya gives your agent the ability to read life sciences papers.** This MCP server takes a PDF, finds
the paper's technical terms, looks each one up in OLS4 (the Ontology Lookup Service at EMBL-EBI) and
picks the definition that fits how the paper uses it.

This is the canonical instruction file for AI agents working with, in or on this folder. It lives in
`agent-instructions/` with the skill and the per-agent connection guides. `SKILL.md` sits next to it.

## What this server provides

- `glossary(pdf_path, max_terms?, ontologies?)`: the glossary table only; writes nothing
- `convert(pdf_path, output_dir?, max_terms?, ontologies?, make_zip?)`: the Maya website's output,
  written to a folder: the paper with definitions inline, a footnoted copy with the table, the JSON
  glossary, the figures and a ZIP

Both need `MAYA_API_KEY`, a key for an OpenAI-compatible model API. The server itself is free and runs
locally; the model calls are billed to that key.

## Run it

```bash
# Zero-install, stdio (most clients)
MAYA_API_KEY=your-key uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp

# From a checkout of cars3/maya
cd mcp && pip install . && maya-mcp
```

The first run downloads Docling and PyTorch, about 3.3 GB on Linux x86_64. Run it once in a terminal
before registering it with a client, so the first tool call does not wait on the install.

## Connect Maya to an agent

| Agent | Registration location | Guide |
|---|---|---|
| Claude Code | `claude mcp add` / `.mcp.json` | [agents/claude-code.md](agents/claude-code.md) |
| Claude Desktop | `claude_desktop_config.json` | [agents/claude-desktop.md](agents/claude-desktop.md) |
| Codex | `~/.codex/config.toml` | [agents/codex.md](agents/codex.md) |
| Antigravity | `~/.gemini/config/mcp_config.json`, `.agents/mcp_config.json` | [agents/antigravity.md](agents/antigravity.md) |
| Cursor | `.cursor/mcp.json` | [agents/cursor.md](agents/cursor.md) |
| OpenCode | `opencode.json` | [agents/opencode.md](agents/opencode.md) |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | [agents/windsurf.md](agents/windsurf.md) |
| Hermes Agent | `~/.hermes/config.yaml` | [agents/hermes.md](agents/hermes.md) |
| Any other MCP client | standard stdio pattern | [agents/generic.md](agents/generic.md) |

The universal stdio pattern:

```json
{
  "mcpServers": {
    "maya": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/cars3/maya#subdirectory=mcp", "maya-mcp"],
      "env": { "MAYA_API_KEY": "your-key" }
    }
  }
}
```

If you are an agent asked to connect Maya on a user's machine: read the guide for the target agent,
apply its snippet to the file it names (create the file if needed and keep anything already there),
ask the user for their model key rather than inventing one, and run the guide's verification step.
Never write a real key into a file that is committed to a repository.

## Using the tools well

- Pass an absolute path. The server does not share your working directory.
- Choose `glossary` when the user wants terms explained or ontology IDs; choose `convert` when they
  want the annotated paper or files to keep.
- A paper takes minutes. The tools report progress; tell the user it is running instead of retrying.
- Report definitions and IDs exactly as returned. Never add a definition Maya did not return, and
  mention the `unresolved` terms instead of defining them yourself.

Full guidance: `agent-instructions/SKILL.md`.

## Layout

```
mcp/                               this server, inside the cars3/maya repository
mcp/maya_mcp/server.py             MCP server and its two tools
mcp/maya_mcp/pipeline.py           PDF reading, output files, glossary table
mcp/maya_mcp/core.py               annotation pipeline, copied from the website's core.py
mcp/maya_mcp/config.py             settings and .env loading
mcp/agent-instructions/            this guide, the skill, per-agent setup
mcp/tests/                         unit and MCP protocol tests (no tokens spent)
```

## Conventions

- `maya_mcp/core.py` is a copy of the website's `core.py` minus its module-level client and demo
  `main()`. Change the logic in both places, or the website and the server will disagree.
- No personal data, keys or machine-specific paths in the repository. `.env` is gitignored.
- Python 3.10+, stdio transport. Run `pytest` from `mcp/` before committing.
- The same `AGENTS.md` and `SKILL.md` serve every agent. Do not add per-agent copies of the skill.
