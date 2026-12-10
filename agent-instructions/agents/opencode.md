# Maya in OpenCode

## Register

OpenCode uses the `mcp` key (not `mcpServers`), every entry needs a `type`, and environment
variables go under `environment`. Add to `opencode.json` at your project root, or to
`~/.config/opencode/opencode.json` for all projects:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "maya": {
      "type": "local",
      "command": ["uvx", "--from", "git+https://github.com/cars3/maya#subdirectory=mcp", "maya-mcp"],
      "environment": { "MAYA_API_KEY": "your-key" },
      "enabled": true
    }
  }
}
```

## Verify

```bash
opencode mcp list     # maya should appear, connected
```

## Notes

If your OpenCode version rejects this shape, check opencode.ai/docs for its MCP config format.
