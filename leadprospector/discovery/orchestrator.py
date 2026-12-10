import asyncio
from typing import Optional
from dataclasses import dataclass, field
from datetime import datetime
from loguru import logger

from leadprospector.config import settings
from leadprospector.discovery.base import RawLead, ScraperRegistry
from leadprospector.discovery.keyword_generator import get_search_strategies, SearchStrategy
from leadprospector.database import get_session
from leadprospector.database.models import Lead, LeadSource, LeadStatus
from leadprospector.crm import PipelineManager


@dataclass
class DiscoveryJob:
    strategy_name: str
    keyword: str
    source: str
    status: str = "pending"
    results_count: int = 0
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


@dataclass
class DiscoveryReport:
    total_strategies: int = 0
    total_keywords: int = 0
    total_leads_found: int = 0
    total_leads_saved: int = 0
    total_leads_qualified: int = 0
    jobs: list[DiscoveryJob] = field(default_factory=list)
    started_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    errors: list[str] = field(default_factory=list)


class DiscoveryOrchestrator:
    def __init__(self, max_concurrent: int = 3):
        self.max_concurrent = max_concurrent
        self.semaphore = asyncio.Semaphore(max_concurrent)
        self.report: Optional[DiscoveryReport] = None

    async def run_full_discovery(self, force_refresh_strategies: bool = False) -> DiscoveryReport:
        self.report = DiscoveryReport()
        
        logger.info("Starting full discovery cycle...")
        
        # Get search strategies
        strategies = await get_search_strategies()
        self.report.total_strategies = len(strategies)
        
        logger.info(f"Running {len(strategies)} search strategies")
        
        # Create jobs for each strategy/keyword/source combination
        jobs = []
        for strategy in strategies:
            for keyword in strategy.keywords:
                for source_name in strategy.sources:
                    scraper = ScraperRegistry.get(source_name)
                    if not scraper:
                        logger.warning(f"Scraper not found for source: {source_name}")
                        continue
                    
                    if not scraper.can_scrape(strategy.max_results_per_keyword):
                        logger.warning(f"Daily limit reached for {source_name}")
                        continue
                    
                    jobs.append(DiscoveryJob(
                        strategy_name=strategy.name,
                        keyword=keyword,
                        source=source_name,
                    ))
        
        self.report.total_keywords = len(jobs)
        logger.info(f"Created {len(jobs)} discovery jobs")
        
        # Run jobs with concurrency control
        await self._run_jobs(jobs)
        
        self.report.completed_at = datetime.utcnow()
        logger.info(f"Discovery complete: {self.report.total_leads_found} leads found, {self.report.total_leads_saved} saved")
        
        return self.report

    async def _run_jobs(self, jobs: list[DiscoveryJob]):
        async def run_job(job: DiscoveryJob):
            async with self.semaphore:
                await self._execute_job(job)

        # Run all jobs concurrently with semaphore limiting
        await asyncio.gather(*[run_job(job) for job in jobs], return_exceptions=True)

    async def _execute_job(self, job: DiscoveryJob):
        job.started_at = datetime.utcnow()
        job.status = "running"
        self.report.jobs.append(job)
        
        scraper = ScraperRegistry.get(job.source)
        if not scraper:
            job.status = "failed"
            job.error = f"Scraper not found: {job.source}"
            self.report.errors.append(job.error)
            return

        try:
            logger.info(f"Running job: {job.strategy_name} | {job.source} | '{job.keyword}'")
            
            leads = await scraper.search(job.keyword, limit=scraper.config.get("max_results_per_keyword", 10) if scraper.config else 10)
            
            job.results_count = len(leads)
            self.report.total_leads_found += len(leads)
            
            # Save leads to database
            saved = await self._save_leads(leads, job)
            self.report.total_leads_saved += saved
            
            job.status = "completed"
            logger.info(f"Job completed: {job.strategy_name} | {len(leads)} leads | {saved} saved")
            
        except Exception as e:
            job.status = "failed"
            job.error = str(e)
            self.report.errors.append(f"{job.strategy_name}: {e}")
            logger.error(f"Job failed: {job.strategy_name} | {e}")
        
        finally:
            job.completed_at = datetime.utcnow()

    async def _save_leads(self, leads: list[RawLead], job: DiscoveryJob) -> int:
        if not leads:
            return 0

        saved = 0
        async with get_session() as session:
            pipeline = PipelineManager(session)
            
            for raw_lead in leads:
                try:
                    # Check if lead already exists
                    existing = None
                    if raw_lead.email:
                        result = await session.execute(
                            Lead.__table__.select().where(Lead.email == raw_lead.email)
                        )
                        existing = result.scalar_one_or_none()
                    elif raw_lead.phone:
                        result = await session.execute(
                            Lead.__table__.select().where(Lead.phone == raw_lead.phone)
                        )
                        existing = result.scalar_one_or_none()
                    elif raw_lead.linkedin_url:
                        result = await session.execute(
                            Lead.__table__.select().where(Lead.linkedin_url == raw_lead.linkedin_url)
                        )
                        existing = result.scalar_one_or_none()

                    if existing:
                        # Update existing lead with new data
                        self._update_lead(existing, raw_lead, job)
                        saved += 1
                    else:
                        # Create new lead
                        lead_data = self._raw_lead_to_dict(raw_lead, job)
                        new_lead = await pipeline.create_lead(lead_data)
                        saved += 1

                except Exception as e:
                    logger.error(f"Failed to save lead: {e}")

            await session.commit()

        return saved

    def _raw_lead_to_dict(self, raw: RawLead, job: DiscoveryJob) -> dict:
        return {
            "source": LeadSource(raw.source) if raw.source in [s.value for s in LeadSource] else LeadSource.MANUAL,
            "source_id": raw.source_id,
            "email": raw.email,
            "phone": raw.phone,
            "whatsapp": raw.whatsapp,
            "linkedin_url": raw.linkedin_url,
            "first_name": raw.first_name,
            "last_name": raw.last_name,
            "full_name": raw.full_name,
            "title": raw.title,
            "company": raw.company,
            "company_domain": raw.company_domain,
            "industry": raw.industry,
            "company_size": raw.company_size,
            "location": raw.location,
            "country": raw.country,
            "raw_data": {
                **(raw.raw_data or {}),
                "discovery_job": {
                    "strategy": job.strategy_name,
                    "keyword": job.keyword,
                    "source": job.source,
                },
            },
        }

    def _update_lead(self, lead: Lead, raw: RawLead, job: DiscoveryJob):
        # Update with new info (don't overwrite existing unless empty)
        if raw.email and not lead.email:
            lead.email = raw.email
        if raw.phone and not lead.phone:
            lead.phone = raw.phone
        if raw.whatsapp and not lead.whatsapp:
            lead.whatsapp = raw.whatsapp
        if raw.linkedin_url and not lead.linkedin_url:
            lead.linkedin_url = raw.linkedin_url
        if raw.title and not lead.title:
            lead.title = raw.title
        if raw.company and not lead.company:
            lead.company = raw.company
        if raw.company_domain and not lead.company_domain:
            lead.company_domain = raw.company_domain
        if raw.industry and not lead.industry:
            lead.industry = raw.industry
        if raw.company_size and not lead.company_size:
            lead.company_size = raw.company_size
        if raw.location and not lead.location:
            lead.location = raw.location
        if raw.country and not lead.country:
            lead.country = raw.country
        
        # Merge raw data
        if raw.raw_data:
            lead.raw_data = {**(lead.raw_data or {}), **raw.raw_data}
            # Track discovery jobs
            if "discovery_jobs" not in lead.raw_data:
                lead.raw_data["discovery_jobs"] = []
            lead.raw_data["discovery_jobs"].append({
                "strategy": job.strategy_name,
                "keyword": job.keyword,
                "source": job.source,
                "timestamp": datetime.utcnow().isoformat(),
            })

    async def run_single_strategy(self, strategy_name: str) -> DiscoveryReport:
        """Run a single named strategy."""
        strategies = await get_search_strategies()
        strategy = next((s for s in strategies if s.name == strategy_name), None)
        
        if not strategy:
            raise ValueError(f"Strategy not found: {strategy_name}")
        
        self.report = DiscoveryReport()
        self.report.total_strategies = 1
        
        jobs = []
        for keyword in strategy.keywords:
            for source_name in strategy.sources:
                scraper = ScraperRegistry.get(source_name)
                if scraper and scraper.can_scrape(strategy.max_results_per_keyword):
                    jobs.append(DiscoveryJob(
                        strategy_name=strategy.name,
                        keyword=keyword,
                        source=source_name,
                    ))
        
        self.report.total_keywords = len(jobs)
        await self._run_jobs(jobs)
        self.report.completed_at = datetime.utcnow()
        
        return self.report


async def run_discovery_cycle() -> DiscoveryReport:
    """Main entry point for scheduled discovery runs."""
    orchestrator = DiscoveryOrchestrator(max_concurrent=settings.discovery.daily_limit // 50 or 3)
    return await orchestrator.run_full_discovery()


async def run_strategy_by_name(strategy_name: str) -> DiscoveryReport:
    """Run a specific strategy by name."""
    orchestrator = DiscoveryOrchestrator(max_concurrent=3)
    return await orchestrator.run_single_strategy(strategy_name)