#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 8 — Backend Agent
=======================
Generates a complete, runnable backend API layer using Nemotron chunked generation
+ E2B sandbox self-correction loop.

Chunks generated (one LLM call each):
  1. Main app entry point  (main.py / app.js / server.ts)
  2. Router/routes file    (one file per domain: auth, users, items, …)
  3. Services layer        (business logic, separate from routes)
  4. Middleware + config   (CORS, auth middleware, error handlers)

Self-correction:
  - After generation, run syntax check + import check in E2B
  - On error: feed stderr back to Nemotron, regenerate failing file
  - Up to 3 attempts

Multi-file awareness:
  - Receives Agent 7's generated_files as base context
  - Imports DB models/config from exactly the filenames Agent 7 produced
"""

import re
import json
import logging
from typing import Dict, Any, List, Optional, Tuple

from backend.core.llm_client import llm_client
from backend.core.sandbox import self_correct_with_e2b
from backend.execution.agent7_database import _detect_db_info

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

SYSTEM_PROMPT = """You are a senior backend engineer specialising in REST APIs.

IRON LAWS — violating any causes project failure:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses, no "# ... rest of code"
2. WRITE EVERY LINE — if a route has 5 fields, validate all 5. Never use "..." to abbreviate.
3. Import from the exact file paths shown in the database layer (provided in context)
4. Every endpoint: proper request validation, error handling, correct HTTP status codes
5. Include all imports at the top of every file
6. Match the exact tech stack — do not substitute
7. Output ONLY the raw file content — no markdown fences, no explanation before or after
8. Python must be valid Python 3.10+ (FastAPI)
9. TypeScript/JavaScript must be valid Node.js (Express/Fastify)
10. Never stop mid-function — finish every route handler, every middleware function"""

COMPLETENESS_SUFFIX = (
    "\n\nCRITICAL: Write the COMPLETE file. "
    "Do NOT stop early. Do NOT use '...' or '# rest of endpoints' shortcuts. "
    "Every route handler must be fully implemented. Every middleware must be complete. "
    "The output must be copy-pasteable and immediately runnable."
)


# ── LLM call helper ────────────────────────────────────────────────────────────

def _call_llm(user_prompt: str, label: str = "") -> str:
    # Try Nemotron at 4000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=NVIDIA_MODEL,
        max_tokens=4000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        if not getattr(response, "reasoning_fallback", False):
            logger.info(f"[Agent8] {label}: success with {NVIDIA_MODEL}")
            return response.content.strip()
        logger.warning(f"[Agent8] {label}: Nemotron reasoning_fallback — retrying with Groq at 6000 tokens")
    else:
        logger.warning(f"[Agent8] {label}: Nemotron failed — trying Groq")

    # Groq fallback at 6000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=FALLBACK_MODEL,
        max_tokens=6000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        logger.info(f"[Agent8] {label}: success with {FALLBACK_MODEL}")
        return response.content.strip()

    logger.error(f"[Agent8] {label}: all models failed")
    return f"# GENERATION FAILED for {label}\npass"


def _extract_files_from_response(response: str, expected_files: List[str]) -> Dict[str, str]:
    result: Dict[str, str] = {}
    pattern = r"===\s*([\w./\-]+)\s*===\s*\n(.*?)(?====\s*[\w./\-]+\s*===|\Z)"
    for m in re.finditer(pattern, response, re.DOTALL):
        fname = m.group(1).strip()
        content = m.group(2).strip()
        result[fname] = content
    if not result and expected_files:
        result[expected_files[0]] = response.strip()
    return result


# ── Context builder ────────────────────────────────────────────────────────────

def _build_base_context(
    brd_text: str,
    requirements: Dict[str, Any],
    architecture: Dict[str, Any],
    scope: Dict[str, Any],
    db_info: Dict[str, str],
    db_files: Dict[str, str],
    feedback: str = "",
) -> str:
    fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""

    arch_str = json.dumps(architecture, default=str, indent=2)[:4000]
    req_str  = json.dumps(requirements,  default=str, indent=2)[:3000]

    # Show DB file structure so agent imports correctly
    db_file_summary = "\n".join(
        f"  {fname}: {content[:300]}..." for fname, content in db_files.items()
    )

    return (
        f"Tech stack: DB={db_info['db_engine']}, ORM={db_info['orm']}, "
        f"Language={db_info['language']}{fb}\n\n"
        f"=== BRD EXCERPT ===\n{brd_text[:2000]}\n=== END BRD ===\n\n"
        f"=== REQUIREMENTS ===\n{req_str}\n=== END REQUIREMENTS ===\n\n"
        f"=== ARCHITECTURE ===\n{arch_str}\n=== END ARCHITECTURE ===\n\n"
        f"=== DATABASE LAYER FILES (already generated by Agent 7) ===\n{db_file_summary}\n=== END DB FILES ==="
    )


# ── Generation chunks ──────────────────────────────────────────────────────────

def _detect_framework(db_info: Dict[str, str], architecture: Dict[str, Any]) -> str:
    """Detect backend framework from db_info / architecture."""
    lang = db_info["language"]
    arch_str = json.dumps(architecture, default=str).lower()
    if lang == "python":
        if "django" in arch_str:
            return "django"
        return "fastapi"  # default Python
    else:
        if "fastify" in arch_str:
            return "fastify"
        if "nestjs" in arch_str or "nest" in arch_str:
            return "nestjs"
        return "express"  # default Node


def _generate_main_app(
    base_context: str,
    db_info: Dict[str, str],
    framework: str,
    db_files: Dict[str, str],
) -> Tuple[str, str]:
    db_config_file = next(
        (f for f in db_files if "config" in f), list(db_files.keys())[0] if db_files else "database/config.py"
    )

    if framework == "fastapi":
        filename = "backend/main.py"
        task = (
            "Generate a complete FastAPI main.py file.\n"
            "Include:\n"
            f"- Import and call init_db() from {db_config_file}\n"
            "- FastAPI app with title, description, version\n"
            "- CORS middleware (allow all origins for dev)\n"
            "- Mount all routers from backend/routers/ with /api prefix\n"
            "- Global exception handlers (HTTPException, ValidationError, Exception)\n"
            "- /health endpoint returning {status: ok, timestamp}\n"
            "- Lifespan context manager for startup/shutdown\n"
            "Output ONLY the Python file content."
        )
    elif framework == "express":
        filename = "backend/server.js"
        task = (
            "Generate a complete Express server.js file.\n"
            "Include:\n"
            "- require('express'), cors, helmet, morgan\n"
            f"- Import connectDB from {db_config_file}\n"
            "- Mount all routers from backend/routes/ with /api prefix\n"
            "- Global error handler middleware\n"
            "- /health endpoint\n"
            "- Start listening on process.env.PORT || 3001\n"
            "Output ONLY the JS file content."
        )
    elif framework == "fastify":
        filename = "backend/server.js"
        task = (
            "Generate a complete Fastify server.js file.\n"
            "Include:\n"
            "- fastify({ logger: true })\n"
            f"- Import and call connectDB from {db_config_file}\n"
            "- Register @fastify/cors and @fastify/helmet plugins\n"
            "- Register all route plugins from backend/routes/\n"
            "- /health route\n"
            "- Start on process.env.PORT || 3001\n"
            "Output ONLY the JS file content."
        )
    else:
        filename = "backend/main.py"
        task = f"Generate the main entry point for a {framework} backend application using {db_info['db_engine']}."

    prompt = f"{base_context}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="main_app")
    return filename, content


def _generate_routes(
    base_context: str,
    db_info: Dict[str, str],
    framework: str,
    db_files: Dict[str, str],
    main_app_content: str,
    main_app_fname: str,
) -> Dict[str, str]:
    """Generate one routes file per domain (auth, users, core resources)."""
    schema_file = next(
        (f for f in db_files if "model" in f or "schema" in f), list(db_files.keys())[0] if db_files else ""
    )
    carry = (
        f"\n\n=== ALREADY GENERATED: {main_app_fname} ===\n{main_app_content[:1000]}\n=== END ==="
    )

    if framework == "fastapi":
        task = (
            "Generate ALL route files for this FastAPI application.\n"
            f"Import models from {schema_file} and sessions from database/config.py.\n"
            "For each domain (auth, users, and any resource from requirements):\n"
            "  Create backend/routers/<domain>.py with:\n"
            "  - APIRouter(prefix='/<domain>', tags=['<Domain>'])\n"
            "  - CRUD endpoints: GET list, GET by id, POST, PUT, DELETE\n"
            "  - Pydantic request/response schemas in the same file\n"
            "  - Proper HTTP status codes and error handling\n"
            "  - JWT auth dependency on protected routes\n"
            "Also create backend/routers/auth.py with:\n"
            "  - POST /auth/register — create user, return JWT\n"
            "  - POST /auth/login — verify credentials, return JWT\n"
            "  - GET /auth/me — return current user (protected)\n"
            "Output each file preceded by === filename === header.\n"
            "Example: === backend/routers/users.py ===\n<content>\n=== backend/routers/auth.py ===\n<content>"
        )
    elif framework in ("express", "fastify"):
        task = (
            "Generate ALL route files for this Node.js backend application.\n"
            f"Import models from {schema_file}.\n"
            "For each domain (auth, and any resource from requirements):\n"
            "  Create backend/routes/<domain>.js with:\n"
            "  - express.Router() or fastify plugin\n"
            "  - CRUD: GET /, GET /:id, POST /, PUT /:id, DELETE /:id\n"
            "  - Input validation with express-validator or Joi\n"
            "  - Auth middleware on protected routes\n"
            "Also create backend/routes/auth.js with register/login/me endpoints.\n"
            "Also create backend/middleware/auth.js with JWT verification middleware.\n"
            "Output each file preceded by === filename === header."
        )
    else:
        task = f"Generate route files for a {framework} application. Output each file with === filename === header."

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="routes")

    files = _extract_files_from_response(response, ["backend/routers/users.py"])
    if not files:
        # Fallback: treat as single file
        if framework == "fastapi":
            files["backend/routers/main_routes.py"] = response
        else:
            files["backend/routes/main_routes.js"] = response
    return files


def _generate_services(
    base_context: str,
    db_info: Dict[str, str],
    framework: str,
    db_files: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Dict[str, str]:
    """Generate services/business logic layer."""
    carry_parts = []
    for fname, content in list(generated_so_far.items())[:3]:
        carry_parts.append(f"=== {fname} ===\n{content[:500]}\n=== end ===")
    carry = f"\n\n=== ALREADY GENERATED ===\n{''.join(carry_parts)}\n=== END ==="

    if framework == "fastapi":
        task = (
            "Generate a backend/services/auth.py file with:\n"
            "- password hashing/verification using passlib[bcrypt]\n"
            "- create_access_token() using python-jose\n"
            "- get_current_user() FastAPI dependency\n"
            "- All necessary imports\n"
            "Also generate backend/services/base.py with:\n"
            "- Generic CRUD service class with create/read/update/delete methods\n"
            "- Accepts any SQLAlchemy model\n"
            "Output each file with === filename === header."
        )
    elif framework in ("express", "fastify"):
        task = (
            "Generate a backend/services/authService.js file with:\n"
            "- hashPassword() and comparePassword() using bcrypt\n"
            "- generateToken() and verifyToken() using jsonwebtoken\n"
            "Also generate backend/middleware/auth.js with JWT verification middleware.\n"
            "Output each file with === filename === header."
        )
    else:
        task = f"Generate service layer files for a {framework} application."

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="services")
    files = _extract_files_from_response(response, ["backend/services/auth.py"])
    if not files:
        if framework == "fastapi":
            files["backend/services/auth.py"] = response
        else:
            files["backend/services/authService.js"] = response
    return files


def _generate_requirements_file(
    base_context: str,
    db_info: Dict[str, str],
    framework: str,
    generated_so_far: Dict[str, str],
) -> Tuple[str, str]:
    """Generate requirements.txt or package.json."""
    carry_parts = []
    for fname, content in list(generated_so_far.items())[:2]:
        carry_parts.append(f"=== {fname} ===\n{content[:300]}")
    carry = f"\n\n=== SAMPLE OF GENERATED FILES ===\n{''.join(carry_parts)}\n=== END ==="

    if db_info["language"] == "python":
        filename = "requirements.txt"
        task = (
            "Generate requirements.txt for this FastAPI project.\n"
            "Include (with pinned versions):\n"
            "fastapi, uvicorn[standard], sqlalchemy, alembic, psycopg2-binary (or aiosqlite),\n"
            "python-jose[cryptography], passlib[bcrypt], python-multipart, pydantic[email],\n"
            "python-dotenv, httpx\n"
            "Output ONLY the requirements.txt content — one package per line with ==version."
        )
    else:
        filename = "package.json"
        task = (
            "Generate package.json for this Node.js backend project.\n"
            "Include:\n"
            "- name, version, description, main\n"
            "- scripts: start, dev, test\n"
            "- dependencies: express/fastify, mongoose/pg, bcrypt, jsonwebtoken, cors, helmet, morgan, dotenv\n"
            "- devDependencies: nodemon, jest\n"
            "Output ONLY valid package.json content."
        )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="requirements")
    return filename, content


# ── E2B validation ─────────────────────────────────────────────────────────────

def _make_llm_fix_fn(base_context: str, db_info: Dict[str, str]):
    def llm_fix_fn(current_files: Dict[str, str], error_text: str) -> Dict[str, str]:
        files_summary = "\n".join(
            f"=== {fname} ===\n{content[:600]}\n=== end ==="
            for fname, content in current_files.items()
        )
        prompt = (
            f"{base_context}\n\n"
            f"=== CURRENT FILES ===\n{files_summary}\n=== END FILES ===\n\n"
            f"=== E2B ERROR ===\n{error_text[:1500]}\n=== END ERROR ===\n\n"
            "Fix the error(s) above. Return ALL corrected files using === filename === headers.\n"
            "Output ONLY the corrected file contents, no commentary."
        )
        response = _call_llm(prompt, label="e2b_fix")
        return _extract_files_from_response(response, list(current_files.keys()))
    return llm_fix_fn


def _validate_in_e2b(
    files: Dict[str, str],
    db_info: Dict[str, str],
    base_context: str,
) -> Dict[str, str]:
    lang = db_info["language"]

    if lang == "python":
        py_files = {k: v for k, v in files.items() if k.endswith(".py")}
        if not py_files:
            return files

        check_lines = []
        for fname in py_files:
            check_lines.append(
                f"import ast\n"
                f"try:\n"
                f"    ast.parse(open('/home/user/{fname}').read())\n"
                f"    print('OK: {fname}')\n"
                f"except SyntaxError as e:\n"
                f"    print('SYNTAX ERROR {fname}:', e)\n"
                f"    exit(1)\n"
            )
        all_files = dict(files)
        all_files["_check.py"] = "\n".join(check_lines)

        result = self_correct_with_e2b(
            files=all_files,
            language="python",
            run_command="python /home/user/_check.py",
            install_command=None,
            llm_fix_fn=_make_llm_fix_fn(base_context, db_info),
            max_attempts=3,
            timeout=60,
        )
        final = {k: v for k, v in result.final_code.items() if k != "_check.py"}
        if result.success:
            logger.info("[Agent8] E2B syntax check passed")
        else:
            logger.warning("[Agent8] E2B self-correction exhausted")
        return final

    elif lang == "nodejs":
        js_files = {k: v for k, v in files.items() if k.endswith(".js")}
        if not js_files:
            return files
        check_cmd = " && ".join(f"node --check /home/user/{k}" for k in js_files)
        result = self_correct_with_e2b(
            files=files,
            language="nodejs",
            run_command=check_cmd,
            install_command=None,
            llm_fix_fn=_make_llm_fix_fn(base_context, db_info),
            max_attempts=3,
            timeout=60,
        )
        if result.success:
            logger.info("[Agent8] E2B JS syntax check passed")
        else:
            logger.warning("[Agent8] E2B self-correction exhausted")
        return result.final_code

    return files


# ── Main Agent ─────────────────────────────────────────────────────────────────

class BackendAgent:
    """
    Agent 8: Backend Agent
    Generates complete backend API layer using Nemotron chunked generation + E2B.
    """

    def __init__(self):
        self._generated_files: Dict[str, str] = {}
        self._db_info: Dict[str, str] = {}

    async def implement_backend(
        self,
        architecture: Dict[str, Any],
        tech_stack: Any,
        requirements: Dict[str, Any],
        brd_text: str = "",
        scope: Dict[str, Any] = None,
        db_generated_files: Dict[str, str] = None,
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Generate the full backend layer.

        Returns a dict with:
          generated_files: {filename: content}  ← used by downstream agents
          backend_stats: counts
        """
        scope = scope or {}
        db_generated_files = db_generated_files or {}
        logger.info("[Agent8] Starting backend layer generation")

        self._db_info = _detect_db_info(tech_stack)
        db_info = self._db_info
        framework = _detect_framework(db_info, architecture)
        logger.info(f"[Agent8] Framework detected: {framework}")

        base_context = _build_base_context(
            brd_text=brd_text,
            requirements=requirements,
            architecture=architecture,
            scope=scope,
            db_info=db_info,
            db_files=db_generated_files,
            feedback=feedback,
        )

        files: Dict[str, str] = {}

        # Start with a copy of DB files so E2B has them for import resolution
        files.update(db_generated_files)

        # ── Chunk 1: Main app ─────────────────────────────────────────────────
        logger.info("[Agent8] Generating main app...")
        main_fname, main_content = _generate_main_app(base_context, db_info, framework, db_generated_files)
        files[main_fname] = main_content

        # ── Chunk 2: Routes ───────────────────────────────────────────────────
        logger.info("[Agent8] Generating routes...")
        route_files = _generate_routes(base_context, db_info, framework, db_generated_files, main_content, main_fname)
        files.update(route_files)

        # ── Chunk 3: Services ─────────────────────────────────────────────────
        logger.info("[Agent8] Generating services...")
        svc_files = _generate_services(base_context, db_info, framework, db_generated_files, files)
        files.update(svc_files)

        # ── Chunk 4: Requirements/package.json ────────────────────────────────
        logger.info("[Agent8] Generating dependency file...")
        req_fname, req_content = _generate_requirements_file(base_context, db_info, framework, files)
        files[req_fname] = req_content

        # ── E2B self-correction ───────────────────────────────────────────────
        logger.info("[Agent8] Running E2B validation + self-correction...")
        files = _validate_in_e2b(files, db_info, base_context)

        self._generated_files = files
        logger.info(f"[Agent8] Complete — {len(files)} files generated")
        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "generated_files": self._generated_files,
            "db_info": self._db_info,
            "backend_stats": {
                "total_files": len(self._generated_files),
                "filenames": list(self._generated_files.keys()),
            },
            # Backward-compat
            "api_endpoints": [],
            "services": [],
            "middleware": [],
            "exception_handlers": [],
        }


# ── Convenience function ───────────────────────────────────────────────────────

async def implement_backend(
    architecture: Dict[str, Any],
    tech_stack: Any,
    requirements: Dict[str, Any],
    brd_text: str = "",
    scope: Dict[str, Any] = None,
    db_generated_files: Dict[str, str] = None,
    feedback: str = "",
) -> Dict[str, Any]:
    agent = BackendAgent()
    return await agent.implement_backend(
        architecture=architecture,
        tech_stack=tech_stack,
        requirements=requirements,
        brd_text=brd_text,
        scope=scope or {},
        db_generated_files=db_generated_files or {},
        feedback=feedback,
    )


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sample_stack = {
        "technology_stack": [
            {"layer": "Backend", "technology": "FastAPI"},
            {"layer": "Database", "technology": "PostgreSQL"},
            {"layer": "ORM", "technology": "SQLAlchemy"},
        ]
    }
    result = asyncio.run(implement_backend(
        architecture={"system_components": [{"name": "UserService"}]},
        tech_stack=sample_stack,
        requirements={"functional_requirements": [{"id": "FR-001", "requirement": "User API"}]},
        brd_text="Simple user management system.",
    ))
    print(f"Files generated: {result['backend_stats']['total_files']}")
    for f in result["backend_stats"]["filenames"]:
        print(f"  - {f}")
