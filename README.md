# GoodFoods WhatsApp Reservation Agent

An intelligent WhatsApp reservation assistant for multi-branch restaurants built with FastAPI, PostgreSQL, and Llama-3.1-8B. The bot handles natural language conversations, searches restaurants, checks availability, and manages reservations via WhatsApp.

# Link to Notion: 
https://www.notion.so/GoodFoods-Brain-Bot-3bab8c0216ad4fb0bfdbfa8103414438?source=copy_link

## Architecture

```
┌─────────────┐
│   Twilio    │  WhatsApp messages
│  Webhook    │ ────────────────┐
└─────────────┘                  │
                                  ▼
                         ┌─────────────────┐
                         │  FastAPI App    │
                         │  (routes_twilio)│
                         └────────┬────────┘
                                  │
                    ┌─────────────┴─────────────┐
                    │                           │
                    ▼                           ▼
         ┌──────────────────┐      ┌──────────────────────┐
         │ Session Store    │      │ Conversation         │
         │ (In-memory)      │      │ Orchestrator         │
         └──────────────────┘      └──────────┬───────────┘
                                               │
                                               ▼
                                    ┌──────────────────┐
                                    │  Llama-3.1-8B    │
                                    │  (HF Inference)  │
                                    └──────────┬───────┘
                                               │
                                               ▼
                                    ┌──────────────────┐
                                    │  Tool Registry   │
                                    │  - search_rest   │
                                    │  - create_reserv │
                                    │  - check_avail   │
                                    └──────────┬───────┘
                                               │
                                               ▼
                                    ┌──────────────────┐
                                    │  PostgreSQL      │
                                    │  + pgvector      │
                                    └──────────────────┘
```

## Features

- **Natural Language Processing**: Understands user queries like "book a table for 2 in Delhi tomorrow at 8 PM"
- **Restaurant Search**: Finds available branches with ratings, occupancy, and wait times
- **Reservation Management**: Creates reservations, manages waitlists, tracks user preferences
- **Multi-turn Conversations**: Maintains context across messages with session memory
- **Personalization**: Remembers user preferences (cuisine, favorite branches) for better recommendations
- **Vector Search**: Semantic search for queries like "cozy veg place" using pgvector

## Prerequisites

- Python 3.10+
- PostgreSQL 12+ with pgvector extension
- Hugging Face API key (for Llama-3.1-8B)
- Twilio account (for WhatsApp integration)

## Quick Start

### 1. Clone and Install

```bash
git clone <repository-url>
cd GoodFoods-brainBot
pip install -e .
```

### 2. Database Setup

```bash
# Create PostgreSQL database
createdb goodfoods

# Or using psql
psql -c "CREATE DATABASE goodfoods;"
```

### 3. Environment Configuration

Create a `.env` file in the project root:

```bash
# Application
APP_ENV=development

# Database
DATABASE_URL=postgresql://username:password@localhost:5432/goodfoods

# Hugging Face (Llama-3.1-8B)
HUGGINGFACE_API_KEY=your_hf_token_here
HUGGINGFACE_MODEL=meta-llama/Llama-3.1-8B
HUGGINGFACE_PROVIDER=featherless-ai

# Twilio (WhatsApp)
TWILIO_ACCOUNT_SID=your_account_sid
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886

# Optional: Embeddings (for vector search)
EMBEDDING_API_URL=https://api-inference.huggingface.co/models/sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_API_KEY=your_hf_token_here
```

### 4. Initialize Database

The database tables and pgvector extension are created automatically on first run. To seed sample data:

```bash
python -m app.db.seed_restaurants
```

### 5. Run the Server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The server will start on `http://localhost:8000`

### 6. Configure Twilio Webhook

1. Go to Twilio Console → WhatsApp Sandbox (or your WhatsApp number)
2. Set webhook URL: `https://your-domain.com/webhooks/twilio/whatsapp`
3. For local testing, use ngrok:
   ```bash
   ngrok http 8000
   # Use the ngrok URL in Twilio webhook
   ```

## Testing

### Health Check

```bash
curl http://localhost:8000/health
```

### Debug Endpoint (Test without WhatsApp)

```bash
curl -X POST http://localhost:8000/debug/brain \
  -H "Content-Type: application/json" \
  -d '{"message": "Find a restaurant for 2 people in Delhi at 8 PM"}'
```

### Simulate Twilio Webhook

```bash
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:+919876543210" \
  -d "Body=Hi, I want to book a table"
```

## Project Structure

```
GoodFoods-brainBot/
├── app/
│   ├── api/              # FastAPI routes (Twilio webhook, debug)
│   ├── core/             # Config, dependencies, session, booking state
│   ├── db/               # Models, seeding, user memory
│   ├── llm/              # LLM client, orchestrator, embeddings
│   ├── mcp/              # Tool registry and restaurant tools
│   └── main.py           # FastAPI app entrypoint
├── tests/                # Test suite
├── scripts/              # Utility scripts
├── pyproject.toml        # Dependencies
├── Dockerfile            # Container image
└── DEVELOPMENT_SUMMARY.md # Development history
```

## Key Components

- **ConversationOrchestrator**: Manages LLM calls and tool execution
- **BookingState**: Tracks conversation state (city, party_size, time) for deterministic behavior
- **Tool Registry**: MCP-style tool system (search_restaurants, create_reservation, etc.)
- **Session Store**: In-memory conversation history (can be swapped with Redis)
- **Vector Search**: Semantic restaurant matching using pgvector

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `HUGGINGFACE_API_KEY` | Yes | HF token for Llama model |
| `HUGGINGFACE_MODEL` | Yes | Model name (meta-llama/Llama-3.1-8B) |
| `HUGGINGFACE_PROVIDER` | Yes | Provider (featherless-ai) |
| `TWILIO_ACCOUNT_SID` | Yes | Twilio account SID |
| `TWILIO_AUTH_TOKEN` | Yes | Twilio auth token |
| `TWILIO_WHATSAPP_NUMBER` | Yes | Twilio WhatsApp number |
| `EMBEDDING_API_URL` | No | Embedding API endpoint (optional) |
| `APP_ENV` | No | Environment (development/production) |

## Docker Deployment

```bash
# Build image
docker build -t goodfoods-bot .

# Run container
docker run -p 8000:8000 --env-file .env goodfoods-bot
```

## Production Notes

- **Rate Limiting**: 20 requests per 60 seconds per phone number
- **Session Storage**: In-memory (sessions lost on restart). Use Redis for production.
- **Twilio Security**: Signature validation enabled in production
- **Logging**: Structured logging with request IDs for traceability

## Troubleshooting

**Database connection errors:**
- Ensure PostgreSQL is running and pgvector extension is installed
- Check `DATABASE_URL` format: `postgresql://user:pass@host:port/dbname`

**LLM not responding:**
- Verify `HUGGINGFACE_API_KEY` is valid
- Check HF API status and rate limits
- Review logs for specific error messages

**Twilio webhook not receiving messages:**
- Verify webhook URL is accessible (use ngrok for local testing)
- Check Twilio console for webhook delivery status
- Ensure signature validation is disabled in development

## Support

For detailed development history and changes, see [DEVELOPMENT_SUMMARY.md](DEVELOPMENT_SUMMARY.md)

