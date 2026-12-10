# Maya in any MCP client

Maya is a standard stdio MCP server. The values are always the same:

- command: `uvx`
- args: `--from git+https://github.com/cars3/maya#subdirectory=mcp maya-mcp`
- environment: `MAYA_API_KEY` (required), plus any optional settings from `.env.example`

Most clients accept:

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

## Shape variations to watch for

- Top-level key: `mcpServers` (most clients), `mcp` (OpenCode), `servers` (VS Code Copilot)
- Environment key: `env` (most clients), `environment` (OpenCode)
- Type field: some clients require `"type": "stdio"` or `"type": "local"`
- Single-array command: some clients want `"command": ["uvx", "--from", ...]`

## Timeouts

A paper takes minutes. If your client stops tool calls after a fixed time (60 seconds is common), raise
it to at least 30 minutes for Maya. Maya sends progress notifications throughout, which keeps clients
that reset their timer on progress from giving up.

## Alternative ways to run it

1. **Installed from git**:

   ```bash
   pip install "git+https://github.com/cars3/maya#subdirectory=mcp"
   ```

   then use the command `maya-mcp`.

2. **From a checkout of cars3/maya**:

   ```json
   {
     "mcpServers": {
       "maya": {
         "command": "/path/to/maya/mcp/.venv/bin/maya-mcp",
         "env": { "MAYA_API_KEY": "your-key" }
       }
     }
   }
   ```

   Or leave out `env` and put the key in `/path/to/maya/mcp/.env`.

## Verify

Once registered, ask the agent: "Which Maya tools do you have?" Expect `convert` and `glossary`.
