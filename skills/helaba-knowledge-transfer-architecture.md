---
name: helaba-knowledge-transfer-architecture
description: Implements the agreed Helaba knowledge-transfer architecture: multimodal and metadata-aware ingestion, versioned RAG retrieval with citations, role-aware agent orchestration, and innovative learning outputs beyond text.
version: 0.1 (draft, FUTURY Build Days #4, LBS / Helaba challenge)
owner: platform workstream
---

# Helaba Knowledge-Transfer Architecture

## Purpose

Turn approved company documents and expert conversations into reusable, reviewable knowledge and learning experiences for future employees.

The system has three product outcomes:

1. Capture experience before it is lost.
2. Convert reviewed knowledge into learner-appropriate formats.
3. Make approved knowledge searchable for day-to-day work.

## Agreed architecture

### Part 1 — Ingestion and knowledge memory

Inputs:

- Expert conversations: typed answers, audio answers, transcripts, and conversation metadata.
- Approved company documents: PDFs, PowerPoints, slides, manuals, circulars, presentations, emails, and repository exports.
- Metadata: source ID, owner, permissions, entity, topic, version, effective-from, effective-until, language, and current/historical status.

Pipeline:

1. Check source authorization before processing.
2. Preserve the original file or transcript reference.
3. Extract text with page/slide/section boundaries.
4. OCR scanned pages when text extraction is empty or incomplete.
5. Normalize text without losing the original evidence.
6. Chunk by document structure first; use overlap only within a section.
7. Create embeddings for each chunk.
8. Store chunks, embeddings, and metadata in PostgreSQL with pgvector for the target deployment. SQLite is acceptable for the local prototype only.
9. Keep source/version/effective-date metadata attached to every chunk.
10. Record an ingestion manifest, extractor version, embedding model, and processing timestamp.

Never flatten different regulatory versions into one undated text pool. Historical knowledge remains searchable for historical or legacy cases but must not silently answer a current question.

### Part 2 — Retrieval-augmented generation

The retrieval path is:

```text
User request
→ classify intent and effective date
→ build retrieval query
→ retrieve approved chunks using semantic + keyword search
→ filter by permissions, entity, topic, and validity period
→ rerank and select top-k evidence
→ attach citations and source metadata
→ call the role-specific system prompt
→ validate the structured result
```

The system prompt defines:

- The agent role.
- The user's access and learner persona.
- What the agent must do.
- What sources it may use.
- What it must ignore.
- How to handle uncertainty and contradictions.
- The required output schema.

The answer must distinguish:

- Current approved requirement.
- Historical requirement.
- Internal procedure.
- Expert account or practice.
- Unverified or conflicting claim.
- Temporary session attachment.

If evidence is missing or contradictory, the agent must say so and route the item to review. It must not fabricate a citation or silently prefer the newest text.

### Part 3 — Agent, skills, tools, and memory

The Supervisor coordinates specialist agents:

- **Retriever:** finds approved, versioned evidence and citations.
- **Interviewer:** asks the next expert question based on gaps and persona expertise.
- **Judge:** extracts quote-backed units and checks evidence, validity, and contradictions.
- **Extractor:** writes structured knowledge units and provenance.
- **Coverage analyst:** checks a learner goal against a checklist and reports blockers.
- **Reviewer:** queues human approvals and records decisions.
- **Learning designer:** turns approved units into learner objectives, scenarios, and activities.
- **Media/storyboard agent:** prepares scripts and scene plans for audio/video output.
- **Practice/game agent:** creates safe quizzes, branching scenarios, flashcards, and simulations.
- **Supervisor:** routes tasks, tracks state, blocks unsafe publication, and summarizes progress.

Skills are versioned instruction sets, not hidden model memory. A skill can be enabled for an agent and should declare:

- Name and purpose.
- Input contract.
- Output contract.
- Allowed tools.
- Evidence requirements.
- Human approval boundary.
- Version and owner.

Tools should be explicit and auditable: retrieve evidence, inspect source metadata, create a storyboard, render an audio script, render a slide outline, generate quiz JSON, and submit a review request.

Memory is separated into:

- Approved company knowledge.
- Interview working state.
- Session-only attachments.
- Agent task state.
- Human review and audit history.

Session-only attachments never become approved knowledge or training data without an explicit ingestion and review action.

## Gap checks to enforce

The hand-drawn architecture is directionally correct but needs these controls:

1. Source permissions and data-protection checks before ingestion.
2. Page/slide/paragraph provenance, not only a vector.
3. Current/historical validity and effective-date filtering.
4. Entity and persona-aware access control.
5. OCR and extraction quality checks.
6. Hybrid retrieval and reranking, not embeddings alone.
7. Citation validation against the retrieved source.
8. Human approval before training publication.
9. Staleness propagation when a source changes.
10. Evaluation cases for contradiction, legacy rules, missing evidence, and wrong persona direction.
11. Output safety checks for media and games; generated content must remain grounded in approved units.
12. Audit records for model, skill, source chunks, output, reviewer, and approval decision.

## Innovative learning outputs

The learning designer may propose more than text, but every output must link back to approved knowledge units.

Supported output intents:

- `text_lesson`: concise explanation with citations.
- `slides`: slide outline and speaker notes.
- `audio_lesson`: narration script, chapter markers, and pronunciation notes.
- `podcast`: host/guest dialogue script with source references.
- `video_storyboard`: scenes, narration, visual direction, captions, and citations.
- `microlearning`: short cards or daily learning steps.
- `quiz`: questions, options, answers, explanations, difficulty, and source units.
- `branching_scenario`: choices, consequences, feedback, and escalation paths.
- `case_simulation`: realistic role-play with hidden conditions and an evaluation rubric.
- `flashcards`: prompt/answer cards with validity labels.
- `knowledge_game`: safe challenge rules, rounds, scoring, hints, and debrief; never gamify a person's performance or confidence.
- `adaptive_path`: ordered learning blocks with prerequisite and pass threshold.

The base system may initially generate structured JSON, scripts, and storyboards. Rendering audio, video, slides, or games is a separate tool step and must not be claimed as complete until the artifact is actually produced and checked.

## Output contract

Every generated learning artifact should include:

```json
{
  "artifact_type": "video_storyboard",
  "audience": "beginner risk analyst",
  "learning_goal": "string",
  "knowledge_unit_ids": ["KU-1"],
  "source_refs": ["MaRisk-06-2026 AT 2.2 p. 12"],
  "validity": "current|historical|mixed|unknown",
  "content": {},
  "warnings": [],
  "review_status": "draft|needs_review|approved"
}
```

No artifact is publishable when a critical source conflict, missing validity date, unsupported claim, or unresolved permission issue remains.

## Supervisor stop conditions

The Supervisor must stop and request review when:

- No approved evidence supports a regulatory claim.
- Current and historical versions cannot be separated.
- A source is restricted or unauthorized.
- The expert and source disagree on a current action.
- The learner persona is not known well enough to choose the right direction.
- An output would teach an unreviewed claim.
- A media/game artifact cannot show its knowledge-unit lineage.
