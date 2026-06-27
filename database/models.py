from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Float, Boolean, JSON
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255))
    file_path = Column(String(500))
    raw_text = Column(Text)
    parsed_profile = Column(JSON)  # Claude-parsed structured profile
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class JobPreference(Base):
    __tablename__ = "job_preferences"

    id = Column(Integer, primary_key=True, index=True)
    resume_id = Column(Integer)
    roles = Column(JSON)          # ["Backend Engineer", "Python Developer"]
    locations = Column(JSON)      # ["Bangalore", "Remote"]
    min_salary = Column(Integer, nullable=True)
    max_salary = Column(Integer, nullable=True)
    experience_min = Column(Float, nullable=True)
    experience_max = Column(Float, nullable=True)
    job_types = Column(JSON)      # ["Full-time", "Remote"]
    portals = Column(JSON)        # ["naukri", "instahyre"]
    min_match_score = Column(Float, default=60.0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    portal = Column(String(50))   # "naukri" | "instahyre"
    job_id = Column(String(200))  # Portal's internal job ID
    title = Column(String(500))
    company = Column(String(300))
    location = Column(String(300))
    salary_range = Column(String(200), nullable=True)
    experience_required = Column(String(200), nullable=True)
    description = Column(Text)
    skills_required = Column(JSON)
    job_url = Column(String(1000))
    match_score = Column(Float, nullable=True)
    match_reasoning = Column(Text, nullable=True)
    discovered_at = Column(DateTime, default=datetime.utcnow)


class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer)
    resume_id = Column(Integer)
    portal = Column(String(50))
    status = Column(String(50), default="pending")  # pending | applied | failed | skipped
    error_message = Column(Text, nullable=True)
    applied_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id = Column(Integer, primary_key=True, index=True)
    resume_id = Column(Integer, nullable=True)
    preference_id = Column(Integer, nullable=True)
    status = Column(String(50), default="running")  # running | completed | failed
    jobs_found = Column(Integer, default=0)
    jobs_applied = Column(Integer, default=0)
    jobs_skipped = Column(Integer, default=0)
    log_messages = Column(JSON, default=list)
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
