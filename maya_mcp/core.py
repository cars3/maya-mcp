"""Maya's annotation pipeline: find a paper's technical terms, look them up in OLS4, choose definitions.

Copied from the Maya web app's core.py so this package installs on its own. Keep the two in step:
the logic below is the same, minus the web app's module-level model client and its demo main().
"""
import json
import os
import re
import requests
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, TypedDict
from pydantic import BaseModel, ConfigDict

@dataclass(frozen=True)
class Paragraph:
    id: str
    section: str
    text: str
    offset: int = 0
    page: int | None = None


class ExtractedMention(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    paragraph_id: str
    priority: Literal["high", "normal"]


class ChunkMentions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mentions: list[ExtractedMention]


@dataclass(frozen=True)
class Keyword:
    lookup_phrase: str
    mentions: tuple[ExtractedMention, ...]


EXTRACTION_PROMPT = """
Extract up to 12 exact mentions that would benefit from a stable biomedical
identifier or a domain-specific definition. Return fewer when appropriate.

Look for named entities, biological processes, structures, and technical
concepts. Include short or ordinary-looking terms when the passage uses them
in a specialized sense. Skip generic measurement phrases and incidental
details.

Copy each phrase verbatim from the body of its paragraph and return the
paragraph_id shown with it. Keep meaningful qualifiers and use the shortest
phrase that still identifies the concept. Within each paragraph, return each
phrase once.

Use high priority for concepts central to the section or terms whose precise
identity matters for understanding it. Use normal priority for supporting
concepts. Do not provide definitions or ontology IDs.
""".strip()


DECISION_PROMPT = """
For each mention, pick the best ontology candidate and the best definition
text offered for that candidate. Return the mention_index, candidate_index,
and definition_index exactly as given. Use -1 for any index when nothing fits.
""".strip()


def lookup_key(text: str) -> str:
    """Group casing, whitespace, and simple hyphenation variants."""
    return " ".join(re.sub(r"[-‐‑]", " ", text.casefold()).split())


def paragraph_chunks(
    paragraphs: Sequence[Paragraph],
    target_words: int,
):
    chunk: list[Paragraph] = []
    word_count = 0

    for paragraph in paragraphs:
        size = len(paragraph.text.split())
        if size == 0:
            continue

        if chunk and (
            paragraph.section != chunk[-1].section
            or word_count + size > target_words
        ):
            yield chunk
            chunk = []
            word_count = 0

        chunk.append(paragraph)
        word_count += size

    if chunk:
        yield chunk


def ask_model(client, model: str, system: str, payload: dict | str, schema, *, empty_error: str | None = None):
    """Send a payload to the model and parse the reply into schema."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": schema.__name__.lower(),
                "strict": True,
                "schema": schema.model_json_schema(),
            },
        },
        temperature=0,
        extra_body={"chat_template_kwargs": {"thinking": False}},
    )
    content = response.choices[0].message.content
    if not content and empty_error:
        raise RuntimeError(empty_error)
    return schema.model_validate_json(content)


def extract_keywords(
    paragraphs: Sequence[Paragraph],
    max_keywords: int = 15,
    chunk_words: int = 1200,
    *,
    client,
    model: str,
    on_round=None,
) -> list[Keyword]:
    """Return up to max_keywords unique lookup phrases with their mentions.

    on_round(done, total), if given, is called after each model round (one per chunk).
    """
    # guard the inputs: positive chunk size, nonnegative cap, unique paragraph ids
    if max_keywords < 0 or chunk_words < 1:
        raise ValueError("max_keywords must be nonnegative and chunk_words positive")
    if max_keywords == 0:
        return []
    paragraphs_by_id = {paragraph.id: paragraph for paragraph in paragraphs}
    if len(paragraphs_by_id) != len(paragraphs):
        raise ValueError("Paragraph IDs must be unique within the paper")

    # 1) ask the model once per chunk, keeping only mentions copied verbatim
    mentions: dict[str, list[ExtractedMention]] = {}
    seen: set[tuple[str, str]] = set()
    chunks = list(paragraph_chunks(paragraphs, chunk_words))
    for round_number, chunk in enumerate(chunks, start=1):
        chunk_text = "\n\n".join(
            f"[{paragraph.id}]\n{paragraph.text}" for paragraph in chunk
        )
        result = ask_model(
            client, model, EXTRACTION_PROMPT,
            f"Section: {chunk[0].section}\n\n{chunk_text}", ChunkMentions,
            empty_error=f"No extraction result for paragraph {chunk[0].id}",
        )
        chunk_ids = {paragraph.id for paragraph in chunk}
        for mention in result.mentions:
            phrase = mention.text.strip()
            key = lookup_key(phrase)
            # skip ids outside this chunk, empty keys, altered phrases, and repeats
            if mention.paragraph_id not in chunk_ids or not key:
                continue
            if phrase not in paragraphs_by_id[mention.paragraph_id].text:
                continue
            if (mention.paragraph_id, phrase) in seen:
                continue
            seen.add((mention.paragraph_id, phrase))
            mentions.setdefault(key, []).append(
                mention.model_copy(update={"text": phrase})
            )
        if on_round:
            on_round(round_number, len(chunks))

    # 2) rank keywords: high priority first, then number of paragraphs covered
    ranked = sorted(
        mentions,
        key=lambda key: (
            any(mention.priority == "high" for mention in mentions[key]),
            len({mention.paragraph_id for mention in mentions[key]}),
        ),
        reverse=True,
    )

    # 3) let each section contribute up to two high-priority picks, round robin
    high_by_section: dict[str, dict[str, bool]] = {}
    for key, items in mentions.items():
        for mention in items:
            section = paragraphs_by_id[mention.paragraph_id].section
            flags = high_by_section.setdefault(section, {})
            flags[key] = flags.get(key, False) or mention.priority == "high"

    selected: dict[str, None] = {}
    for _ in range(2):
        for flags in high_by_section.values():
            pick = next(
                (key for key, high in flags.items() if high and key not in selected),
                None,
            )
            if pick and len(selected) < max_keywords:
                selected[pick] = None

    # 4) fill the remaining slots with the best-ranked leftovers
    for key in ranked:
        if len(selected) >= max_keywords:
            break
        selected[key] = None

    # 5) return one lookup phrase per keyword, preferring a high-priority spelling
    return [
        Keyword(
            lookup_phrase=next(
                (mention.text for mention in mentions[key] if mention.priority == "high"),
                mentions[key][0].text,
            ),
            mentions=tuple(mentions[key]),
        )
        for key in selected
    ]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mention_index: int
    candidate_index: int
    definition_index: int


class Decisions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[Decision]


# search via the ontology endpoint

OLS_SEARCH_URL = "https://www.ebi.ac.uk/ols4/api/search"


class Candidate(TypedDict):
    iri: str
    id: str
    label: str
    ontology: str
    descriptions: list[str]


def normalize_query(phrase: str) -> str:
    """Collapse whitespace and casing before searching."""
    return " ".join(phrase.casefold().split())


def search_ols4(
    session: requests.Session,
    phrase: str,
    *,
    ontologies: tuple[str, ...] = (),
    limit: int = 5,
) -> list[Candidate]:
    params = {
        "q": normalize_query(phrase),
        "rows": max(limit, 10),
        "groupField": "true",
        "fieldList": "iri,obo_id,short_form,label,ontology_name,description",
    }
    if ontologies:
        params["ontology"] = ",".join(ontologies)

    # try labels and synonyms first, then the whole index; keep only hits with a definition
    candidates: dict[str, Candidate] = {}
    for fields in ("label,synonym", None):
        query = {**params, "queryFields": fields} if fields else params
        response = session.get(OLS_SEARCH_URL, params=query, timeout=(5, 20))
        response.raise_for_status()
        for hit in response.json()["response"]["docs"]:
            iri = hit.get("iri")
            raw = hit.get("description") or []
            descriptions = [raw] if isinstance(raw, str) else raw
            definitions = [d.strip() for d in descriptions if isinstance(d, str) and d.strip()]
            if iri and definitions and iri not in candidates:
                candidates[iri] = {
                    "iri": iri,
                    "id": hit.get("obo_id") or hit.get("short_form") or iri,
                    "label": hit.get("label") or phrase,
                    "ontology": hit.get("ontology_name") or "",
                    "descriptions": definitions,
                }
                if len(candidates) == limit:
                    return list(candidates.values())
        if candidates:
            break
    return list(candidates.values())


@dataclass(frozen=True)
class Annotation:
    mention: str
    paragraph_id: str
    offset: int
    definition: str
    candidate: Candidate


@dataclass(frozen=True)
class PaperAnnotations:
    annotations: list[Annotation]
    unresolved: list[ExtractedMention]
    glossary: str
    inline: str


def find_mention(text: str, phrase: str):
    """Find the phrase in the paragraph, exact first, then case-insensitive."""
    return re.search(re.escape(phrase), text) or re.search(
        re.escape(phrase), text, re.IGNORECASE
    )


def annotate_paper(
    markdown: str,
    *,
    client,
    model: str,
    decision_model: str | None = None,
    max_keywords: int = 15,
    ontologies: tuple[str, ...] = (),
    progress=None,
) -> PaperAnnotations:
    """Produce sourced annotations and two views of the original text.

    progress(stage, done, total), if given, reports work completed in each stage.
    """
    report = progress or (lambda stage, done, total: None)
    report("extract", 0, 0)
    paragraphs = markdown_to_paragraphs(markdown)
    keywords = extract_keywords(
        paragraphs, max_keywords, client=client, model=model,
        on_round=lambda done, total: report("extract", done, total),
    )
    report("lookup", 0, len(keywords))
    by_paragraph: dict[str, list[tuple[ExtractedMention, list[Candidate]]]] = defaultdict(list)
    unresolved: list[ExtractedMention] = []

    with requests.Session() as session:
        for index, keyword in enumerate(keywords, 1):
            candidates = search_ols4(session, keyword.lookup_phrase, ontologies=ontologies)
            for mention in keyword.mentions:
                if candidates:
                    by_paragraph[mention.paragraph_id].append((mention, candidates))
                else:
                    unresolved.append(mention)
            report("lookup", index, len(keywords))

    # 2) ask the decision model to choose a candidate and definition per paragraph
    annotations: list[Annotation] = []
    total_rounds = len(by_paragraph)
    decided = 0
    report("decide", 0, total_rounds)
    for paragraph in paragraphs:
        items = by_paragraph.get(paragraph.id)
        if not items:
            continue
        result = ask_model(
            client,
            decision_model or model,
            DECISION_PROMPT,
            {
                "section": paragraph.section,
                "paragraph": paragraph.text,
                "items": [
                    {"mention_index": index, "mention": mention.text, "candidates": candidates}
                    for index, (mention, candidates) in enumerate(items)
                ],
            },
            Decisions,
        )
        decided += 1
        report("decide", decided, total_rounds)
        chosen = {decision.mention_index: decision for decision in result.decisions}

        # 3) keep only decisions pointing at a real candidate, definition, and text span
        for index, (mention, candidates) in enumerate(items):
            decision = chosen.get(index)
            if decision is None or not (0 <= decision.candidate_index < len(candidates)):
                unresolved.append(mention)
                continue
            candidate = candidates[decision.candidate_index]
            definitions = candidate["descriptions"]
            match = find_mention(paragraph.text, mention.text)
            if not match or not (0 <= decision.definition_index < len(definitions)):
                unresolved.append(mention)
                continue
            annotations.append(Annotation(
                mention.text, paragraph.id, paragraph.offset + match.start(),
                definitions[decision.definition_index], candidate,
            ))

    # Move each chosen term to its earliest occurrence in the document body.
    first_occurrences = []
    for annotation in annotations:
        for paragraph in paragraphs:
            phrase = annotation.mention
            pattern = (r"(?<!\w)" if phrase[0].isalnum() else "") + re.escape(phrase)
            pattern += r"(?!\w)" if phrase[-1].isalnum() else ""
            match = re.search(pattern, paragraph.text, re.IGNORECASE)
            if match:
                first_occurrences.append(Annotation(
                    match.group(), paragraph.id, paragraph.offset + match.start(),
                    annotation.definition, annotation.candidate,
                ))
                break
    return render_annotations(markdown, first_occurrences, unresolved)


def render_annotations(
    markdown: str, annotations: list[Annotation], unresolved: list[ExtractedMention]
) -> PaperAnnotations:
    """Return the glossary view, the inline view, and the annotations used."""
    # 1) keep the first annotation per ontology term, dropping any that overlap
    selected: list[Annotation] = []
    seen: set[str] = set()
    cursor = 0
    for annotation in sorted(annotations, key=lambda item: (item.offset, -len(item.mention))):
        iri = annotation.candidate["iri"]
        if iri in seen or annotation.offset < cursor:
            continue
        selected.append(annotation)
        seen.add(iri)
        cursor = annotation.offset + len(annotation.mention)

    # 2) splice each annotation in twice: a footnote number and the definition itself
    def splice(suffix) -> str:
        parts: list[str] = []
        cursor = 0
        for number, annotation in enumerate(selected, start=1):
            end = annotation.offset + len(annotation.mention)
            parts.append(markdown[cursor:end] + suffix(number, annotation))
            cursor = end
        return "".join(parts + [markdown[cursor:]])

    glossary = splice(lambda number, annotation: f" **[{number}]**")
    inline = splice(lambda number, annotation: f" {{{annotation.definition}}}")

    # 3) append the source table to the footnote view only
    if selected:
        rows = ["| # | Term | Definition | Source |", "|---|---|---|---|"]
        for number, annotation in enumerate(selected, start=1):
            term = annotation.mention.replace("|", r"\|")
            definition = " ".join(annotation.definition.splitlines()).replace("|", r"\|")
            source = f'[{annotation.candidate["id"]}](<{annotation.candidate["iri"]}>)'
            rows.append(f"| {number} | {term} | {definition} | {source} |")
        glossary += "\n\n## Ontology glossary\n\n" + "\n".join(rows) + "\n"

    return PaperAnnotations(selected, unresolved, glossary, inline)


def markdown_to_paragraphs(markdown: str) -> list[Paragraph]:
    paragraphs: list[Paragraph] = []
    section = "Introduction"
    position = 0

    for raw in markdown.split("\n\n"):
        block = raw.strip()
        start = position + (len(raw) - len(raw.lstrip()))
        position += len(raw) + 2
        if not block or block.startswith("<!--"):
            continue
        if block.startswith("#"):
            section = block.lstrip("#").strip() or section
            continue
        paragraphs.append(
            Paragraph(
                id=f"p{len(paragraphs) + 1}",
                section=section,
                text=block,
                offset=start,
            )
        )

    return paragraphs
