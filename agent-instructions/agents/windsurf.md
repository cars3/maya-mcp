# Maya in Windsurf

## Register

Edit `~/.codeium/windsurf/mcp_config.json` (create it if missing):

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

## Verify

Windsurf → Cascade → MCP servers: maya should be listed and running. Then ask Cascade: "Use Maya to
build a glossary of /home/me/papers/review.pdf."

## Notes

- Use the absolute path to `uvx` (`which uvx`) if Windsurf can't find it on its PATH.
