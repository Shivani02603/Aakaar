# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Is

**Aakaar** is an autonomous SDLC platform that transforms Business Requirements Documents (BRDs) into fully functional, tested, and deployed web applications. It uses a 13-agent pipeline with 3 human approval gates.

## Development Commands

### Frontend (Next.js)
```bash
npm run dev       # Start frontend dev server (port 3000)
npm run build     # Production build
npm run start     # Start production server
npm run lint      # ESLint
```

### Backend (FastAPI)
```bash
# Start backend API server
uvicorn backend.api.main:app --reload --port 8003

# Run tests
pytest
pytest tests/test_specific.py   # Single test file
pytest -k "test_name"           # Single test by name
```

### Environment
Copy `.env` and configure credentials before running. The backend binds to port 8003; the frontend API client in [lib/api.tsx](lib/api.tsx) points to `http://localhost:8003/api`.

## Architecture Overview

### Three-Layer Pipeline

**Layer 1 — Intelligence (Agents 1–6):** Parses BRD, extracts requirements, defines scope, generates SOW PDF, identifies tech stack, runs parallel web research (5 tracks), creates HLD/LLD/ADRs, and produces a work breakdown structure.

**Layer 2 — Execution (Agents 7–12):** Receives human-approved plans from Layer 1. Generates DB schema, backend API, frontend React components, DevOps (Terraform + CI/CD), runs 7-point adversarial critique, then pushes to GitHub with an audit trail PDF.

**Layer 3 — Learning (Agent 13):** Runs asynchronously post-delivery to extract verified patterns into the pattern library with confidence scores.

### Human Gates
- **Gate 1** — SOW review: user approves/edits/rejects the Statement of Work before architecture begins
- **Gate 2** — Architecture review: user approves/modifies the HLD, LLD, ADRs, and tech stack before code generation begins
- **Gate 3** — Delivery review: user approves the complete generated application before GitHub push

### Frontend Page Flow
```
index.tsx (upload) → review.tsx (Gate 1) → architecture.tsx (Gate 2) → build.tsx (live SSE) → report.tsx (download)
```

Pages are large (10k–27k lines) and self-contained with inline styles. All backend communication goes through [lib/api.tsx](lib/api.tsx).

### Key Backend Files
| File | Role |
|------|------|
| [backend/api/main.py](backend/api/main.py) | FastAPI app, all routes |
| [backend/core/orchestrator.py](backend/core/orchestrator.py) | Pipeline state machine, agent sequencing |
| [router/llm_router.py](router/llm_router.py) | LiteLLM provider routing with cost tracking |
| [backend/core/secrets_vault.py](backend/core/secrets_vault.py) | Injects APP_* credentials into generated apps |
| [backend/core/sandbox.py](backend/core/sandbox.py) | Code execution via E2B (cloud), Docker, or local |

### Memory System (backend/core/memory/)
Four memory types: working (current task), episodic (event log with pgvector), semantic (research/patterns with pgvector), procedural (static "iron laws" always injected). A token budget manager fills context as a knapsack.

### LLM Model Tiers
Defined in `.env` and enforced by `llm_router.py`:
- `INTELLIGENCE_MODEL` — analysis and planning agents
- `EXECUTION_MODEL` — code generation agents
- `CRITIC_MODEL` — adversarial review agent
- `CHEAP_MODEL` — lightweight tasks (stack ID, etc.)
- `LEGAL_MODEL` — compliance review

Primary provider is Anthropic (Claude Sonnet); fallbacks via LiteLLM to Gemini, Groq, GPT-4.

### Database
PostgreSQL with pgvector extension. SQLAlchemy models in [backend/api/database.py](backend/api/database.py). Pipeline state stored in [backend/api/pipeline.py](backend/api/pipeline.py). Agentic checkpointing via LangGraph Postgres checkpointer.

### Code Execution Sandbox
E2B cloud sandbox is the default. `backend/core/sandbox.py` also supports Docker and local subprocess for development.

## .env Structure
Two sections:
1. **Aakaar operational credentials** — LLM provider keys, GitHub token, E2B key, PostgreSQL URL, model tier assignments
2. **Secrets Vault (APP_* prefix)** — credentials injected into generated applications (DB, auth, storage, etc.)

## Scope Limitations
The system explicitly refuses to generate: blockchain smart contracts, embedded firmware, safety-critical medical/industrial systems, and mobile app store deployments.

## Master Specification
[AAKAAR_ULTIMATE_FINAL_PROMPT.md](AAKAAR_ULTIMATE_FINAL_PROMPT.md) (2,495 lines) is the authoritative specification for the entire system — agent responsibilities, memory architecture, gate behavior, .env variables, and quality targets. Consult it when making changes to agent logic or pipeline orchestration.
