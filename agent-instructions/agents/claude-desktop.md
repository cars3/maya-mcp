# Maya in Claude Desktop

## 1. Edit the config

Add Maya under `mcpServers` in `claude_desktop_config.json`:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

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

Add it alongside any servers already listed; don't replace them.

## 2. Install once, then restart Claude Desktop

Run `uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp` once in a terminal and stop it with Ctrl+C when it is waiting. This
does the large first-time install (Docling and PyTorch) outside Desktop. Then quit Claude Desktop fully
(macOS: Cmd+Q; closing the window is not enough) and reopen it.

## Verify

Maya should appear in the tools menu with `convert` and `glossary`. Desktop asks you to approve each
call the first time. Then ask: "Use Maya to explain the terms in /Users/me/Downloads/paper.pdf."

## Troubleshooting

- **`uvx` not found**: Desktop doesn't always inherit your shell PATH. Run `which uvx` in a terminal
  and use that absolute path as `"command"`.
- **Maya doesn't appear**: fully quit and reopen (step 2).
- Server log (macOS): `~/Library/Logs/Claude/mcp-server-maya.log`.

## Notes

Don't have uv? Install it: `curl -LsSf https://astral.sh/uv/install.sh | sh` (or `brew install uv`).
