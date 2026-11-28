#!/usr/bin/env python3
"""Knowledge Transfer Lab: dependency-free local prototype server.

The server deliberately works without an API key. Set OPENAI_API_KEY to enable
LLM-backed chat, interviewer questions, and audio transcription. The deterministic
fallback keeps the full workflow usable for a demo and local development.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import math
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import sys
import time
import uuid
import zipfile
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib import error, parse, request
import control_plane
import audio_export
import pdf_export
import pptx_export

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from a local .env without overriding the real environment."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).expanduser()
UPLOADS = DATA / "uploads"
STORE_PATH = DATA / "store.json"
VECTOR_DB_PATH = DATA / "vectors.sqlite3"
SKILLS_DIR = Path(os.getenv("SKILLS_DIR", str(ROOT / "skills"))).expanduser()
MARISK_DIR = Path(os.getenv("MARISK_DIR", str(ROOT / "marisk"))).expanduser()
SKILL_PATH = Path(os.getenv("INTERVIEWER_SKILL_PATH", str(SKILLS_DIR / "knowledge-interviewer-skill.md"))).expanduser()
JUDGE_SKILL_PATH = Path(os.getenv("JUDGE_SKILL_PATH", str(SKILLS_DIR / "interview-judge-skill.md"))).expanduser()
COVERAGE_SKILL_PATH = Path(os.getenv("COVERAGE_SKILL_PATH", str(SKILLS_DIR / "interview-coverage-skill.md"))).expanduser()
MARISK_MANIFEST_PATH = Path(os.getenv("MARISK_MANIFEST_PATH", str(MARISK_DIR / "marisk-manifest.v2.json"))).expanduser()
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8787"))
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", "0"))
CONTROL_PLANE_PATH = DATA / "control_plane.json"
SESSIONS_PATH = DATA / "sessions.json"

for directory in (DATA, UPLOADS):
    directory.mkdir(parents=True, exist_ok=True)


def load_store() -> dict[str, Any]:
    if STORE_PATH.exists():
        try:
            return json.loads(STORE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"documents": [], "messages": [], "claims": [], "interviews": {}}


STORE = load_store()
STORE_LOCK = threading.Lock()
CONTROL_STATE = control_plane.load_state(CONTROL_PLANE_PATH, SKILLS_DIR)
control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
PERSONAS = [
    {"persona_id": "sabine-kraemer", "name": "Sabine Krämer", "title": "Team Lead, Risk Controlling · LBS Hessen-Thüringen", "organization": "LBS Hessen-Thüringen", "is_expert": True, "expertise": ["credit risk", "Bauspar products", "risk inventory"]},
    {"persona_id": "thomas-brenner", "name": "Thomas Brenner", "title": "Senior Expert, Group Risk Controlling", "organization": "Helaba Group Risk Controlling", "is_expert": True, "expertise": ["risk inventory framework", "regulatory history", "consolidation"]},
    {"persona_id": "aylin-demir", "name": "Aylin Demir", "title": "Risk Inventory Lead", "organization": "Frankfurter Sparkasse", "is_expert": True, "expertise": ["audit discipline", "risk inventory process", "governance"]},
    {"persona_id": "markus-weidner", "name": "Markus Weidner", "title": "Risk Quantification Specialist", "organization": "Helaba Group Risk Controlling", "is_expert": True, "expertise": ["risk quantification", "risk-bearing capacity", "models"]},
    {"persona_id": "julia-hoffmann", "name": "Julia Hoffmann", "title": "Operational Risk Specialist", "organization": "Helaba Operational Risk · Erfurt", "is_expert": True, "expertise": ["operational risk", "loss events", "GRC"]},
    {"persona_id": "learner-risk-analyst", "name": "New Risk Analyst", "title": "Learner · Risk Management", "organization": "Helaba Group", "is_expert": False, "expertise": []},
    {"persona_id": "learner-business-user", "name": "Business User", "title": "Learner · Internal Knowledge", "organization": "Helaba Group", "is_expert": False, "expertise": []},
]
CONTROL_STATE.setdefault("people", [dict(persona) for persona in PERSONAS])
PERSONAS = CONTROL_STATE["people"]
control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
PERSONA_BY_ID = {persona["persona_id"]: persona for persona in PERSONAS}


def load_sessions() -> dict[str, dict[str, Any]]:
    """Login sessions survive server restarts so open browser tabs keep working."""
    try:
        return json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


AUTH_SESSIONS: dict[str, dict[str, Any]] = load_sessions()
SESSION_UPLOADS: dict[str, list[dict[str, Any]]] = {}
SESSION_EVENTS: dict[str, list[dict[str, Any]]] = {}
def public_persona(persona: dict[str, Any]) -> dict[str, Any]:
    return {key: persona[key] for key in ("persona_id", "name", "title", "organization", "is_expert", "expertise")}


def record_session_event(session_id: str, event_type: str, detail: dict[str, Any] | None = None) -> None:
    SESSION_EVENTS.setdefault(session_id, []).append({"event_id": f"evt-{uuid.uuid4().hex[:10]}", "type": event_type, "detail": detail or {}, "created_at": now()})


def create_session(persona_id: str) -> dict[str, Any]:
    persona = PERSONA_BY_ID.get(persona_id)
    if not persona:
        raise ValueError("unknown persona")
    session_id = f"sess-{uuid.uuid4().hex}"
    session = {"session_id": session_id, "persona": public_persona(persona), "created_at": now()}
    AUTH_SESSIONS[session_id] = session
    SESSIONS_PATH.write_text(json.dumps(AUTH_SESSIONS, ensure_ascii=False), encoding="utf-8")
    SESSION_UPLOADS[session_id] = []
    SESSION_EVENTS[session_id] = []
    record_session_event(session_id, "session_started", {"persona_id": persona_id})
    return session


def require_session(session_id: str) -> dict[str, Any]:
    session = AUTH_SESSIONS.get(session_id)
    if not session:
        raise PermissionError("login required")
    return session


def save_store() -> None:
    temporary = STORE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(STORE, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(STORE_PATH)

def init_vector_db() -> None:
    with sqlite3.connect(VECTOR_DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                embedding TEXT,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks(document_id)")


init_vector_db()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def clean_filename(name: str) -> str:
    name = Path(name or "upload").name
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:120] or "upload"


def strip_xml(value: str) -> str:
    value = re.sub(r"<w:tab[^>]*/>", "\t", value)
    value = re.sub(r"</w:p\s*>", "\n", value)
    value = re.sub(r"</a:p\s*>", "\n", value)
    value = re.sub(r"<[^>]+>", "", value)
    return html.unescape(value)


def extract_text(filename: str, content: bytes) -> str:
    """Extract useful text using only the Python standard library."""
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".xml", ".html"}:
        return content.decode("utf-8", errors="replace")
    if suffix in {".docx", ".pptx", ".xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = [n for n in archive.namelist() if n.endswith(".xml")]
                chunks = [strip_xml(archive.read(n).decode("utf-8", errors="ignore")) for n in names]
            return "\n".join(chunks)
        except (zipfile.BadZipFile, KeyError):
            return ""
    if suffix == ".pdf":
        pdf_tool = shutil.which("pdftotext")
        if pdf_tool:
            try:
                result = subprocess.run([pdf_tool, "-layout", "-", "-"], input=content, capture_output=True, timeout=120, check=False)
                text = result.stdout.decode("utf-8", errors="replace").strip()
                if text:
                    return text
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        except (ImportError, OSError, ValueError):
            raw = content.decode("latin-1", errors="ignore")
            readable = re.sub(r"[^\x09\x0a\x0d\x20-\x7e]", " ", raw)
            return re.sub(r"\s+", " ", readable).strip()
    return content.decode("utf-8", errors="replace")


def split_sentences(text: str) -> list[str]:
    compact = re.sub(r"\s+", " ", text).strip()
    if not compact:
        return []
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", compact) if part.strip()]

def chunk_text(text: str, size: int = 1200, overlap: int = 180) -> list[str]:
    compact = re.sub(r"\s+", " ", text).strip()
    if not compact:
        return []
    chunks = []
    start = 0
    while start < len(compact):
        end = min(len(compact), start + size)
        if end < len(compact):
            boundary = compact.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(compact[start:end].strip())
        if end >= len(compact):
            break
        start = max(end - overlap, start + 1)
    return chunks


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    if not OPENAI_API_KEY or not EMBEDDING_MODEL or not texts:
        return None
    payload: dict[str, Any] = {"model": EMBEDDING_MODEL, "input": texts}
    if EMBEDDING_DIMENSIONS > 0:
        payload["dimensions"] = EMBEDDING_DIMENSIONS
    data = json_bytes(payload)
    req = request.Request(
        f"{OPENAI_BASE_URL}/embeddings",
        data=data,
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
        ordered = sorted(result["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in ordered]
    except (error.URLError, error.HTTPError, KeyError, json.JSONDecodeError) as exc:
        print(f"Embedding request failed: {exc}")
        return None


def index_document(document: dict[str, Any]) -> dict[str, Any]:
    chunks = chunk_text(document.get("text", ""))
    embeddings = embed_texts(chunks)
    with sqlite3.connect(VECTOR_DB_PATH) as connection:
        connection.execute("DELETE FROM chunks WHERE document_id = ?", (document["document_id"],))
        connection.executemany(
            "INSERT INTO chunks (chunk_id, document_id, chunk_index, text, embedding, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (f"{document['document_id']}-chunk-{index}", document["document_id"], index, text,
                 json.dumps(embeddings[index]) if embeddings else None, now())
                for index, text in enumerate(chunks)
            ],
        )
    return {"chunks": len(chunks), "embedded": bool(embeddings), "embedding_model": EMBEDDING_MODEL if embeddings else None}

def manifest_status(entry: dict[str, Any]) -> str:
    if entry.get("kind") in {"cover_letter", "change_comparison"}:
        return "reference"
    as_of = os.getenv("AS_OF_DATE", time.strftime("%Y-%m-%d"))
    start = entry.get("in_force_from")
    end = entry.get("in_force_to")
    if start and as_of < start:
        return "future"
    if end and as_of >= end:
        return "historical"
    return "current"


def ingest_marisk_manifest(force: bool = False) -> dict[str, Any]:
    if not MARISK_MANIFEST_PATH.exists():
        raise ValueError(f"MaRisk manifest not found: {MARISK_MANIFEST_PATH}")
    manifest = json.loads(MARISK_MANIFEST_PATH.read_text(encoding="utf-8"))
    requested_families = {item.strip() for item in os.getenv("INGEST_FAMILIES", "MaRisk").split(",") if item.strip()}
    entries = [entry for entry in manifest.get("documents", []) if entry.get("family") in requested_families]
    existing = {document.get("document_id"): document for document in STORE.get("documents", [])}
    created = []
    skipped = []
    missing = []
    for entry in entries:
        document_id = entry.get("doc_id")
        filename = (entry.get("file") or {}).get("name")
        source_path = MARISK_DIR / filename if filename else None
        if not document_id or not source_path or not source_path.exists():
            missing.append(filename or document_id or "unknown")
            continue
        source_bytes = source_path.read_bytes()
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        if not force and existing.get(document_id, {}).get("source_sha256") == source_hash:
            skipped.append(document_id)
            continue
        text = extract_text(filename, source_bytes)
        document = {
            "document_id": document_id,
            "source_id": document_id,
            "name": entry.get("title") or filename,
            "stored_name": str(source_path.relative_to(ROOT)) if str(source_path).startswith(str(ROOT)) else str(source_path),
            "size": len(source_bytes),
            "text": text,
            "preview": re.sub(r"\s+", " ", text).strip()[:500],
            "created_at": now(),
            "source_sha256": source_hash,
            "family": entry.get("family"),
            "kind": entry.get("kind"),
            "version_seq": entry.get("version_seq"),
            "version": entry.get("title"),
            "issuer": entry.get("issuer"),
            "published": entry.get("published"),
            "valid_from": entry.get("in_force_from"),
            "valid_until": entry.get("in_force_to"),
            "status": manifest_status(entry),
            "manifest_source": str(MARISK_MANIFEST_PATH),
        }
        document["claims"] = extract_claims(text, document_id)
        document["judge"] = judge_claim(text[:2000], "document")
        document["index"] = index_document(document)
        if document_id in existing:
            STORE["documents"] = [item for item in STORE.get("documents", []) if item.get("document_id") != document_id]
            STORE["claims"] = [item for item in STORE.get("claims", []) if document_id not in item.get("source_ids", [])]
        STORE.setdefault("documents", []).append(document)
        STORE.setdefault("claims", []).extend(document["claims"])
        existing[document_id] = document
        created.append({"document_id": document_id, "name": document["name"], "status": document["status"], "chunks": document["index"]["chunks"], "embedded": document["index"]["embedded"]})
    save_store()
    return {"manifest": str(MARISK_MANIFEST_PATH), "families": sorted(requested_families), "created_or_updated": created, "skipped": skipped, "missing": missing}


def cosine_similarity(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


def query_effective_date(query: str) -> str | None:
    if re.search(r"historical|previous|older|old version|legacy", query.lower()):
        year_match = re.search(r"\b(20\d{2})\b", query)
        return f"{year_match.group(1)}-12-31" if year_match else None
    year_match = re.search(r"\b(20\d{2})\b", query)
    if year_match:
        return f"{year_match.group(1)}-12-31"
    return os.getenv("AS_OF_DATE", time.strftime("%Y-%m-%d"))


def retrieve_chunks(query: str, limit: int = 6) -> list[dict[str, Any]]:
    documents = {document["document_id"]: document for document in STORE.get("documents", [])}
    as_of = query_effective_date(query)
    with sqlite3.connect(VECTOR_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = [dict(row) for row in connection.execute("SELECT * FROM chunks")]
    if not rows:
        return []
    eligible = []
    for row in rows:
        document = documents.get(row["document_id"], {})
        valid_from = document.get("valid_from")
        valid_until = document.get("valid_until")
        if as_of and valid_from and as_of < valid_from:
            continue
        if as_of and valid_until and as_of >= valid_until:
            continue
        row["document_status"] = document.get("status", "unknown")
        eligible.append(row)
    query_terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", query.lower()))
    query_embedding = embed_texts([query])
    scored = []
    for row in eligible:
        if query_embedding and row["embedding"]:
            score = cosine_similarity(query_embedding[0], json.loads(row["embedding"]))
            method = "semantic"
        else:
            terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", row["text"].lower()))
            score = len(query_terms & terms) / max(1, len(query_terms))
            method = "keyword-fallback"
        scored.append((score, method, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [{**row, "score": round(score, 4), "retrieval": method} for score, method, row in scored[:limit] if score > 0]


def vector_status() -> dict[str, Any]:
    with sqlite3.connect(VECTOR_DB_PATH) as connection:
        total, embedded = connection.execute("SELECT COUNT(*), COUNT(embedding) FROM chunks").fetchone()
    return {
        "chunks": total,
        "embedded_chunks": embedded,
        "semantic_ready": bool(OPENAI_API_KEY and EMBEDDING_MODEL and total and embedded),
        "embedding_model": EMBEDDING_MODEL,
        "store": str(VECTOR_DB_PATH),
    }

def extract_claims(text: str, source_id: str) -> list[dict[str, Any]]:
    """Small deterministic extractor; replace with an LLM extractor later."""
    sentences = split_sentences(text)
    claims: list[dict[str, Any]] = []
    markers = {
        "rule": ["must", "shall", "required", "according to", "maRisk", "regulation"],
        "procedure": ["first", "then", "after", "process", "monitor", "report", "check"],
        "exception": ["except", "unless", "only if", "legacy", "however"],
        "risk": ["risk", "limit", "threshold", "breach", "escalat"],
    }
    for sentence in sentences:
        lower = sentence.lower()
        matched = [kind for kind, words in markers.items() if any(word in lower for word in words)]
        if not matched:
            continue
        claims.append({
            "claim_id": f"claim-{uuid.uuid4().hex[:8]}",
            "text": sentence,
            "source_ids": [source_id],
            "kind": matched[0],
            "validity": "unknown",
            "review_status": "needs_review",
            "created_at": now(),
        })
    return claims[:30]


def judge_claim(text: str, source_type: str = "interview") -> dict[str, Any]:
    """Heuristic judge for the base layer; later replace with a scored LLM judge."""
    lower = text.lower()
    clues = {
        "regulatory": ["marisk", "regulation", "circular", "baFin", "directive", "compliance"],
        "operational": ["process", "procedure", "report", "monitor", "escalat", "responsible"],
        "decision": ["decision", "threshold", "limit", "criteria", "approve", "reject"],
        "exception": ["except", "unless", "legacy", "special case", "however"],
        "failure": ["mistake", "error", "incident", "near miss", "failed", "wrong"],
        "tacit": ["in practice", "usually", "I learned", "experience", "difficult", "trick"],
    }
    matched = [name for name, words in clues.items() if any(word in lower for word in words)]
    score = min(0.98, 0.28 + len(matched) * 0.12 + (0.12 if source_type == "interview" else 0))
    learn = score >= 0.48
    return {
        "learn": learn,
        "score": round(score, 2),
        "clues": matched,
        "reason": (
            "Keep for review: it contains company-relevant operational, regulatory, decision, "
            "exception, failure, or tacit knowledge clues."
            if learn else
            "Probably conversational or low-value; retain only if it supports a later claim."
        ),
        "requires_human_review": any(k in matched for k in ("regulatory", "exception", "decision")),
    }


def relevant_chunks(message: str, limit: int = 6) -> list[dict[str, Any]]:
    return retrieve_chunks(message, limit=limit)

def session_relevant_chunks(session_id: str, query: str, limit: int = 4) -> list[dict[str, Any]]:
    terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", query.lower()))
    scored = []
    for document in SESSION_UPLOADS.get(session_id, []):
        for chunk in document.get("chunks", []):
            words = set(re.findall(r"[a-zA-Z0-9_]{3,}", chunk["text"].lower()))
            score = len(terms & words) / max(1, len(terms))
            if score > 0:
                scored.append({**chunk, "document_id": document["document_id"], "name": document["name"], "retrieval": "session-keyword", "score": round(score, 4), "session_only": True})
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:limit]


def relevant_documents(message: str, limit: int = 4) -> list[dict[str, Any]]:
    chunks = relevant_chunks(message, limit=max(limit * 2, 6))
    documents_by_id = {document["document_id"]: document for document in STORE.get("documents", [])}
    results = []
    seen = set()
    for chunk in chunks:
        document = documents_by_id.get(chunk["document_id"])
        if document and document["document_id"] not in seen:
            results.append(document)
            seen.add(document["document_id"])
        if len(results) >= limit:
            break
    return results


def fallback_interviewer(session_id: str, answer: str = "") -> dict[str, Any]:
    default_gaps = [
        "scope and definition", "normal procedure", "decision criteria", "exceptions",
        "current versus historical validity", "escalation", "common mistakes", "critical incident"
    ]
    interview = STORE.setdefault("interviews", {}).setdefault(session_id, {})
    interview.setdefault("covered", [])
    interview.setdefault("turn", 0)
    interview.setdefault("claims", [])
    interview.setdefault("open_gaps", default_gaps.copy())
    starting_confirmation = interview["turn"] == 0 and bool(re.fullmatch(r"(?:yes|yeah|yep|sure|okay|ok)(?:[,.!?\s].*)?", answer.strip(), re.IGNORECASE))
    if answer.strip() and not starting_confirmation:
        lower = answer.lower()
        mapping = {
            "scope and definition": ["means", "defined", "scope", "what is"],
            "normal procedure": ["first", "then", "process", "step", "monitor", "check"],
            "decision criteria": ["criteria", "threshold", "limit", "decide", "factor"],
            "exceptions": ["except", "unless", "legacy", "special case", "however"],
            "current versus historical validity": ["current", "valid", "version", "changed", "before", "historical"],
            "escalation": ["escalat", "inform", "report", "committee", "manager"],
            "common mistakes": ["mistake", "error", "wrong", "avoid"],
            "critical incident": ["incident", "difficult", "unusual", "near miss", "case"],
        }
        for gap, words in mapping.items():
            if any(word in lower for word in words) and gap in interview["open_gaps"]:
                interview["open_gaps"].remove(gap)
                interview["covered"].append(gap)
        interview["claims"].extend(extract_claims(answer, f"interview-{session_id}"))
    interview["turn"] += 1
    gap = interview["open_gaps"][0] if interview["open_gaps"] else None
    questions = {
        "scope and definition": "Which MaRisk responsibility or process are you describing, and which cases are in or out of scope?",
        "normal procedure": "Please walk through the normal process from the first signal to the final decision. What must a new employee do first, next, and last?",
        "decision criteria": "What factors, thresholds, or limits determine the decision, and in what order do you check them?",
        "exceptions": "When does the normal process not apply, and how can a new employee recognize that exception?",
        "current versus historical validity": "Which version or rule applies today, what applied before it, and how can an employee identify the correct version?",
        "escalation": "What triggers escalation, who must be informed, through which channel, and what happens next?",
        "common mistakes": "What is the most common mistake beginners make here, and what should they check to avoid it?",
        "critical incident": "Describe a difficult, unusual, or high-risk case you handled. What signals did you notice, what decision did you make, and what would a new employee likely miss?",
    }
    if gap:
        question = questions[gap]
        if starting_confirmation:
            question = f"Great — thank you. Let’s begin. {question}"
        qtype = "critical_incident" if gap == "critical incident" else gap.replace(" ", "_")
        status = "continue"
    else:
        question = "Let me check my understanding: please confirm the main rule, its exceptions, the current source, and the escalation path. Is this summary correct?"
        qtype = "teach_back"
        status = "topic_ready"
    result = {
        "question": question,
        "question_type": qtype,
        "target_topic": "MaRisk expert knowledge",
        "target_gap": gap or "expert confirmation",
        "reason": "The next question targets the highest-priority uncovered area in the interview map.",
        "risk_level": "high" if gap in {"decision criteria", "exceptions", "current versus historical validity", "escalation"} else "medium",
        "expected_information": [gap or "confirmation of the captured knowledge"],
        "evidence_used": [],
        "warnings": ["Deterministic demo interviewer active; configure OPENAI_API_KEY for LLM probing."] if not OPENAI_API_KEY else [],
        "status": status,
        "coverage": {"covered": interview["covered"], "open_gaps": interview["open_gaps"], "turn": interview["turn"]},
    }
    save_store()
    return result


def skill_text() -> str:
    return SKILL_PATH.read_text(encoding="utf-8") if SKILL_PATH.exists() else ""
def persona_skill_text() -> str:
    persona_path = SKILLS_DIR / "expert-personas-risikoinventur.md"
    return persona_path.read_text(encoding="utf-8") if persona_path.exists() else ""


def judge_skill_text() -> str:
    return JUDGE_SKILL_PATH.read_text(encoding="utf-8") if JUDGE_SKILL_PATH.exists() else ""


def coverage_skill_text() -> str:
    return COVERAGE_SKILL_PATH.read_text(encoding="utf-8") if COVERAGE_SKILL_PATH.exists() else ""


def call_llm(system: str, user: str, json_mode: bool = False, timeout: int = 90) -> str | None:
    if not OPENAI_API_KEY:
        return None
    payload: dict[str, Any] = {
        "model": OPENAI_MODEL,
        "temperature": 0.2,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    data = json_bytes(payload)
    req = request.Request(
        f"{OPENAI_BASE_URL}/chat/completions",
        data=data,
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        return result["choices"][0]["message"]["content"]
    except (error.URLError, error.HTTPError, KeyError, json.JSONDecodeError) as exc:
        print(f"LLM request failed: {exc}")
        return None

def judge_skill_text() -> str:
    return JUDGE_SKILL_PATH.read_text(encoding="utf-8") if JUDGE_SKILL_PATH.exists() else ""


def llm_judge(session_id: str, answer: str) -> dict[str, Any] | None:
    """Run the supplied Interview Judge skill when an API key is configured."""
    if not OPENAI_API_KEY or not judge_skill_text():
        return None
    state = STORE.get("interviews", {}).get(session_id, {})
    documents = relevant_documents(answer)
    passages = [
        {
            "doc_id": document["document_id"],
            "section": document["name"],
            "version": "unknown",
            "valid_from": None,
            "valid_to": None,
            "status": "unknown",
            "authority": "unknown",
            "passage": document.get("text", "")[:5000],
        }
        for document in documents
    ]
    prompt = json.dumps({
        "topic_and_gap_map": {"open_gaps": state.get("open_gaps", []), "covered": state.get("covered", [])},
        "expert_context": state.get("expert_persona", {}),
        "learner_context": state.get("learner_persona", {}),
        "document_passages": passages,
        "knowledge_units_so_far": STORE.get("claims", [])[-50:],
        "open_questions": state.get("open_gaps", []),
        "recent_moves": [],
        "transcript": {"current_answer": answer},
    }, ensure_ascii=False)
    response = call_llm(judge_skill_text(), prompt, json_mode=True)
    if not response:
        return None
    try:
        result = json.loads(response)
    except json.JSONDecodeError:
        return None
    units = result.get("new_units", [])
    updates = result.get("unit_updates", [])
    next_move = result.get("next_move", {})
    result["learn"] = bool(units or updates)
    result["score"] = round(min(0.98, 0.4 + 0.1 * len(units) + 0.05 * len(updates)), 2)
    result["clues"] = [unit.get("type", "knowledge") for unit in units[:6]]
    if next_move.get("move"):
        result["clues"].append(next_move["move"])
    result["reason"] = result.get("reasoning") or next_move.get("reason") or "Judge completed."
    result["requires_human_review"] = any(
        unit.get("status") != "captured" or unit.get("doc_check") in {"contradicts", "not_checkable"}
        for unit in units
    )
    result["judge_skill"] = "judge-skill.md"
    return result


def interview_transcript(session_id: str, current_answer: str, limit: int = 8) -> dict[str, Any]:
    """Recent interview exchange so the interviewer can respond to what was actually said."""
    history = [m for m in STORE.get("messages", []) if m.get("session_id") == session_id and m.get("mode") == "interview"]
    if history and history[-1]["role"] == "user" and history[-1]["content"] == current_answer:
        history = history[:-1]
    previous_question = next(
        (m["content"] for m in reversed(history) if m["role"] == "assistant"),
        "Welcome message: thanked the expert for their time and asked them to say when they are ready to start.",
    )
    return {
        "recent_exchange": [
            {"speaker": "interviewer" if m["role"] == "assistant" else "expert", "text": m["content"]}
            for m in history[-limit:]
        ],
        "previous_question": previous_question,
        "current_answer": current_answer,
    }


def llm_interviewer(session_id: str, answer: str) -> dict[str, Any] | None:
    if not OPENAI_API_KEY:
        return None
    state = STORE.get("interviews", {}).get(session_id, {})
    prompt = json.dumps({
        "session_id": session_id,
        "interview_state": state,
        "transcript": interview_transcript(session_id, answer),
    }, ensure_ascii=False)
    response = call_llm(skill_text(), prompt, json_mode=True)
    if not response:
        return None
    try:
        result = json.loads(response)
        result["coverage"] = {"covered": state.get("covered", []), "open_gaps": state.get("open_gaps", [])}
        return result
    except json.JSONDecodeError:
        return None


def learner_answer(message: str, session_id: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    normalized = message.strip().lower()
    if re.fullmatch(r"(?:hi|hello|hey|good morning|good afternoon|good evening)[!.\s]*", normalized):
        return "Hello — good to meet you. I can help you understand the approved MaRisk knowledge, walk through a risk process, or explain a term in plain language. What are you working on?", []
    if normalized in {"how are you", "how are you doing", "what's up"}:
        return "I’m ready to help. We can explore a MaRisk topic, compare current and historical rules, or work through a practical example.", []
    if normalized in {"thanks", "thank you", "thx"}:
        return "You’re welcome. If you want, we can go one step deeper or look at a concrete example.", []
    if normalized in {"help", "what can you do", "what do you do"}:
        return "I can explain approved MaRisk material, show the source context, distinguish current from historical rules, and help you practise with scenarios. What would be useful right now?", []
    global_chunks = relevant_chunks(message)
    temporary_chunks = session_relevant_chunks(session_id, message) if session_id else []
    chunks = sorted(global_chunks + temporary_chunks, key=lambda item: item.get("score", 0), reverse=True)[:6]
    documents_by_id = {document["document_id"]: document for document in STORE.get("documents", [])}
    docs = [documents_by_id[chunk["document_id"]] for chunk in chunks if chunk["document_id"] in documents_by_id]
    context = "\n\n".join(
        f"[{chunk['document_id']} / chunk {chunk.get('chunk_index', 0)} / {chunk['retrieval']} score={chunk['score']} / {'session-only' if chunk.get('session_only') else 'approved-corpus'}]\n{chunk['text']}"
        for chunk in chunks
    )
    if OPENAI_API_KEY:
        prompt = f"Answer like a thoughtful internal colleague, not a document dump. Acknowledge the user's intent, explain naturally, and ask one useful follow-up only when it helps. Use only the approved retrieved context and clearly label session-only context. Cite source IDs. If evidence is insufficient, say that plainly.\n\nContext:\n{context or '(no matching documents)'}\n\nQuestion (answer in the language of this question, even if the context is in another language): {message}"
        answer = call_llm("You are Helia, a warm, concise internal knowledge assistant at Helaba. Never invent policy or regulatory facts.", prompt)
        if answer:
            return answer, docs
    if not chunks:
        return "I’m not finding enough approved context for that yet. Could you tell me the MaRisk topic, process, or term you mean?", []
    snippets = [
        f"**{chunk.get('name', documents_by_id.get(chunk['document_id'], {}).get('name', 'session file'))}** ({chunk['document_id']}, {chunk['retrieval']}): {chunk['text']}"
        for chunk in chunks
    ]
    return "Retrieved context for review:\n\n" + "\n\n".join(snippets), docs


LEARNING_FORMATS = {
    "text_lesson": "a concise text lesson: a short introduction, 3–5 sections with headings, and a key-takeaways list.",
    "slides": "a slide deck of 6–10 slides, or exactly as many slides or pages as the request asks for. Start each slide with a heading '## Slide N: Title', give 3–5 short bullets, then one line starting with '**Speaker notes:**' containing what the presenter says.",
    "audio_lesson": "an audio lesson script that a voice will read aloud: short spoken paragraphs under a few chapter headings, no bullet lists or tables, about 2–4 minutes long unless the request asks for a length.",
    "podcast": "a podcast script that two voices will read aloud: a dialogue between a Host and an Expert, every line starting with '**Host:**' or '**Expert:**', natural spoken language, no bullet lists, about 3–5 minutes long unless the request asks for a length.",
    "adaptive_path": "an adaptive learning path: ordered modules with prerequisites, one check question per module, and the score needed to unlock the next module.",
    "quiz": (
        'a quiz. Return one JSON object: {"title": string, "questions": [{"question": string, "options": [4 strings], '
        '"answer": index 0-3 of the correct option, "explanation": one sentence, "source": the citation such as '
        '"Interview: Thomas Brenner" or a document id}]}. Use 5–8 questions unless the request asks for a number.'
    ),
    "branching_scenario": (
        'a branching scenario. Return one JSON object: {"title": string, "situation": string, "start": node id, '
        '"nodes": {node id: {"text": string, "choices": [{"label": string, "next": node id, "feedback": string}], '
        '"outcome": "good" | "mixed" | "poor" (endings only)}}}. Use 2–3 decision points with 2–3 choices each; '
        'ending nodes have an empty "choices" list and explain the consequence. Every "next" must be an existing node id.'
    ),
    "knowledge_game": (
        'a knowledge game. Return one JSON object: {"title": string, "rules": string, "rounds": [{"name": string, '
        '"challenges": [{"prompt": string, "options": [3-4 strings], "answer": index of the correct option, '
        '"hint": string, "points": 10-30}]}], "debrief": string}. Use three rounds with 2–3 challenges each; '
        'using a hint halves the points.'
    ),
}
INTERACTIVE_FORMATS = {"quiz", "branching_scenario", "knowledge_game"}
VIDEO_UNAVAILABLE = "This feature can be developed as soon as a better model is provided."


def expert_knowledge(limit: int = 30) -> list[dict[str, str]]:
    """Substantive expert answers captured in interviews, newest last."""
    interviews = STORE.get("interviews", {})
    answers = [
        {"expert": (interviews.get(m["session_id"], {}).get("persona") or {}).get("name", "Expert"), "text": m["content"]}
        for m in STORE.get("messages", [])
        if m.get("mode") == "interview" and m.get("role") == "user" and len(m.get("content", "").split()) >= 6
    ]
    return answers[-limit:]


GROUNDING_RULES = (
    "Base your work on the expert interview knowledge and MaRisk passages provided; prefer the experts' practical "
    "knowledge and use the passages for the regulatory frame. Cite sources in square brackets, e.g. "
    "[Interview: Thomas Brenner] or the document id. Never invent regulatory facts; if the sources do not cover "
    "something the request needs, say so briefly. Reply in the language of the request, even when the sources are in "
    "another language."
)


def grounding_context(session_id: str, request_text: str) -> dict[str, Any]:
    """Expert interview answers plus the MaRisk passages that best match the request."""
    knowledge = expert_knowledge()
    query = " ".join([request_text, *(item["text"] for item in knowledge[-5:])])[:2000]
    chunks = sorted(relevant_chunks(query) + session_relevant_chunks(session_id, query), key=lambda item: item.get("score", 0), reverse=True)[:6]
    interview_context = "\n".join(f"[Interview: {item['expert']}] {item['text']}" for item in knowledge)
    document_context = "\n\n".join(f"[{chunk['document_id']}]\n{chunk['text']}" for chunk in chunks)
    return {
        "prompt": f"Expert interview knowledge:\n{interview_context or '(none captured yet)'}\n\nMaRisk passages:\n{document_context or '(no matching passages)'}",
        "experts": sorted({item["expert"] for item in knowledge}),
        "documents": sorted({chunk["document_id"] for chunk in chunks}),
    }


def answer_index(item: dict[str, Any]) -> int | None:
    """Accept 1, "1" or "B" from the model and return a valid option index."""
    answer, options = item.get("answer"), item.get("options")
    if not isinstance(options, list) or len(options) < 2:
        return None
    if isinstance(answer, str):
        answer = int(answer) if answer.strip().isdigit() else "ABCDEFGH".find(answer.strip()[:1].upper())
    return answer if isinstance(answer, int) and 0 <= answer < len(options) else None


def choice_items(items: Any, text_key: str) -> list[dict[str, Any]]:
    valid = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get(text_key) and answer_index(item) is not None:
            valid.append({**item, "answer": answer_index(item), "options": [str(option) for option in item["options"]]})
    return valid


def validate_interactive(output_type: str, data: dict[str, Any]) -> dict[str, Any]:
    if output_type == "quiz":
        data["questions"] = choice_items(data.get("questions"), "question")
        usable = bool(data["questions"])
    elif output_type == "knowledge_game":
        rounds = [{**round_, "challenges": choice_items(round_.get("challenges"), "prompt")} for round_ in data.get("rounds", []) if isinstance(round_, dict)]
        data["rounds"] = [round_ for round_ in rounds if round_["challenges"]]
        usable = bool(data["rounds"])
    else:
        nodes = {str(key): node for key, node in (data.get("nodes") or {}).items() if isinstance(node, dict) and node.get("text")}
        for node in nodes.values():
            node["choices"] = [choice for choice in node.get("choices") or [] if isinstance(choice, dict) and choice.get("label") and str(choice.get("next")) in nodes]
            for choice in node["choices"]:
                choice["next"] = str(choice["next"])
        data["nodes"], data["start"] = nodes, str(data.get("start"))
        usable = data["start"] in nodes and bool(nodes[data["start"]]["choices"])
    if not usable:
        raise ValueError("The model returned something that cannot be played. Please press Create again.")
    return data


def interactive_markdown(output_type: str, data: dict[str, Any]) -> str:
    """Printable version of a quiz, scenario, or game for the PDF download."""
    letters = "ABCDEFGH"
    lines = [f"# {data.get('title') or 'Untitled'}", ""]

    def options_and_answer(item: dict[str, Any]) -> list[str]:
        return [*(f"- {letters[index]}. {option}" for index, option in enumerate(item["options"])), f"**Answer:** {letters[item['answer']]}. {item['options'][item['answer']]}"]

    if output_type == "quiz":
        for number, question in enumerate(data["questions"], start=1):
            source = f" [{question['source']}]" if question.get("source") else ""
            lines += [f"## Question {number}", str(question["question"]), *options_and_answer(question), f"**Why:** {question.get('explanation', '')}{source}", ""]
    elif output_type == "knowledge_game":
        lines += [f"**Rules:** {data.get('rules', '')}", ""]
        for round_number, round_ in enumerate(data["rounds"], start=1):
            lines.append(f"## Round {round_number}: {round_.get('name', '')}")
            for number, challenge in enumerate(round_["challenges"], start=1):
                lines += [f"### Challenge {number} ({challenge.get('points', 10)} points)", str(challenge["prompt"]), *options_and_answer(challenge), f"**Hint:** {challenge.get('hint', '')}", ""]
        lines += ["## Debrief", str(data.get("debrief", ""))]
    else:
        lines += [str(data.get("situation", "")), ""]
        for node_id, node in data["nodes"].items():
            label = "Start" if node_id == data["start"] else f"Outcome ({node.get('outcome', 'mixed')})" if not node["choices"] else "Decision"
            lines += [f"## {label}: {node_id}", str(node["text"]), *(f"- **{choice['label']}** → {choice['next']}: {choice.get('feedback', '')}" for choice in node["choices"]), ""]
    return "\n".join(lines)


def generate_learning_output(payload: dict[str, Any]) -> dict[str, Any]:
    session_id = str(payload.get("session_id") or "")
    require_session(session_id)
    output_type = str(payload.get("output_type") or "")
    request_text = str(payload.get("request") or "").strip()
    if output_type == "video_storyboard":
        raise ValueError(VIDEO_UNAVAILABLE)
    if output_type not in LEARNING_FORMATS:
        raise ValueError(f"output_type must be one of: {', '.join(LEARNING_FORMATS)}")
    if not request_text:
        raise ValueError("describe what you want to create")
    if not OPENAI_API_KEY:
        raise ValueError("Creating learning material needs an LLM. Set OPENAI_API_KEY in .env.")
    context = grounding_context(session_id, request_text)
    interactive = output_type in INTERACTIVE_FORMATS
    response = call_llm(
        f"You create learning material for employees of Helaba and LBS. {GROUNDING_RULES} If the request asks for a "
        "length (pages, slides, questions, minutes), follow it exactly. The app turns your answer into the file or "
        "interactive format itself, so never say you cannot create a file. "
        + ("Reply with the JSON object only." if interactive else "Reply with Markdown only."),
        f"Create {LEARNING_FORMATS[output_type]}\n\n{context['prompt']}\n\nRequest (reply in the language of this request): {request_text}",
        json_mode=interactive,
        timeout=300,
    )
    if not response:
        raise ValueError("The model did not return anything. Please try again.")
    result = {"output_type": output_type, "experts": context["experts"], "documents": context["documents"]}
    if interactive:
        try:
            data = validate_interactive(output_type, json.loads(response))
        except (json.JSONDecodeError, AttributeError) as exc:
            raise ValueError("The model returned something that cannot be played. Please press Create again.") from exc
        return {**result, "data": data, "content": interactive_markdown(output_type, data)}
    if output_type == "slides":
        # The same structure the PowerPoint is built from, so the in-page viewer matches the file.
        deck_title, slides = pptx_export.split_slides(response)
        return {**result, "content": response, "deck": {"title": deck_title, "slides": slides}}
    return {**result, "content": response}


def learning_output_export(payload: dict[str, Any]) -> tuple[bytes, str, str]:
    """The file for a studio result: PowerPoint for slides, audio for audio formats, PDF otherwise."""
    require_session(str(payload.get("session_id") or ""))
    output_type = str(payload.get("output_type") or "")
    content = str(payload.get("content") or "")
    if output_type not in LEARNING_FORMATS:
        raise ValueError(f"output_type must be one of: {', '.join(LEARNING_FORMATS)}")
    if not content.strip():
        raise ValueError("nothing to export")
    title = f"Helia · {str(payload.get('title') or output_type.replace('_', ' ').capitalize())}"
    name = f"helia-{output_type.replace('_', '-')}"
    if output_type == "slides":
        return pptx_export.render_pptx(content, title), f"{name}.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    if output_type in {"audio_lesson", "podcast"}:
        try:
            body, extension, mime = audio_export.synthesize(content, podcast=output_type == "podcast")
        except audio_export.AudioUnavailable as exc:
            raise ValueError(str(exc)) from exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Recording the audio failed. Please try again.") from exc
        return body, f"{name}.{extension}", mime
    return pdf_export.render_pdf(content, title), f"{name}.pdf", "application/pdf"


AGENT_DESIGNER_PROMPT = (
    "You design AI agents for an internal knowledge-transfer website at Helaba and LBS Hessen-Thüringen, where "
    "departing experts' practical knowledge about MaRisk, the risk inventory, and building savings is captured and "
    "taught to colleagues. You receive an agent name, a short description, and the expert's request. Return one JSON "
    "object with: \"role\" (one sentence saying what the agent does), \"capabilities\" (3–5 short capability tags), and "
    "\"instructions\" (the agent's system prompt, 120–250 words, written as 'You ...': its purpose, how it works step by "
    "step, its tone, what it asks the user when information is missing, and its limits)."
)


def custom_agent(agent_id: str) -> dict[str, Any]:
    agent = next((item for item in CONTROL_STATE.get("agents", []) if item["agent_id"] == agent_id), None)
    if not agent:
        raise ValueError("unknown agent")
    return agent


def create_agent(payload: dict[str, Any]) -> dict[str, Any]:
    session = require_session(str(payload.get("session_id") or ""))
    if not session["persona"].get("is_expert"):
        raise PermissionError("only experts can create agents")
    name = str(payload.get("name") or "").strip()
    description = str(payload.get("description") or "").strip()
    request_text = str(payload.get("request") or "").strip()
    if not name or not request_text:
        raise ValueError("name and what the agent should do are required")
    if not OPENAI_API_KEY:
        raise ValueError("Creating agents needs an LLM. Set OPENAI_API_KEY in .env.")
    response = call_llm(AGENT_DESIGNER_PROMPT, json.dumps({"name": name, "description": description, "request": request_text}, ensure_ascii=False), json_mode=True, timeout=180)
    try:
        design = json.loads(response or "")
    except json.JSONDecodeError:
        design = {}
    instructions = str(design.get("instructions") or "").strip()
    if not instructions:
        raise ValueError("The model could not design this agent. Please try again.")
    agent = {
        "agent_id": f"custom-{uuid.uuid4().hex[:8]}",
        "name": name,
        "role": description or str(design.get("role") or ""),
        "kind": "custom",
        "capabilities": [str(item) for item in design.get("capabilities", [])][:5],
        "instructions": instructions,
        "request": request_text,
        "created_by": session["persona"]["name"],
        "created_at": now(),
    }
    CONTROL_STATE.setdefault("agents", []).append(agent)
    control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
    return {"agent": agent}


def delete_agent(payload: dict[str, Any]) -> dict[str, Any]:
    session = require_session(str(payload.get("session_id") or ""))
    if not session["persona"].get("is_expert"):
        raise PermissionError("only experts can delete agents")
    agent = custom_agent(str(payload.get("agent_id") or ""))
    CONTROL_STATE["agents"].remove(agent)
    control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
    return {"deleted": agent["agent_id"]}


def run_agent(payload: dict[str, Any]) -> dict[str, Any]:
    session_id = str(payload.get("session_id") or "")
    require_session(session_id)
    agent = custom_agent(str(payload.get("agent_id") or ""))
    message = str(payload.get("message") or "").strip()
    if not message:
        raise ValueError("message is required")
    if not OPENAI_API_KEY:
        raise ValueError("Agents need an LLM. Set OPENAI_API_KEY in .env.")
    context = grounding_context(session_id, message)
    answer = call_llm(f"{agent['instructions']}\n\n{GROUNDING_RULES} Reply with Markdown only.", f"{context['prompt']}\n\nRequest (reply in the language of this request): {message}", timeout=180)
    if not answer:
        raise ValueError("The agent did not answer. Please try again.")
    return {"answer": answer, "experts": context["experts"], "documents": context["documents"]}


def transcribe_audio(filename: str, content: bytes) -> str | None:
    if not OPENAI_API_KEY:
        return None
    boundary = f"----KnowledgeTransfer{uuid.uuid4().hex}"
    parts = []
    def field(name: str, value: str) -> None:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    field("model", os.getenv("OPENAI_TRANSCRIPTION_MODEL", "whisper-1"))
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{clean_filename(filename)}\"\r\nContent-Type: {mimetypes.guess_type(filename)[0] or 'audio/webm'}\r\n\r\n".encode()
        + content + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    req = request.Request(
        f"{OPENAI_BASE_URL}/audio/transcriptions",
        data=b"".join(parts),
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=120) as response:
            return json.loads(response.read().decode("utf-8")).get("text", "")
    except (error.URLError, error.HTTPError, json.JSONDecodeError):
        return None


START_PHRASE = re.compile(
    r"\b(?:let'?s|let us|lass uns)\s+(?:start|begin|go|get started|anfangen|beginnen|loslegen)\b"
    r"|\b(?:i'?m|i am|we'?re|we are)\s+ready\b|\bready to (?:start|begin|go)\b|\bgo ahead\b"
    r"|\blos geht'?s\b|\bfangen wir an\b|\bbin bereit\b",
    re.IGNORECASE,
)
START_WORDS = re.compile(r"(?:yes|yeah|yep|sure|ok(?:ay)?|ready|start|go|ja|klar|gerne|bereit)(?:[\s,.!]+(?:please|bitte|sure|ok(?:ay)?|ready))*[\s.!]*", re.IGNORECASE)
GREETING = re.compile(r"(?:hey|hi|hello|hallo|moin|servus|good (?:morning|afternoon|evening)|guten (?:morgen|tag|abend))(?:\s+\w+)?[\s!.,]*", re.IGNORECASE)


def is_start_signal(message: str) -> bool:
    """True when the expert says they are ready to begin the interview."""
    text = message.replace("\u2019", "'").strip()
    return bool(START_PHRASE.search(text) or START_WORDS.fullmatch(text))


def prestart_reply(persona: dict[str, Any], message: str) -> str:
    """Reply before the interview starts: respond in kind, ask nothing, wait for the start signal."""
    first_name = (persona.get("name") or "").split(" ")[0]
    invite = "Just say “let’s start” whenever you’re ready."
    if GREETING.fullmatch(message.strip()):
        return f"Hey {first_name}! Good to have you here. {invite}" if first_name else f"Hey! Good to have you here. {invite}"
    reply = call_llm(
        "You are a friendly interviewer about to interview an experienced colleague so their practical MaRisk "
        "knowledge can be preserved for future colleagues. The interview has not started yet. Reply briefly and "
        "warmly to their message, answering simple questions about the interview if asked. Do not ask any interview "
        "questions. End by inviting them to say “let’s start” when they are ready. Reply in the language they write "
        "in, in under 50 words.",
        f"{persona.get('name') or 'Expert'}: {message}",
    )
    return reply or f"Happy to help. {invite}"


def handle_chat(payload: dict[str, Any]) -> dict[str, Any]:
    session_id = str(payload.get("session_id") or "")
    session = require_session(session_id)
    message = str(payload.get("message") or "").strip()
    mode = str(payload.get("mode") or "learner")
    if not message:
        raise ValueError("message is required")
    if mode == "interview" and not session["persona"]["is_expert"]:
        raise PermissionError("only expert personas can access the interview")
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    with STORE_LOCK:
        interview = STORE.setdefault("interviews", {}).setdefault(session_id, {})
        interview["persona"] = session["persona"]
        interview["expert_persona"] = session["persona"]
        if isinstance(context.get("learner_persona"), dict):
            interview["learner_persona"] = context["learner_persona"]
        STORE.setdefault("messages", []).append({"session_id": session_id, "role": "user", "content": message, "mode": mode, "created_at": now()})
        record_session_event(session_id, "message_received", {"mode": mode})
        if mode == "interview" and not interview.get("started") and not is_start_signal(message):
            answer = prestart_reply(session["persona"], message)
            result = {"stage": "waiting_to_start"}
            record_session_event(session_id, "interview_waiting_to_start", {})
        elif mode == "interview":
            only_start_signal = not interview.get("started") and len(message.split()) <= 6
            interview["started"] = True
            record_session_event(session_id, "interviewer_started", {"skill": "knowledge-interviewer-skill"})
            result = llm_interviewer(session_id, message) or fallback_interviewer(session_id, message)
            answer = result["question"]
            if not only_start_signal:
                record_session_event(session_id, "judge_started", {"skill": "interview-judge-skill"})
                judge = llm_judge(session_id, message) or judge_claim(message, "interview")
                record_session_event(session_id, "extractor_started", {"skill": "interview-coverage-skill"})
                claims = extract_claims(message, f"interview-{session_id}")
                STORE.setdefault("claims", []).extend(claims)
                result["judge"] = judge
                result["extracted_claims"] = claims
            record_session_event(session_id, "interview_pipeline_completed", {"claims": len(result.get("extracted_claims", []))})
        else:
            record_session_event(session_id, "retriever_started", {"scope": "approved_corpus_plus_session_context"})
            answer, docs = learner_answer(message, session_id=session_id)
            result = {"sources": [{"document_id": d["document_id"], "name": d["name"]} for d in docs]}
            record_session_event(session_id, "chat_response_completed", {"sources": len(docs)})
        STORE.setdefault("messages", []).append({"session_id": session_id, "role": "assistant", "content": answer, "mode": mode, "created_at": now()})
        save_store()
    return {"session_id": session_id, "persona": session["persona"], "mode": mode, "answer": answer, "analysis": result}


class Handler(BaseHTTPRequestHandler):
    server_version = "KnowledgeTransferLab/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def send_json(self, value: Any, status: int = 200) -> None:
        body = json_bytes(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path) -> None:
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_download(self, body: bytes, filename: str, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 30 * 1024 * 1024:
            raise ValueError("request exceeds 30 MB")
        return self.rfile.read(length)

    def parse_json(self) -> dict[str, Any]:
        return json.loads(self.read_body().decode("utf-8"))

    def multipart(self) -> list[tuple[str, str, bytes, str]]:
        body = self.read_body()
        content_type = self.headers.get("Content-Type", "")
        message = BytesParser(policy=default).parsebytes((f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n").encode() + body)
        fields = []
        for part in message.iter_parts():
            disposition = part.get("Content-Disposition", "")
            name_match = re.search(r'name="([^"]+)"', disposition)
            filename_match = re.search(r'filename="([^"]*)"', disposition)
            if not name_match:
                continue
            fields.append((name_match.group(1), filename_match.group(1) if filename_match else "", part.get_payload(decode=True) or b"", part.get_content_type()))
        return fields

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/personas":
            self.send_json({"personas": [public_persona(persona) for persona in PERSONAS]})
            return
        if path in {"/api/session", "/api/control-plane", "/api/skills", "/api/agents", "/api/history", "/api/trace", "/api/people"}:
            session_id = parse.parse_qs(parsed.query).get("session_id", [""])[0]
            session = AUTH_SESSIONS.get(session_id)
            if not session:
                self.send_json({"error": "login required"}, 403)
                return
            if path == "/api/session":
                self.send_json(session)
            elif path == "/api/control-plane":
                self.send_json(control_plane.control_plane(CONTROL_STATE, session["persona"]))
            elif path == "/api/skills":
                self.send_json({"skills": CONTROL_STATE.get("skills", [])})
            elif path == "/api/agents":
                self.send_json({"agents": control_plane.AGENTS + CONTROL_STATE.get("agents", [])})
            elif path == "/api/people":
                self.send_json({"people": [public_persona(persona) for persona in PERSONAS]})
            elif path == "/api/history":
                messages = [message for message in STORE.get("messages", []) if message.get("session_id") == session_id]
                self.send_json({"messages": messages[-100:]})
            elif path == "/api/trace":
                claims = [claim for claim in STORE.get("claims", []) if session_id in str(claim.get("source_ids", []))]
                self.send_json({"session_id": session_id, "events": SESSION_EVENTS.get(session_id, [])[-100:], "interview": STORE.get("interviews", {}).get(session_id, {}), "claims": claims[-50:], "policy": ["Approved corpus is version-filtered before retrieval.", "Session-only attachments are temporary and excluded from company knowledge.", "Generated material cites the expert interviews and documents it draws on."]})
            return
        if path == "/api/health":
            self.send_json({"ok": True, "llm_configured": bool(OPENAI_API_KEY), "model": OPENAI_MODEL if OPENAI_API_KEY else "deterministic-demo", "rag": vector_status()})
            return
        if path == "/api/state":
            self.send_json({"documents": STORE.get("documents", []), "messages": STORE.get("messages", [])[-50:], "claims": STORE.get("claims", [])[-50:]})
            return
        relative = path.lstrip("/") or "index.html"
        candidate = (STATIC / relative).resolve()
        if STATIC.resolve() not in candidate.parents and candidate != STATIC.resolve():
            self.send_json({"error": "not found"}, 404)
            return
        if candidate.is_file():
            self.send_file(candidate)
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = parse.urlparse(self.path).path
        try:
            if path == "/api/login":
                payload = self.parse_json()
                self.send_json(create_session(str(payload.get("persona_id") or "")))
                return
            if path == "/api/people":
                payload = self.parse_json()
                session = require_session(str(payload.get("session_id") or ""))
                if not session["persona"].get("is_expert"):
                    raise PermissionError("only experts can manage people")
                name = str(payload.get("name") or "").strip()
                title = str(payload.get("title") or "Learner").strip()
                organization = str(payload.get("organization") or "Internal").strip()
                if not name:
                    raise ValueError("name is required")
                person = {"persona_id": str(payload.get("persona_id") or f"persona-{uuid.uuid4().hex[:8]}"), "name": name, "title": title, "organization": organization, "is_expert": bool(payload.get("is_expert", False)), "expertise": payload.get("expertise", []) if isinstance(payload.get("expertise", []), list) else [], "persona_file": str(payload.get("persona_file") or ""), "created_at": now()}
                CONTROL_STATE.setdefault("people", []).append(person)
                control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
                PERSONAS.append(person)
                PERSONA_BY_ID[person["persona_id"]] = person
                self.send_json({"person": public_persona(person) | {"persona_file": person["persona_file"]}})
                return
            if path == "/api/skills":
                payload = self.parse_json()
                session = require_session(str(payload.get("session_id") or ""))
                if path == "/api/skills":
                    if not session["persona"].get("is_expert"):
                        raise PermissionError("only experts can manage skills")
                    name = str(payload.get("name") or "").strip()
                    content = str(payload.get("content") or "")
                    if not name or not content:
                        raise ValueError("name and content are required")
                    skill = {
                        "skill_id": str(payload.get("skill_id") or f"custom-{uuid.uuid4().hex[:8]}"),
                        "name": name,
                        "description": str(payload.get("description") or "Custom skill"),
                        "content": content,
                        "enabled": bool(payload.get("enabled", True)),
                        "source": "custom",
                        "updated_at": now(),
                    }
                    existing = [item for item in CONTROL_STATE.get("skills", []) if item.get("skill_id") != skill["skill_id"]]
                    CONTROL_STATE["skills"] = existing + [skill]
                    control_plane.save_state(CONTROL_PLANE_PATH, CONTROL_STATE)
                    self.send_json({"skill": {key: skill.get(key) for key in ("skill_id", "name", "description", "enabled", "source", "updated_at")}})
                    return
            if path == "/api/chat":
                self.send_json(handle_chat(self.parse_json()))
                return
            if path == "/api/learning-output":
                self.send_json(generate_learning_output(self.parse_json()))
                return
            if path == "/api/learning-output/export":
                body, filename, content_type = learning_output_export(self.parse_json())
                self.send_download(body, filename, content_type)
                return
            if path == "/api/agents":
                self.send_json(create_agent(self.parse_json()))
                return
            if path == "/api/agents/delete":
                self.send_json(delete_agent(self.parse_json()))
                return
            if path == "/api/agents/run":
                self.send_json(run_agent(self.parse_json()))
                return
            if path == "/api/session-upload":
                self.handle_session_upload()
                return
            if path == "/api/upload":
                self.handle_session_upload()
                return
            if path == "/api/transcribe":
                self.handle_transcribe()
                return
            if path == "/api/reindex":
                self.handle_reindex()
                return
            if path == "/api/ingest-marisk":
                force = parse.parse_qs(parse.urlparse(self.path).query).get("force", ["0"])[0] == "1"
                self.send_json(ingest_marisk_manifest(force=force))
                return
            self.send_json({"error": "not found"}, 404)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:  # keep the local demo responsive with useful errors
            print(f"request error: {exc}")
            self.send_json({"error": "internal error", "detail": str(exc)}, 500)

    def handle_session_upload(self) -> None:
        fields = self.multipart()
        session_values = [content.decode("utf-8", errors="replace") for name, filename, content, _ in fields if name == "session_id" and not filename]
        session_id = session_values[0] if session_values else ""
        require_session(session_id)
        uploads = [item for item in fields if item[1]]
        if not uploads:
            raise ValueError("attach at least one file")
        created = []
        session_files = SESSION_UPLOADS.setdefault(session_id, [])
        for _, filename, content, _ in uploads:
            text = extract_text(filename, content)
            document = {
                "document_id": f"session-doc-{uuid.uuid4().hex[:8]}",
                "name": filename,
                "size": len(content),
                "text": text[:100000],
                "chunks": [{"chunk_index": index, "text": chunk} for index, chunk in enumerate(chunk_text(text))],
                "session_only": True,
                "created_at": now(),
            }
            session_files.append(document)
            created.append({"document_id": document["document_id"], "name": filename, "size": len(content), "chunks": len(document["chunks"]), "session_only": True})
        self.send_json({"uploaded": created, "training": False, "indexed": False, "scope": "session"})


    def handle_reindex(self) -> None:
        if not OPENAI_API_KEY:
            self.send_json({"reindexed": 0, "semantic_ready": False, "message": "Set OPENAI_API_KEY before reindexing for semantic embeddings."})
            return
        results = []
        with STORE_LOCK:
            for document in STORE.get("documents", []):
                document["index"] = index_document(document)
                results.append({"document_id": document["document_id"], **document["index"]})
            save_store()
        self.send_json({"reindexed": len(results), "documents": results})

    def handle_transcribe(self) -> None:
        uploads = [item for item in self.multipart() if item[1]]
        if not uploads:
            raise ValueError("attach an audio file")
        _, filename, content, _ = uploads[0]
        transcript = transcribe_audio(filename, content)
        if transcript is None:
            self.send_json({"transcript": "", "configured": False, "message": "Audio upload received. Set OPENAI_API_KEY for server transcription, or use browser speech recognition."})
            return
        self.send_json({"transcript": transcript, "configured": True})


if __name__ == "__main__":
    if "--ingest-marisk" in sys.argv:
        result = ingest_marisk_manifest(force="--force" in sys.argv)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    print(f"Knowledge Transfer Lab running at http://{HOST}:{PORT}")
    print(f"LLM mode: {f'OpenAI-compatible · {OPENAI_MODEL} via {OPENAI_BASE_URL}' if OPENAI_API_KEY else 'deterministic demo'}")
    print(f"MaRisk corpus: {MARISK_DIR}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
