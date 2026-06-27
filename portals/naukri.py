import asyncio
import logging
import re
from typing import Optional
from playwright.async_api import Page

from browser.manager import browser_manager
from config.settings import settings

logger = logging.getLogger(__name__)

NAUKRI_BASE = "https://www.naukri.com"


class NaukriPortal:
    def __init__(self):
        self._logged_in = False
        self._page: Optional[Page] = None

    async def _get_page(self) -> Page:
        if not self._page or self._page.is_closed():
            self._page = await browser_manager.new_page("naukri")
        return self._page

    async def login(self) -> bool:
        if self._logged_in:
            return True
        page = await self._get_page()
        try:
            await page.goto(f"{NAUKRI_BASE}/nlogin/login", wait_until="domcontentloaded")
            await asyncio.sleep(2)

            await page.fill("input[placeholder='Enter your active Email ID / Username']", settings.naukri_email)
            await asyncio.sleep(0.5)
            await page.fill("input[placeholder='Enter your password']", settings.naukri_password)
            await asyncio.sleep(0.5)
            await page.click("button[type='submit']")
            await page.wait_for_load_state("networkidle", timeout=15000)
            await asyncio.sleep(2)

            if "naukri.com" in page.url and "login" not in page.url:
                self._logged_in = True
                logger.info("Naukri login successful")
                return True

            # Try alternate success check
            logged_in_el = page.locator(".nI-gNb-drawer__icon")
            if await logged_in_el.count() > 0:
                self._logged_in = True
                return True

            logger.error(f"Naukri login failed, current URL: {page.url}")
            return False
        except Exception as e:
            logger.error(f"Naukri login error: {e}")
            return False

    async def search_jobs(self, keyword: str, location: str = "", pages: int = 3) -> list[dict]:
        if not await self.login():
            return []

        page = await self._get_page()
        jobs = []
        location_slug = location.lower().replace(" ", "-") if location else ""
        keyword_slug = keyword.lower().replace(" ", "-")

        for page_num in range(1, pages + 1):
            try:
                if location_slug:
                    url = f"{NAUKRI_BASE}/{keyword_slug}-jobs-in-{location_slug}-{page_num}"
                else:
                    url = f"{NAUKRI_BASE}/{keyword_slug}-jobs-{page_num}"

                await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                await asyncio.sleep(2)

                job_cards = await page.query_selector_all("article.jobTuple")
                if not job_cards:
                    job_cards = await page.query_selector_all(".srp-jobtuple-wrapper")

                logger.info(f"Naukri page {page_num}: found {len(job_cards)} jobs for '{keyword}'")

                for card in job_cards:
                    try:
                        job = await self._parse_job_card(card)
                        if job:
                            jobs.append(job)
                    except Exception as e:
                        logger.debug(f"Error parsing job card: {e}")

                if len(job_cards) == 0:
                    break

                await asyncio.sleep(1.5)

            except Exception as e:
                logger.error(f"Error on Naukri page {page_num}: {e}")
                break

        return jobs

    async def _parse_job_card(self, card) -> Optional[dict]:
        try:
            title_el = await card.query_selector("a.title")
            if not title_el:
                title_el = await card.query_selector(".jobTupleHeader a")

            company_el = await card.query_selector("a.subTitle")
            if not company_el:
                company_el = await card.query_selector(".companyInfo a")

            location_el = await card.query_selector("li.location")
            experience_el = await card.query_selector("li.experience")
            salary_el = await card.query_selector("li.salary")
            description_el = await card.query_selector(".job-description")
            skills_els = await card.query_selector_all(".techSkill")

            title = await title_el.inner_text() if title_el else "Unknown"
            job_url = await title_el.get_attribute("href") if title_el else ""
            company = await company_el.inner_text() if company_el else "Unknown"
            location = await location_el.inner_text() if location_el else ""
            experience = await experience_el.inner_text() if experience_el else ""
            salary = await salary_el.inner_text() if salary_el else ""
            description = await description_el.inner_text() if description_el else ""
            skills = [await s.inner_text() for s in skills_els]

            # Extract job ID from URL
            job_id = re.search(r'-(\d+)\.htm', job_url or "")
            job_id = job_id.group(1) if job_id else job_url

            return {
                "portal": "naukri",
                "job_id": job_id,
                "title": title.strip(),
                "company": company.strip(),
                "location": location.strip(),
                "experience_required": experience.strip(),
                "salary_range": salary.strip(),
                "description": description.strip(),
                "skills_required": [s.strip() for s in skills if s.strip()],
                "job_url": job_url if job_url.startswith("http") else f"{NAUKRI_BASE}{job_url}",
            }
        except Exception as e:
            logger.debug(f"Card parse error: {e}")
            return None

    async def apply_to_job(self, job_url: str, resume_path: str) -> tuple[bool, str]:
        """Apply to a specific Naukri job. Returns (success, message)."""
        if not await self.login():
            return False, "Login failed"

        page = await self._get_page()
        try:
            await page.goto(job_url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            # Look for Apply button
            apply_btn = page.locator("button:has-text('Apply'), a:has-text('Apply Now'), .apply-button")
            if await apply_btn.count() == 0:
                # Already applied?
                applied_el = page.locator("button:has-text('Applied'), .alreadyApplied")
                if await applied_el.count() > 0:
                    return True, "Already applied"
                return False, "Apply button not found"

            await apply_btn.first.click()
            await asyncio.sleep(2)

            # Handle resume selection modal
            resume_modal = page.locator(".resumeHeadline, .chatbot_Resume, [data-label='resumeHeadline']")
            if await resume_modal.count() > 0:
                # Use existing resume on profile
                continue_btn = page.locator("button:has-text('Apply'), button:has-text('Submit')")
                if await continue_btn.count() > 0:
                    await continue_btn.first.click()
                    await asyncio.sleep(2)

            # Check success
            success_el = page.locator(".success-msg, :has-text('Application Submitted'), :has-text('successfully applied')")
            if await success_el.count() > 0:
                return True, "Applied successfully"

            # Check if redirected to applied state
            if "jobdescription" in page.url or "job-listings" in page.url:
                applied_check = page.locator("button:has-text('Applied'), .alreadyApplied")
                if await applied_check.count() > 0:
                    return True, "Applied successfully"

            return True, "Application likely submitted (no error shown)"

        except Exception as e:
            logger.error(f"Apply error for {job_url}: {e}")
            return False, str(e)

    async def close(self):
        self._logged_in = False
        if self._page and not self._page.is_closed():
            await self._page.close()
