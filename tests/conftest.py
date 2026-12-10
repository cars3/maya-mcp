"""Shared fixtures: a fake model provider and a tiny PDF, so the tests spend no tokens.

The fake speaks the OpenAI chat-completions API over HTTP and answers the two kinds of request Maya
makes: term extraction (return one term per paragraph it can find) and the definition decision
(always pick candidate 0, definition 0).
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

TERMS = ("mitochondria", "ribosome", "chloroplast", "nucleus")


class _FakeModel(BaseHTTPRequestHandler):
    calls: list[str] = []

    def log_message(self, *args):  # keep test output quiet
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        if self.headers.get("Authorization") != "Bearer test-key":
            self._send(401, {"error": {"message": "bad key", "type": "invalid_request_error"}})
            return
        if "Extract up to 12" in system:
            type(self).calls.append("extract")
            mentions = []
            for pid, text in re.findall(r"\[(p\d+)\]\n(.*?)(?=\n\n\[p\d+\]|\Z)", user, re.S):
                for term in TERMS:
                    if term in text:
                        mentions.append({"text": term, "paragraph_id": pid, "priority": "high"})
            content = {"mentions": mentions}
        else:
            type(self).calls.append("decide")
            items = json.loads(user)["items"]
            content = {"decisions": [
                {"mention_index": item["mention_index"], "candidate_index": 0, "definition_index": 0}
                for item in items
            ]}
        self._send(200, {
            "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(content)}}],
        })

    def _send(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def fake_model():
    _FakeModel.calls = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeModel)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {"base_url": f"http://127.0.0.1:{server.server_port}/v1", "calls": _FakeModel.calls}
    server.shutdown()


def _pdf_with_text(lines: list[str]) -> bytes:
    """A minimal valid one-page PDF with selectable text, built by hand (no extra dependency)."""
    text_ops = ["BT", "/F1 12 Tf", "72 720 Td", "14 TL"]
    for line in lines:
        safe = line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        text_ops.append(f"({safe}) Tj T*")
    text_ops.append("ET")
    stream = "\n".join(text_ops).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


@pytest.fixture()
def sample_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "cell biology notes.pdf"
    path.write_bytes(_pdf_with_text([
        "Cell structure",
        "",
        "The mitochondria produce most of the energy a cell uses.",
        "",
        "Proteins are assembled by the ribosome from amino acids.",
    ]))
    return path
