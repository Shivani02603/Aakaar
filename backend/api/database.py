"""
Aakaar Platform Database
========================
PostgreSQL via SQLAlchemy.
Singleton connection pool. Retry on failure.
Stores: projects, requirements, build jobs, generated files.
"""

import os
import logging
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    create_engine, Column, String, Integer,
    JSON, DateTime, Text, Boolean, Float,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import QueuePool
from sqlalchemy.exc import OperationalError
from tenacity import (
    retry, stop_after_attempt,
    wait_exponential, retry_if_exception_type,
)
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

Base = declarative_base()

# ── Singleton Engine ──────────────────────────────────────────

_engine       = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        url = os.getenv("POSTGRES_URL", "")
        if not url or url.startswith("postgresql://your"):
            raise ValueError(
                "POSTGRES_URL not configured. "
                "Sign up at neon.tech and set POSTGRES_URL in .env"
            )
        _engine = create_engine(
            url,
            poolclass     = QueuePool,
            pool_size     = 5,
            max_overflow  = 10,
            pool_timeout  = 30,
            pool_recycle  = 1800,
            pool_pre_ping = True,
            echo          = False,
        )
        logger.info("PostgreSQL connection pool ready")
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind       = get_engine(),
            autocommit = False,
            autoflush  = False,
        )
    return _SessionLocal


def get_db() -> Session:
    """FastAPI dependency — yields a database session."""
    factory = get_session_factory()
    db      = factory()
    try:
        yield db
    finally:
        db.close()


# ── Models ────────────────────────────────────────────────────

class ProjectModel(Base):
    __tablename__ = "projects"

    project_id    = Column(String,  primary_key=True)
    name          = Column(String,  nullable=False)
    status        = Column(String,  default="CREATED")
    filename      = Column(String)
    github_url    = Column(String)
    total_reqs    = Column(Integer, default=0)
    in_scope_reqs = Column(Integer, default=0)
    total_cost    = Column(Float,   default=0.0)
    rtm_json      = Column(JSON)
    domain_ctx    = Column(JSON)
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Status values:
    # CREATED → EXTRACTING → REVIEWING → PLANNING →
    # BUILDING → BUILD_COMPLETE → DEPLOYING → DEPLOYED → FAILED


class RequirementModel(Base):
    __tablename__ = "requirements"

    req_id        = Column(String,  primary_key=True)
    project_id    = Column(String,  nullable=False, index=True)
    original_text = Column(Text,    nullable=False)
    normalised    = Column(Text)
    priority      = Column(String,  default="SHOULD")
    scope         = Column(String,  default="PENDING")
    complexity    = Column(String,  default="M")
    criteria_json = Column(JSON)
    status        = Column(String,  default="EXTRACTED")
    source_section = Column(String)
    created_at    = Column(DateTime, default=datetime.utcnow)


class BuildJobModel(Base):
    __tablename__ = "build_jobs"

    job_id        = Column(String,  primary_key=True)
    project_id    = Column(String,  nullable=False, index=True)
    task_id       = Column(String,  index=True)
    req_ids_json  = Column(JSON)
    status        = Column(String,  default="PENDING")
    attempts      = Column(Integer, default=0)
    tests_passed  = Column(Integer, default=0)
    tests_failed  = Column(Integer, default=0)
    critic_verdict = Column(String)
    error_log     = Column(Text)
    cost_usd      = Column(Float,   default=0.0)
    model_used    = Column(String)
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GeneratedFileModel(Base):
    __tablename__ = "generated_files"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    project_id    = Column(String,  nullable=False, index=True)
    job_id        = Column(String,  nullable=False, index=True)
    file_path     = Column(String,  nullable=False)
    content       = Column(Text,    nullable=False)
    req_ids_json  = Column(JSON)
    created_at    = Column(DateTime, default=datetime.utcnow)


# ── Init ──────────────────────────────────────────────────────

@retry(
    stop         = stop_after_attempt(5),
    wait         = wait_exponential(multiplier=1, min=2, max=30),
    retry        = retry_if_exception_type(OperationalError),
    before_sleep = lambda rs: logger.warning(
        f"PostgreSQL not ready — retry {rs.attempt_number}/5"
    ),
)
def init_db():
    """Create all tables. Retries if PostgreSQL is starting up."""
    Base.metadata.create_all(get_engine())
    logger.info("Database tables created / verified")


# ── Repository ────────────────────────────────────────────────

class ProjectRepository:
    """All database operations for projects and build jobs."""

    def __init__(self, db: Session):
        self.db = db

    def create_project(
        self,
        project_id: str,
        name:       str,
        filename:   str,
    ) -> ProjectModel:
        project = ProjectModel(
            project_id = project_id,
            name       = name,
            filename   = filename,
            status     = "CREATED",
        )
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def update_project_status(self, project_id: str, status: str) -> None:
        project = self.db.query(ProjectModel).filter_by(
            project_id=project_id
        ).first()
        if project:
            project.status     = status
            project.updated_at = datetime.utcnow()
            self.db.commit()

    def update_project_rtm(
        self,
        project_id:   str,
        rtm_json:     dict,
        total_reqs:   int,
        in_scope_reqs: int,
    ) -> None:
        project = self.db.query(ProjectModel).filter_by(
            project_id=project_id
        ).first()
        if project:
            project.rtm_json      = rtm_json
            project.total_reqs    = total_reqs
            project.in_scope_reqs = in_scope_reqs
            project.updated_at    = datetime.utcnow()
            self.db.commit()

    def update_github_url(self, project_id: str, url: str) -> None:
        project = self.db.query(ProjectModel).filter_by(
            project_id=project_id
        ).first()
        if project:
            project.github_url = url
            project.updated_at = datetime.utcnow()
            self.db.commit()

    def get_project(self, project_id: str) -> Optional[ProjectModel]:
        return self.db.query(ProjectModel).filter_by(
            project_id=project_id
        ).first()

    def list_projects(self) -> list[ProjectModel]:
        return self.db.query(ProjectModel).order_by(
            ProjectModel.created_at.desc()
        ).all()

    def save_requirements(
        self,
        project_id:   str,
        requirements: list[dict],
    ) -> None:
        for req in requirements:
            existing = self.db.query(RequirementModel).filter_by(
                req_id=req["req_id"]
            ).first()
            if not existing:
                self.db.add(RequirementModel(
                    req_id        = req["req_id"],
                    project_id    = project_id,
                    original_text = req["original_text"],
                    normalised    = req["normalised_text"],
                    priority      = req.get("priority", "SHOULD"),
                    scope         = req.get("scope", "PENDING"),
                    complexity    = req.get("complexity", "M"),
                    criteria_json = req.get("acceptance_criteria", []),
                    source_section = req.get("source_section", ""),
                ))
        self.db.commit()

    def save_build_job(
        self,
        job_id:     str,
        project_id: str,
        task_id:    str,
        req_ids:    list[str],
    ) -> BuildJobModel:
        job = BuildJobModel(
            job_id       = job_id,
            project_id   = project_id,
            task_id      = task_id,
            req_ids_json = req_ids,
            status       = "PENDING",
        )
        self.db.add(job)
        self.db.commit()
        return job

    def update_build_job(
        self,
        job_id:    str,
        **kwargs,
    ) -> None:
        job = self.db.query(BuildJobModel).filter_by(job_id=job_id).first()
        if job:
            for key, value in kwargs.items():
                if hasattr(job, key):
                    setattr(job, key, value)
            job.updated_at = datetime.utcnow()
            self.db.commit()

    def save_generated_files(
        self,
        project_id: str,
        job_id:     str,
        files:      dict[str, str],
        req_ids:    list[str],
    ) -> None:
        for path, content in files.items():
            self.db.add(GeneratedFileModel(
                project_id   = project_id,
                job_id       = job_id,
                file_path    = path,
                content      = content,
                req_ids_json = req_ids,
            ))
        self.db.commit()

    def get_generated_files(self, project_id: str) -> dict[str, str]:
        """Get all generated files for a project."""
        records = self.db.query(GeneratedFileModel).filter_by(
            project_id=project_id
        ).all()
        return {r.file_path: r.content for r in records}
