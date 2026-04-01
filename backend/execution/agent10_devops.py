#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 10 — DevOps Agent
=======================
Generates a complete DevOps layer using Nemotron chunked generation.

Chunks generated (one LLM call each):
  1. Dockerfile(s)        — backend + frontend multi-stage builds
  2. docker-compose.yml   — full stack orchestration (app + db + redis if needed)
  3. GitHub Actions CI/CD — lint, test, build, deploy workflow
  4. Startup scripts      — entrypoint.sh, wait-for-it.sh, Makefile
  5. .env.example         — all required environment variables documented

Multi-file awareness:
  - Receives Agent 7 (DB) + Agent 8 (backend) + Agent 9 (frontend) generated_files
  - Detects: language, framework, DB engine, port numbers from actual generated code
  - E2B validates: docker-compose YAML syntax, shell script syntax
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

SYSTEM_PROMPT = """You are a senior DevOps engineer specialising in Docker, GitHub Actions, and cloud deployments.

IRON LAWS — violating any causes project failure:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses, no "# ... rest of config"
2. WRITE EVERY LINE — if docker-compose has 4 services, define all 4 fully
3. Dockerfiles must use multi-stage builds where appropriate
4. docker-compose: all services with healthchecks, depends_on, volume mounts
5. GitHub Actions workflows: pinned action versions (@v4), all steps fully defined
6. All environment variables documented in .env.example
7. Output ONLY the raw file content — no markdown fences, no explanation
8. Shell scripts: #!/bin/bash, set -e, every command on its own line
9. Never stop mid-file — finish every service block, every workflow step"""

COMPLETENESS_SUFFIX = (
    "\n\nCRITICAL: Write the COMPLETE file. "
    "Do NOT stop early. Do NOT use '...' or '# rest of config' shortcuts. "
    "Every service, every step, every environment variable must be written out fully."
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
            logger.info(f"[Agent10] {label}: success with {NVIDIA_MODEL}")
            return response.content.strip()
        logger.warning(f"[Agent10] {label}: Nemotron reasoning_fallback — retrying with Groq at 6000 tokens")
    else:
        logger.warning(f"[Agent10] {label}: Nemotron failed — trying Groq")

    # Groq fallback at 6000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=FALLBACK_MODEL,
        max_tokens=6000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        logger.info(f"[Agent10] {label}: success with {FALLBACK_MODEL}")
        return response.content.strip()

    logger.error(f"[Agent10] {label}: all models failed")
    return f"# GENERATION FAILED for {label}"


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


# ── Stack detection from generated files ──────────────────────────────────────

def _sniff_stack_from_files(
    db_files: Dict[str, str],
    backend_files: Dict[str, str],
    frontend_files: Dict[str, str],
    tech_stack: Any,
) -> Dict[str, str]:
    db_info = _detect_db_info(tech_stack)

    # Detect backend language / framework / port
    be_lang = db_info["language"]
    be_framework = "fastapi"
    be_port = "8000"
    be_start_cmd = "uvicorn backend.main:app --host 0.0.0.0 --port 8000"

    all_be_content = " ".join(backend_files.values()).lower()
    if "express" in all_be_content or "require('express')" in all_be_content:
        be_framework = "express"
        be_start_cmd = "node backend/server.js"
        be_port = "3001"
    elif "fastify" in all_be_content:
        be_framework = "fastify"
        be_start_cmd = "node backend/server.js"
        be_port = "3001"
    elif "fastapi" in all_be_content:
        be_framework = "fastapi"

    # Detect frontend framework / port
    fe_lang = "node"
    fe_port = "5173"
    fe_build_cmd = "npm run build"
    fe_start_cmd = "npm run dev"

    all_fe = " ".join(frontend_files.values()).lower()
    if "next" in all_fe and "nextjs" not in all_fe:
        fe_start_cmd = "npm run start"
        fe_port = "3000"
    fe_has_package_json = any("package.json" in f for f in frontend_files)

    # Detect DB port
    db_port = "5432"
    db_image = "postgres:15"
    if db_info["db_engine"] == "MySQL":
        db_port = "3306"
        db_image = "mysql:8"
    elif db_info["db_engine"] == "MongoDB":
        db_port = "27017"
        db_image = "mongo:7"
    elif db_info["db_engine"] == "SQLite":
        db_port = ""
        db_image = ""

    # Detect if requirements.txt or package.json for backend
    be_deps_file = "requirements.txt" if be_lang == "python" else "package.json"
    be_install = "pip install -r requirements.txt" if be_lang == "python" else "npm ci"

    return {
        "be_lang": be_lang,
        "be_framework": be_framework,
        "be_port": be_port,
        "be_start_cmd": be_start_cmd,
        "be_deps_file": be_deps_file,
        "be_install": be_install,
        "fe_port": fe_port,
        "fe_build_cmd": fe_build_cmd,
        "fe_start_cmd": fe_start_cmd,
        "fe_has_package_json": str(fe_has_package_json),
        "db_engine": db_info["db_engine"],
        "db_port": db_port,
        "db_image": db_image,
        "db_url_env": db_info["db_url_env"],
    }


# ── Base context ───────────────────────────────────────────────────────────────

def _build_base_context(
    brd_text: str,
    requirements: Dict[str, Any],
    stack: Dict[str, str],
    db_files: Dict[str, str],
    backend_files: Dict[str, str],
    frontend_files: Dict[str, str],
    feedback: str = "",
) -> str:
    fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""

    be_filelist = list(backend_files.keys())[:10]
    fe_filelist = list(frontend_files.keys())[:10]
    db_filelist = list(db_files.keys())[:5]

    return (
        f"Stack: backend={stack['be_framework']} on port {stack['be_port']}, "
        f"frontend on port {stack['fe_port']}, db={stack['db_engine']} on port {stack['db_port']}{fb}\n\n"
        f"=== BRD EXCERPT ===\n{brd_text[:1500]}\n=== END BRD ===\n\n"
        f"=== BACKEND FILES ===\n{be_filelist}\n=== END ===\n\n"
        f"=== FRONTEND FILES ===\n{fe_filelist}\n=== END ===\n\n"
        f"=== DATABASE FILES ===\n{db_filelist}\n=== END ===\n\n"
        f"Key env vars: {stack['db_url_env']}, JWT_SECRET, PORT"
    )


# ── Generation chunks ──────────────────────────────────────────────────────────

def _generate_dockerfiles(
    base_context: str,
    stack: Dict[str, str],
) -> Dict[str, str]:
    be_lang = stack["be_lang"]
    be_port = stack["be_port"]
    fe_port = stack["fe_port"]
    be_install = stack["be_install"]
    be_start   = stack["be_start_cmd"]
    be_deps    = stack["be_deps_file"]

    if be_lang == "python":
        be_dockerfile_task = (
            "=== Dockerfile.backend ===\n"
            "Multi-stage Python Dockerfile:\n"
            "Stage 1 (builder): python:3.11-slim, install deps from requirements.txt\n"
            "Stage 2 (runtime): python:3.11-slim, copy from builder, copy app code, "
            f"EXPOSE {be_port}, CMD uvicorn backend.main:app --host 0.0.0.0 --port {be_port}\n"
            "Use non-root user 'appuser'."
        )
    else:
        be_dockerfile_task = (
            "=== Dockerfile.backend ===\n"
            "Multi-stage Node.js Dockerfile:\n"
            "Stage 1 (builder): node:20-alpine, npm ci --only=production\n"
            "Stage 2 (runtime): node:20-alpine, copy from builder, copy app, "
            f"EXPOSE {be_port}, CMD node backend/server.js\n"
            "Use non-root user 'node'."
        )

    fe_dockerfile_task = (
        "=== Dockerfile.frontend ===\n"
        "Multi-stage frontend Dockerfile:\n"
        "Stage 1 (builder): node:20-alpine, npm ci, npm run build\n"
        "Stage 2 (runtime): nginx:alpine, copy build output to /usr/share/nginx/html, "
        f"EXPOSE 80, configure nginx to proxy /api to backend:{be_port}\n"
    )

    task = (
        f"Generate these Dockerfiles:\n{be_dockerfile_task}\n{fe_dockerfile_task}\n"
        ".dockerignore:\n"
        "=== .dockerignore ===\n"
        "node_modules, __pycache__, .env, .git, *.pyc, dist\n"
        "Output each file with === filename === header."
    )

    prompt = f"{base_context}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="dockerfiles")
    return _extract_files_from_response(response, ["Dockerfile.backend"])


def _generate_docker_compose(
    base_context: str,
    stack: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Tuple[str, str]:
    db_engine = stack["db_engine"]
    db_image  = stack["db_image"]
    db_port   = stack["db_port"]
    be_port   = stack["be_port"]
    fe_port   = stack["fe_port"]
    db_url_env = stack["db_url_env"]

    carry = f"\n\n=== ALREADY GENERATED: {list(generated_so_far.keys())}\n=== END ==="

    if db_engine == "SQLite":
        db_service = "# SQLite — no separate DB service needed"
        db_depends = ""
        db_url_val = "sqlite:///./app.db"
    elif db_engine == "MongoDB":
        db_service = (
            f"  mongodb:\n"
            f"    image: {db_image}\n"
            f"    restart: unless-stopped\n"
            f"    ports:\n      - '{db_port}:{db_port}'\n"
            f"    volumes:\n      - mongodb_data:/data/db\n"
            f"    environment:\n      MONGO_INITDB_ROOT_USERNAME: root\n      MONGO_INITDB_ROOT_PASSWORD: example"
        )
        db_depends = "    depends_on:\n      - mongodb"
        db_url_val = "mongodb://root:example@mongodb:27017/appdb?authSource=admin"
    elif db_engine == "MySQL":
        db_service = (
            f"  mysql:\n"
            f"    image: {db_image}\n"
            f"    restart: unless-stopped\n"
            f"    ports:\n      - '{db_port}:{db_port}'\n"
            f"    volumes:\n      - mysql_data:/var/lib/mysql\n"
            f"    environment:\n      MYSQL_ROOT_PASSWORD: secret\n      MYSQL_DATABASE: appdb"
        )
        db_depends = "    depends_on:\n      - mysql"
        db_url_val = "mysql+pymysql://root:secret@mysql:3306/appdb"
    else:  # PostgreSQL
        db_service = (
            f"  postgres:\n"
            f"    image: {db_image}\n"
            f"    restart: unless-stopped\n"
            f"    ports:\n      - '{db_port}:{db_port}'\n"
            f"    volumes:\n      - postgres_data:/var/lib/postgresql/data\n"
            f"    environment:\n      POSTGRES_USER: appuser\n      POSTGRES_PASSWORD: secret\n      POSTGRES_DB: appdb\n"
            f"    healthcheck:\n      test: ['CMD-SHELL', 'pg_isready -U appuser']\n      interval: 5s\n      retries: 5"
        )
        db_depends = "    depends_on:\n      postgres:\n        condition: service_healthy"
        db_url_val = "postgresql://appuser:secret@postgres:5432/appdb"

    task = (
        "Generate docker-compose.yml for the full stack.\n"
        "Structure:\n"
        "services:\n"
        f"{db_service}\n"
        "  backend:\n"
        f"    build: {{context: ., dockerfile: Dockerfile.backend}}\n"
        f"    ports: ['{be_port}:{be_port}']\n"
        f"{db_depends}\n"
        f"    environment: {{{db_url_env}: {db_url_val}, JWT_SECRET: changeme_in_prod, PORT: {be_port}}}\n"
        "    restart: unless-stopped\n"
        "  frontend:\n"
        "    build: {context: ., dockerfile: Dockerfile.frontend}\n"
        f"    ports: ['80:80']\n"
        "    depends_on: [backend]\n"
        "    restart: unless-stopped\n"
        "volumes: (all named volumes)\n"
        "Output ONLY the docker-compose.yml content."
    )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="docker_compose")
    return "docker-compose.yml", content


def _generate_github_actions(
    base_context: str,
    stack: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Tuple[str, str]:
    be_lang = stack["be_lang"]
    carry = f"\n\n=== ALREADY GENERATED: {list(generated_so_far.keys())[:4]}\n=== END ==="

    if be_lang == "python":
        lint_test = (
            "      - name: Lint\n        run: pip install flake8 && flake8 backend/ --max-line-length=120\n"
            "      - name: Test\n        run: pip install pytest && pytest tests/ -v --tb=short || true\n"
        )
        setup_steps = (
            "      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.11'\n"
            "      - run: pip install -r requirements.txt\n"
        )
    else:
        lint_test = (
            "      - name: Lint\n        run: npm run lint || true\n"
            "      - name: Test\n        run: npm test -- --passWithNoTests\n"
        )
        setup_steps = (
            "      - uses: actions/setup-node@v4\n        with:\n          node-version: '20'\n"
            "      - run: npm ci\n"
        )

    task = (
        "Generate a complete GitHub Actions CI/CD workflow file (.github/workflows/ci.yml).\n"
        "Include:\n"
        "- name: CI/CD Pipeline\n"
        "- on: push (main, develop branches), pull_request\n"
        "- jobs:\n"
        "    test:\n"
        "      runs-on: ubuntu-latest\n"
        "      steps:\n"
        "        - uses: actions/checkout@v4\n"
        f"{setup_steps}"
        f"{lint_test}"
        "    build-and-push:\n"
        "      needs: test\n"
        "      if: github.ref == 'refs/heads/main'\n"
        "      runs-on: ubuntu-latest\n"
        "      steps:\n"
        "        - uses: actions/checkout@v4\n"
        "        - uses: docker/setup-buildx-action@v3\n"
        "        - uses: docker/login-action@v3\n"
        "          with: {registry: ghcr.io, username: ${{github.actor}}, password: ${{secrets.GITHUB_TOKEN}}}\n"
        "        - Build and push Dockerfile.backend image\n"
        "        - Build and push Dockerfile.frontend image\n"
        "Output ONLY the YAML file content."
    )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="github_actions")
    return ".github/workflows/ci.yml", content


def _generate_scripts(
    base_context: str,
    stack: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Dict[str, str]:
    be_lang    = stack["be_lang"]
    be_install = stack["be_install"]
    be_start   = stack["be_start_cmd"]
    db_engine  = stack["db_engine"]
    db_url_env = stack["db_url_env"]
    fe_port    = stack["fe_port"]

    carry = f"\n\n=== ALREADY GENERATED: {list(generated_so_far.keys())[:4]}\n=== END ==="

    task = (
        "Generate these utility files:\n"
        "=== scripts/entrypoint.sh ===\n"
        "#!/bin/bash\nset -e\n"
        f"Run DB migrations ({'alembic upgrade head' if be_lang == 'python' else 'npx prisma migrate deploy || true'})\n"
        f"Then exec {be_start}\n"
        "=== scripts/dev.sh ===\n"
        "#!/bin/bash\nset -e\n"
        "Start backend in background, start frontend dev server, wait\n"
        "=== Makefile ===\n"
        "Targets: install, dev, build, test, docker-up, docker-down, clean\n"
        "=== .env.example ===\n"
        f"Document all environment variables:\n"
        f"  {db_url_env}=<connection string>\n"
        "  JWT_SECRET=<random secret>\n"
        "  PORT=<backend port>\n"
        "  VITE_API_URL=http://localhost:<backend port>\n"
        "  (any others detected from the generated code)\n"
        "Output each file with === filename === header."
    )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="scripts")
    return _extract_files_from_response(response, ["scripts/entrypoint.sh"])


# ── E2B validation ─────────────────────────────────────────────────────────────

def _make_llm_fix_fn(base_context: str):
    def llm_fix_fn(current_files: Dict[str, str], error_text: str) -> Dict[str, str]:
        files_summary = "\n".join(
            f"=== {fname} ===\n{content[:400]}\n=== end ==="
            for fname, content in current_files.items()
        )
        prompt = (
            f"{base_context}\n\n"
            f"=== CURRENT FILES ===\n{files_summary}\n=== END FILES ===\n\n"
            f"=== E2B ERROR ===\n{error_text[:1500]}\n=== END ERROR ===\n\n"
            "Fix the error(s). Return ALL corrected files with === filename === headers."
        )
        response = _call_llm(prompt, label="e2b_fix")
        return _extract_files_from_response(response, list(current_files.keys()))
    return llm_fix_fn


def _validate_in_e2b(files: Dict[str, str], base_context: str) -> Dict[str, str]:
    """Validate docker-compose YAML and shell scripts with bash -n."""
    sh_files = {k: v for k, v in files.items() if k.endswith(".sh")}
    yml_files = {k: v for k, v in files.items() if k.endswith(".yml") or k.endswith(".yaml")}

    if not sh_files and not yml_files:
        return files

    # Write all files + run bash -n on shell scripts and python -c yaml.safe_load on YAMLs
    check_parts = []
    for fname in sh_files:
        check_parts.append(f"bash -n /home/user/{fname} && echo 'OK: {fname}'")
    for fname in yml_files:
        check_parts.append(
            f"python3 -c \"import yaml; yaml.safe_load(open('/home/user/{fname}').read()); print('OK: {fname}')\""
        )

    check_cmd = " && ".join(check_parts)

    # Install pyyaml for the yaml check
    install_cmd = "pip install pyyaml -q" if yml_files else None

    result = self_correct_with_e2b(
        files=files,
        language="python",
        run_command=f"bash -c '{check_cmd}'",
        install_command=install_cmd,
        llm_fix_fn=_make_llm_fix_fn(base_context),
        max_attempts=3,
        timeout=60,
    )
    if result.success:
        logger.info("[Agent10] E2B DevOps validation passed")
    else:
        logger.warning("[Agent10] E2B self-correction exhausted")
    return result.final_code


# ── Main Agent ─────────────────────────────────────────────────────────────────

class DevOpsAgent:
    """
    Agent 10: DevOps Agent
    Generates complete DevOps layer using Nemotron chunked generation.
    """

    def __init__(self):
        self._generated_files: Dict[str, str] = {}
        self._stack: Dict[str, str] = {}

    async def implement_devops(
        self,
        architecture: Dict[str, Any],
        tech_stack: Any,
        requirements: Dict[str, Any],
        brd_text: str = "",
        scope: Dict[str, Any] = None,
        db_generated_files: Dict[str, str] = None,
        backend_generated_files: Dict[str, str] = None,
        frontend_generated_files: Dict[str, str] = None,
        feedback: str = "",
    ) -> Dict[str, Any]:
        scope = scope or {}
        db_generated_files = db_generated_files or {}
        backend_generated_files = backend_generated_files or {}
        frontend_generated_files = frontend_generated_files or {}

        logger.info("[Agent10] Starting DevOps layer generation")

        self._stack = _sniff_stack_from_files(
            db_files=db_generated_files,
            backend_files=backend_generated_files,
            frontend_files=frontend_generated_files,
            tech_stack=tech_stack,
        )
        stack = self._stack

        base_context = _build_base_context(
            brd_text=brd_text,
            requirements=requirements,
            stack=stack,
            db_files=db_generated_files,
            backend_files=backend_generated_files,
            frontend_files=frontend_generated_files,
            feedback=feedback,
        )

        files: Dict[str, str] = {}

        # ── Chunk 1: Dockerfiles ──────────────────────────────────────────────
        logger.info("[Agent10] Generating Dockerfiles...")
        docker_files = _generate_dockerfiles(base_context, stack)
        files.update(docker_files)

        # ── Chunk 2: docker-compose ───────────────────────────────────────────
        logger.info("[Agent10] Generating docker-compose.yml...")
        dc_fname, dc_content = _generate_docker_compose(base_context, stack, files)
        files[dc_fname] = dc_content

        # ── Chunk 3: GitHub Actions ───────────────────────────────────────────
        logger.info("[Agent10] Generating GitHub Actions workflow...")
        ga_fname, ga_content = _generate_github_actions(base_context, stack, files)
        files[ga_fname] = ga_content

        # ── Chunk 4: Scripts + .env.example ──────────────────────────────────
        logger.info("[Agent10] Generating scripts and .env.example...")
        script_files = _generate_scripts(base_context, stack, files)
        files.update(script_files)

        # ── E2B self-correction ───────────────────────────────────────────────
        logger.info("[Agent10] Running E2B validation...")
        files = _validate_in_e2b(files, base_context)

        self._generated_files = files
        logger.info(f"[Agent10] Complete — {len(files)} files generated")
        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "generated_files": self._generated_files,
            "stack_info": self._stack,
            "devops_stats": {
                "total_files": len(self._generated_files),
                "filenames": list(self._generated_files.keys()),
            },
            # Backward-compat
            "pipelines": [],
            "docker_configs": [],
            "deployment_scripts": [],
        }


# ── Convenience function ───────────────────────────────────────────────────────

async def implement_devops(
    architecture: Dict[str, Any],
    tech_stack: Any,
    requirements: Dict[str, Any],
    brd_text: str = "",
    scope: Dict[str, Any] = None,
    db_generated_files: Dict[str, str] = None,
    backend_generated_files: Dict[str, str] = None,
    frontend_generated_files: Dict[str, str] = None,
    feedback: str = "",
) -> Dict[str, Any]:
    agent = DevOpsAgent()
    return await agent.implement_devops(
        architecture=architecture,
        tech_stack=tech_stack,
        requirements=requirements,
        brd_text=brd_text,
        scope=scope or {},
        db_generated_files=db_generated_files or {},
        backend_generated_files=backend_generated_files or {},
        frontend_generated_files=frontend_generated_files or {},
        feedback=feedback,
    )


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sample_stack = {
        "technology_stack": [
            {"layer": "Backend", "technology": "FastAPI"},
            {"layer": "Database", "technology": "PostgreSQL"},
            {"layer": "Frontend", "technology": "React"},
        ]
    }
    result = asyncio.run(implement_devops(
        architecture={},
        tech_stack=sample_stack,
        requirements={"functional_requirements": []},
        brd_text="E-commerce platform.",
    ))
    print(f"Files generated: {result['devops_stats']['total_files']}")
    for f in result["devops_stats"]["filenames"]:
        print(f"  - {f}")
