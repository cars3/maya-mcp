---
name: maya
description: >-
  Read life sciences papers: find a PDF's technical terms and attach their ontology definitions from
  OLS4 (EMBL-EBI), with source IDs. Use when the user asks to explain the terms in a paper, build a
  glossary, get ontology IDs (GO, ChEBI, NCBITaxon and others) for a paper's concepts, or produce an
  annotated copy of a paper with definitions inline.
license: MIT
---

# maya: life sciences paper reader

Maya is an MCP server. Given a PDF, it finds the paper's field-specific terms with a language model,
searches each one in OLS4, the Ontology Lookup Service at EMBL-EBI, and picks the definition that fits
how the paper uses it. Every definition is OLS4's own text with its ontology ID.

## Tools

### glossary(pdf_path, max_terms?, ontologies?) -> terms, table, unresolved
The glossary only. Writes nothing.
- `pdf_path`: absolute path to the PDF on the machine running the server.
- `max_terms`: 1 to 40, default 15. More terms means more model rounds and a longer wait.
- `ontologies`: OLS4 ontology names to search, e.g. `["go"]` for processes and components,
  `["chebi"]` for chemicals, `["ncbitaxon"]` for organisms. Default: all of OLS4.

Returns `terms` (number, term, definition, ontology_id, ontology, label, iri), the same as a Markdown
`table`, and `unresolved`: terms found in the paper with no fitting definition.

### convert(pdf_path, output_dir?, max_terms?, ontologies?, make_zip?) -> output_dir, files, table
The Maya website's output, written to `output_dir` (default: a new folder under `~/maya-output`):
- `document.md`: the paper with each term's definition in braces after its first use
- `document-glossary.md`: the paper with numbered footnotes and the glossary table at the end
- `glossary.json`, `images/` with the figures, and `maya-results.zip` with all of it

Returns the folder, each file's path, the table and the unresolved terms.

## Choosing a tool

| The user wants | Use |
|---|---|
| "What do the terms in this paper mean?", a reading aid, ontology IDs | `glossary` |
| An annotated copy of the paper, files to keep or share, the figures | `convert` |
| Both | `convert`; its result includes the table |

## Workflow

1. Get the PDF's absolute path. Expand `~` yourself and confirm the file exists if you can. If the user
   gives a URL, download the PDF first, then pass the local path.
2. Call the tool once. A paper takes minutes; the tool reports progress (reading the PDF, finding the
   terms, OLS4 lookups, choosing definitions). Tell the user it is running. Do not call it again while
   it works: each call spends the user's model tokens.
3. Show the `table` as returned. Keep each definition and ontology ID exactly as given.
4. Mention `unresolved` terms as found but not defined. Never fill in a definition yourself.
5. After `convert`, give the user the output folder and say which file to open: `document.md` to read
   the paper with definitions inline, `document-glossary.md` for footnotes and the table.

## Errors

Errors come back as readable messages; act on them rather than retrying blindly.

- `MAYA_API_KEY is not set` or `rejected MAYA_API_KEY`: the user must add or fix the key in the MCP
  client config and restart the client. Do not ask them to paste the key into the chat.
- `Pass an absolute path`, `No file at`, `not a PDF`, `the limit is`: fix the input and call again.
- `rate limiting`, `Could not reach`, `OLS4 ... did not answer`: wait a minute, then one retry.

## Connecting Maya to an agent

Registration snippets for every supported agent are in `agent-instructions/agents/`. Canonical
instructions: `agent-instructions/AGENTS.md`.
