# Maya in Antigravity

Antigravity tools share one MCP configuration, so registering Maya once makes it available across the
suite.

## Global (all workspaces)

Edit `~/.gemini/config/mcp_config.json`:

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

## Per project

The same JSON in `.agents/mcp_config.json` at the project root.

## CLI shortcut

```bash
agy mcp add --env MAYA_API_KEY=your-key maya uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp
```

## Verify

Open the MCP manager (or `agy mcp list`) and confirm maya is connected with `convert` and
`glossary`.
