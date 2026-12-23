# Helia — Knowledge Transfer Lab

> Built in two days at **FUTURY Build Days #4** (Frankfurt, November 2026) for the **LBS Hessen-Thüringen / Helaba "Knowledge Transfer"** challenge.

Helia captures what experienced banking experts know before they leave, checks it against the regulation (MaRisk), and turns it into training that colleagues can use straight away: chat answers, slide decks, podcasts, quizzes, scenarios, and games.

## Screenshots

**Expert interview:** the interviewer asks follow-ups while the judge, extractor and coverage panels update.

![Expert interview with judge, extractor and coverage panels](docs/screenshots/expert-interview.jpg)

| Learning studio: request a deck | Learning studio: generated slides with sources |
|---|---|
| ![Requesting a slide deck in the learning studio](docs/screenshots/learning-studio-request.jpg) | ![Generated slide with expert citations and speaker notes](docs/screenshots/learning-studio-slides.jpg) |

## The problem

LBS and Helaba run on expert knowledge: tariffs and contract generations, legal and supervisory rules, funding programmes, and years of special cases. Much of it is scattered across manuals, circulars, PDFs, and e-mails, and a large part exists only in people's heads. When experts retire, it leaves with them. Classic training takes weeks to produce and is often outdated by the time it ships.

**Challenge question:** *How might we turn expert knowledge into ready-to-use training, automatically?*

The jury asked for an AI that interviews an expert, asks targeted follow-ups until the knowledge is complete, keeps historical and currently valid rules apart, and produces slides, a speaker script, and a quiz, while staying transparent, secure, and explainable.

## Features

| Area | What it does |
| --- | --- |
| **Expert interview** | An AI interviewer greets the expert and waits until they say "let's start". It then asks one focused, conversational question at a time, picks the next gap to probe, and runs a judge on every answer that extracts quote-backed knowledge units, compares them with MaRisk passages, and flags contradictions or outdated statements. A coverage panel shows which areas are still open. |
| **Chat with Helia** | Colleagues ask questions in plain language. Helia answers from the captured expert knowledge and the approved MaRisk corpus, cites its sources, says when the sources don't cover something, and replies in the language of the question. Files attached with **+** are used only for that session and never enter company knowledge. |
| **Learning studio** | Pick a format and describe what it should cover. Each format produces its own output (see below). |
| **Agent control** | Experts create their own agents for a specific process: a name, a short description, and "I want an agent for …". The LLM writes the agent's role, capabilities, and instructions; the agent then answers in a chat panel, grounded in the interviews and MaRisk. |
| **Time validity** | Every MaRisk document carries version, effective dates, and current/historical status from `marisk/marisk-manifest.v2.json`; retrieval filters by effective date, so superseded circulars are not presented as current. |
| **People & personas** | Five synthetic risk experts (Sabine, Thomas, Aylin, Markus, Julia) and two learner personas to demo the flows. New people can be added. |
| **Trace & history** | Each session's messages, interview state, and extracted claims can be reviewed. |

### Learning studio outputs

| Format | Output |
| --- | --- |
| Slides + notes | A slide viewer in the page (previous/next, arrow keys, full screen, speaker notes). **Download PowerPoint** builds a real `.pptx` with the notes in PowerPoint's notes pane. |
| Podcast / Audio lesson | A narrated recording with a player in the page. Podcasts use two voices (host and expert); German scripts get German voices. `.m4a` on macOS, `.mp3` on Linux. |
| Quiz / Branching scenario / Knowledge game | Playable in the page: answers with feedback and sources, decisions with consequences, rounds with hints and points. Printable PDF on request. |
| Text lesson / Adaptive path | Shown in the page, **Download PDF** on request. |
| Video storyboard | Not available yet; it needs a stronger model. |

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (static/)"]
        UI["Single-page app<br/>chat · interview · studio · agents"]
    end
    subgraph Server["Python server (server.py, standard library only)"]
        API["HTTP API + persona sessions"]
        RAG["Retrieval<br/>keyword or embeddings<br/>+ effective-date filter"]
        INT["Interviewer + judge + coverage<br/>(skills/*.md as system prompts)"]
        STUDIO["Learning studio + custom agents"]
        EXP["Exporters<br/>pptx_export · pdf_export · audio_export"]
    end
    subgraph Storage["data/ (local, not in git)"]
        STORE["store.json<br/>documents, interviews, claims"]
        VEC["vectors.sqlite3<br/>chunks + optional embeddings"]
        CP["control_plane.json<br/>skills, people, agents"]
    end
    CORPUS["marisk/<br/>PDFs + version manifest"]
    LLM["OpenAI-compatible LLM API"]

    UI <--> API
    API --> INT & STUDIO & RAG
    INT --> RAG
    STUDIO --> RAG
    STUDIO --> EXP
    INT & STUDIO --> LLM
    RAG --> VEC
    API --> STORE & CP
    CORPUS -- "--ingest-marisk" --> STORE & VEC
```

**How a request flows**

1. **Ingest.** `python3 server.py --ingest-marisk` reads the bundled MaRisk PDFs listed in the manifest, keeps their version, effective dates, and status, splits them into overlapping chunks, and stores them in SQLite (with embeddings if an embedding model is configured).
2. **Capture.** In an interview, the interviewer skill (`skills/knowledge-interviewer-skill.md`) receives the recent conversation and interview state and writes the next question; the judge skill (`skills/interview-judge-skill.md`) turns the answer into reviewable knowledge units with document checks.
3. **Ground.** For chat, the studio, and agents, the server combines the experts' captured answers with the best-matching, currently valid MaRisk chunks and sends both to the model with strict rules: cite sources, never invent regulatory facts, say when evidence is missing.
4. **Deliver.** The model returns Markdown or structured JSON (for playable formats, validated before use). The browser renders it; exporters build PowerPoint, PDF, or audio on request.

**Design choices**

- **No dependencies.** The server, the vector store (SQLite), and all three exporters use the Python standard library only. PowerPoint and PDF files are written by hand from Office Open XML and PDF primitives.
- **Model-agnostic.** Any OpenAI-compatible endpoint works (`OPENAI_BASE_URL`). Without a key, chat and interviews fall back to deterministic demo logic.
- **Skills as files.** Interviewer, judge, coverage, and persona behaviour live in Markdown skills in `skills/` that domain experts can read and edit.
- **Separation of knowledge.** Session attachments are temporary; the approved corpus and captured expert knowledge are kept apart and cited separately.

### Repository layout

```text
server.py             HTTP server, retrieval, interview pipeline, studio, agents
control_plane.py      navigation, built-in agents, skills persistence
pptx_export.py        dependency-free PowerPoint writer
pdf_export.py         dependency-free PDF writer
audio_export.py       text-to-speech (macOS say / espeak-ng) and encoding
static/               single-page frontend (HTML, CSS, JS)
skills/               interviewer, judge, coverage, persona, and architecture skills
marisk/               public MaRisk / BAIT / KWG / DORA texts + version manifest
judge-skill.md        original judge skill supplied for the challenge
.env.example          configuration template
```

## Getting started

**Requirements:** Python 3.10+. For reading the bundled PDFs, `pdftotext` (poppler) or `pip install pypdf`. For audio on Linux, `espeak-ng` and `ffmpeg` (macOS uses its built-in voices).

```bash
git clone <this repository>
cd <repository folder>
cp .env.example .env          # then add your API key and model
python3 server.py --ingest-marisk
python3 server.py
```

Open <http://127.0.0.1:8787>, pick a persona, and start. Expert personas see the interview and admin pages; learner personas see chat, history, studio, and session pages.

### Configuration (`.env`)

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Key for the LLM provider. Without it the app runs in demo mode; the studio and agents need it. |
| `OPENAI_BASE_URL` | Any OpenAI-compatible endpoint, including the `/v1` suffix. |
| `OPENAI_MODEL` | Chat model used for everything. |
| `EMBEDDING_MODEL` | Embedding model for semantic retrieval; leave empty to use keyword retrieval. |
| `HOST`, `PORT` | Where the server listens (default `127.0.0.1:8787`). |
| `INGEST_FAMILIES` | Which manifest families to ingest, e.g. `MaRisk,KWG,DORA,BAIT,AM` (default `MaRisk`). |

Variables exported in the shell take precedence over `.env`. The key is used only by the server and never sent to the browser.

## API overview

| Endpoint | Purpose |
| --- | --- |
| `GET /api/personas`, `POST /api/login` | Persona directory and session login |
| `POST /api/chat` | Chat with Helia (`mode: learner`) or the expert interview (`mode: interview`) |
| `POST /api/learning-output` | Create studio material for an `output_type` and a request |
| `POST /api/learning-output/export` | Build the PowerPoint, PDF, or audio file for a result |
| `GET /api/agents`, `POST /api/agents`, `/api/agents/run`, `/api/agents/delete` | List, create, use, and delete agents |
| `GET/POST /api/skills`, `GET/POST /api/people` | Skills library and people directory |
| `GET /api/history`, `GET /api/trace` | Session messages and interview trace |
| `POST /api/session-upload` | Session-only attachments |
| `POST /api/ingest-marisk`, `POST /api/reindex` | Corpus ingestion and re-embedding |
| `GET /api/health` | Model and retrieval status |

## Security and data

- No secrets are in this repository. API keys live only in a local `.env`, which is git-ignored, as is `data/` (sessions, interview transcripts, and the local index).
- The persona login is a prototype stand-in. Production would use Helaba SSO/OIDC, directory-backed roles, and source-level permissions.
- Whatever LLM endpoint you configure receives the questions and retrieved passages. Use an approved provider for real internal content.
- All personas, careers, and interview content are synthetic. The `marisk/` folder contains publicly available regulatory texts (BaFin circulars, KWG, EU DORA).

## Limitations and next steps

- Generated material is not reviewed by a human before it is shown; a review step would be required before publishing company training.
- Retrieval is keyword-based unless an embedding model is configured; production would use pgvector or a similar store with hybrid search.
- Voices are system text-to-speech; slides are clean text slides without images or branding; video is not implemented.
- Interview turns call the model twice (interviewer and judge) and can take tens of seconds; returning the question first and judging in the background is the obvious next optimisation.
- Next: SCORM export, translation at the push of a button, adaptive learning paths with unlock thresholds, and an evaluation set for the judge.
