import asyncio
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from database.models import Resume, JobPreference, AgentRun
from agents.orchestrator import run_job_agent
from browser.manager import browser_manager

router = APIRouter(prefix="/api/agent", tags=["agent"])
logger = logging.getLogger(__name__)

# Track running agents
_running_runs: dict[int, asyncio.Task] = {}


class RunConfig(BaseModel):
    resume_id: Optional[int] = None
    roles: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    portals: list[str] = Field(default=["naukri", "instahyre"])
    min_match_score: float = Field(default=65.0, ge=0, le=100)
    max_applications: int = Field(default=20, ge=1, le=100)


async def _execute_run(run_id: int, profile: dict, file_path: str, prefs: dict, db_url: str):
    """Background task that runs the agent and updates DB on completion."""
    from database.db import AsyncSessionLocal
    from database.models import AgentRun

    try:
        await browser_manager.start()
        result = await run_job_agent(profile, prefs, file_path, run_id)
    except Exception as e:
        result = {
            "jobs_found": 0,
            "jobs_applied": 0,
            "jobs_skipped": 0,
            "log_messages": [f"Fatal error: {e}"],
        }
        logger.error(f"Run {run_id} failed: {e}")

    # Update the run record
    async with AsyncSessionLocal() as session:
        db_run = await session.get(AgentRun, run_id)
        if db_run:
            db_run.status = "completed" if result["jobs_applied"] > 0 or result["jobs_found"] > 0 else "failed"
            db_run.jobs_found = result["jobs_found"]
            db_run.jobs_applied = result["jobs_applied"]
            db_run.jobs_skipped = result["jobs_skipped"]
            db_run.log_messages = result["log_messages"]
            db_run.completed_at = datetime.utcnow()
            await session.commit()

    _running_runs.pop(run_id, None)
    logger.info(f"Run {run_id} completed: {result}")


@router.post("/run")
async def start_agent_run(config: RunConfig, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    # Get active resume
    if config.resume_id:
        result = await db.execute(select(Resume).where(Resume.id == config.resume_id))
    else:
        result = await db.execute(select(Resume).where(Resume.is_active == True).order_by(Resume.created_at.desc()))
    resume = result.scalars().first()

    if not resume:
        raise HTTPException(404, "No resume found. Upload a resume first.")

    profile = resume.parsed_profile or {}

    # Use preferences from config or fall back to profile defaults
    prefs = {
        "roles": config.roles or profile.get("preferred_roles", []),
        "locations": config.locations or profile.get("preferred_locations", []),
        "portals": config.portals,
        "min_match_score": config.min_match_score,
        "max_applications": config.max_applications,
    }

    if not prefs["roles"]:
        raise HTTPException(400, "No target roles specified. Add roles in config or ensure resume has preferred_roles.")

    # Create run record
    run = AgentRun(
        resume_id=resume.id,
        status="running",
        log_messages=["Agent started"],
    )
    db.add(run)
    await db.flush()
    run_id = run.id

    # Launch background task
    from config.settings import settings
    task = asyncio.create_task(
        _execute_run(run_id, profile, resume.file_path, prefs, settings.database_url)
    )
    _running_runs[run_id] = task

    return {
        "run_id": run_id,
        "status": "started",
        "resume": resume.filename,
        "preferences": prefs,
        "message": "Agent started. Check /api/agent/runs for progress.",
    }


@router.get("/runs")
async def list_runs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(20))
    runs = result.scalars().all()
    return [
        {
            "id": r.id,
            "status": r.status,
            "jobs_found": r.jobs_found,
            "jobs_applied": r.jobs_applied,
            "jobs_skipped": r.jobs_skipped,
            "started_at": r.started_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "is_running": r.id in _running_runs,
        }
        for r in runs
    ]


@router.get("/runs/{run_id}")
async def get_run(run_id: int, db: AsyncSession = Depends(get_db)):
    run = await db.get(AgentRun, run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return {
        "id": run.id,
        "status": run.status,
        "jobs_found": run.jobs_found,
        "jobs_applied": run.jobs_applied,
        "jobs_skipped": run.jobs_skipped,
        "log_messages": run.log_messages or [],
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "is_running": run_id in _running_runs,
    }


@router.delete("/runs/{run_id}/cancel")
async def cancel_run(run_id: int):
    task = _running_runs.get(run_id)
    if not task:
        raise HTTPException(404, "Run not found or already completed")
    task.cancel()
    _running_runs.pop(run_id, None)
    return {"message": f"Run {run_id} cancelled"}
