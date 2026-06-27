import io
import json
import logging
from pathlib import Path

import anthropic
import PyPDF2
from docx import Document

from config.settings import settings

logger = logging.getLogger(__name__)
client = anthropic.Anthropic(api_key=settings.anthropic_api_key)


def extract_text_from_pdf(file_path: str) -> str:
    text = []
    with open(file_path, "rb") as f:
        reader = PyPDF2.PdfReader(f)
        for page in reader.pages:
            text.append(page.extract_text() or "")
    return "\n".join(text)


def extract_text_from_docx(file_path: str) -> str:
    doc = Document(file_path)
    return "\n".join(para.text for para in doc.paragraphs if para.text.strip())


def extract_resume_text(file_path: str) -> str:
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_text_from_pdf(file_path)
    elif suffix in (".docx", ".doc"):
        return extract_text_from_docx(file_path)
    else:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()


def parse_resume_with_claude(raw_text: str) -> dict:
    """Use Claude to extract a structured profile from raw resume text."""
    prompt = f"""Parse this resume and extract all information into a structured JSON object.

Resume text:
{raw_text}

Return ONLY valid JSON with this exact structure (fill in what you find, use null for missing fields):
{{
  "name": "Full Name",
  "email": "email@example.com",
  "phone": "+91XXXXXXXXXX",
  "location": "City, State",
  "linkedin": "linkedin url or null",
  "github": "github url or null",
  "summary": "Professional summary",
  "total_experience_years": 3.5,
  "current_role": "Current Job Title",
  "current_company": "Current Company Name",
  "skills": ["Python", "Django", "PostgreSQL"],
  "skills_primary": ["Python", "FastAPI"],
  "skills_secondary": ["Docker", "AWS"],
  "education": [
    {{
      "degree": "B.Tech Computer Science",
      "institution": "University Name",
      "year": "2020",
      "percentage_or_cgpa": "8.5 CGPA"
    }}
  ],
  "experience": [
    {{
      "title": "Software Engineer",
      "company": "Company Name",
      "duration": "Jan 2021 - Present",
      "years": 2.5,
      "location": "Bangalore",
      "highlights": ["Built X", "Improved Y by Z%"]
    }}
  ],
  "certifications": ["AWS Certified Developer"],
  "languages": ["English", "Hindi"],
  "preferred_roles": ["Backend Developer", "Python Developer", "Software Engineer"],
  "preferred_locations": ["Bangalore", "Remote"],
  "notice_period": "30 days or null",
  "current_salary": "12 LPA or null",
  "expected_salary": "18 LPA or null"
}}"""

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}]
    )

    text = response.content[0].text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude response as JSON: {e}")
        return {"raw_text": text, "parse_error": str(e)}


async def process_resume(file_path: str) -> tuple[str, dict]:
    """Extract text and parse profile from a resume file."""
    raw_text = extract_resume_text(file_path)
    profile = parse_resume_with_claude(raw_text)
    return raw_text, profile
