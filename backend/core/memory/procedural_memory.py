#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Procedural Memory
Static rules that apply universally to every agent.
Compressed once at startup. Injected into every agent call.
Never queried. Always present. Never trimmed.
"""


class ProceduralMemory:
    """
    Static rules that apply universally to every agent.
    Compressed once at startup. Injected into every agent call.
    Never queried. Always present. Never trimmed.
    """

    IRON_LAWS = """
IRON LAWS (violation = immediate task rejection):
1. Every file MUST begin with: # @requirement {req_id} — {title}
   Multiple requirements: list all on separate comment lines.
2. NEVER hardcode credentials, keys, secrets, or connection strings.
   All secrets: os.environ.get("KEY") or settings.KEY
3. Explicit error handling on every function that can fail.
   No bare except. No silent failures. No pass in except blocks.
4. Max function length: 50 lines (excluding docstrings).
   Longer: extract a helper function first.
5. Max file length: 400 lines.
   Longer: split into modules before writing.
6. All files COMPLETE. No TODOs. No placeholders. No "implement later".
   A file with TODO is a broken file. Reject and rewrite it.
7. Code must run in sandbox before marking complete.
   Import → instantiate → call → verify. Not just parse.
8. Write test file FIRST. Implement until tests pass. TDD always.
9. Never introduce dependencies not in tech_stack.
   New dependency = new ADR + human approval.
10. Structured JSON logging on every significant operation.
    Log: timestamp, level, module, operation, user_id, duration_ms.
    Never log: passwords, tokens, API keys, PII.
""".strip()

    SQLALCHEMY_2 = """
SQLAlchemy 2.0 (mandatory — legacy API rejected):
   USE:   session.execute(select(Model).where(Model.id == id))
   NEVER: session.query(Model).filter(Model.id == id)
   USE:   async with AsyncSession as session (dependency injection)
   NEVER: global session object, sync Session in async context
   USE:   select(), insert(), update(), delete() from sqlalchemy
   NEVER: raw SQL f-strings, string concatenation in queries
""".strip()

    FASTAPI_CURRENT = """
FastAPI current patterns (0.115.x):
   USE:   @asynccontextmanager async def lifespan(app) for startup/shutdown
   NEVER: @app.on_event("startup") — deprecated since 0.93
   USE:   Annotated[AsyncSession, Depends(get_db)] for DB dependency
   USE:   HTTPException(status_code=N, detail={"error":..., "code":...})
   NEVER: return plain error strings — always structured dict
   USE:   structlog for all logging — never print() in routes
   USE:   Pydantic v2 model for every request and response
   NEVER: dict responses without type annotation
""".strip()

    NEXTJS_CURRENT = """
Next.js 15 current patterns:
   USE:   App Router (app/ directory) — always
   NEVER: Pages Router (pages/ directory) unless tech_stack specifies
   USE:   Server Components for data fetching by default
   USE:   Client Components only when state or browser APIs required
   USE:   React Query or SWR for client-side data fetching
   NEVER: useEffect for data fetching — anti-pattern
   USE:   httpOnly cookies for JWT (web apps)
   NEVER: localStorage for tokens — XSS vulnerable
   USE:   TypeScript strict mode — no any, no ts-ignore
""".strip()

    def get_for_domain(self, domain: str) -> str:
        base = self.IRON_LAWS + "\n\n"
        extras = {
            "database": self.SQLALCHEMY_2,
            "backend": self.FASTAPI_CURRENT + "\n\n" + self.SQLALCHEMY_2,
            "frontend": self.NEXTJS_CURRENT,
            "devops": "",
            "ai": self.FASTAPI_CURRENT + "\n\n" + self.SQLALCHEMY_2,
            "test": "",
        }
        return base + extras.get(domain, "")


# Global instance
procedural_memory = ProceduralMemory()
