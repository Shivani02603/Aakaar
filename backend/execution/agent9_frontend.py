#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 9 — Frontend Agent
========================
Generates a complete, runnable frontend layer using Nemotron chunked generation
+ E2B sandbox syntax check with self-correction.

Chunks (one LLM call each, framework-aware):
  1. Project config    (package.json / vite.config / index.html / CSS)
  2. API client        (fetch/axios wrapper aligned to Agent 8 routes)
  3. Auth components   (Login, Register + auth context/store or plain JS helpers)
  4. Core pages        (one List + one Form per resource module)
  5. App shell         (App + routing + Nav + entry point)

Framework-aware: React+Vite | Next.js | Vue 3 | Vanilla HTML+JS
"""

import re
import json
import logging
from typing import Dict, Any, List, Optional, Tuple

from backend.core.llm_client import llm_client
from backend.core.sandbox import self_correct_with_e2b
from backend.execution.agent7_database import _detect_db_info

logger = logging.getLogger(__name__)

NVIDIA_MODEL  = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

# ── Framework-specific system prompts ──────────────────────────────────────────

REACT_SYSTEM_PROMPT = """You are a senior frontend engineer specialising in React 18 + Vite + TypeScript.

IRON LAWS — violating any of these causes project failure:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses, no "// ... rest of code"
2. WRITE EVERY LINE — if a form has 5 fields, write all 5. If a table has 6 columns, write all 6.
3. Every file: valid exportable React component/module with ALL imports at the top
4. Use EXACT API endpoints from the context — never invent paths
5. TypeScript throughout — proper types for all props, state, API responses
6. Tailwind CSS for all styling — className not class
7. Output ONLY the raw file content — no markdown fences, no explanation, no prefix text
8. Never stop mid-function — finish every bracket, every JSX tag, every statement"""

NEXTJS_SYSTEM_PROMPT = """You are a senior frontend engineer specialising in Next.js 14 App Router + TypeScript.

IRON LAWS:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses
2. WRITE EVERY LINE — never abbreviate or truncate
3. Next.js 14 App Router (app/ directory) — 'use client' only when needed
4. Server Components by default, Client Components only for interactivity
5. Use EXACT API endpoints from context
6. TypeScript with full type annotations
7. Tailwind CSS — className not class
8. Output ONLY raw file content — no markdown, no explanation"""

VUE_SYSTEM_PROMPT = """You are a senior frontend engineer specialising in Vue 3 Composition API + TypeScript.

IRON LAWS:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses
2. WRITE EVERY LINE — never abbreviate or truncate
3. Vue 3 <script setup> syntax throughout
4. Pinia for state management
5. Use EXACT API endpoints from context
6. TypeScript types throughout
7. Tailwind CSS
8. Output ONLY raw file content — no markdown, no explanation"""

VANILLA_SYSTEM_PROMPT = """You are a senior web developer building a plain HTML + CSS + vanilla JavaScript application.

IRON LAWS — violating any of these causes the app to break:
1. COMPLETE FILES ONLY — no placeholders, no TODOs, no ellipses, no "// ... rest of code"
2. WRITE EVERY LINE — if a form has 5 fields, write all 5. Never abbreviate.
3. NO React, NO JSX, NO TypeScript, NO Vue, NO Angular — pure vanilla JS (ES6+) only
4. NO import/export statements in browser JS files — the browser runs these directly
   - Use global functions, IIFE, or assign to window object instead
   - Script files are loaded via <script src="..."> tags in index.html
5. NO npm packages for the browser — use CDN URLs in <script> tags inside index.html
6. Use fetch() for ALL API calls — never axios
7. Plain CSS in a separate .css file, or Tailwind CSS via CDN <link> in index.html
8. Output ONLY raw file content — no markdown fences, no explanation, no prefix text
9. Every function must be fully implemented — no stubs, no "implement later"
10. index.html must include ALL script tags needed to run the app"""


def _get_system_prompt(framework: str) -> str:
    return {
        "react":  REACT_SYSTEM_PROMPT,
        "nextjs": NEXTJS_SYSTEM_PROMPT,
        "vue":    VUE_SYSTEM_PROMPT,
        "vanilla": VANILLA_SYSTEM_PROMPT,
    }.get(framework, REACT_SYSTEM_PROMPT)


COMPLETENESS_SUFFIX = (
    "\n\nCRITICAL: Write the COMPLETE file. "
    "Do NOT stop early. Do NOT use '...' or '// rest of code' or '<!-- more -->' shortcuts. "
    "Every function body must be fully implemented. Every HTML element must be closed. "
    "The output must be copy-pasteable and immediately runnable."
)


# ── LLM call helper (framework-aware system prompt) ───────────────────────────

def _call_llm(user_prompt: str, label: str = "", framework: str = "react") -> str:
    system_prompt = _get_system_prompt(framework)

    # Try Nemotron at 4000 tokens
    response = llm_client.call(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model=NVIDIA_MODEL,
        max_tokens=4000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        if not getattr(response, "reasoning_fallback", False):
            logger.info(f"[Agent9] {label}: success with {NVIDIA_MODEL}")
            return response.content.strip()
        logger.warning(f"[Agent9] {label}: Nemotron reasoning_fallback — retrying with Groq at 6000 tokens")
    else:
        logger.warning(f"[Agent9] {label}: Nemotron failed — trying Groq")

    # Groq fallback at 6000 tokens
    response = llm_client.call(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model=FALLBACK_MODEL,
        max_tokens=6000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        logger.info(f"[Agent9] {label}: success with {FALLBACK_MODEL}")
        return response.content.strip()

    logger.error(f"[Agent9] {label}: all models failed")
    return f"// GENERATION FAILED for {label}"


def _extract_files_from_response(response: str, expected_files: List[str]) -> Dict[str, str]:
    """Parse === filename === blocks. Falls back to single-file if no delimiters."""
    result: Dict[str, str] = {}
    pattern = r"===\s*([\w./\-]+)\s*===\s*\n(.*?)(?====\s*[\w./\-]+\s*===|\Z)"
    for m in re.finditer(pattern, response, re.DOTALL):
        fname = m.group(1).strip()
        content = m.group(2).strip()
        if content:
            result[fname] = content
    if not result and expected_files:
        result[expected_files[0]] = response.strip()
    return result


# ── Frontend tech-stack detection ─────────────────────────────────────────────

def _detect_frontend_info(tech_stack: Any, architecture: Dict[str, Any]) -> Dict[str, str]:
    info = {
        "framework": "react",       # react | nextjs | vue | vanilla
        "language": "typescript",
        "styling":  "tailwind",
        "state":    "useState",
        "src_dir":  "frontend/src",
    }

    items: List[Dict] = []
    if isinstance(tech_stack, list):
        items = tech_stack
    elif isinstance(tech_stack, dict):
        items = tech_stack.get("technology_stack", [])

    # First match wins for framework (prevents later items from overriding)
    framework_set = False
    for item in items:
        if not isinstance(item, dict):
            continue
        combined = (
            str(item.get("layer", "")).lower() + " " +
            str(item.get("technology", "")).lower() + " " +
            str(item.get("name", "")).lower() + " " +
            str(item.get("description", "")).lower()
        )
        if not framework_set:
            if "next" in combined or "nextjs" in combined or "next.js" in combined:
                info["framework"] = "nextjs"
                info["src_dir"]   = "frontend"
                framework_set = True
            elif "vue" in combined:
                info["framework"] = "vue"
                info["src_dir"]   = "frontend/src"
                framework_set = True
            elif ("vanilla" in combined or "plain html" in combined
                  or "static html" in combined or "html/js" in combined
                  or "html + js" in combined or "html5" in combined):
                info["framework"] = "vanilla"
                info["src_dir"]   = "frontend"
                info["language"]  = "javascript"
                framework_set = True
            elif "react" in combined:
                info["framework"] = "react"
                framework_set = True

        # Only detect language for non-vanilla stacks
        if info["framework"] != "vanilla":
            if "javascript" in combined and "typescript" not in combined:
                info["language"] = "javascript"
            elif "typescript" in combined:
                info["language"] = "typescript"

        if "tailwind" in combined:
            info["styling"] = "tailwind"
        elif "styled" in combined:
            info["styling"] = "styled-components"
        elif "scss" in combined or "sass" in combined:
            info["styling"] = "scss"

        if "zustand" in combined:
            info["state"] = "zustand"
        elif "redux" in combined:
            info["state"] = "redux"
        elif "pinia" in combined:
            info["state"] = "pinia"

    # Derive file extension
    if info["framework"] == "vanilla":
        info["ext"] = "js"
        info["language"] = "javascript"
    elif info["language"] == "typescript":
        info["ext"] = "tsx" if info["framework"] in ("react", "nextjs") else "ts"
    else:
        info["ext"] = "jsx" if info["framework"] in ("react",) else "js"

    logger.info(f"[Agent9] Detected frontend: {info}")
    return info


# ── Base context builder ───────────────────────────────────────────────────────

def _build_base_context(
    brd_text: str,
    requirements: Dict[str, Any],
    architecture: Dict[str, Any],
    scope: Dict[str, Any],
    fe_info: Dict[str, str],
    backend_files: Dict[str, str],
    feedback: str = "",
) -> str:
    fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""
    req_str = json.dumps(requirements, default=str, indent=2)[:3000]

    # Extract route paths from backend files
    route_hints: List[str] = []
    for fname, content in backend_files.items():
        if "router" in fname.lower() or "route" in fname.lower() or "server" in fname.lower():
            paths = re.findall(r"['\"](/api/[^'\"]{2,60})['\"]", content)
            route_hints.extend(paths[:15])
    routes_summary = "\n".join(sorted(set(route_hints))) if route_hints else "Use /api/<resource> REST pattern"

    # Brief backend summary
    be_summary = "\n".join(
        f"  {fname}" for fname in list(backend_files.keys())[:8]
    )

    fw = fe_info["framework"]
    lang = fe_info["language"]

    return (
        f"Frontend stack: framework={fw}, language={lang}, "
        f"styling={fe_info['styling']}, state_mgmt={fe_info['state']}{fb}\n\n"
        f"=== BRD EXCERPT ===\n{brd_text[:1500]}\n=== END BRD ===\n\n"
        f"=== REQUIREMENTS ===\n{req_str}\n=== END REQUIREMENTS ===\n\n"
        f"=== BACKEND API ROUTES (use these EXACT paths) ===\n{routes_summary}\n=== END ROUTES ===\n\n"
        f"=== BACKEND FILES AVAILABLE ===\n{be_summary}\n=== END BACKEND FILES ==="
    )


# ── Chunk 1: Project config ────────────────────────────────────────────────────

def _generate_project_config(base_context: str, fe_info: Dict[str, str]) -> Dict[str, str]:
    fw   = fe_info["framework"]
    lang = fe_info["language"]
    src  = fe_info["src_dir"]

    if fw == "nextjs":
        task = (
            "Generate these Next.js 14 project config files.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            "=== frontend/package.json ===\n"
            "- dependencies: next@14, react@18, react-dom@18, axios, @types/node, @types/react, typescript, tailwindcss, autoprefixer, postcss\n"
            "- scripts: dev, build, start, lint\n\n"
            "=== frontend/next.config.js ===\n"
            "- minimal config, output standalone\n\n"
            "=== frontend/tailwind.config.js ===\n"
            "- content: ['./app/**/*.{ts,tsx}','./components/**/*.{ts,tsx}']\n\n"
            "=== frontend/tsconfig.json ===\n"
            "- standard Next.js tsconfig with path aliases\n\n"
            "=== frontend/app/globals.css ===\n"
            "- Tailwind directives @tailwind base/components/utilities\n"
        )
    elif fw == "react":
        task = (
            "Generate these React 18 + Vite project config files.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            "=== frontend/package.json ===\n"
            "- dependencies: react@18, react-dom@18, react-router-dom@6, axios\n"
            "- devDependencies: vite, @vitejs/plugin-react, typescript, tailwindcss, autoprefixer, postcss, @types/react, @types/react-dom\n"
            "- scripts: dev (vite), build, preview, lint\n\n"
            "=== frontend/vite.config.ts ===\n"
            "- react plugin, server proxy /api → http://localhost:8000\n\n"
            "=== frontend/tailwind.config.js ===\n"
            "- content: ['./index.html','./src/**/*.{ts,tsx}']\n\n"
            "=== frontend/tsconfig.json ===\n"
            "- standard Vite+React tsconfig\n\n"
            "=== frontend/index.html ===\n"
            "- <!DOCTYPE html> with <div id='root'> and <script type='module' src='/src/main.tsx'>\n\n"
            "=== frontend/src/index.css ===\n"
            "- Tailwind directives @tailwind base/components/utilities\n"
        )
    elif fw == "vue":
        task = (
            "Generate Vue 3 + Vite project config files.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            "=== frontend/package.json ===\n"
            "- dependencies: vue@3, vue-router@4, pinia, axios\n"
            "- devDependencies: vite, @vitejs/plugin-vue, typescript, tailwindcss, autoprefixer, postcss\n\n"
            "=== frontend/vite.config.ts ===\n"
            "- vue plugin, server proxy /api → http://localhost:8000\n\n"
            "=== frontend/tailwind.config.js ===\n"
            "- content: ['./index.html','./src/**/*.{vue,ts}']\n\n"
            "=== frontend/index.html ===\n"
            "- <div id='app'> with module script\n\n"
            "=== frontend/src/style.css ===\n"
            "- Tailwind directives\n"
        )
    else:  # vanilla
        task = (
            "Generate a plain HTML + CSS + vanilla JavaScript project.\n"
            "NO build tools. NO npm packages for the browser. Runs directly in the browser.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            "=== frontend/package.json ===\n"
            "- ONLY devDependency: 'http-server': '^14.0.0'\n"
            "- scripts: { 'start': 'http-server . -p 3000 -c-1', 'dev': 'http-server . -p 3000 -c-1 -o' }\n"
            "- name, version, description fields\n\n"
            "=== frontend/css/style.css ===\n"
            "- Complete CSS file with:\n"
            "  * CSS reset/normalize\n"
            "  * CSS variables for colors, spacing\n"
            "  * Layout styles: .container, .navbar, .sidebar, .main-content\n"
            "  * Component styles: .card, .btn, .btn-primary, .btn-danger, .form-group, .form-control\n"
            "  * Table styles: .table, .table th, .table td\n"
            "  * Alert styles: .alert, .alert-success, .alert-error\n"
            "  * Modal styles: .modal, .modal-overlay\n"
            "  * Spinner: .spinner\n"
            "  * Utility classes: .hidden, .flex, .text-center\n"
            "  * Responsive breakpoints\n\n"
            "=== frontend/index.html ===\n"
            "- Complete HTML shell with:\n"
            "  * <link> to css/style.css\n"
            "  * Tailwind CSS CDN: <script src='https://cdn.tailwindcss.com'></script>\n"
            "  * <nav> with app name, nav links (Login, Register, Dashboard — some hidden by default)\n"
            "  * <div id='app'> as the router outlet\n"
            "  * <script src='js/api.js'></script>\n"
            "  * <script src='js/auth.js'></script>\n"
            "  * <script src='js/router.js'></script>\n"
            "  * <script src='js/pages/login.js'></script>\n"
            "  * <script src='js/pages/register.js'></script>\n"
            "  * <script src='js/pages/dashboard.js'></script>\n"
            "  * <script src='js/pages/tasks.js'></script>\n"
            "  * <script src='js/app.js'></script> (last — bootstraps router)\n"
        )

    prompt = f"{base_context}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="project_config", framework=fw)
    return _extract_files_from_response(response, ["frontend/package.json"])


# ── Chunk 2: API client ────────────────────────────────────────────────────────

def _generate_api_client(
    base_context: str,
    fe_info: Dict[str, str],
    config_files: Dict[str, str],
) -> Tuple[str, str]:
    fw   = fe_info["framework"]
    lang = fe_info["language"]
    src  = fe_info["src_dir"]
    ext  = fe_info["ext"]
    carry = f"\n\n=== FILES ALREADY GENERATED ===\n{list(config_files.keys())}\n=== END ==="

    if fw == "vanilla":
        fname = "frontend/js/api.js"
        task = (
            "Generate the file: frontend/js/api.js\n\n"
            "This is a plain browser JavaScript file (no import/export, no build step).\n"
            "It is loaded via <script src='js/api.js'> BEFORE other scripts.\n\n"
            "Requirements:\n"
            "1. Create a global API object: const API = {}; (or window.API = {})\n"
            "2. Add a BASE_URL constant: const BASE_URL = '/api';\n"
            "3. Add a _request helper using fetch():\n"
            "   - Sets Content-Type: application/json\n"
            "   - Reads token from localStorage ('token') and adds Authorization: Bearer <token> header\n"
            "   - On 401 response: clear localStorage and redirect to #login\n"
            "   - Returns parsed JSON or throws Error with response message\n"
            "4. One named function per API route shown in context above, e.g.:\n"
            "   - API.login = (data) => _request('/api/auth/login', 'POST', data)\n"
            "   - API.register = (data) => _request('/api/auth/register', 'POST', data)\n"
            "   - API.getTasks = () => _request('/api/tasks', 'GET')\n"
            "   - API.createTask = (data) => _request('/api/tasks', 'POST', data)\n"
            "   - API.updateTask = (id, data) => _request('/api/tasks/'+id, 'PUT', data)\n"
            "   - API.deleteTask = (id) => _request('/api/tasks/'+id, 'DELETE')\n"
            "   (Generate all routes that match the backend routes shown in context)\n"
            "5. Output ONLY the JavaScript file content — no === headers.\n"
        )
    else:
        fname = f"{src}/api/client.{ext}"
        if fw == "nextjs":
            base_url_line = "process.env.NEXT_PUBLIC_API_URL || ''"
        else:
            base_url_line = "import.meta.env.VITE_API_URL || ''"

        task = (
            f"Generate the complete API client file: {fname}\n\n"
            "Requirements:\n"
            f"1. Create axios instance with baseURL = {base_url_line}\n"
            "2. Request interceptor: read JWT from localStorage('token'), add Authorization: Bearer header\n"
            "3. Response interceptor: on 401 clear localStorage and redirect to /login\n"
            "4. One named export per API route shown in context:\n"
            "   export const login = (data) => api.post('/api/auth/login', data)\n"
            "   export const register = (data) => api.post('/api/auth/register', data)\n"
            "   (generate all routes that match the backend)\n"
            f"5. TypeScript interfaces for request/response types {'(since TypeScript is used)' if lang == 'typescript' else ''}\n"
            f"6. Output ONLY the {ext} file content — no === headers.\n"
        )

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    content = _call_llm(prompt, label="api_client", framework=fw)
    # Strip === filename === wrapper if LLM added it
    content = re.sub(r"^===\s*[\w./\-]+\s*===\s*\n", "", content.strip())
    return fname, content


# ── Chunk 3: Auth components ───────────────────────────────────────────────────

def _generate_auth_components(
    base_context: str,
    fe_info: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Dict[str, str]:
    fw  = fe_info["framework"]
    ext = fe_info["ext"]
    src = fe_info["src_dir"]
    carry = f"\n\n=== FILES ALREADY GENERATED ===\n{list(generated_so_far.keys())[:5]}\n=== END ==="

    if fw == "vanilla":
        task = (
            "Generate these two plain JavaScript files.\n"
            "NO import/export, NO React, NO JSX — plain browser JS loaded via <script> tags.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            "=== frontend/js/auth.js ===\n"
            "- Global Auth object: const Auth = {}; (or window.Auth = {})\n"
            "- Auth.getToken() — reads 'token' from localStorage\n"
            "- Auth.setToken(token) — saves to localStorage, also parse JWT payload and save user info\n"
            "- Auth.getUser() — reads parsed user from localStorage('user'), returns object or null\n"
            "- Auth.isLoggedIn() — returns true if valid token exists\n"
            "- Auth.logout() — clears localStorage, redirects to #login\n"
            "- Auth.requireAuth() — if not logged in, redirect to #login\n\n"
            "=== frontend/js/pages/login.js ===\n"
            "- Global function: function renderLogin() { return '<complete HTML string for login form>' }\n"
            "- The HTML must include: a form with id='loginForm', email input, password input, submit button, error div\n"
            "- Global function: function setupLogin() — attaches submit event to #loginForm:\n"
            "  * Calls API.login({email, password})\n"
            "  * On success: Auth.setToken(data.token), navigate to #dashboard\n"
            "  * On error: show error message in error div\n\n"
            "=== frontend/js/pages/register.js ===\n"
            "- Global function: function renderRegister() { return '<complete HTML string for register form>' }\n"
            "- The HTML must include: form with id='registerForm', name/email/password/confirm fields, submit button, error div\n"
            "- Global function: function setupRegister() — attaches submit event:\n"
            "  * Validates passwords match\n"
            "  * Calls API.register({name, email, password})\n"
            "  * On success: navigate to #login with success message\n"
            "  * On error: show error message\n"
        )
        expected = ["frontend/js/auth.js"]
    elif fw == "nextjs":
        task = (
            "Generate these Next.js 14 auth files.\n"
            "Output each with === filename === header then complete content.\n\n"
            f"=== frontend/app/login/page.{ext} ===\n"
            "- 'use client' directive\n"
            "- Login form with email + password using useState\n"
            "- On submit: POST /api/auth/login, store token in localStorage, router.push('/dashboard')\n"
            "- Show loading state and error messages\n\n"
            f"=== frontend/app/register/page.{ext} ===\n"
            "- 'use client' directive\n"
            "- Register form with name, email, password, confirm password\n"
            "- On submit: POST /api/auth/register, router.push('/login')\n"
            "- Password match validation, error display\n\n"
            f"=== frontend/lib/auth.{ext} ===\n"
            "- getToken(), setToken(token), removeToken(), isAuthenticated(), getUser()\n"
            "- parseJwt(token) — decode JWT payload without library\n\n"
            f"=== frontend/components/AuthGuard.{ext} ===\n"
            "- 'use client' component that wraps protected pages\n"
            "- Redirects to /login if not authenticated\n"
        )
        expected = [f"frontend/app/login/page.{ext}"]
    else:  # react or vue
        if fw == "vue":
            task = (
                "Generate Vue 3 auth components.\n"
                "Output each with === filename === header then complete content.\n\n"
                "=== frontend/src/views/LoginView.vue ===\n"
                "- <script setup> with reactive form, calls API.login, stores token, router.push('/dashboard')\n"
                "- Full <template> with form fields, error display, loading state\n\n"
                "=== frontend/src/views/RegisterView.vue ===\n"
                "- <script setup> with reactive form, calls API.register\n"
                "- Full <template> with name/email/password/confirm fields\n\n"
                "=== frontend/src/stores/auth.ts ===\n"
                "- Pinia store: user, token, isAuthenticated\n"
                "- Actions: login(credentials), logout(), checkAuth()\n\n"
            )
            expected = ["frontend/src/views/LoginView.vue"]
        else:  # react
            task = (
                "Generate React auth components.\n"
                "Output each with === filename === header then complete content.\n\n"
                f"=== {src}/pages/Login.{ext} ===\n"
                "- Login form with email + password using useState\n"
                "- On submit: import and call login() from api/client, store token in localStorage\n"
                "- useNavigate() to /dashboard on success\n"
                "- Show error state and loading spinner on button\n"
                "- Full Tailwind styling\n\n"
                f"=== {src}/pages/Register.{ext} ===\n"
                "- Register form: name, email, password, confirm password\n"
                "- Password match validation\n"
                "- Calls register() from api/client, navigates to /login on success\n"
                "- Full Tailwind styling\n\n"
                f"=== {src}/context/AuthContext.{ext} ===\n"
                "- createContext with: user, token, isAuthenticated, login(token), logout()\n"
                "- Reads + parses JWT from localStorage on mount\n"
                "- Exports useAuth() hook\n\n"
                f"=== {src}/components/ProtectedRoute.{ext} ===\n"
                "- Checks isAuthenticated from useAuth()\n"
                "- Returns <Navigate to='/login' /> if not authenticated\n"
                "- Otherwise renders <Outlet />\n"
            )
            expected = [f"{src}/pages/Login.{ext}"]

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="auth_components", framework=fw)
    return _extract_files_from_response(response, expected)


# ── Chunk 4: Resource pages ────────────────────────────────────────────────────

def _generate_resource_pages(
    base_context: str,
    fe_info: Dict[str, str],
    generated_so_far: Dict[str, str],
    requirements: Dict[str, Any],
) -> Dict[str, str]:
    fw  = fe_info["framework"]
    ext = fe_info["ext"]
    src = fe_info["src_dir"]

    # Extract resource modules
    fr = requirements.get("functional_requirements", [])
    modules = list({r.get("module", "") for r in fr if r.get("module", "")})[:4]
    if not modules:
        modules = ["Tasks", "Users"]

    carry_keys = list(generated_so_far.keys())[:4]
    carry = f"\n\n=== FILES ALREADY GENERATED ===\n{carry_keys}\n=== END ==="
    modules_str = ", ".join(modules)

    if fw == "vanilla":
        files_to_gen = []
        for mod in modules:
            files_to_gen.append(
                f"=== frontend/js/pages/{mod.lower()}.js ===\n"
                f"- function render{mod}() returns complete HTML string for {mod} list view:\n"
                f"  * Table with all relevant columns for {mod}\n"
                f"  * 'Add New' button, search input\n"
                f"  * Each row has Edit and Delete buttons\n"
                f"- function setup{mod}() attaches all event listeners:\n"
                f"  * On load: calls API.get{mod}(), renders rows\n"
                f"  * Delete button: calls API.delete{mod}(id), refreshes list\n"
                f"  * Add/Edit button: calls renderModal{mod}Form() to show a modal form\n"
                f"- function renderModal{mod}Form(item) renders a modal with all {mod} fields\n"
                f"- function setup{mod}Form(item) handles form submit:\n"
                f"  * If item: calls API.update{mod}(id, data)\n"
                f"  * Else: calls API.create{mod}(data)\n"
                f"  * Closes modal on success, refreshes list\n"
            )

        dashboard_def = (
            "=== frontend/js/pages/dashboard.js ===\n"
            "- function renderDashboard() returns complete HTML string:\n"
            "  * Welcome header with username from Auth.getUser()\n"
            f"  * Stat cards for each module: {modules_str}\n"
            "  * Each stat card shows count loaded from API\n"
            "- function setupDashboard() loads counts from API and populates stat cards\n"
        )

        task = (
            f"Generate these plain JavaScript page files for modules: {modules_str}\n"
            "NO import/export, NO React, NO JSX — plain browser JS loaded via <script> tags.\n"
            "Output each with === filename === header then the complete file content.\n\n"
            + "\n".join(files_to_gen)
            + "\n" + dashboard_def
        )
        expected = [f"frontend/js/pages/{modules[0].lower()}.js"]

    elif fw == "vue":
        files_to_gen = []
        for mod in modules:
            files_to_gen.append(
                f"=== frontend/src/views/{mod}ListView.vue ===\n"
                f"- <script setup>: ref for items list, loading, error state\n"
                f"- onMounted: fetch {mod} list from API\n"
                "- <template>: data table with all columns, search, pagination, delete/edit buttons\n\n"
                f"=== frontend/src/views/{mod}FormView.vue ===\n"
                f"- <script setup>: reactive form for all {mod} fields, handles create + edit\n"
                "- <template>: complete labeled form with validation messages\n\n"
            )
        task = (
            f"Generate Vue 3 resource pages for: {modules_str}\n"
            "Output each with === filename === header.\n\n"
            + "\n".join(files_to_gen)
            + f"\n=== frontend/src/views/DashboardView.vue ===\n"
            "- <script setup>: load counts for each resource\n"
            "- <template>: stat cards, quick-action buttons, recent items\n"
        )
        expected = [f"frontend/src/views/{modules[0]}ListView.vue"]

    elif fw == "nextjs":
        files_to_gen = []
        for mod in modules:
            files_to_gen.append(
                f"=== frontend/app/{mod.lower()}/page.{ext} ===\n"
                f"- 'use client'\n"
                f"- Full list view for {mod}: useEffect to fetch, table with all fields, delete button\n\n"
                f"=== frontend/app/{mod.lower()}/new/page.{ext} ===\n"
                f"- 'use client'\n"
                f"- Create form for {mod} with all fields, validation, submit\n\n"
            )
        task = (
            f"Generate Next.js resource pages for: {modules_str}\n"
            "Output each with === filename === header.\n\n"
            + "\n".join(files_to_gen)
            + f"\n=== frontend/app/dashboard/page.{ext} ===\n"
            "- 'use client'\n"
            "- Stat cards for each module, recent items table\n"
        )
        expected = [f"frontend/app/{modules[0].lower()}/page.{ext}"]

    else:  # react
        files_to_gen = []
        for mod in modules:
            files_to_gen.append(
                f"=== {src}/pages/{mod}List.{ext} ===\n"
                f"- useState for: items[], loading, error, search\n"
                f"- useEffect: call get{mod}s() from api/client on mount\n"
                f"- Render table with ALL {mod} fields as columns\n"
                "- Delete button: calls delete API, refreshes list\n"
                "- Add New button: links to /"+mod.lower()+"/new\n"
                "- Search bar: filters table client-side\n"
                "- Loading spinner and error alert states\n"
                "- Full Tailwind styling\n\n"
                f"=== {src}/pages/{mod}Form.{ext} ===\n"
                f"- Shared create + edit form for {mod}\n"
                "- useParams() for edit mode (if id present, fetch and populate form)\n"
                f"- All fields for {mod} with proper input types\n"
                "- On submit: create or update via api/client\n"
                "- useNavigate back to list on success\n"
                "- Validation and error display\n"
                "- Full Tailwind styling\n\n"
            )
        task = (
            f"Generate React resource pages for modules: {modules_str}\n"
            "Import all API functions from ../api/client\n"
            "Output each with === filename === header.\n\n"
            + "\n".join(files_to_gen)
            + f"\n=== {src}/pages/Dashboard.{ext} ===\n"
            "- useEffect: fetch counts for each resource\n"
            "- Stat cards grid, recent items, quick actions\n"
            "- Full Tailwind styling\n"
        )
        expected = [f"{src}/pages/{modules[0]}List.{ext}"]

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="resource_pages", framework=fw)
    return _extract_files_from_response(response, expected)


# ── Chunk 5: App shell ─────────────────────────────────────────────────────────

def _generate_app_shell(
    base_context: str,
    fe_info: Dict[str, str],
    generated_so_far: Dict[str, str],
) -> Dict[str, str]:
    fw  = fe_info["framework"]
    ext = fe_info["ext"]
    src = fe_info["src_dir"]

    pages = [f for f in generated_so_far if "/pages/" in f or "/views/" in f or "/app/" in f]
    carry = f"\n\n=== ALL GENERATED FILES SO FAR ===\n{list(generated_so_far.keys())}\n=== END ==="

    if fw == "vanilla":
        task = (
            "Generate these plain JavaScript files for the app shell.\n"
            "NO import/export, NO React — plain browser JS.\n"
            "Output each with === filename === header.\n\n"
            "=== frontend/js/router.js ===\n"
            "- Hash-based router: listens to window.hashchange and window.load\n"
            "- Routes map: {\n"
            "    '': 'dashboard',\n"
            "    'login': { render: renderLogin, setup: setupLogin, auth: false },\n"
            "    'register': { render: renderRegister, setup: setupRegister, auth: false },\n"
            "    'dashboard': { render: renderDashboard, setup: setupDashboard, auth: true },\n"
            "    'tasks': { render: renderTasks, setup: setupTasks, auth: true },\n"
            "    (one entry per resource page generated above)\n"
            "  }\n"
            "- navigate(hash) function: updates window.location.hash\n"
            "- Router.init() function:\n"
            "  * Gets current hash (strip #)\n"
            "  * Looks up route config\n"
            "  * If auth required and not Auth.isLoggedIn(): redirect to #login\n"
            "  * Sets document.getElementById('app').innerHTML = route.render()\n"
            "  * Calls route.setup() to attach event listeners\n"
            "  * Updates nav links visibility based on auth state\n\n"
            "=== frontend/js/app.js ===\n"
            "- Bootstraps the application on DOMContentLoaded\n"
            "- Calls Router.init()\n"
            "- Sets up nav logout button click handler\n"
            "- Updates nav link visibility based on Auth.isLoggedIn()\n\n"
            "=== frontend/index.html ===\n"
            "- COMPLETE HTML file (rewrite/improve the existing one)\n"
            "- DOCTYPE, html, head with: charset, viewport, title, Tailwind CDN script, link to css/style.css\n"
            "- <body> with:\n"
            "  * <nav class='navbar'> with app brand, nav links (Login, Register shown to guests; Dashboard, resource links, Logout shown to logged-in users)\n"
            "  * <main><div id='app' class='container'></div></main>\n"
            "  * All <script src='...'> tags in correct load order:\n"
            "    1. js/api.js\n"
            "    2. js/auth.js\n"
            "    3. js/pages/login.js\n"
            "    4. js/pages/register.js\n"
            "    5. js/pages/dashboard.js\n"
            "    6. js/pages/tasks.js  (one per resource)\n"
            "    7. js/router.js\n"
            "    8. js/app.js\n"
        )
        expected = ["frontend/js/router.js"]

    elif fw == "nextjs":
        task = (
            "Generate Next.js 14 app shell files.\n"
            "Output each with === filename === header.\n\n"
            f"=== frontend/app/layout.{ext} ===\n"
            "- Root layout: html+body, imports globals.css\n"
            "- Includes <Navbar /> component\n"
            "- Wraps children in <AuthProvider>\n\n"
            f"=== frontend/app/page.{ext} ===\n"
            "- Home page: redirect() to /dashboard\n\n"
            f"=== frontend/app/dashboard/layout.{ext} ===\n"
            "- Protected layout: checks auth, redirects to /login if not authenticated\n\n"
            f"=== frontend/components/Navbar.{ext} ===\n"
            "'use client' — navigation with auth-aware links and logout button\n\n"
            f"=== frontend/providers/AuthProvider.{ext} ===\n"
            "'use client' — context provider for auth state, wraps the app\n"
        )
        expected = [f"frontend/app/layout.{ext}"]

    elif fw == "vue":
        task = (
            "Generate Vue 3 app shell files.\n"
            "Output each with === filename === header.\n\n"
            "=== frontend/src/App.vue ===\n"
            "- Root component with <RouterView />\n\n"
            f"=== frontend/src/main.{ext} ===\n"
            "- createApp, use router, use pinia, mount('#app')\n"
            "- imports App.vue, router, pinia store\n\n"
            f"=== frontend/src/router/index.{ext} ===\n"
            "- vue-router routes for: /, /login, /register, /dashboard, one route per resource\n"
            "- Navigation guard: redirect to /login if not authenticated for protected routes\n\n"
            "=== frontend/src/components/Navbar.vue ===\n"
            "- Navigation with auth-conditional links, logout button\n"
        )
        expected = ["frontend/src/App.vue"]

    else:  # react
        task = (
            "Generate React app shell files.\n"
            "Output each with === filename === header.\n\n"
            f"=== {src}/App.{ext} ===\n"
            "- BrowserRouter with Routes:\n"
            "  * / → <Navigate to='/dashboard' />\n"
            "  * /login → <Login />\n"
            "  * /register → <Register />\n"
            "  * Protected routes wrapped in <ProtectedRoute>:\n"
            "    - /dashboard → <Dashboard />\n"
            f"    - one route per resource page generated above (e.g. /tasks → <TaskList />)\n"
            "- Wraps everything in <AuthProvider>\n\n"
            f"=== {src}/main.{ext} ===\n"
            "- ReactDOM.createRoot(document.getElementById('root')!)\n"
            "- Renders <React.StrictMode><App /></React.StrictMode>\n"
            "- Imports index.css\n\n"
            f"=== {src}/components/Navbar.{ext} ===\n"
            "- Responsive nav: brand name, links to all resource pages\n"
            "- Shows Logout button when authenticated (useAuth)\n"
            "- Tailwind styling, mobile menu toggle\n\n"
            f"=== {src}/components/Layout.{ext} ===\n"
            "- Wrapper: <Navbar /> + <main> with Outlet or children\n"
            "- Tailwind max-w-7xl container\n"
        )
        expected = [f"{src}/App.{ext}"]

    prompt = f"{base_context}{carry}\n\n---\nTASK:\n{task}{COMPLETENESS_SUFFIX}"
    response = _call_llm(prompt, label="app_shell", framework=fw)
    return _extract_files_from_response(response, expected)


# ── E2B validation ─────────────────────────────────────────────────────────────

def _make_llm_fix_fn(base_context: str, fe_info: Dict[str, str]):
    fw = fe_info["framework"]
    def llm_fix_fn(current_files: Dict[str, str], error_text: str) -> Dict[str, str]:
        files_summary = "\n".join(
            f"=== {fname} ===\n{content[:600]}\n=== end ==="
            for fname, content in current_files.items()
        )
        prompt = (
            f"{base_context}\n\n"
            f"=== CURRENT FILES ===\n{files_summary}\n=== END FILES ===\n\n"
            f"=== E2B ERROR ===\n{error_text[:1500]}\n=== END ERROR ===\n\n"
            "Fix ALL errors. Return COMPLETE corrected files with === filename === headers.\n"
            "Do not abbreviate. Write every line of every fixed file."
        )
        response = _call_llm(prompt, label="e2b_fix", framework=fw)
        return _extract_files_from_response(response, list(current_files.keys()))
    return llm_fix_fn


def _validate_in_e2b(
    files: Dict[str, str],
    fe_info: Dict[str, str],
    base_context: str,
) -> Dict[str, str]:
    """Syntax-check JS files with node --check."""
    js_files = {k: v for k, v in files.items()
                if k.endswith(".js") or k.endswith(".jsx") or k.endswith(".ts") or k.endswith(".tsx")}
    # Skip HTML/CSS/config files from syntax check
    js_files = {k: v for k, v in js_files.items()
                if not k.endswith(".config.js") and not k.endswith(".config.ts")}
    if not js_files:
        logger.info("[Agent9] No JS/TS files to check in E2B")
        return files

    # For TS files node --check won't work; only check .js files
    check_files = {k: v for k, v in js_files.items() if k.endswith(".js")}
    if not check_files:
        return files

    check_cmd = " && ".join(f"node --check /home/user/{k}" for k in list(check_files.keys())[:5])
    result = self_correct_with_e2b(
        files=files,
        language="nodejs",
        run_command=check_cmd,
        install_command=None,
        llm_fix_fn=_make_llm_fix_fn(base_context, fe_info),
        max_attempts=3,
        timeout=60,
    )
    if result.success:
        logger.info("[Agent9] E2B JS syntax check passed")
    else:
        logger.warning("[Agent9] E2B self-correction exhausted — using best attempt")
    return result.final_code


# ── Main Agent ─────────────────────────────────────────────────────────────────

class FrontendAgent:
    def __init__(self):
        self._generated_files: Dict[str, str] = {}
        self._fe_info: Dict[str, str] = {}

    async def implement_frontend(
        self,
        architecture: Dict[str, Any],
        tech_stack: Any,
        requirements: Dict[str, Any],
        brd_text: str = "",
        scope: Dict[str, Any] = None,
        db_generated_files: Dict[str, str] = None,
        backend_generated_files: Dict[str, str] = None,
        feedback: str = "",
    ) -> Dict[str, Any]:
        scope = scope or {}
        db_generated_files = db_generated_files or {}
        backend_generated_files = backend_generated_files or {}
        logger.info("[Agent9] Starting frontend layer generation")

        self._fe_info = _detect_frontend_info(tech_stack, architecture)
        fe_info = self._fe_info
        logger.info(f"[Agent9] Framework: {fe_info['framework']}, Lang: {fe_info['language']}")

        base_context = _build_base_context(
            brd_text=brd_text,
            requirements=requirements,
            architecture=architecture,
            scope=scope,
            fe_info=fe_info,
            backend_files=backend_generated_files,
            feedback=feedback,
        )

        files: Dict[str, str] = {}

        logger.info("[Agent9] Chunk 1/5: Project config...")
        cfg = _generate_project_config(base_context, fe_info)
        files.update(cfg)
        logger.info(f"[Agent9] Config files: {list(cfg.keys())}")

        logger.info("[Agent9] Chunk 2/5: API client...")
        api_fname, api_content = _generate_api_client(base_context, fe_info, files)
        files[api_fname] = api_content
        logger.info(f"[Agent9] API client: {api_fname}")

        logger.info("[Agent9] Chunk 3/5: Auth components...")
        auth_files = _generate_auth_components(base_context, fe_info, files)
        files.update(auth_files)
        logger.info(f"[Agent9] Auth files: {list(auth_files.keys())}")

        logger.info("[Agent9] Chunk 4/5: Resource pages...")
        page_files = _generate_resource_pages(base_context, fe_info, files, requirements)
        files.update(page_files)
        logger.info(f"[Agent9] Page files: {list(page_files.keys())}")

        logger.info("[Agent9] Chunk 5/5: App shell...")
        shell_files = _generate_app_shell(base_context, fe_info, files)
        files.update(shell_files)
        logger.info(f"[Agent9] Shell files: {list(shell_files.keys())}")

        logger.info("[Agent9] Running E2B validation...")
        files = _validate_in_e2b(files, fe_info, base_context)

        self._generated_files = files
        logger.info(f"[Agent9] Complete — {len(files)} files generated")
        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "generated_files": self._generated_files,
            "fe_info": self._fe_info,
            "frontend_stats": {
                "total_files": len(self._generated_files),
                "filenames": list(self._generated_files.keys()),
            },
            "components": [],
            "pages": [],
            "state_management": {},
            "api_hooks": [],
        }


# ── Convenience function ───────────────────────────────────────────────────────

async def implement_frontend(
    architecture: Dict[str, Any],
    tech_stack: Any,
    requirements: Dict[str, Any],
    brd_text: str = "",
    scope: Dict[str, Any] = None,
    db_generated_files: Dict[str, str] = None,
    backend_generated_files: Dict[str, str] = None,
    feedback: str = "",
) -> Dict[str, Any]:
    agent = FrontendAgent()
    return await agent.implement_frontend(
        architecture=architecture,
        tech_stack=tech_stack,
        requirements=requirements,
        brd_text=brd_text,
        scope=scope or {},
        db_generated_files=db_generated_files or {},
        backend_generated_files=backend_generated_files or {},
        feedback=feedback,
    )


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sample_stack = {
        "technology_stack": [
            {"layer": "Frontend", "technology": "React"},
            {"layer": "Language", "technology": "TypeScript"},
            {"layer": "Styling",  "technology": "Tailwind CSS"},
        ]
    }
    result = asyncio.run(implement_frontend(
        architecture={"system_components": [{"name": "UserUI"}]},
        tech_stack=sample_stack,
        requirements={"functional_requirements": [
            {"id": "FR-001", "module": "Tasks", "requirement": "Task management UI"},
            {"id": "FR-002", "module": "Users", "requirement": "User management UI"},
        ]},
        brd_text="Task management SaaS. Users can create, assign, and track tasks.",
    ))
    print(f"\nFiles generated: {result['frontend_stats']['total_files']}")
    for f in result["frontend_stats"]["filenames"]:
        print(f"  - {f}")
