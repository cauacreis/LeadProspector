import asyncio
import sys
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from loguru import logger

from leadprospector.config import settings, load_config_from_yaml
from leadprospector.database import init_db, close_db
from leadprospector.discovery import (
    discover_leads, ScraperRegistry, 
    get_search_strategies, run_discovery_cycle, run_strategy_by_name
)
from leadprospector.qualification import qualify_lead, enrich_lead
from leadprospector.conversation import conversation_engine
from leadprospector.channels.whatsapp import whatsapp_manager, session_manager
from leadprospector.crm import PipelineManager, create_pipeline_manager
from leadprospector.analytics import get_analytics
from leadprospector.scheduler import scheduler
from leadprospector.knowledge import seed_knowledge_base

app = typer.Typer(name="leadprospector", help="Autonomous AI agent for lead generation and conversion")
console = Console()


def setup_logging(level: str = "INFO"):
    logger.remove()
    logger.add(sys.stderr, level=level, format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>")


@app.command()
def init(
    config: Optional[Path] = typer.Option(None, "--config", "-c", help="Path to config.yaml"),
    reset: bool = typer.Option(False, "--reset", help="Reset database"),
):
    """Initialize the database and seed knowledge base."""
    setup_logging()

    if config and config.exists():
        global settings
        settings = load_config_from_yaml(config)
        console.print(f"[green]Loaded config from {config}[/green]")

    async def _init():
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
            task = progress.add_task("Initializing database...", total=None)
            await init_db()
            progress.update(task, description="Seeding knowledge base...")
            await seed_knowledge_base()
            progress.update(task, description="Done!")

    asyncio.run(_init())
    console.print("[green]✓ Initialization complete![/green]")


@app.command()
def discover(
    query: str = typer.Argument(..., help="Search query (e.g., 'SaaS companies in São Paulo')"),
    sources: str = typer.Option("google_maps", "--sources", "-s", help="Comma-separated sources"),
    limit: int = typer.Option(10, "--limit", "-l", help="Max leads to find"),
    save: bool = typer.Option(False, "--save", help="Save leads to database"),
):
    """Discover leads from various sources."""
    setup_logging()
    source_list = [s.strip() for s in sources.split(",")]

    async def _discover():
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
            task = progress.add_task(f"Searching {sources} for '{query}'...", total=None)
            leads = await discover_leads(query, source_list, limit)
            progress.update(task, description=f"Found {len(leads)} leads")

        if not leads:
            console.print("[yellow]No leads found[/yellow]")
            return

        table = Table(title=f"Discovered Leads ({len(leads)})")
        table.add_column("Source", style="cyan")
        table.add_column("Name/Company", style="green")
        table.add_column("Title", style="yellow")
        table.add_column("Email", style="blue")
        table.add_column("Phone", style="magenta")

        for lead in leads:
            table.add_row(
                lead.source,
                lead.company or lead.full_name or "N/A",
                lead.title or "N/A",
                lead.email or "N/A",
                lead.phone or "N/A",
            )

        console.print(table)

        if save:
            await init_db()
            async with create_pipeline_manager() as pipeline:
                for lead in leads:
                    lead_data = {
                        "source": lead.source,
                        "source_id": lead.source_id,
                        "email": lead.email,
                        "phone": lead.phone,
                        "whatsapp": lead.whatsapp,
                        "linkedin_url": lead.linkedin_url,
                        "first_name": lead.first_name,
                        "last_name": lead.last_name,
                        "full_name": lead.full_name,
                        "title": lead.title,
                        "company": lead.company,
                        "company_domain": lead.company_domain,
                        "industry": lead.industry,
                        "company_size": lead.company_size,
                        "location": lead.location,
                        "country": lead.country,
                        "raw_data": lead.raw_data,
                    }
                    await pipeline.create_lead(lead_data)
            console.print("[green]✓ Leads saved to database[/green]")

    asyncio.run(_discover())


@app.command()
def qualify(
    lead_id: Optional[str] = typer.Argument(None, help="Lead ID to qualify"),
    all_new: bool = typer.Option(False, "--all-new", help="Qualify all new leads"),
    min_score: int = typer.Option(70, "--min-score", help="Minimum ICP score"),
):
    """Qualify leads against ICP."""
    setup_logging()

    async def _qualify():
        await init_db()
        async with create_pipeline_manager() as pipeline:
            if lead_id:
                lead = await pipeline.get_lead(lead_id)
                if not lead:
                    console.print(f"[red]Lead {lead_id} not found[/red]")
                    return
                leads = [lead]
            elif all_new:
                leads = await pipeline.get_leads_by_status(settings.database.models.LeadStatus.NEW, limit=100)
            else:
                console.print("[red]Specify --lead-id or --all-new[/red]")
                return

            if not leads:
                console.print("[yellow]No leads to qualify[/yellow]")
                return

            with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
                task = progress.add_task(f"Qualifying {len(leads)} leads...", total=len(leads))

                for lead in leads:
                    raw_lead = type('RawLead', (), {
                        'email': lead.email, 'phone': lead.phone, 'whatsapp': lead.whatsapp,
                        'first_name': lead.first_name, 'last_name': lead.last_name,
                        'full_name': lead.full_name, 'title': lead.title, 'company': lead.company,
                        'company_domain': lead.company_domain, 'industry': lead.industry,
                        'company_size': lead.company_size, 'location': lead.location,
                        'country': lead.country, 'raw_data': lead.raw_data,
                    })()

                    score, reasoning, details = await qualify_lead(raw_lead)

                    lead.icp_score = score
                    lead.qualification_notes = reasoning
                    lead.updated_at = lead.updated_at

                    if score >= min_score:
                        lead.status = settings.database.models.LeadStatus.QUALIFIED
                        console.print(f"[green]✓ {lead.full_name or lead.company}: {score:.0f} - QUALIFIED[/green]")
                    else:
                        lead.status = settings.database.models.LeadStatus.LOST
                        lead.disqualification_reason = f"Low ICP score: {score}"
                        console.print(f"[red]✗ {lead.full_name or lead.company}: {score:.0f} - DISQUALIFIED[/red]")

                    progress.advance(task)

            console.print("[green]✓ Qualification complete[/green]")

    asyncio.run(_qualify())


@app.command()
def enrich(
    lead_id: Optional[str] = typer.Argument(None, help="Lead ID to enrich"),
    all_new: bool = typer.Option(False, "--all-new", help="Enrich all new leads"),
):
    """Enrich leads with additional data."""
    setup_logging()

    async def _enrich():
        await init_db()
        async with create_pipeline_manager() as pipeline:
            if lead_id:
                lead = await pipeline.get_lead(lead_id)
                if not lead:
                    console.print(f"[red]Lead {lead_id} not found[/red]")
                    return
                leads = [lead]
            elif all_new:
                leads = await pipeline.get_leads_by_status(settings.database.models.LeadStatus.NEW, limit=100)
            else:
                console.print("[red]Specify --lead-id or --all-new[/red]")
                return

            if not leads:
                console.print("[yellow]No leads to enrich[/yellow]")
                return

            with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
                task = progress.add_task(f"Enriching {len(leads)} leads...", total=len(leads))

                for lead in leads:
                    raw_lead = type('RawLead', (), {
                        'email': lead.email, 'phone': lead.phone, 'whatsapp': lead.whatsapp,
                        'first_name': lead.first_name, 'last_name': lead.last_name,
                        'full_name': lead.full_name, 'title': lead.title, 'company': lead.company,
                        'company_domain': lead.company_domain, 'industry': lead.industry,
                        'company_size': lead.company_size, 'location': lead.location,
                        'country': lead.country, 'raw_data': lead.raw_data,
                    })()

                    enriched = await enrich_lead(raw_lead)

                    lead.email = enriched.email or lead.email
                    lead.phone = enriched.phone or lead.phone
                    lead.whatsapp = enriched.whatsapp or lead.whatsapp
                    lead.linkedin_url = enriched.linkedin_url or lead.linkedin_url
                    lead.first_name = enriched.first_name or lead.first_name
                    lead.last_name = enriched.last_name or lead.last_name
                    lead.title = enriched.title or lead.title
                    lead.company = enriched.company or lead.company
                    lead.company_domain = enriched.company_domain or lead.company_domain
                    lead.industry = enriched.industry or lead.industry
                    lead.company_size = enriched.company_size or lead.company_size
                    lead.location = enriched.location or lead.location
                    lead.country = enriched.country or lead.country
                    if enriched.raw_data:
                        lead.raw_data = {**(lead.raw_data or {}), **(enriched.raw_data or {})}

                    progress.advance(task)

            console.print("[green]✓ Enrichment complete[/green]")

    asyncio.run(_enrich())


@app.command()
def outreach(
    lead_id: Optional[str] = typer.Argument(None, help="Lead ID to contact"),
    campaign: Optional[str] = typer.Option(None, "--campaign", help="Campaign name"),
    channel: str = typer.Option("whatsapp", "--channel", help="Channel: whatsapp, email"),
    template: str = typer.Option("cold_opener_v1", "--template", "-t", help="Template name"),
    max_leads: int = typer.Option(10, "--max", help="Max leads to contact"),
):
    """Send outreach messages to leads."""
    setup_logging()

    async def _outreach():
        await init_db()

        if not await whatsapp_manager.start():
            console.print("[red]Failed to start WhatsApp[/red]")
            return

        async with create_pipeline_manager() as pipeline:
            if lead_id:
                lead = await pipeline.get_lead(lead_id)
                if not lead:
                    console.print(f"[red]Lead {lead_id} not found[/red]")
                    return
                leads = [lead]
            else:
                leads = await pipeline.get_leads_by_status(settings.database.models.LeadStatus.QUALIFIED, limit=max_leads)

            if not leads:
                console.print("[yellow]No qualified leads to contact[/red]")
                return

            console.print(f"[cyan]Contacting {len(leads)} leads via {channel}...[/cyan]")

            for lead in leads:
                variables = {
                    "first_name": lead.first_name or "lá",
                    "company": lead.company or "sua empresa",
                    "title": lead.title or "sua posição",
                    "product_name": settings.product.name,
                    "product_description": settings.product.description,
                    "low_ticket_price": settings.product.pricing_low_ticket,
                    "high_ticket_price": settings.product.pricing_high_ticket,
                    "value_props": "\n".join(f"• {v}" for v in settings.product.value_props),
                }

                sent = await session_manager.send_message(lead, template, variables)

                if sent:
                    lead.status = settings.database.models.LeadStatus.CONTACTED
                    lead.last_contact_at = lead.last_contact_at
                    lead.conversation_count += 1
                    console.print(f"[green]✓ Sent to {lead.full_name or lead.company}[/green]")
                else:
                    console.print(f"[red]✗ Failed to send to {lead.full_name or lead.company}[/red]")

            await whatsapp_manager.stop()
            console.print("[green]✓ Outreach complete[/green]")

    asyncio.run(_outreach())


@app.command()
def run(
    campaign: Optional[str] = typer.Option(None, "--campaign", help="Campaign name"),
    continuous: bool = typer.Option(False, "--continuous", "-c", help="Run continuously"),
    interval: int = typer.Option(30, "--interval", help="Interval in minutes for continuous mode"),
):
    """Run the full autonomous pipeline."""
    setup_logging("DEBUG")

    console.print(Panel.fit(
        f"[bold]LeadProspector Autonomous Agent[/bold]\n"
        f"Product: {settings.product.name}\n"
        f"WhatsApp: {settings.whatsapp.provider} ({settings.whatsapp.phone_number})\n"
        f"Mode: {'Continuous' if continuous else 'Single run'}",
        title="Starting",
    ))

    async def _run():
        await init_db()

        if not await whatsapp_manager.start():
            console.print("[red]Failed to start WhatsApp[/red]")
            return

        scheduler.start()

        if continuous:
            console.print("[cyan]Running in continuous mode. Press Ctrl+C to stop.[/cyan]")
            try:
                while True:
                    await asyncio.sleep(interval * 60)
            except KeyboardInterrupt:
                console.print("\n[yellow]Stopping...[/yellow]")
        else:
            await _run_single_cycle()

        scheduler.stop()
        await whatsapp_manager.stop()
        await close_db()

    async def _run_single_cycle():
        console.print("[cyan]Running single cycle...[/cyan]")

        leads = await discover_leads("SaaS companies", settings.discovery.sources, 20)
        console.print(f"Discovered {len(leads)} leads")

        qualified = 0
        for raw_lead in leads:
            score, reasoning, details = await qualify_lead(raw_lead)
            if score >= settings.qualification.min_score:
                qualified += 1
                console.print(f"[green]Qualified: {raw_lead.company} ({score:.0f})[/green]")
            else:
                console.print(f"[dim]Disqualified: {raw_lead.company} ({score:.0f})[/dim]")

        console.print(f"[green]Cycle complete: {qualified} qualified out of {len(leads)}[/green]")

    asyncio.run(_run())


@app.command()
def dashboard(port: int = typer.Option(8501, "--port", "-p", help="Port for dashboard")):
    """Launch the Streamlit analytics dashboard."""
    import subprocess
    dashboard_path = Path(__file__).parent / "analytics" / "dashboard.py"
    subprocess.run(["streamlit", "run", str(dashboard_path), "--server.port", str(port)])


@app.command()
def stats(days: int = typer.Option(30, "--days", "-d", help="Days to analyze")):
    """Show pipeline statistics."""
    setup_logging()

    async def _stats():
        data = await get_analytics(days)

        overview = data["overview"]
        console.print(Panel.fit(
            f"Total Leads: {overview['total_leads']}\n"
            f"New ({days}d): {overview['new_leads_period']}\n"
            f"Reply Rate: {overview['reply_rate_pct']:.1f}%\n"
            f"Qualification Rate: {overview['qualification_rate_pct']:.1f}%\n"
            f"Conversion Rate: {overview['conversion_rate_pct']:.1f}%",
            title="Overview",
        ))

        table = Table(title="Funnel")
        table.add_column("Stage", style="cyan")
        table.add_column("Count", style="green")
        for stage in data["funnel"]["funnel"]:
            table.add_row(stage["stage"], str(stage["count"]))
        console.print(table)

    asyncio.run(_stats())


@app.command()
def export(
    format: str = typer.Option("csv", "--format", "-f", help="Format: csv, json, instantly, smartlead"),
    status: Optional[str] = typer.Option(None, "--status", help="Filter by status"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output file"),
):
    """Export leads to file."""
    setup_logging()

    async def _export():
        await init_db()
        from leadprospector.crm.export import export_leads
        from leadprospector.database.models import LeadStatus

        status_enum = LeadStatus(status) if status else None
        result = await export_leads(format, status=status_enum)

        if output:
            output.write_text(result)
            console.print(f"[green]✓ Exported to {output}[/green]")
        else:
            console.print(result)

    asyncio.run(_export())


@app.command()
def config_show():
    """Show current configuration."""
    console.print(Panel.fit(
        f"Product: {settings.product.name}\n"
        f"ICP: {settings.icp.description}\n"
        f"Discovery Sources: {settings.discovery.sources}\n"
        f"WhatsApp Provider: {settings.whatsapp.provider}\n"
        f"AI Provider: {settings.ai.provider} ({settings.ai.model})\n"
        f"Database: {settings.crm.type}",
        title="Configuration",
    ))


@app.command()
def strategies(
    show_keywords: bool = typer.Option(False, "--keywords", "-k", help="Show keywords for each strategy"),
):
    """List all AI-generated search strategies."""
    setup_logging()

    async def _strategies():
        strategies = await get_search_strategies()

        table = Table(title=f"Search Strategies ({len(strategies)})")
        table.add_column("Name", style="cyan")
        table.add_column("Priority", style="yellow")
        table.add_column("Sources", style="green")
        table.add_column("Description", style="white")
        table.add_column("Keywords", style="blue")

        for s in strategies:
            kw_display = ", ".join(s.keywords[:3]) + ("..." if len(s.keywords) > 3 else "")
            if not show_keywords:
                kw_display = f"{len(s.keywords)} keywords"
            
            table.add_row(
                s.name,
                str(s.priority),
                ", ".join(s.sources),
                s.description[:60] + "..." if len(s.description) > 60 else s.description,
                kw_display,
            )

        console.print(table)

    asyncio.run(_strategies())


@app.command()
def discover_full(
    force_refresh: bool = typer.Option(False, "--refresh", help="Regenerate AI strategies"),
    max_concurrent: int = typer.Option(3, "--concurrent", "-c", help="Max concurrent jobs"),
):
    """Run full autonomous discovery cycle with AI-generated strategies."""
    setup_logging()

    async def _discover_full():
        await init_db()
        console.print("[cyan]Starting full discovery cycle with AI strategies...[/cyan]")
        
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
            task = progress.add_task("Generating strategies...", total=None)
            from leadprospector.discovery.orchestrator import DiscoveryOrchestrator
            orchestrator = DiscoveryOrchestrator(max_concurrent=max_concurrent)
            progress.update(task, description="Running discovery...")
            report = await orchestrator.run_full_discovery(force_refresh_strategies=force_refresh)
        
        console.print(Panel.fit(
            f"Strategies: {report.total_strategies}\n"
            f"Keywords: {report.total_keywords}\n"
            f"Leads Found: {report.total_leads_found}\n"
            f"Leads Saved: {report.total_leads_saved}\n"
            f"Duration: {(report.completed_at - report.started_at).total_seconds():.0f}s",
            title="Discovery Complete",
        ))
        
        if report.errors:
            console.print(f"[yellow]Errors: {len(report.errors)}[/yellow]")
            for err in report.errors[:5]:
                console.print(f"  - {err}")

    asyncio.run(_discover_full())


@app.command()
def discover_strategy(
    strategy_name: str = typer.Argument(..., help="Strategy name to run"),
):
    """Run a specific discovery strategy by name."""
    setup_logging()

    async def _discover_strategy():
        await init_db()
        console.print(f"[cyan]Running strategy: {strategy_name}[/cyan]")
        
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
            task = progress.add_task(f"Running {strategy_name}...", total=None)
            report = await run_strategy_by_name(strategy_name)
            progress.update(task, description="Complete!")
        
        console.print(Panel.fit(
            f"Keywords: {report.total_keywords}\n"
            f"Leads Found: {report.total_leads_found}\n"
            f"Leads Saved: {report.total_leads_saved}",
            title=f"Strategy: {strategy_name}",
        ))

    asyncio.run(_discover_strategy())


@app.command()
def apollo_enrich(
    email: Optional[str] = typer.Option(None, "--email", help="Email to enrich"),
    linkedin_url: Optional[str] = typer.Option(None, "--linkedin", help="LinkedIn URL to enrich"),
    domain: Optional[str] = typer.Option(None, "--domain", help="Company domain to enrich"),
):
    """Enrich person/company using Apollo.io."""
    setup_logging()

    if not any([email, linkedin_url, domain]):
        console.print("[red]Provide --email, --linkedin, or --domain[/red]")
        return

    async def _apollo_enrich():
        await init_db()
        from leadprospector.discovery.apis import ApolloScraper
        
        apollo = ApolloScraper()
        
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
            task = progress.add_task("Enriching with Apollo...", total=None)
            
            if email:
                lead = await apollo.enrich_person(email=email)
            elif linkedin_url:
                lead = await apollo.enrich_person(linkedin_url=linkedin_url)
            elif domain:
                company = await apollo.enrich_company(domain)
                if company:
                    console.print(f"[green]Company enriched: {company.get('name')}[/green]")
                    console.print(f"  Domain: {company.get('domain')}")
                    console.print(f"  Employees: {company.get('estimated_num_employees')}")
                    console.print(f"  Industry: {company.get('industry')}")
                    console.print(f"  Tech Stack: {[t.get('name') for t in company.get('technologies', [])[:5]]}")
                    console.print(f"  Funding: {company.get('funding_data', {}).get('total_funding')}")
                return
            
            progress.update(task, description="Complete!")
        
        if lead:
            console.print(f"[green]Person enriched:[/green]")
            console.print(f"  Name: {lead.first_name} {lead.last_name}")
            console.print(f"  Title: {lead.title}")
            console.print(f"  Company: {lead.company}")
            console.print(f"  Email: {lead.email}")
            console.print(f"  Phone: {lead.phone}")
            console.print(f"  LinkedIn: {lead.linkedin_url}")
            console.print(f"  Tech Stack: {lead.raw_data.get('tech_stack', [])[:5]}")
            console.print(f"  Intent Signals: {lead.raw_data.get('intent_signals', {})}")
        else:
            console.print("[yellow]No data found[/yellow]")

    asyncio.run(_apollo_enrich())


if __name__ == "__main__":
    app()