import os
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from database.models import Resume
from agents.resume_parser import process_resume
from config.settings import settings

router = APIRouter(prefix="/api/resume", tags=["resume"])

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt"}


@router.post("/upload")
async def upload_resume(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"File type '{ext}' not supported. Use PDF or DOCX.")

    filename = f"{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{file.filename}"
    file_path = os.path.join(settings.upload_dir, filename)

    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    raw_text, profile = await process_resume(file_path)

    # Deactivate previous resumes
    await db.execute(
        Resume.__table__.update().where(Resume.is_active == True).values(is_active=False)
    )

    resume = Resume(
        filename=file.filename,
        file_path=file_path,
        raw_text=raw_text,
        parsed_profile=profile,
        is_active=True,
    )
    db.add(resume)
    await db.flush()

    return {
        "id": resume.id,
        "filename": resume.filename,
        "profile": profile,
        "message": "Resume uploaded and parsed successfully",
    }


@router.get("/active")
async def get_active_resume(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Resume).where(Resume.is_active == True).order_by(Resume.created_at.desc()))
    resume = result.scalars().first()
    if not resume:
        raise HTTPException(404, "No active resume found. Please upload one.")
    return {
        "id": resume.id,
        "filename": resume.filename,
        "profile": resume.parsed_profile,
        "file_path": resume.file_path,
        "created_at": resume.created_at.isoformat(),
    }


@router.get("/list")
async def list_resumes(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Resume).order_by(Resume.created_at.desc()))
    resumes = result.scalars().all()
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "is_active": r.is_active,
            "created_at": r.created_at.isoformat(),
            "name": (r.parsed_profile or {}).get("name", "Unknown"),
        }
        for r in resumes
    ]
