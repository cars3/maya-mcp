# Maya in Claude Code

## Register

Quickest, the CLI:

```bash
claude mcp add maya -e MAYA_API_KEY=your-key -- uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp
```

Add `-s user` to make it available in every project. Or add it to `.mcp.json` at your project root,
alongside any servers already listed:

```json
{
  "mcpServers": {
    "maya": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/cars3/maya#subdirectory=mcp", "maya-mcp"],
      "env": { "MAYA_API_KEY": "${MAYA_API_KEY}" }
    }
  }
}
```

`.mcp.json` is often committed, so it reads the key from your shell environment with
`${MAYA_API_KEY}` instead of holding it. Export `MAYA_API_KEY` before starting Claude Code.

## Use

Ask naturally: "Use Maya to build a glossary of the terms in /home/me/papers/review.pdf." Claude Code
calls `glossary` or `convert` and shows progress while the paper is read.

## Verify

```bash
claude mcp list     # maya should be listed and connected
```

Then ask: "Which Maya tools do you have?" Expect `convert` and `glossary`.

## Notes

- Claude Code allows long stdio tool calls by default, so a multi-minute paper needs no timeout change.
- The first launch installs Docling and PyTorch. If `claude mcp list` shows maya as failed to connect,
  run `uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp` once in a terminal, stop it with Ctrl+C, and check again.
