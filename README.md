# Ireo — AI Business Operating System on WhatsApp 🤖

Ireo turns a WhatsApp chat into a full business back office for entrepreneurs in Africa.
Business owners talk to Ireo in plain language (or send photos or voice notes), and she
manages their catalog, takes payments, runs an online store, and reports on sales — no app
to install, no dashboard to learn.

## What it does

Ireo is a single AI agent that a business owner chats with on WhatsApp, plus a set of
customer-facing web surfaces (an online store, cart/checkout, and an analytics dashboard)
that Ireo generates and manages automatically.

### For the business owner (all via WhatsApp chat)

- **Onboarding** — Say what you do or send a photo; Ireo detects the business type,
  names the store, and themes it to match. Supports retail, food, services, creative,
  membership, digital, automotive, and many more business types.
- **Product & catalog management** — Send a product photo, Ireo identifies it and adds it
  with a name, price, category, and description. Update, delete, search, and de-duplicate
  products by chatting.
- **Inventory / stock** — Set exact counts, restock, record sales, or mark items as
  unlimited. Products auto-flag as out of stock at zero.
- **Product variants** — Combinatorial options (e.g. Size × Color) with per-variant price
  and stock.
- **Orders** — View, filter, and update order status (pending → confirmed → delivered →
  cancelled). Stock decrements automatically on delivery.
- **Payments** — Generate Paystack payment links for any product.
- **Discount codes** — Percentage or fixed codes with usage limits and expiry.
- **Marketing content** — Generate social captions and WhatsApp broadcast messages.
- **Scheduled broadcasts** — Schedule marketing messages to all customers (max 1/day),
  sent by a background scheduler.
- **Bookings / appointments** — For service businesses: set availability, book slots,
  confirm/complete/cancel.
- **Memberships** — Subscription tiers with members, for gyms, clubs, courses, etc.
- **CRM** — See customers, their total spend, and order counts.
- **Analytics** — Quick stats in chat (revenue, best sellers, low stock) or a link to the
  full web dashboard.

### For the business's customers (web)

- **Online storefront** — A public, themed store at `/store/{slug}` with product pages,
  search, and discount validation.
- **Cart & checkout** — Add to cart, update quantities, and check out.
- **Paystack payment** — Hosted checkout with callback and webhook confirmation.

### Analytics dashboard (web, OTP-protected)

- `/dashboard/{slug}` — Owner enters their phone number, receives a 6-digit OTP over
  WhatsApp, and gets revenue (today/week/month), recent orders, best sellers, stock
  alerts, and store visitor stats.

## How it works

Ireo's brain is a **LangGraph ReAct agent** (see [ireo_agent.py](app/agents/ireo_agent.py))
with ~40 tools (see [tools.py](app/agents/tools.py)). There's no regex or state machine —
the agent reads each message plus conversation history and decides which tools to call.

Inbound WhatsApp messages support **text, images, and voice notes** (voice is transcribed
with Gemini). See [webhook.py](app/routers/webhook.py).

### AI providers

- **Vision & agent reasoning + voice transcription** — Google Gemini (`gemini-2.5-flash`),
  which handles images and audio natively.
- **Text content generation** — CUDOS ASI Cloud (`google/gemma-4-31b-it`) via an
  OpenAI-compatible API.

See [ai_service.py](app/services/ai_service.py).

### Architecture

```
Customer web ─┐                         ┌─ Storefront  /store/{slug}
              │                         ├─ Cart/Checkout
Owner's phone ─┤                         ├─ Paystack callback/webhook
   (WhatsApp)  │                         └─ Dashboard  /dashboard/{slug} (OTP)
              ▼                         ▲
   Meta Cloud API → ngrok → FastAPI ────┤
                                        │
                              /webhook ─┘
                                   │
                          LangGraph ReAct Agent (Gemini)
                                   │  ~40 tools
                    ┌──────────────┼───────────────┐
                 Catalog        Payments        Store builder
                 Orders         Bookings        Marketing
                 Inventory      Memberships     Analytics / CRM
                                   │
                        SQLite (SQLAlchemy async)
                        Local filesystem (images)
```

## Tech stack

- **Backend**: FastAPI + Uvicorn
- **Agent**: LangGraph ReAct agent + LangChain
- **AI**: Google Gemini (vision/agent/voice) + CUDOS ASI Cloud Gemma-4 (text content)
- **Database**: SQLite via SQLAlchemy 2.0 (async, aiosqlite)
- **Payments**: Paystack
- **Messaging**: Meta WhatsApp Cloud API
- **Storefront/dashboard**: Server-rendered HTML (Jinja2) with per-business themes
- **Storage**: Local filesystem for product images

## Quick Start

### 1. Install dependencies

```bash
cd ireo
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Set up credentials

```bash
cp .env.example .env
# Edit .env with your actual credentials
```

You need:

| Variable | What it's for | Where to get it |
|----------|---------------|-----------------|
| `ASI_API_KEY` | Text content generation (Gemma-4) | [asicloud.cudos.org](https://asicloud.cudos.org) |
| `GEMINI_API_KEY` | Vision, agent reasoning, voice transcription | [Google AI Studio](https://aistudio.google.com) |
| `WHATSAPP_ACCESS_TOKEN` | Send/receive WhatsApp messages | Meta Developer Dashboard |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp sender identity | Meta Developer Dashboard |
| `WHATSAPP_VERIFY_TOKEN` | Webhook verification | Any secret string you choose |
| `PAYSTACK_SECRET_KEY` / `PAYSTACK_PUBLIC_KEY` | Payments | Paystack Dashboard |
| `BASE_URL` | Storefront links & payment callbacks | Your public URL (auto-detected from ngrok if left as localhost) |

### 3. Run the server

```bash
uvicorn app.main:app --reload --port 8000
```

The database initializes on startup and the broadcast scheduler starts automatically.

### 4. Expose with ngrok

```bash
ngrok http 8000
```

Ireo auto-detects the ngrok URL and uses it for storefront links and payment callbacks
when `BASE_URL` is still localhost.

### 5. Configure the WhatsApp webhook

1. [Meta for Developers](https://developers.facebook.com/) → Your App → WhatsApp → Configuration
2. Callback URL: `https://your-ngrok-url.ngrok-free.app/webhook`
3. Verify Token: same as `WHATSAPP_VERIFY_TOKEN` in your `.env`
4. Subscribe to: `messages`

### 6. Test it

Send "Hi" to your WhatsApp Business test number and follow the onboarding.

## HTTP endpoints

| Method & path | Purpose |
|---------------|---------|
| `GET/POST /webhook` | WhatsApp verification + inbound messages |
| `GET /store/{slug}` | Public storefront |
| `GET /store/{slug}/product/{id}` | Product page |
| `GET /store/{slug}/search` | Product search |
| `POST /store/{slug}/validate-discount` | Validate a discount code |
| `GET /store/{slug}/checkout/{id}` · `POST /store/{slug}/pay/{id}` | Single-product checkout & pay |
| `POST /store/{slug}/cart/*`, `GET /store/{slug}/cart` | Cart add/update/remove/view/count/checkout |
| `GET /paystack/callback` · `POST /paystack/webhook` | Payment confirmation |
| `POST /dashboard/{slug}/request-otp` · `verify-otp` · `logout` | Dashboard auth |
| `GET /dashboard/{slug}` · `GET /api/dashboard/{slug}/stats` | Dashboard page & stats |
| `GET /health` | Health check |

## Project layout

```
app/
  main.py                 FastAPI app, lifespan, router wiring
  config.py               Settings (.env), ngrok auto-detection
  agents/
    ireo_agent.py         LangGraph ReAct agent + system prompt
    tools.py              ~40 agent tools (catalog, orders, payments, ...)
    templates.py          Business-type templates
    catalog.py, payment.py
  services/
    ai_service.py         Gemini vision + ASI text generation
    whatsapp_service.py   Meta Cloud API client
    media_service.py      Download/store WhatsApp media
    scheduler_service.py  Background broadcast scheduler
    paystack_service.py   Paystack integration
    storefront_themes.py  Per-business-type theming
    state_manager.py
  routers/
    webhook.py            WhatsApp webhook + message handling
    storefront.py         Public store + checkout + Paystack
    cart.py               Cart & multi-item checkout
    dashboard.py          OTP-protected analytics dashboard
  models/
    database.py           SQLAlchemy models (~22 tables)
    schemas.py            Pydantic schemas
  prompts/                Vision & content prompts
  templates/              Jinja2 HTML (storefront, dashboard)
```
