"""
Aakaar FastAPI Backend
=======================
The platform API. Powers the web interface.
All routes are real. All calls go through real agents.
"""

import os
import uuid
import logging
import asyncio
import tempfile
import json
from pathlib import Path
from typing import Optional, List
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from dotenv import load_dotenv

from backend.core.config import get_settings

project_root = Path(__file__).parent.parent.parent
env_path = project_root / ".env"
if env_path.exists():
    load_dotenv(env_path)

settings = get_settings()

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    description="Autonomous SDLC Platform - Transform BRDs into production applications",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"status": "healthy", "service": "aakaar", "version": "1.0.0"}


@app.get("/health")
async def health():
    """Health check endpoint for frontend polling"""
    from backend.core.config import get_llm_providers, get_github_config, get_e2b_config

    providers = get_llm_providers()
    github = get_github_config()
    e2b = get_e2b_config()

    checks = {
        "api": "ok",
        "llm": "ok" if providers else "missing",
        "github": "ok" if github.is_configured else "not configured",
        "e2b": "ok" if e2b.is_configured else "not configured",
    }

    overall = "healthy" if providers else "degraded"

    return {"status": overall, "checks": checks, "version": "1.0.0"}


@app.get("/api/health")
async def api_health():
    """Legacy health endpoint"""
    return await health()


class CreateProjectRequest(BaseModel):
    project_name: str
    brd_text: str


class ApproveGateRequest(BaseModel):
    approved: bool
    feedback: str = ""
    approved_by: str = "user"


class BuildRequest(BaseModel):
    confirmed_req_ids: List[str] = []
    overrides: dict = {}


@app.post("/projects")
async def create_project(
    name: str,
    file: UploadFile = File(...),
):
    """Create a new project with uploaded BRD file - matches frontend API"""
    try:
        from backend.core.orchestrator import orchestrator

        # Read file content
        content = await file.read()

        # Check file extension
        filename = file.filename or ""
        if filename.endswith(".docx"):
            # Use python-docx for .docx files
            try:
                import io
                from docx import Document

                doc = Document(io.BytesIO(content))
                brd_text = "\n".join([para.text for para in doc.paragraphs])
            except Exception as e:
                logger.warning(f"python-docx failed: {e}, using raw text")
                brd_text = content.decode("utf-8", errors="ignore")
        elif filename.endswith((".pdf", ".doc")):
            # Try textract for PDF/DOC
            try:
                import textract
                import io

                temp_file = io.BytesIO(content)
                temp_file.name = filename
                brd_text = textract.extract_text(temp_file, encoding="utf-8")
            except ImportError:
                logger.warning("textract not available, using raw text")
                brd_text = content.decode("utf-8", errors="ignore")
        else:
            brd_text = content.decode("utf-8", errors="ignore")

        project_id = orchestrator.create_project(project_name=name, brd_text=brd_text)

        logger.info(f"Created project: {name} -> {project_id}")

        # Start pipeline in background so the upload endpoint returns immediately.
        # The frontend polls /api/projects/{id}/requirements while the pipeline runs.
        asyncio.create_task(orchestrator.start_pipeline(project_id))

        return {
            "project_id": project_id,
            "name": name,
            "status": "running",
            "message": "Project created and pipeline started.",
        }
    except Exception as e:
        logger.error(f"Failed to create project: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects")
async def create_project_json(request: CreateProjectRequest):
    """Create a new project with BRD (JSON version)"""
    try:
        from backend.core.orchestrator import orchestrator

        project_id = orchestrator.create_project(
            project_name=request.project_name, brd_text=request.brd_text
        )

        # Start pipeline in background so the endpoint returns immediately
        asyncio.create_task(orchestrator.start_pipeline(project_id))
        logger.info(f"Created project: {request.project_name} -> {project_id}")

        return {
            "project_id": project_id,
            "project_name": request.project_name,
            "status": "created",
            "message": "Project created. Requirements extraction in progress.",
        }
    except Exception as e:
        logger.error(f"Failed to create project: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects")
async def list_projects():
    """List all projects"""
    try:
        from backend.core.orchestrator import orchestrator

        projects = orchestrator.list_projects()
        return {"projects": projects, "count": len(projects)}
    except Exception as e:
        logger.error(f"Failed to list projects: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/projects")
async def list_projects_frontend():
    """List all projects - matches frontend API"""
    try:
        from backend.core.orchestrator import orchestrator

        projects = orchestrator.list_projects()

        # Transform to frontend expected format
        formatted = [
            {
                "project_id": p.get("project_id", p.get("id", "")),
                "name": p.get("project_name", p.get("name", "")),
                "status": p.get("status", "unknown"),
                "created_at": p.get("created_at", ""),
                "github_url": p.get("github_url", ""),
            }
            for p in projects
        ]

        return {"projects": formatted}
    except Exception as e:
        logger.error(f"Failed to list projects: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}")
async def get_project(project_id: str):
    """Get project status and details"""
    try:
        from backend.core.orchestrator import orchestrator

        status = orchestrator.get_project_status(project_id)
        if not status:
            raise HTTPException(status_code=404, detail="Project not found")

        return status
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get project: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/projects/{project_id}/status")
async def get_project_status(project_id: str):
    """Get project build status - matches frontend API"""
    try:
        from backend.core.orchestrator import orchestrator

        status = orchestrator.get_project_status(project_id)
        if not status:
            raise HTTPException(status_code=404, detail="Project not found")

        return {
            "project_id": project_id,
            "status": status.get("status", "UNKNOWN"),
            "github_url": status.get("github_url", ""),
            "progress": status.get("progress", 0),
            "gate": status.get("gate"),
            "requirements": status.get("requirements", {}),
            "sow": status.get("sow", {}),
            "architecture": status.get("architecture", {}),
            "plan": status.get("plan", {}),
            "implementation": status.get("implementation", {}),
            "critic_review": status.get("critic_review", {}),
            "delivery": status.get("delivery", {}),
            "error": status.get("error"),
            "warnings": status.get("warnings", []),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get project status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/start")
async def start_pipeline(project_id: str, background_tasks: BackgroundTasks):
    """Start or resume pipeline execution"""
    try:
        from backend.core.orchestrator import orchestrator

        status = await orchestrator.start_pipeline(project_id)

        if "error" in status:
            raise HTTPException(status_code=400, detail=status["error"])

        return status
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start pipeline: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/projects/{project_id}/build")
async def start_build(project_id: str, request: BuildRequest):
    """Start build with confirmed requirements - matches frontend API"""
    try:
        from backend.core.orchestrator import orchestrator

        # Filter requirements based on confirmed_req_ids
        # This would be handled by the orchestrator internally

        status = await orchestrator.start_pipeline(project_id)

        if "error" in status:
            raise HTTPException(status_code=400, detail=status["error"])

        return {
            "status": status.get("status", "BUILDING"),
            "message": "Build started successfully",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start build: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/build")
async def start_build_api(project_id: str, request: BuildRequest):
    """Start build — Gate 1 must already be approved; this continues the pipeline."""
    try:
        from backend.core.orchestrator import orchestrator

        status = await orchestrator.start_pipeline(project_id)
        if "error" in status:
            raise HTTPException(status_code=400, detail=status["error"])
        return {"status": status.get("status", "running"), "message": "Pipeline resumed"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start build: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/approve")
async def approve_gate(project_id: str, request: ApproveGateRequest):
    """Approve or reject a gate"""
    try:
        from backend.core.orchestrator import orchestrator

        result = await orchestrator.approve_gate(
            project_id=project_id,
            approved=request.approved,
            feedback=request.feedback,
            approved_by=request.approved_by,
        )

        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])

        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to approve gate: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/requirements")
async def get_requirements(project_id: str):
    """Get extracted requirements in frontend-compatible format"""
    try:
        from backend.core.orchestrator import orchestrator

        state = orchestrator._get_state(project_id)
        if not state:
            raise HTTPException(status_code=404, detail="Project not found")

        requirements = state.requirements if state else {}

        # Check if extraction is complete
        if not requirements or not requirements.get("functional_requirements"):
            return {
                "requirements": [],
                "warnings": ["Extraction in progress — check back in a moment"],
            }

        # Convert to frontend format
        functional = requirements.get("functional_requirements", [])
        req_list = []

        for req in functional:
            req_list.append(
                {
                    "req_id": req.get("id", ""),
                    "requirement": req.get("requirement", ""),
                    "module": req.get("module", ""),
                    "priority": req.get("priority", "MEDIUM"),
                    "scope": "IN_SCOPE",  # Default to IN_SCOPE
                    "source": req.get("source_section", ""),
                }
            )

        return {
            "requirements": req_list,
            "warnings": [],
            "project_meta": requirements.get("project_meta", {}),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get requirements: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/architecture")
async def get_architecture(project_id: str):
    """Get architecture"""
    try:
        from backend.core.orchestrator import orchestrator

        state = orchestrator._get_state(project_id)
        if not state:
            raise HTTPException(status_code=404, detail="Project not found")

        return state.architecture
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get architecture: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/sow")
async def get_sow(project_id: str):
    """Get SOW"""
    try:
        from backend.core.orchestrator import orchestrator

        state = orchestrator._get_state(project_id)
        if not state:
            raise HTTPException(status_code=404, detail="Project not found")

        return state.sow
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get SOW: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str):
    """Delete a project"""
    try:
        state_file = Path(f"./pipeline_state/{project_id}.json")
        if state_file.exists():
            state_file.unlink()

        return {"message": "Project deleted"}
    except Exception as e:
        logger.error(f"Failed to delete project: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/stats")
async def get_stats():
    """Get system statistics"""
    try:
        from backend.core.orchestrator import orchestrator

        projects = orchestrator.list_projects()

        stats = {
            "total_projects": len(projects),
            "by_status": {},
        }

        for p in projects:
            status = p.get("status", "unknown")
            stats["by_status"][status] = stats["by_status"].get(status, 0) + 1

        return stats
    except Exception as e:
        logger.error(f"Failed to get stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/stream")
async def stream_project_status(project_id: str):
    """
    Server-Sent Events (SSE) endpoint for real-time build progress.
    Frontend connects to this endpoint and receives updates as agents execute.
    """
    from fastapi.responses import StreamingResponse
    import asyncio

    async def event_generator():
        last_status = ""

        while True:
            try:
                from backend.core.orchestrator import orchestrator

                status = orchestrator.get_project_status(project_id)

                if not status:
                    yield 'data: {"error": "Project not found"}\n\n'
                    break

                current_status = status.get("status", "")

                if current_status != last_status:
                    last_status = current_status

                    event_data = {
                        "status": current_status,
                        "project_id": project_id,
                        "current_agent": status.get("current_agent", {}),
                        "progress": status.get("progress", 0),
                        "requirements_count": status.get("requirements_count", 0),
                        "files_count": status.get("files_count", 0),
                        "tests_passed": status.get("tests_passed", 0),
                        "cost_usd": status.get("cost_usd", 0.0),
                        "github_url": status.get("github_url", ""),
                        "error": status.get("error"),
                        "gate": status.get("gate"),
                    }

                    yield f"data: {json.dumps(event_data)}\n\n"

                if current_status in ["completed", "failed", "cancelled"]:
                    break

                await asyncio.sleep(2)

            except Exception as e:
                logger.error(f"SSE error: {e}")
                yield f'data: {{"error": "{str(e)}"}}\n\n'
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.host, port=settings.port)
