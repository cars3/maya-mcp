# Maya in Codex

## Register

Add to `~/.codex/config.toml`:

```toml
[mcp_servers.maya]
command = "uvx"
args = ["--from", "git+https://github.com/cars3/maya#subdirectory=mcp", "maya-mcp"]
startup_timeout_sec = 120
tool_timeout_sec = 1800

[mcp_servers.maya.env]
MAYA_API_KEY = "your-key"
```

**Keep the two timeouts.** Codex defaults to 10 seconds to start a server and 60 seconds per tool call.
Maya's first start installs Docling and PyTorch, and reading a paper takes minutes, so the defaults cut
it off. `tool_timeout_sec = 1800` allows 30 minutes per paper.

The CLI route sets the key but not the timeouts, so add those two lines to the table it writes:

```bash
codex mcp add maya --env MAYA_API_KEY=your-key -- uvx --from "git+https://github.com/cars3/maya#subdirectory=mcp" maya-mcp
```

## Use

```text
Use the maya tools to build a glossary of the terms in /home/me/papers/review.pdf.
```

Headless:

```bash
codex exec "Use maya to annotate /home/me/papers/review.pdf and save it to /home/me/papers/review-maya"
```

## Verify

Start a session and run `/mcp`, or ask: "Which maya tools do you have?" Expect `convert` and
`glossary`.
