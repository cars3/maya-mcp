# Maya in Cursor

## Register

Add to `.cursor/mcp.json` (project) or `~/.cursor/mcp.json` (global):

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

Use the global file for the key if the project's `.cursor/` folder is committed.

## Verify

Cursor → Settings → MCP should list maya as connected. Then ask the Agent: "Use Maya to build a
glossary of /home/me/papers/review.pdf."

## Notes

- Run `uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp` once in a terminal first; the initial install is large.
- The skill lives at `agent-instructions/SKILL.md`; reference it from a Cursor rule to load it.
