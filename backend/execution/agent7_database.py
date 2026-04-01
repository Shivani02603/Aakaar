#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 7 — Database Agent
========================
Generates a complete, runnable database layer using Nemotron chunked generation
+ E2B sandbox self-correction loop.

Chunks generated (one LLM call each):
  1. Schema file  (models/schema + ORM classes)
  2. Migration file (Alembic / raw SQL / Prisma)
  3. Seed file (sample data for testing)
  4. DB config file (connection, pooling, env vars)

Self-correction:
  - After all files are generated, run them in E2B
  - On error: feed stderr back to Nemotron, regenerate failing file
  - Up to 3 attempts

Tech-stack aware:
  - Reads Agent 4B output to detect: DB engine, ORM, language
  - Adapts generated code accordingly (SQLAlchemy/PostgreSQL, Prisma/PostgreSQL,
    Mongoose/MongoDB, plain SQL/SQLite, etc.)
"""

import re
import logging
from typing import Dict, Any, List, Optional, Tuple

from backend.core.llm_client import llm_client
from backend.core.sandbox import self_correct_with_e2b

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

SYSTEM_PROMPT = """You are a senior database architect and backend engineer.

IRON LAWS — violating any causes project failure:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses, no "# ... rest of code"
2. WRITE EVERY LINE — if a table has 8 columns, define all 8. If seeding 5 rows, write all 5.
3. Every file must work standalone given the described environment
4. Use exact table/column names consistently across all files
5. Include all imports, all constraints, all indexes
6. Match the exact tech stack specified — do not substitute
7. Output ONLY the raw file content — no markdown fences, no explanation before or after
8. If you write Python, it must be valid Python 3.10+
9. If you write SQL, it must be valid for the specified database engine
10. Never stop mid-function — finish every CREATE TABLE, every INSERT, every class definition"""

COMPLETENESS_SUFFIX = (
    "\n\nCRITICAL: Write the COMPLETE file. "
    "Do NOT stop early. Do NOT use '...' or '# rest of code' shortcuts. "
    "Every function must be fully implemented. Every SQL statement must be complete. "
    "The output must be copy-pasteable and immediately runnable."
)


# ── Tech-stack detection ───────────────────────────────────────────────────────

def _detect_db_info(tech_stack: Any) -> Dict[str, str]:
    """
    Parse Agent 4B's technology_stack output to determine:
      db_engine   — e.g. "PostgreSQL", "SQLite", "MongoDB", "MySQL"
      orm         — e.g. "SQLAlchemy", "Prisma", "Mongoose", "raw SQL"
      language    — e.g. "python", "nodejs"
      db_url_env  — environment variable name for the DB URL
    """
    info = {
        "db_engine": "PostgreSQL",
        "orm": "SQLAlchemy",
        "language": "python",
        "db_url_env": "DATABASE_URL",
    }

    # tech_stack can be a list of dicts OR a dict with a "technology_stack" key
    items: List[Dict] = []
    if isinstance(tech_stack, list):
        items = tech_stack
    elif isinstance(tech_stack, dict):
        items = tech_stack.get("technology_stack", [])
        if not items:
            # flat dict like {"database": "PostgreSQL", "orm": "SQLAlchemy"}
            items = [{"layer": k, "technology": v} for k, v in tech_stack.items()]

    for item in items:
        if not isinstance(item, dict):
            continue
        layer = str(item.get("layer", "")).lower()
        tech  = str(item.get("technology", "")).lower()
        name  = str(item.get("name", "")).lower()
        combined = layer + " " + tech + " " + name

        # DB engine
        if any(x in combined for x in ("postgresql", "postgres")):
            info["db_engine"] = "PostgreSQL"
            info["db_url_env"] = "DATABASE_URL"
        elif "sqlite" in combined:
            info["db_engine"] = "SQLite"
            info["db_url_env"] = "DATABASE_URL"
        elif "mongodb" in combined or "mongo" in combined:
            info["db_engine"] = "MongoDB"
            info["db_url_env"] = "MONGODB_URI"
        elif "mysql" in combined or "mariadb" in combined:
            info["db_engine"] = "MySQL"
            info["db_url_env"] = "DATABASE_URL"

        # ORM
        if "sqlalchemy" in combined:
            info["orm"] = "SQLAlchemy"
        elif "prisma" in combined:
            info["orm"] = "Prisma"
        elif "mongoose" in combined:
            info["orm"] = "Mongoose"
        elif "tortoise" in combined:
            info["orm"] = "Tortoise-ORM"
        elif "peewee" in combined:
            info["orm"] = "Peewee"
        elif "drizzle" in combined:
            info["orm"] = "Drizzle"

        # Language
        if any(x in combined for x in ("node", "express", "next", "react", "typescript", "javascript")):
            info["language"] = "nodejs"
        elif any(x in combined for x in ("fastapi", "flask", "django", "python")):
            info["language"] = "python"

    # MongoDB typically uses Mongoose in Node or Motor in Python — infer ORM if not set
    if info["db_engine"] == "MongoDB":
        if info["language"] == "nodejs":
            if info["orm"] not in ("Mongoose",):
                info["orm"] = "Mongoose"
        else:
            if info["orm"] not in ("Motor", "PyMongo"):
                info["orm"] = "Motor"

    logger.info(f"[Agent7] DB info detected: {info}")
    return info


# ── Context builder ────────────────────────────────────────────────────────────

def _build_base_context(
    brd_text: str,
    requirements: Dict[str, Any],
    architecture: Dict[str, Any],
    scope: Dict[str, Any],
    db_info: Dict[str, str],
    feedback: str = "",
) -> str:
    import json

    fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""

    arch_str = json.dumps(architecture, default=str, indent=2)[:6000]
    req_str  = json.dumps(requirements,  default=str, indent=2)[:4000]
    scope_str = json.dumps(scope,        default=str, indent=2)[:2000]

    return (
        f"Tech stack: DB={db_info['db_engine']}, ORM={db_info['orm']}, "
        f"Language={db_info['language']}, DB URL env={db_info['db_url_env']}{fb}\n\n"
        f"=== BRD EXCERPT ===\n{brd_text[:3000]}\n=== END BRD ===\n\n"
        f"=== REQUIREMENTS ===\n{req_str}\n=== END REQUIREMENTS ===\n\n"
        f"=== ARCHITECTURE ===\n{arch_str}\n=== END ARCHITECTURE ===\n\n"
        f"=== SCOPE ===\n{scope_str}\n=== END SCOPE ==="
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
            logger.info(f"[Agent7] {label}: success with {NVIDIA_MODEL}")
            return response.content.strip()
        logger.warning(f"[Agent7] {label}: Nemotron reasoning_fallback — retrying with Groq at 6000 tokens")
    else:
        logger.warning(f"[Agent7] {label}: Nemotron failed — trying Groq")

    # Groq fallback at 6000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=FALLBACK_MODEL,
        max_tokens=6000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        logger.info(f"[Agent7] {label}: success with {FALLBACK_MODEL}")
        return response.content.strip()

    logger.error(f"[Agent7] {label}: all models failed")
    return f"# GENERATION FAILED for {label}\npass"


# ── File extraction from LLM fix response ─────────────────────────────────────

def _extract_files_from_fix(response: str, expected_files: List[str]) -> Dict[str, str]:
    """
    Parse LLM fix response for sections like:
      === filename.py ===
      <content>
      === end ===
    Falls back to returning full response for the first expected file.
    """
    result: Dict[str, str] = {}
    pattern = r"===\s*([\w./\-]+)\s*===\s*\n(.*?)(?====\s*[\w./\-]+\s*===|\Z)"
    for m in re.finditer(pattern, response, re.DOTALL):
        fname = m.group(1).strip()
        content = m.group(2).strip()
        result[fname] = content

    if not result and expected_files:
        # No structured sections — treat whole response as first file
        result[expected_files[0]] = response.strip()

    return result


# ── Generation chunks ──────────────────────────────────────────────────────────

def _generate_schema(base_context: str, db_info: Dict[str, str]) -> Tuple[str, str]:
    """Returns (filename, content)."""
    lang = db_info["language"]
    db   = db_info["db_engine"]
    orm  = db_info["orm"]

    if lang == "python":
        filename = "database/models.py"
        task = (
            f"Generate a complete {orm} models file (database/models.py) for a {db} database.\n"
            "Include:\n"
            "- All imports (SQLAlchemy declarative_base or equivalent)\n"
            "- Base = declarative_base() and engine/session setup using os.environ[DATABASE_URL_ENV]\n"
            "- One class per entity extracted from the requirements\n"
            "- All columns with correct types, nullable flags, defaults\n"
            "- Proper relationships (ForeignKey, relationship())\n"
            "- __repr__ methods\n"
            "- Index definitions on frequently queried columns\n"
            "Output ONLY the Python file content."
        )
    elif orm == "Prisma":
        filename = "prisma/schema.prisma"
        task = (
            f"Generate a complete Prisma schema file (prisma/schema.prisma) for a {db} database.\n"
            "Include:\n"
            "- datasource db block with provider and url from environment\n"
            "- generator client block\n"
            "- One model per entity from the requirements\n"
            "- All fields with correct types and attributes\n"
            "- Relations between models\n"
            "Output ONLY the Prisma schema file content."
        )
    elif orm == "Mongoose":
        filename = "database/models.js"
        task = (
            f"Generate a complete Mongoose models file (database/models.js) for MongoDB.\n"
            "Include:\n"
            "- require('mongoose') at the top\n"
            "- One Schema + Model per entity from the requirements\n"
            "- All fields with types, required flags, defaults\n"
            "- Indexes on frequently queried fields\n"
            "- module.exports = { Model1, Model2, ... } at the bottom\n"
            "Output ONLY the JS file content."
        )
    else:
        filename = "database/schema.sql"
        task = (
            f"Generate a complete SQL schema file (database/schema.sql) for {db}.\n"
            "Include:\n"
            "- CREATE TABLE IF NOT EXISTS for each entity\n"
            "- All columns with correct types, constraints\n"
            "- PRIMARY KEY, FOREIGN KEY, UNIQUE, NOT NULL, DEFAULT\n"
            "- CREATE INDEX for frequently queried columns\n"
            "Output ONLY the SQL file content."
        )

    prompt = f"{base_context}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="schema")
    return filename, content


def _generate_migration(
    base_context: str,
    db_info: Dict[str, str],
    schema_content: str,
    schema_filename: str,
) -> Tuple[str, str]:
    """Returns (filename, content)."""
    lang = db_info["language"]
    orm  = db_info["orm"]
    db   = db_info["db_engine"]

    carry = f"\n\n=== ALREADY GENERATED: {schema_filename} ===\n{schema_content[:2000]}\n=== END ==="

    if lang == "python" and orm == "SQLAlchemy":
        filename = "database/migrations/env.py"
        task = (
            "Generate a complete Alembic env.py migration environment file.\n"
            "Include:\n"
            "- Proper imports (alembic, sqlalchemy, logging)\n"
            "- target_metadata pointing to the Base.metadata from models.py\n"
            "- run_migrations_offline() and run_migrations_online() functions\n"
            "- DATABASE_URL read from environment variable\n"
            "Also generate the initial migration script as a second file:\n"
            "database/migrations/versions/001_initial_schema.py\n"
            "with upgrade() and downgrade() functions.\n"
            "Output both files, each preceded by === filename === header."
        )
    elif orm == "Prisma":
        filename = "database/seed.ts"
        task = (
            "Prisma handles migrations via 'prisma migrate dev'.\n"
            "Generate a Prisma seed script (database/seed.ts) that:\n"
            "- Imports PrismaClient\n"
            "- Creates sample records for all models\n"
            "- Handles upsert to avoid duplicates\n"
            "- Disconnects at the end\n"
            "Output ONLY the TypeScript file content."
        )
    else:
        filename = "database/migrate.sql"
        task = (
            f"Generate a migration SQL file (database/migrate.sql) for {db}.\n"
            "Include:\n"
            "- All CREATE TABLE statements in dependency order\n"
            "- All foreign key constraints\n"
            "- All indexes\n"
            "Output ONLY the SQL file content."
        )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="migration")

    # If LLM returned multiple files with === headers, extract them
    if "===" in content and "\n" in content:
        files = _extract_files_from_fix(content, [filename])
        if files:
            # Return the first file; caller will merge extras
            first_name = list(files.keys())[0]
            return first_name, files[first_name]

    return filename, content


def _generate_seed(
    base_context: str,
    db_info: Dict[str, str],
    schema_content: str,
    schema_filename: str,
) -> Tuple[str, str]:
    """Returns (filename, content)."""
    lang = db_info["language"]
    orm  = db_info["orm"]

    carry = f"\n\n=== ALREADY GENERATED: {schema_filename} ===\n{schema_content[:2000]}\n=== END ==="

    if lang == "python":
        filename = "database/seed.py"
        task = (
            "Generate a complete Python seed script (database/seed.py).\n"
            "Include:\n"
            "- Import all models from database/models.py\n"
            "- Create a database session\n"
            "- Insert realistic sample data for each table (minimum 3 rows per table)\n"
            "- Respect foreign key order (parents before children)\n"
            "- Use try/except with session.rollback() on error\n"
            "- if __name__ == '__main__': block to run directly\n"
            "Output ONLY the Python file content."
        )
    else:
        filename = "database/seed.js"
        task = (
            "Generate a complete Node.js seed script (database/seed.js).\n"
            "Include:\n"
            "- Import models from database/models.js\n"
            "- Connect to the database\n"
            "- Insert realistic sample data for each collection/table (minimum 3 records)\n"
            "- Use async/await with proper error handling\n"
            "- Disconnect after completion\n"
            "Output ONLY the JS file content."
        )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="seed")
    return filename, content


def _generate_db_config(
    base_context: str,
    db_info: Dict[str, str],
    schema_content: str,
    schema_filename: str,
) -> Tuple[str, str]:
    """Returns (filename, content)."""
    lang = db_info["language"]
    orm  = db_info["orm"]
    db   = db_info["db_engine"]
    url_env = db_info["db_url_env"]

    carry = f"\n\n=== ALREADY GENERATED: {schema_filename} ===\n{schema_content[:1500]}\n=== END ==="

    if lang == "python":
        filename = "database/config.py"
        task = (
            f"Generate a complete database configuration file (database/config.py) for {db} + {orm}.\n"
            "Include:\n"
            f"- Read {url_env} from os.environ (raise clear error if missing)\n"
            "- SQLAlchemy engine with connection pooling (pool_size=5, max_overflow=10, pool_pre_ping=True)\n"
            "- SessionLocal factory (sessionmaker)\n"
            "- get_db() dependency for FastAPI (yields session, closes on exit)\n"
            "- init_db() function that creates all tables\n"
            "- Health check function that tests the connection\n"
            "Output ONLY the Python file content."
        )
    else:
        filename = "database/config.js"
        task = (
            f"Generate a complete database configuration file (database/config.js) for {db} + {orm}.\n"
            "Include:\n"
            f"- Read {url_env} from process.env (throw clear error if missing)\n"
            "- Connection setup with retry logic (3 attempts, 2s delay)\n"
            "- connectDB() async function\n"
            "- disconnectDB() async function\n"
            "- Health check function\n"
            "- module.exports at the bottom\n"
            "Output ONLY the JS file content."
        )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="db_config")
    return filename, content


# ── E2B validation ─────────────────────────────────────────────────────────────

def _make_llm_fix_fn(base_context: str, db_info: Dict[str, str]):
    """Returns a closure that Nemotron uses to fix E2B errors."""

    def llm_fix_fn(current_files: Dict[str, str], error_text: str) -> Dict[str, str]:
        files_summary = "\n".join(
            f"=== {fname} ===\n{content[:800]}\n=== end ==="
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
        return _extract_files_from_fix(response, list(current_files.keys()))

    return llm_fix_fn


def _validate_in_e2b(
    files: Dict[str, str],
    db_info: Dict[str, str],
    base_context: str,
) -> Dict[str, str]:
    """Run E2B syntax/import check and self-correct. Returns final files."""
    lang = db_info["language"]

    if lang == "python":
        # Syntax-only check (no real DB needed)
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
        check_script = "\n".join(check_lines)

        all_files = dict(files)
        all_files["_check_syntax.py"] = check_script

        result = self_correct_with_e2b(
            files=all_files,
            language="python",
            run_command="python /home/user/_check_syntax.py",
            install_command=None,
            llm_fix_fn=_make_llm_fix_fn(base_context, db_info),
            max_attempts=3,
            timeout=60,
        )
        # Return without the check script
        final = {k: v for k, v in result.final_code.items() if k != "_check_syntax.py"}
        if result.success:
            logger.info("[Agent7] E2B syntax check passed")
        else:
            logger.warning("[Agent7] E2B self-correction exhausted — returning best-effort files")
        return final

    elif lang == "nodejs":
        js_files = {k: v for k, v in files.items() if k.endswith(".js") or k.endswith(".ts")}
        if not js_files:
            return files

        check_cmd = " && ".join(f"node --check /home/user/{k}" for k in js_files if k.endswith(".js"))
        if not check_cmd:
            return files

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
            logger.info("[Agent7] E2B JS syntax check passed")
        else:
            logger.warning("[Agent7] E2B self-correction exhausted — returning best-effort files")
        return result.final_code

    return files


# ── Main Agent ─────────────────────────────────────────────────────────────────

class DatabaseAgent:
    """
    Agent 7: Database Agent
    Generates a complete, runnable database layer using Nemotron chunked generation
    + E2B sandbox self-correction.
    """

    def __init__(self):
        self._generated_files: Dict[str, str] = {}
        self._db_info: Dict[str, str] = {}
        self._llm_calls: List[Dict] = []

    async def implement_database(
        self,
        architecture: Dict[str, Any],
        tech_stack: Any,
        requirements: Dict[str, Any],
        brd_text: str = "",
        scope: Dict[str, Any] = None,
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Generate the full database layer.

        Returns a dict with:
          generated_files: {filename: content}  ← used by downstream agents
          db_info: detected tech stack info
          db_stats: counts + llm_calls
        """
        scope = scope or {}
        logger.info("[Agent7] Starting database layer generation")

        self._db_info = _detect_db_info(tech_stack)
        db_info = self._db_info

        base_context = _build_base_context(
            brd_text=brd_text,
            requirements=requirements,
            architecture=architecture,
            scope=scope,
            db_info=db_info,
            feedback=feedback,
        )

        files: Dict[str, str] = {}

        # ── Chunk 1: Schema ───────────────────────────────────────────────────
        logger.info("[Agent7] Generating schema...")
        schema_fname, schema_content = _generate_schema(base_context, db_info)
        files[schema_fname] = schema_content

        # ── Chunk 2: Migration ────────────────────────────────────────────────
        logger.info("[Agent7] Generating migration...")
        mig_fname, mig_content = _generate_migration(
            base_context, db_info, schema_content, schema_fname
        )
        files[mig_fname] = mig_content

        # ── Chunk 3: Seed data ────────────────────────────────────────────────
        logger.info("[Agent7] Generating seed data...")
        seed_fname, seed_content = _generate_seed(
            base_context, db_info, schema_content, schema_fname
        )
        files[seed_fname] = seed_content

        # ── Chunk 4: DB config ────────────────────────────────────────────────
        logger.info("[Agent7] Generating DB config...")
        config_fname, config_content = _generate_db_config(
            base_context, db_info, schema_content, schema_fname
        )
        files[config_fname] = config_content

        # ── E2B self-correction ───────────────────────────────────────────────
        logger.info("[Agent7] Running E2B validation + self-correction...")
        files = _validate_in_e2b(files, db_info, base_context)

        self._generated_files = files
        logger.info(f"[Agent7] Complete — {len(files)} files generated")

        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "generated_files": self._generated_files,
            "db_info": self._db_info,
            "db_stats": {
                "total_files": len(self._generated_files),
                "filenames": list(self._generated_files.keys()),
            },
            # Backward-compat keys expected by orchestrator
            "database_models": [],
            "migration_scripts": [],
            "connection_config": {},
            "seed_data": [],
        }


# ── Convenience function ───────────────────────────────────────────────────────

async def implement_database(
    architecture: Dict[str, Any],
    tech_stack: Any,
    requirements: Dict[str, Any],
    brd_text: str = "",
    scope: Dict[str, Any] = None,
    feedback: str = "",
) -> Dict[str, Any]:
    agent = DatabaseAgent()
    return await agent.implement_database(
        architecture=architecture,
        tech_stack=tech_stack,
        requirements=requirements,
        brd_text=brd_text,
        scope=scope or {},
        feedback=feedback,
    )


if __name__ == "__main__":
    import asyncio
    import logging

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sample_stack = {
        "technology_stack": [
            {"layer": "Backend", "technology": "FastAPI"},
            {"layer": "Database", "technology": "PostgreSQL"},
            {"layer": "ORM", "technology": "SQLAlchemy"},
        ]
    }
    sample_arch = {
        "system_components": [
            {"name": "UserService", "description": "Handles user auth"},
            {"name": "ProductService", "description": "Handles products"},
        ]
    }
    sample_reqs = {
        "functional_requirements": [
            {"id": "FR-001", "requirement": "User registration and login"},
            {"id": "FR-002", "requirement": "Product CRUD"},
        ]
    }

    result = asyncio.run(implement_database(
        architecture=sample_arch,
        tech_stack=sample_stack,
        requirements=sample_reqs,
        brd_text="E-commerce platform with users and products.",
    ))

    print(f"Files generated: {result['db_stats']['total_files']}")
    for fname in result["db_stats"]["filenames"]:
        print(f"  - {fname}")
