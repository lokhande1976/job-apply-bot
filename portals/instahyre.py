import asyncio
import logging
from typing import Optional
from playwright.async_api import Page

from browser.manager import browser_manager
from config.settings import settings

logger = logging.getLogger(__name__)

INSTAHYRE_BASE = "https://www.instahyre.com"


class InstahyrePortal:
    def __init__(self):
        self._logged_in = False
        self._page: Optional[Page] = None

    async def _get_page(self) -> Page:
        if not self._page or self._page.is_closed():
            self._page = await browser_manager.new_page("instahyre")
        return self._page

    async def login(self) -> bool:
        if self._logged_in:
            return True
        page = await self._get_page()
        try:
            await page.goto(f"{INSTAHYRE_BASE}/candidate/login/", wait_until="domcontentloaded")
            await asyncio.sleep(2)

            await page.fill("input[name='email'], input[type='email']", settings.instahyre_email)
            await asyncio.sleep(0.4)
            await page.fill("input[name='password'], input[type='password']", settings.instahyre_password)
            await asyncio.sleep(0.4)

            submit = page.locator("button[type='submit'], input[type='submit']")
            await submit.first.click()
            await page.wait_for_load_state("networkidle", timeout=15000)
            await asyncio.sleep(2)

            if "dashboard" in page.url or "opportunity" in page.url or "login" not in page.url:
                self._logged_in = True
                logger.info("Instahyre login successful")
                return True

            logger.error(f"Instahyre login failed, URL: {page.url}")
            return False
        except Exception as e:
            logger.error(f"Instahyre login error: {e}")
            return False

    async def search_jobs(self, keyword: str, location: str = "", pages: int = 3) -> list[dict]:
        if not await self.login():
            return []

        page = await self._get_page()
        jobs = []

        try:
            search_url = f"{INSTAHYRE_BASE}/candidate/opportunity/?q={keyword.replace(' ', '+')}"
            if location:
                search_url += f"&location={location.replace(' ', '+')}"

            await page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            for page_num in range(pages):
                job_cards = await page.query_selector_all(".opportunity-card, .job-card, [class*='opportunity']")
                logger.info(f"Instahyre page {page_num+1}: found {len(job_cards)} jobs")

                for card in job_cards:
                    try:
                        job = await self._parse_job_card(card, page)
                        if job:
                            jobs.append(job)
                    except Exception as e:
                        logger.debug(f"Card parse error: {e}")

                # Try to load more / next page
                next_btn = page.locator("button:has-text('Load More'), a[rel='next'], .next-page")
                if await next_btn.count() > 0:
                    await next_btn.first.click()
                    await asyncio.sleep(2)
                else:
                    break

        except Exception as e:
            logger.error(f"Instahyre search error: {e}")

        return jobs

    async def _parse_job_card(self, card, page: Page) -> Optional[dict]:
        try:
            title_el = await card.query_selector("h2, h3, .job-title, [class*='title']")
            company_el = await card.query_selector(".company-name, [class*='company']")
            location_el = await card.query_selector(".location, [class*='location']")
            salary_el = await card.query_selector(".salary, [class*='salary'], [class*='ctc']")
            exp_el = await card.query_selector(".experience, [class*='experience']")
            skills_els = await card.query_selector_all(".skill, .tag, [class*='skill']")
            link_el = await card.query_selector("a")

            title = await title_el.inner_text() if title_el else "Unknown"
            company = await company_el.inner_text() if company_el else "Unknown"
            location = await location_el.inner_text() if location_el else ""
            salary = await salary_el.inner_text() if salary_el else ""
            experience = await exp_el.inner_text() if exp_el else ""
            skills = [await s.inner_text() for s in skills_els]
            href = await link_el.get_attribute("href") if link_el else ""

            job_url = href if href.startswith("http") else f"{INSTAHYRE_BASE}{href}"
            job_id = href.rstrip("/").split("/")[-1] if href else ""

            return {
                "portal": "instahyre",
                "job_id": job_id,
                "title": title.strip(),
                "company": company.strip(),
                "location": location.strip(),
                "experience_required": experience.strip(),
                "salary_range": salary.strip(),
                "description": "",
                "skills_required": [s.strip() for s in skills if s.strip()],
                "job_url": job_url,
            }
        except Exception as e:
            logger.debug(f"Instahyre card parse error: {e}")
            return None

    async def get_job_description(self, job_url: str) -> str:
        page = await self._get_page()
        try:
            await page.goto(job_url, wait_until="domcontentloaded", timeout=15000)
            await asyncio.sleep(1.5)
            desc_el = await page.query_selector(".job-description, [class*='description'], .opportunity-detail")
            return (await desc_el.inner_text()) if desc_el else ""
        except Exception:
            return ""

    async def apply_to_job(self, job_url: str, resume_path: str) -> tuple[bool, str]:
        """Apply to a specific Instahyre job. Returns (success, message)."""
        if not await self.login():
            return False, "Login failed"

        page = await self._get_page()
        try:
            await page.goto(job_url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            # Check if already applied
            applied = page.locator(":has-text('You have already applied'), :has-text('Applied')")
            if await applied.count() > 0:
                return True, "Already applied"

            # Find and click apply button
            apply_btn = page.locator("button:has-text('Apply'), a:has-text('Apply Now'), button:has-text('Express Interest')")
            if await apply_btn.count() == 0:
                return False, "Apply button not found"

            await apply_btn.first.click()
            await asyncio.sleep(2)

            # Handle any confirmation modal
            confirm_btn = page.locator("button:has-text('Confirm'), button:has-text('Submit'), button:has-text('Apply')")
            if await confirm_btn.count() > 0:
                await confirm_btn.first.click()
                await asyncio.sleep(2)

            # Verify success
            success = page.locator(":has-text('Application submitted'), :has-text('successfully applied'), :has-text('Applied')")
            if await success.count() > 0:
                return True, "Applied successfully"

            return True, "Application likely submitted"

        except Exception as e:
            logger.error(f"Instahyre apply error for {job_url}: {e}")
            return False, str(e)

    async def close(self):
        self._logged_in = False
        if self._page and not self._page.is_closed():
            await self._page.close()
