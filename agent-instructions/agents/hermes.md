# Maya in Hermes Agent

## Register

Add to `~/.hermes/config.yaml`. Hermes passes a stdio server only the variables listed under `env`, so
the key must go there; an `export` in your shell does not reach the server.

```yaml
mcp_servers:
  maya:
    command: "uvx"
    args: ["--from", "git+https://github.com/cars3/maya#subdirectory=mcp", "maya-mcp"]
    env:
      MAYA_API_KEY: "your-key"
```

## Use

Restart Hermes Agent. The tools are discovered automatically and appear as `mcp_maya_convert` and
`mcp_maya_glossary`.

## Verify

```bash
hermes mcp list
hermes mcp test maya
```

## Notes

Hermes blocks its own file tools from editing `config.yaml`, so an agent cannot register Maya by
editing the file. Edit it yourself, or use `hermes mcp add maya` and answer its prompts.
