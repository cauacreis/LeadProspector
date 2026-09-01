# LeadProspector

**Autonomous AI agent for lead generation and conversion via WhatsApp**

An open-source, self-hosted platform that automatically discovers leads, qualifies them against your Ideal Customer Profile (ICP), and engages them through personalized WhatsApp conversations to book meetings and close deals.

## Features

- **Automated Lead Discovery** - Google Maps, LinkedIn, Apollo, Hunter, Clearbit, website crawling
- **AI-Powered Qualification** - LLM evaluates fit against your ICP with detailed reasoning
- **Multi-Channel Outreach** - WhatsApp (Baileys or Business API) + Email
- **Intelligent Conversations** - State machine with objection handling, human handoff
- **CRM Integration** - Built-in pipeline + HubSpot, Pipedrive sync
- **Analytics Dashboard** - Funnel, channel performance, template A/B testing
- **Fully Autonomous** - Runs 24/7 with scheduler, follows up automatically

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
                    LeadProspector Agent
├─────────────────────────────────────────────────────────────┤
│  Discovery  │ Qualification │ Conversation │ Communication  │
│  Engine     │ Engine        │ Engine       │ Layer          │
└─────────────┴───────────────┴──────────────┴────────────────┘
       │              │                │               │
       ▼              ▼                ▼               ▼
┌─────────────────────────────────────────────────────────────┐
│  Google Maps  │  LLM Scoring  │  State Machine │  WhatsApp   │
│  LinkedIn     │  Enrichment   │  Templates     │  (Baileys)  │
│  APIs         │  Intent Detect│  Objections    │  Email      │
│  Website      │               │  Human Handoff │  CRM Sync   │
└─────────────────────────────────────────────────────────────┘
```

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ (for WhatsApp Baileys)
- Docker (optional, for PostgreSQL/Redis)

### Installation

```bash
# Clone the repository
git clone https://github.com/cauacreis/LeadProspector.git
cd LeadProspector/leadprospector

# Install Python dependencies
pip install -e .

# Install WhatsApp bot dependencies
cd baileys-bot && npm install && cd ..

# Copy and configure environment
cp .env.example .env
# Edit .env with your API keys
```

### Configuration

Edit `.env` with your credentials:

```bash
# Required: OpenAI API key (or OpenRouter/Ollama)
OPENAI_API_KEY=sk-your-key

# Required for WhatsApp: Phone number in international format
WHATSAPP_PHONE_NUMBER=+5511999999999

# Optional: Enhanced discovery APIs
APOLLO_API_KEY=your-key
HUNTER_API_KEY=your-key

# Optional: CRM integrations
HUBSPOT_API_KEY=your-token
PIPEDRIVE_API_KEY=your-token
```

### Initialize Database

```bash
leadprospector init
```

### Run Discovery

```bash
# Find leads from Google Maps
leadprospector discover "SaaS companies in São Paulo" --sources google_maps --limit 20 --save
```

### Qualify Leads

```bash
# Qualify all new leads
leadprospector qualify --all-new --min-score 70
```

### Run Autonomous Agent

```bash
# Single cycle
leadprospector run

# Continuous mode (runs forever)
leadprospector run --continuous --interval 30
```

### Launch Dashboard

```bash
leadprospector dashboard
# Opens at http://localhost:8501
```

## WhatsApp Setup

### Option 1: Baileys (Recommended for Development)

Free, runs locally using WhatsApp Web protocol.

1. Run `leadprospector run` or `leadprospector outreach`
2. Scan QR code in terminal with your WhatsApp
3. Session persists in `./baileys_session`

### Option 2: WhatsApp Business API (Production)

Official Meta API with verified badge.

1. Create Meta Business Account
2. Set up WhatsApp Business API
3. Configure in `.env`:
   ```bash
   WHATSAPP_PROVIDER=business_api
   WHATSAPP_BUSINESS_API_TOKEN=your-access-token
   WHATSAPP_BUSINESS_API_PHONE_ID=your-phone-id
   ```

## Commands

| Command | Description |
|---------|-------------|
| `init` | Initialize database and seed knowledge base |
| `discover` | Find leads from sources |
| `qualify` | Score leads against ICP |
| `enrich` | Enrich leads with additional data |
| `outreach` | Send messages to qualified leads |
| `run` | Execute full autonomous pipeline |
| `dashboard` | Launch Streamlit analytics dashboard |
| `stats` | Show pipeline statistics |
| `export` | Export leads (CSV, JSON, Instantly, Smartlead) |
| `config-show` | Display current configuration |

## Project Structure

```
leadprospector/
├── leadprospector/
│   ├── __main__.py           # CLI entry point
│   ├── config.py             # Configuration management
│   ├── database/             # SQLAlchemy models & session
│   ├── discovery/            # Lead discovery engines
│   │   ├── google_maps.py    # Playwright-based scraper
│   │   ├── linkedin.py       # LinkedIn search
│   │   ├── apis.py           # Apollo, Hunter, Clearbit
│   │   └── website.py        # Website crawler
│   ├── qualification/        # Lead qualification
│   │   ├── icp.py            # ICP parsing & matching
│   │   ├── scorer.py         # AI lead scoring
│   │   └── enricher.py       # Data enrichment
│   ├── conversation/         # Conversation engine
│   │   ├── engine.py         # State machine
│   │   ├── templates.py      # Message templates
│   │   ├── objection_handler.py
│   │   └── human_handoff.py  # Escalation to humans
│   ├── channels/
│   │   └── whatsapp/         # WhatsApp integration
│   │       ├── baileys_bridge.py  # Python ↔ Node.js
│   │       ├── business_api.py    # Official API
│   │       └── session_manager.py
│   ├── crm/                  # Pipeline & integrations
│   ├── analytics/            # Metrics & dashboard
│   ├── knowledge/            # RAG knowledge base
│   └── scheduler/            # Automated jobs
├── baileys-bot/              # Node.js WhatsApp bot
├── config.yaml               # Configuration file
├── .env.example              # Environment template
├── docker-compose.yml        # Local development
├── docker-compose.prod.yml   # Production
├── Dockerfile
└── pyproject.toml
```

## Conversation Flow

### Low-Ticket Products (< $500)
```
Greeting → Quick Qualify (3 Qs) → Demo/Value → Soft Close → Payment Link
Timeline: 1-3 messages over 24-48 hours
Automation: 95%
```

### High-Ticket Products (> $500)
```
Greeting → Discovery Call Booking → Pre-call Research → Consultative Call
→ Proposal → Negotiation → Close
Timeline: 5-15 messages over 1-4 weeks
Automation: 60% (qualification, scheduling, follow-up)
```

## Templates

Built-in templates for each stage:
- `cold_opener_v1` - Initial contact
- `followup_v1` - 24h follow-up
- `email_followup_v1` - Email backup
- Objection handlers: price, time, competitor, trust, authority, need

Customize in `leadprospector/conversation/templates.py` or add to knowledge base.

## Knowledge Base

Seed with product info, FAQs, case studies, objection responses:

```bash
leadprospector init  # Seeds default knowledge
```

Add custom entries via API or directly in database.

## Deployment

### Docker Compose (Development)

```bash
docker-compose up -d
# API: http://localhost:8000
# Dashboard: http://localhost:8501
```

### Production

```bash
# Create secrets
echo "your-password" | docker secret create postgres_password -
echo "sk-your-key" | docker secret create openai_key -

docker-compose -f docker-compose.prod.yml up -d
```

## API Reference

### REST API (when running `uvicorn leadprospector.api:app`)

- `GET /api/health` - Health check
- `POST /api/leads` - Create lead
- `GET /api/leads` - List leads (filter by status)
- `PATCH /api/leads/{id}` - Update lead
- `POST /api/conversations` - Start conversation
- `POST /api/webhook/whatsapp` - WhatsApp webhook
- `GET /api/analytics` - Pipeline metrics

Full Swagger docs at `/api/docs`.

## Compliance

- **LGPD/GDPR**: Opt-out handling, data deletion, consent logs
- **WhatsApp ToS**: Rate limits, template approval, business hours
- **Email**: SPF/DKIM/DMARC, unsubscribe links, bounce handling

## Contributing

1. Fork the repository
2. Create feature branch
3. Make changes with tests
4. Run `ruff check . && mypy leadprospector`
5. Submit PR

## License

MIT License - see LICENSE file for details.

## Support

- Issues: GitHub Issues
- Discussions: GitHub Discussions
- Telegram: @leadprospector

---

Built with ❤️ for sales teams who want to automate prospecting and focus on closing.