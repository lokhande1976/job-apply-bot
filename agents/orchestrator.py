"""
Claude-powered agent that orchestrates job search and application across portals.
Uses tool-use to call search, match, and apply functions.
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import AsyncGenerator, Optional

import anthropic

from config.settings import settings
from portals.naukri import NaukriPortal
from portals.instahyre import InstahyrePortal

logger = logging.getLogger(__name__)
client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

# ──────────────────────────────────────────────────────────────────────────────
# Tool definitions for Claude
# ──────────────────────────────────────────────────────────────────────────────
TOOLS = [
    {
        "name": "search_naukri",
        "description": "Search for jobs on Naukri.com based on a keyword and optional location.",
        "input_schema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "Job title or skill keyword e.g. 'Python Developer'"},
                "location": {"type": "string", "description": "City name e.g. 'Bangalore'. Leave empty for all India."},
                "pages": {"type": "integer", "description": "Number of pages to scrape (1-5)", "default": 2},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "search_instahyre",
        "description": "Search for jobs on Instahyre based on a keyword and optional location.",
        "input_schema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "Job title or skill keyword"},
                "location": {"type": "string", "description": "City name. Leave empty for all India."},
                "pages": {"type": "integer", "description": "Number of pages to scrape (1-5)", "default": 2},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "score_job_match",
        "description": "Score how well a job matches the candidate's profile. Returns a score 0-100 and reasoning.",
        "input_schema": {
            "type": "object",
            "properties": {
                "job": {
                    "type": "object",
                    "description": "The job object with title, company, description, skills_required etc.",
                },
                "candidate_profile": {
                    "type": "object",
                    "description": "The parsed candidate profile with skills, experience, preferences etc.",
                },
                "min_score": {"type": "number", "description": "Minimum score to accept (default 60)"},
            },
            "required": ["job", "candidate_profile"],
        },
    },
    {
        "name": "apply_to_job",
        "description": "Apply to a specific job on its portal.",
        "input_schema": {
            "type": "object",
            "properties": {
                "portal": {"type": "string", "description": "'naukri' or 'instahyre'"},
                "job_url": {"type": "string", "description": "The direct URL of the job posting"},
                "resume_path": {"type": "string", "description": "Local path to the resume file"},
            },
            "required": ["portal", "job_url", "resume_path"],
        },
    },
    {
        "name": "report_progress",
        "description": "Report current progress and status to the user.",
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Progress message"},
                "jobs_found": {"type": "integer"},
                "jobs_applied": {"type": "integer"},
                "jobs_skipped": {"type": "integer"},
            },
            "required": ["message"],
        },
    },
]


# ──────────────────────────────────────────────────────────────────────────────
# Tool implementations
# ──────────────────────────────────────────────────────────────────────────────
class JobAgentTools:
    def __init__(self, resume_path: str):
        self.resume_path = resume_path
        self.naukri = NaukriPortal()
        self.instahyre = InstahyrePortal()
        self.jobs_applied = 0
        self.jobs_skipped = 0
        self.jobs_found = 0
        self.log_messages: list[str] = []

    def _log(self, msg: str):
        self.log_messages.append(f"[{datetime.utcnow().strftime('%H:%M:%S')}] {msg}")
        logger.info(msg)

    async def search_naukri(self, keyword: str, location: str = "", pages: int = 2) -> dict:
        self._log(f"Searching Naukri: '{keyword}' in '{location or 'All India'}' ({pages} pages)")
        jobs = await self.naukri.search_jobs(keyword, location, pages)
        self.jobs_found += len(jobs)
        return {"found": len(jobs), "jobs": jobs}

    async def search_instahyre(self, keyword: str, location: str = "", pages: int = 2) -> dict:
        self._log(f"Searching Instahyre: '{keyword}' in '{location or 'All India'}' ({pages} pages)")
        jobs = await self.instahyre.search_jobs(keyword, location, pages)
        self.jobs_found += len(jobs)
        return {"found": len(jobs), "jobs": jobs}

    def score_job_match(self, job: dict, candidate_profile: dict, min_score: float = 60.0) -> dict:
        """Quick Claude call to score a job against the candidate profile."""
        prompt = f"""Score how well this job matches the candidate profile. Return JSON only.

Job:
- Title: {job.get('title')}
- Company: {job.get('company')}
- Skills Required: {job.get('skills_required', [])}
- Experience: {job.get('experience_required')}
- Description: {job.get('description', '')[:500]}

Candidate Profile:
- Skills: {candidate_profile.get('skills', [])}
- Experience: {candidate_profile.get('total_experience_years')} years
- Current Role: {candidate_profile.get('current_role')}
- Preferred Roles: {candidate_profile.get('preferred_roles', [])}

Return ONLY JSON: {{"score": 75, "should_apply": true, "reasoning": "brief reason", "missing_skills": ["skill1"]}}"""

        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}]
        )
        text = response.content[0].text.strip()
        if "```" in text:
            text = text.split("```")[1].lstrip("json").strip()
        try:
            result = json.loads(text)
            result["should_apply"] = result.get("score", 0) >= min_score
            return result
        except Exception:
            return {"score": 50, "should_apply": True, "reasoning": "Could not score", "missing_skills": []}

    async def apply_to_job(self, portal: str, job_url: str, resume_path: str) -> dict:
        self._log(f"Applying to job on {portal}: {job_url}")
        try:
            if portal == "naukri":
                success, msg = await self.naukri.apply_to_job(job_url, resume_path)
            elif portal == "instahyre":
                success, msg = await self.instahyre.apply_to_job(job_url, resume_path)
            else:
                return {"success": False, "message": f"Unknown portal: {portal}"}

            if success:
                self.jobs_applied += 1
                self._log(f"Applied: {job_url} — {msg}")
            else:
                self.jobs_skipped += 1
                self._log(f"Failed: {job_url} — {msg}")

            return {"success": success, "message": msg}
        except Exception as e:
            self.jobs_skipped += 1
            return {"success": False, "message": str(e)}

    def report_progress(self, message: str, jobs_found: int = 0, jobs_applied: int = 0, jobs_skipped: int = 0) -> dict:
        self._log(message)
        return {"status": "logged", "message": message}

    async def dispatch_tool(self, tool_name: str, tool_input: dict) -> str:
        if tool_name == "search_naukri":
            result = await self.search_naukri(**tool_input)
        elif tool_name == "search_instahyre":
            result = await self.search_instahyre(**tool_input)
        elif tool_name == "score_job_match":
            result = self.score_job_match(**tool_input)
        elif tool_name == "apply_to_job":
            result = await self.apply_to_job(**tool_input)
        elif tool_name == "report_progress":
            result = self.report_progress(**tool_input)
        else:
            result = {"error": f"Unknown tool: {tool_name}"}
        return json.dumps(result)

    async def close(self):
        await self.naukri.close()
        await self.instahyre.close()


# ──────────────────────────────────────────────────────────────────────────────
# Main agent runner
# ──────────────────────────────────────────────────────────────────────────────
async def run_job_agent(
    candidate_profile: dict,
    preferences: dict,
    resume_path: str,
    run_id: int,
    on_log: Optional[callable] = None,
) -> dict:
    """
    Run the Claude agent to search and apply for jobs.

    preferences: {
        roles: list[str],
        locations: list[str],
        portals: list[str],  # ["naukri", "instahyre"]
        min_match_score: float,
        max_applications: int,  # safety limit
    }
    """
    tools_impl = JobAgentTools(resume_path)

    portals_str = ", ".join(preferences.get("portals", ["naukri", "instahyre"]))
    roles_str = ", ".join(preferences.get("roles", candidate_profile.get("preferred_roles", [])))
    locations_str = ", ".join(preferences.get("locations", candidate_profile.get("preferred_locations", [""])))
    max_apps = preferences.get("max_applications", 20)
    min_score = preferences.get("min_match_score", 60)

    system_prompt = f"""You are an intelligent job application agent. Your job is to:
1. Search for relevant jobs on the specified portals
2. Score each job against the candidate's profile
3. Apply to jobs that score >= {min_score}/100
4. Stop after applying to {max_apps} jobs (safety limit)
5. Report progress regularly

Be thorough but efficient. Search with multiple keyword variations to find more jobs.
Always score BEFORE applying. Skip jobs that don't match well.
Use report_progress to keep the user informed."""

    user_message = f"""Please find and apply to jobs for this candidate:

Candidate Profile:
{json.dumps(candidate_profile, indent=2)}

Preferences:
- Target Roles: {roles_str}
- Preferred Locations: {locations_str}
- Portals to use: {portals_str}
- Minimum match score: {min_score}/100
- Maximum applications: {max_apps}

Start searching now. Search all specified portals, score each job, and apply to matching ones.
Report your progress as you go."""

    messages = [{"role": "user", "content": user_message}]

    try:
        while True:
            response = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                system=system_prompt,
                tools=TOOLS,
                messages=messages,
            )

            # Collect text output
            for block in response.content:
                if hasattr(block, "text") and block.text:
                    if on_log:
                        await on_log(block.text)
                    tools_impl._log(f"Agent: {block.text[:200]}")

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "tool_use":
                # Process all tool calls
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        result = await tools_impl.dispatch_tool(block.name, block.input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })
                        if on_log:
                            await on_log(f"Tool: {block.name} → {result[:200]}")

                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})
            else:
                break

            # Safety: stop if applied to max
            if tools_impl.jobs_applied >= max_apps:
                tools_impl._log(f"Reached maximum application limit of {max_apps}")
                break

    except Exception as e:
        logger.error(f"Agent run error: {e}")
        tools_impl._log(f"Agent error: {e}")
    finally:
        await tools_impl.close()

    return {
        "jobs_found": tools_impl.jobs_found,
        "jobs_applied": tools_impl.jobs_applied,
        "jobs_skipped": tools_impl.jobs_skipped,
        "log_messages": tools_impl.log_messages,
    }
