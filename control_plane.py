from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


AGENTS = [
    {
        "agent_id": "supervisor",
        "name": "Supervisor",
        "role": "Orchestrates the end-to-end knowledge-transfer workflow and routes work to the specialists.",
        "kind": "orchestrator",
        "capabilities": ["route tasks", "track state", "surface blockers"],
    },
    {
        "agent_id": "interviewer",
        "name": "Expert Interviewer",
        "role": "Asks adaptive follow-up questions to capture tacit expert knowledge.",
        "kind": "specialist",
        "capabilities": ["probe gaps", "ask for exceptions", "check validity", "adapt to persona"],
    },
    {
        "agent_id": "judge",
        "name": "Interview Judge",
        "role": "Extracts reviewable knowledge units and checks evidence, validity, and contradictions.",
        "kind": "specialist",
        "capabilities": ["extract units", "compare sources", "find contradictions", "select next move"],
    },
    {
        "agent_id": "coverage",
        "name": "Coverage Analyst",
        "role": "Checks whether a learning goal is sufficiently covered for a target learner.",
        "kind": "specialist",
        "capabilities": ["build checklist", "find gaps", "assess readiness", "flag risks"],
    },
    {
        "agent_id": "extractor",
        "name": "Knowledge Extractor",
        "role": "Turns approved interview evidence into structured knowledge units.",
        "kind": "specialist",
        "capabilities": ["extract claims", "preserve quotes", "tag slots", "track provenance"],
    },
    {
        "agent_id": "retriever",
        "name": "Knowledge Retriever",
        "role": "Finds relevant approved and versioned source passages for a question.",
        "kind": "specialist",
        "capabilities": ["retrieve chunks", "filter validity", "cite sources", "label temporary context"],
    },
]

NAV = [
    {"id": "chat", "label": "Chat with Helia", "icon": "◌", "roles": ["expert", "learner"]},
    {"id": "interview", "label": "Expert interview", "icon": "◎", "roles": ["expert"]},
    {"id": "history", "label": "Chat history", "icon": "◷", "roles": ["expert", "learner"]},
    {"id": "trace", "label": "Trace & evidence", "icon": "⌁", "roles": ["expert"]},
    {"id": "studio", "label": "Learning studio", "icon": "✧", "roles": ["expert", "learner"]},
    {"id": "people", "label": "People & personas", "icon": "♙", "roles": ["expert"]},
    {"id": "agents", "label": "Agent control", "icon": "◇", "roles": ["expert"]},
    {"id": "session", "label": "Session & access", "icon": "◉", "roles": ["expert", "learner"]},
]



def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def default_skills(skills_dir: Path) -> list[dict[str, Any]]:
    definitions = [
        ("knowledge-interviewer-skill.md", "Expert interviewer", "Adaptive probing for departing MaRisk experts."),
        ("interview-judge-skill.md", "Interview judge", "Evidence-aware extraction, gap finding, and next-move selection."),
        ("interview-coverage-skill.md", "Coverage analyst", "Learning-goal coverage and readiness assessment."),
        ("expert-personas-risikoinventur.md", "Expert personas", "Synthetic Helaba risk personas and interview context."),
        ("helaba-knowledge-transfer-architecture.md", "Helaba architecture", "Metadata-aware ingestion, RAG, agents, skills, and innovative learning outputs."),
    ]
    skills = []
    for filename, name, description in definitions:
        path = skills_dir / filename
        content = path.read_text(encoding="utf-8") if path.exists() else ""
        skills.append({
            "skill_id": filename.removesuffix(".md"),
            "name": name,
            "description": description,
            "content": content,
            "enabled": bool(content),
            "source": "bundled",
            "updated_at": now(),
        })
    return skills


def load_state(path: Path, skills_dir: Path) -> dict[str, Any]:
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            state = {}
    else:
        state = {}
    bundled = default_skills(skills_dir)
    existing_ids = {skill.get("skill_id") for skill in state.get("skills", [])}
    state.setdefault("skills", [])
    state["skills"].extend(skill for skill in bundled if skill["skill_id"] not in existing_ids)
    state.setdefault("agents", [])
    return state


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def public_skills(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {key: skill.get(key) for key in ("skill_id", "name", "description", "enabled", "source", "updated_at")}
        for skill in state.get("skills", [])
    ]


def control_plane(state: dict[str, Any], persona: dict[str, Any]) -> dict[str, Any]:
    role = "expert" if persona.get("is_expert") else "learner"
    nav = [item for item in NAV if role in item["roles"]]
    return {
        "nav": nav,
        "pages": [item["id"] for item in nav],
        "current_persona": persona,
        "skills": public_skills(state),
    }
