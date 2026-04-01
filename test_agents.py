"""
test_agents.py
==============
Test agents 7-12 directly using an existing pipeline state JSON.
No frontend, no API, no re-running agents 1-6.

Usage:
    python test_agents.py                          # runs agent 7 only
    python test_agents.py --agent 8                # runs agent 8 only
    python test_agents.py --agent all              # runs agents 7 through 12
    python test_agents.py --agent 7 --e2b          # runs agent 7 + prints E2B result
    python test_agents.py --agent all --save       # saves all generated files to test_output/<project>/
"""

import asyncio
import argparse
import json
import os
import sys
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)

# ── Load state from JSON ───────────────────────────────────────────────────────

STATE_FILE = Path("pipeline_state/proj_a93390a710e9.json")

def load_state() -> dict:
    with open(STATE_FILE, encoding="utf-8") as f:
        return json.load(f)

# ── Save generated files to disk ──────────────────────────────────────────────

def save_files(project_name: str, agent_label: str, files: dict, base_dir: Path):
    """
    Save all generated files under:
      test_output/<project_name>/<agent_label>/<original folder structure>
    """
    if not files:
        return

    # Sanitise project name for use as folder name
    safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in project_name).strip()
    safe_name = safe_name.replace(" ", "_")

    out_root = base_dir / safe_name / agent_label
    out_root.mkdir(parents=True, exist_ok=True)

    saved = []
    for fname, content in files.items():
        dest = out_root / fname
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content or "", encoding="utf-8")
        saved.append(str(dest.relative_to(base_dir)))

    print(f"\n  Saved {len(saved)} files to test_output/{safe_name}/{agent_label}/")
    for p in saved:
        print(f"    {p}")


# ── Pretty-print generated files ──────────────────────────────────────────────

def print_files(label: str, result: dict, project_name: str = "", save: bool = False):
    files: dict = result.get("generated_files", {})
    if not files:
        print(f"\n[{label}] No generated_files in result.")
        print("Keys returned:", list(result.keys()))
        return

    print(f"\n{'='*60}")
    print(f"[{label}] {len(files)} files generated:")
    for fname, content in files.items():
        lines = content.count("\n") + 1 if content else 0
        chars = len(content) if content else 0
        print(f"  {fname}  ({lines} lines, {chars} chars)")

    # Print first file preview
    first_name, first_content = next(iter(files.items()))
    print(f"\n--- Preview: {first_name} ---")
    preview = first_content[:800] if first_content else "(empty)"
    print(preview)
    if first_content and len(first_content) > 800:
        print("... (truncated)")
    print(f"{'='*60}")

    if save and project_name:
        save_files(project_name, label.split("—")[0].strip().lower().replace(" ", "_"),
                   files, Path("test_output"))


# ── Agent runners ──────────────────────────────────────────────────────────────

async def run_agent7(state: dict, save: bool = False) -> dict:
    from backend.execution.agent7_database import DatabaseAgent
    agent = DatabaseAgent()
    result = await agent.implement_database(
        architecture=state.get("architecture", {}),
        tech_stack=state.get("sow", {}).get("tech_stack", {}),
        requirements=state.get("requirements", {}),
        brd_text=state.get("brd_text", ""),
        scope=state.get("scope", {}),
    )
    print_files("Agent 7 — Database", result, state.get("project_name", "project"), save)
    return result


async def run_agent8(state: dict, agent7_result: dict = None, save: bool = False) -> dict:
    from backend.execution.agent8_backend import BackendAgent
    agent = BackendAgent()
    db_files = (agent7_result or {}).get("generated_files", {})
    result = await agent.implement_backend(
        architecture=state.get("architecture", {}),
        tech_stack=state.get("sow", {}).get("tech_stack", {}),
        requirements=state.get("requirements", {}),
        brd_text=state.get("brd_text", ""),
        scope=state.get("scope", {}),
        db_generated_files=db_files,
    )
    print_files("Agent 8 — Backend", result, state.get("project_name", "project"), save)
    return result


async def run_agent9(state: dict, agent7_result: dict = None, agent8_result: dict = None, save: bool = False) -> dict:
    from backend.execution.agent9_frontend import FrontendAgent
    agent = FrontendAgent()
    db_files = (agent7_result or {}).get("generated_files", {})
    be_files = (agent8_result or {}).get("generated_files", {})
    result = await agent.implement_frontend(
        architecture=state.get("architecture", {}),
        tech_stack=state.get("sow", {}).get("tech_stack", {}),
        requirements=state.get("requirements", {}),
        brd_text=state.get("brd_text", ""),
        scope=state.get("scope", {}),
        db_generated_files=db_files,
        backend_generated_files=be_files,
    )
    print_files("Agent 9 — Frontend", result, state.get("project_name", "project"), save)
    return result


async def run_agent10(state: dict, a7=None, a8=None, a9=None, save: bool = False) -> dict:
    from backend.execution.agent10_devops import DevOpsAgent
    agent = DevOpsAgent()
    result = await agent.implement_devops(
        architecture=state.get("architecture", {}),
        tech_stack=state.get("sow", {}).get("tech_stack", {}),
        requirements=state.get("requirements", {}),
        brd_text=state.get("brd_text", ""),
        scope=state.get("scope", {}),
        db_generated_files=(a7 or {}).get("generated_files", {}),
        backend_generated_files=(a8 or {}).get("generated_files", {}),
        frontend_generated_files=(a9 or {}).get("generated_files", {}),
    )
    print_files("Agent 10 — DevOps", result, state.get("project_name", "project"), save)
    return result


async def run_agent11(state: dict, a7=None, a8=None, a9=None, a10=None) -> dict:
    from backend.execution.agent11_critic import CriticAgent
    agent = CriticAgent()
    wbs = state.get("architecture", {}).get("wbs", {})
    result = await agent.review(
        architecture=state.get("architecture", {}),
        requirements=state.get("requirements", {}),
        wbs=wbs,
        brd_text=state.get("brd_text", ""),
        db_generated_files=(a7 or {}).get("generated_files", {}),
        backend_generated_files=(a8 or {}).get("generated_files", {}),
        frontend_generated_files=(a9 or {}).get("generated_files", {}),
        devops_generated_files=(a10 or {}).get("generated_files", {}),
    )
    print(f"\n{'='*60}")
    print(f"[Agent 11 — Critic] Overall: {result.get('overall_status', '?').upper()}")
    stats = result.get("critic_stats", {})
    print(f"  PASS: {stats.get('pass_count',0)}  WARN: {stats.get('warn_count',0)}  FAIL: {stats.get('fail_count',0)}")
    for dim in result.get("dimension_results", []):
        print(f"  {dim['name']}: {dim['status'].upper()}")
    print(f"{'='*60}")
    return result


async def run_agent12(state: dict, impl: dict, critic: dict, github: bool = False) -> dict:
    from backend.execution.agent12_delivery import DeliveryAgent
    agent = DeliveryAgent()
    project_info = {
        "name": state.get("project_name", "test"),
        "project_name": state.get("project_name", "test"),
        "client": state.get("requirements", {}).get("project_meta", {}).get("client", "Unknown"),
    }

    token    = os.getenv("GITHUB_TOKEN", "") if github else ""
    username = os.getenv("GITHUB_USERNAME", "") if github else ""

    if github and not token:
        print("\n[Agent 12] WARNING: --github set but GITHUB_TOKEN not found in .env — push will be skipped")
    if github and not username:
        print("\n[Agent 12] WARNING: --github set but GITHUB_USERNAME not found in .env — push will be skipped")
    if github and token and username:
        print(f"\n[Agent 12] GitHub push enabled: user={username}, token=***{token[-4:]}")

    repo_name = f"aakaar-{state.get('project_name', 'test').lower().replace(' ', '-')}-{state.get('project_id','test')[:8]}"

    result = agent.deliver(
        project_info=project_info,
        requirements=state.get("requirements", {}),
        architecture=state.get("architecture", {}),
        sow=state.get("sow", {}),
        scope=state.get("scope", {}),
        implementation=impl,
        critic_report=critic,
        github_token=token,
        github_username=username,
        repo_name=repo_name,
    )
    print(f"\n{'='*60}")
    print(f"[Agent 12 — Delivery]")
    print(f"  Success     : {result.success}")
    print(f"  GitHub URL  : {result.github_url or 'N/A'}")
    print(f"  Files pushed: {result.files_pushed}")
    if result.error:
        print(f"  Error       : {result.error}")
    print(f"{'='*60}")
    return {"success": result.success, "github_url": result.github_url, "files_pushed": result.files_pushed}


# ── E2B standalone test ────────────────────────────────────────────────────────

def test_e2b():
    """Quick E2B connectivity test — runs a hello world in the sandbox."""
    from backend.core.sandbox import E2BSandbox
    print("\n--- E2B connectivity test ---")
    sbx = E2BSandbox()
    if not sbx.is_available():
        print("E2B not available — E2B_API_KEY not set in .env")
        return
    result = sbx.run_files(
        files={"hello.py": "print('E2B is working!')"},
        language="python",
        run_command="python /home/user/hello.py",
        timeout=30,
    )
    print(f"  Success : {result.success}")
    print(f"  Stdout  : {result.stdout.strip()}")
    print(f"  Stderr  : {result.stderr.strip() or 'none'}")
    print(f"  Duration: {result.duration_ms}ms")
    print("--- E2B test complete ---\n")


# ── Main ───────────────────────────────────────────────────────────────────────

def print_folder_tree(base_dir: Path, project_name: str):
    """Print a tree of all files saved under test_output/<project_name>/"""
    safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in project_name).strip().replace(" ", "_")
    root = base_dir / safe_name
    if not root.exists():
        return
    print(f"\n{'='*60}")
    print(f"Generated file tree: test_output/{safe_name}/")
    print(f"{'='*60}")
    all_files = sorted(root.rglob("*"))
    prev_parts: list = []
    for p in all_files:
        if p.is_dir():
            continue
        rel = p.relative_to(root)
        parts = list(rel.parts)
        # Print directory headers when we enter a new folder
        for i, part in enumerate(parts[:-1]):
            if i >= len(prev_parts) or prev_parts[i] != part:
                indent = "  " * i
                print(f"{indent}{part}/")
        indent = "  " * (len(parts) - 1)
        size = p.stat().st_size
        print(f"{indent}{parts[-1]}  ({size:,} bytes)")
        prev_parts = parts
    total = sum(p.stat().st_size for p in all_files if p.is_file())
    total_files = sum(1 for p in all_files if p.is_file())
    print(f"{'='*60}")
    print(f"Total: {total_files} files, {total:,} bytes")


async def main():
    parser = argparse.ArgumentParser(description="Test Aakaar execution agents")
    parser.add_argument("--agent", default="7", help="Agent number to run: 7,8,9,10,11,12 or 'all'")
    parser.add_argument("--e2b", action="store_true", help="Run E2B connectivity test first")
    parser.add_argument("--save", action="store_true", help="Save generated files to test_output/<project>/")
    parser.add_argument("--github", action="store_true", help="Push to GitHub using GITHUB_TOKEN/GITHUB_USERNAME from .env")
    args = parser.parse_args()

    # Load .env
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    if args.e2b:
        test_e2b()

    print(f"\nLoading state from: {STATE_FILE}")
    state = load_state()
    print(f"Project  : {state['project_name']}")
    print(f"BRD      : {state['brd_text'][:80]}...")
    print(f"Status   : {state['status']}")

    target = args.agent.lower()
    save   = args.save
    github = args.github
    a7 = a8 = a9 = a10 = a11 = None

    if save:
        Path("test_output").mkdir(exist_ok=True)
        print(f"\nFiles will be saved to: test_output/{state.get('project_name', 'project').replace(' ', '_')}/\n")

    if target in ("7", "all"):
        a7 = await run_agent7(state, save)

    if target in ("8", "all"):
        a8 = await run_agent8(state, a7, save)

    if target in ("9", "all"):
        a9 = await run_agent9(state, a7, a8, save)

    if target in ("10", "all"):
        a10 = await run_agent10(state, a7, a8, a9, save)

    if target in ("11", "all"):
        a11 = await run_agent11(state, a7, a8, a9, a10)

    if target in ("12", "all"):
        impl = {
            "agent7": a7 or {}, "agent8": a8 or {},
            "agent9": a9 or {}, "agent10": a10 or {},
        }
        await run_agent12(state, impl, a11 or {}, github=github)

    if save:
        print_folder_tree(Path("test_output"), state.get("project_name", "project"))

    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
