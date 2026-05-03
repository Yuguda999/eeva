# Eeva — WhatsApp AI Marketing Assistant 🤖

Your AI marketer on WhatsApp. Send business photos, get marketing content instantly.

## What it does

1. **You send images** of your products/business on WhatsApp
2. **Eeva analyzes** what you sell using Gemma-4 vision AI
3. **Eeva generates** social media captions + WhatsApp broadcast messages
4. **You iterate** — change tone, target audience, or get more content

## Quick Start

### 1. Install Dependencies

```bash
cd eeva
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Set Up Credentials

```bash
cp .env.example .env
# Edit .env with your actual credentials
```

You need:
- **ASI_API_KEY** — from [asicloud.cudos.org](https://asicloud.cudos.org)
- **WHATSAPP_ACCESS_TOKEN** — from Meta Developer Dashboard
- **WHATSAPP_PHONE_NUMBER_ID** — from Meta Developer Dashboard
- **WHATSAPP_VERIFY_TOKEN** — any secret string you choose

### 3. Run the Server

```bash
uvicorn app.main:app --reload --port 8000
```

### 4. Expose with ngrok

```bash
ngrok http 8000
```

### 5. Configure WhatsApp Webhook

1. Go to [Meta for Developers](https://developers.facebook.com/) → Your App → WhatsApp → Configuration
2. Set Callback URL: `https://your-ngrok-url.ngrok-free.app/webhook`
3. Set Verify Token: same as `WHATSAPP_VERIFY_TOKEN` in your `.env`
4. Subscribe to: `messages`

### 6. Test It!

Send "Hi" to your WhatsApp Business test number.

## Commands

| Command | What it does |
|---------|-------------|
| Send images | Eeva analyzes your business |
| `yes` | Generate marketing content |
| `more` | Get fresh content |
| `change tone to luxury` | Regenerate with different tone |
| `target students` | Change target audience |
| `reset` | Start over |

## Architecture

```
WhatsApp → ngrok → FastAPI → Message Router → State Machine
                                    ↓
                              AI Service (CUDOS Gemma-4)
                                    ↓
                              Response → WhatsApp
```

## Tech Stack

- **Backend**: FastAPI + Uvicorn
- **AI**: CUDOS ASI Cloud (Gemma-4-31b-it) — vision + content
- **Database**: SQLite (local dev)
- **Storage**: Local filesystem
- **WhatsApp**: Meta Cloud API
