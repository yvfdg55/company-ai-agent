# Company AI Agent

Local Autonomous AI Agent for WhatsApp with Arabic and English support.

## Features

- Arabic, English, and Egyptian Arabic support
- Qwen3 through Ollama
- Excel and Google Sheets data sources
- Customer conversation memory with SQLite
- Optional MySQL analytics store for centralized reporting
- Automatic customer registration
- Multilingual semantic search and RAG-style retrieval
- Controlled tool calling
- Product price calculation
- Support ticket creation
- Preliminary order drafts for staff review
- WhatsApp Cloud API webhook integration
- Meta webhook signature verification
- Per-customer locking and daily message limits
- Explainable automatic recommendations for operations
- Management chat for customer and sales questions
- Explainable marketing recommendation engine
- Local diagnostics and language tests

## Analytics and MySQL

SQLite remains the default local database, so the agent can run without MySQL. The optional `mysql_analytics.py` module adds a central MySQL store with tables for customers, products, customer events, orders, and tickets. The analytics layer produces customer totals, locations, products, event types, orders, tickets, daily/hourly activity, monthly sales, sales by place, top customers, and deterministic recommendations with a priority, action, and measured reason.

The management interface can answer questions such as:

- How many customers are registered?
- Who is the best customer and how much did they purchase?
- Which place has the highest sales?
- What are the sales totals by month or by place?
- What actions do you recommend?

## Marketing recommendations

The project now includes a dependency-light recommendation engine in `recommendation_engine.py`. It provides:

- RFM recency/frequency/monetary scoring and segments: VIP, loyal, new, price-sensitive, and at-risk.
- Product-pair association rules with support, confidence, and lift; this is the small-data baseline for FP-Growth/Apriori.
- Content-based product recommendations for customers with limited history.
- Transparent purchase-propensity and churn-risk scores.
- Marketing actions with priority, reason, confidence, and `approval_required=true`.
- MySQL schema for `order_items`, `marketing_campaigns`, `campaign_results`, and `recommendations`.

The production upgrade path is to train CatBoost/LightGBM models when labeled purchase data is sufficient, then add uplift modeling and contextual bandits after campaign results are collected. The system does not send campaigns, change prices, or alter inventory automatically.

Recommendations do not make purchases, send broadcasts, or change inventory automatically. They are suggestions for human review.

Install the optional connector:

```bash
pip install mysql-connector-python
```

Configure these environment variables only in the runtime environment; never commit passwords or customer data:

```env
MYSQL_ANALYTICS_ENABLED=false
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=company_agent
MYSQL_USER=company_agent
MYSQL_PASSWORD=
```

In the notebook, run `initialize_mysql_analytics()` after configuring MySQL. Use `get_mysql_analysis(days=30)` to return the snapshot and explainable recommended actions. If MySQL is disabled or unavailable, the local SQLite agent continues to work.

## Jupyter Notebook

The complete implementation is organized as separate cells in [`company_ai_agent.ipynb`](./company_ai_agent.ipynb).
The final cells contain the optional MySQL analytics setup, synchronization helpers, and analysis functions.

## Configuration

Copy the environment settings into a `.env` file and configure the required values before running the agent. Do not commit real API tokens, secrets, service-account files, or customer data.

Required integrations include:

- Ollama with the configured Qwen3 model
- An Excel file or Google Sheets service account
- WhatsApp Cloud API credentials

### Any external AI API

The customer agent supports any provider that implements the OpenAI-compatible
`POST /chat/completions` contract. This includes OpenAI-compatible gateways and
services such as OpenRouter, Groq, Together, Azure-compatible endpoints, and
private company APIs. Set the provider and endpoint in the server environment;
the dashboard only stores form values locally and never uploads secrets:

```env
CUSTOMER_AGENT_PROVIDER=external_api
CUSTOMER_AGENT_API_URL=https://api.example.com/v1
CUSTOMER_AGENT_API_KEY_ENV=CUSTOMER_AGENT_API_KEY
CUSTOMER_AGENT_API_MODEL=your-model-name
CUSTOMER_AGENT_API_TIMEOUT=60
CUSTOMER_AGENT_API_KEY=replace-this-only-in-the-runtime-environment
```

The URL may be either a base URL such as `https://api.example.com/v1` or the
full `.../chat/completions` URL. The API key is read using the variable named
by `CUSTOMER_AGENT_API_KEY_ENV`, sent only in the outbound request, and never
returned by the dashboard or written to GitHub. The agent sends the ranked
company-data context in the user message so the external model can answer
grounded customer questions. The Arabic customer-service and product-marketing
system prompt is defined in `app/agents/prompts.py` and is used by both Ollama
and the external API provider. It welcomes customers, answers general questions,
recommends available products politely, and forbids invented prices or policies.
For external providers it can be overridden with `CUSTOMER_AGENT_SYSTEM_PROMPT`
in the runtime environment. Restart the Flask process after changing `.env`.

## Local startup

Run the notebook cells in order, test the local agent, configure the WhatsApp credentials, then call:

```python
start_company_agent()
```

The Flask webhook listens on port `5000` by default.

## Preview

`preview_app.py` provides a safe Gradio preview with separate tables for customers, products, locations, time periods, events, customer purchases, monthly sales, place sales, and recommendations. It includes a management chat tab and a marketing recommendation tab showing RFM segments, product associations, and approval-required actions. The preview does not connect to WhatsApp or a real MySQL server and does not store real secrets.

## Project status

This project is an initial local autonomous-agent implementation intended for controlled business operations and human review of preliminary orders.

## Management Agent

`management_agent.py` adds a separate read-only management agent. It reuses `mysql_analytics.py` for KPIs and operational recommendations and `recommendation_engine.py` for explainable customer and product recommendations. MySQL is the default provider; set `MANAGEMENT_DATA_PROVIDER=sqlite` to use the local SQLite database when central analytics are unavailable.

Example:

```python
from management_agent import ManagementAgent

agent = ManagementAgent()
report = agent.analyze(days=30)
print(report["recommendations"])
print(agent.answer("ما التوصيات الإدارية؟", days=30))
```

The management agent is read-only: it does not send campaigns, change prices or inventory, confirm orders, or perform other business actions. Every recommendation is marked for human review. When Ollama is unavailable, deterministic grounded answers remain available with `agent.answer(question, use_llm=False)`.

### Management HTTP API

To expose the read-only management agent through Flask, set `MANAGEMENT_API_ENABLED=true`, use `MANAGEMENT_DATA_PROVIDER=sqlite` for the local database, and set a strong `MANAGEMENT_AUTH_TOKEN`. Send the token as `Authorization: Bearer <token>` or `X-Management-Token: <token>`:

```bash
curl -H "Authorization: Bearer $MANAGEMENT_AUTH_TOKEN" \
  http://127.0.0.1:5000/management/health

curl -X POST -H "Authorization: Bearer $MANAGEMENT_AUTH_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"question":"كم عدد العملاء؟","use_llm":false}' \
  http://127.0.0.1:5000/management/answer
```

The endpoints are read-only and require a non-empty management token. They return analytics and recommendations but cannot approve orders, send campaigns, change prices, or change inventory.

## Agent Platform Foundation

The new `app/` package is the foundation for the company-wide agent platform. It currently includes shared settings, domain models, central policies, an SQLite audit log, a constrained tool registry, product tools, reviewable customer actions, and the first `CustomerAgent`. The customer agent is deliberately limited to product lookup, price-tool integration, support-ticket requests, and reviewable order drafts.

The foundation is tested with direct Python tests in `tests/test_foundation.py`. The environment used for development does not include pytest, so the same scenarios were also executed through a standalone Python test run. WhatsApp transport and the Ollama orchestration layer will be connected after these shared contracts are stabilized.

The next integration layer is now present: `app/data/company.py` loads company records from Excel, `app/llm/ollama.py` provides grounded Ollama responses, `app/channels/whatsapp.py` verifies and parses WhatsApp Cloud API events, and `app/runtime.py` connects the channel to `CustomerAgent` with duplicate-message protection. The channel sender is still not activated against real credentials until the runtime configuration is explicitly tested.

The standalone Flask Webhook is in `app/server.py`:

```bash
python -m app.server
```

It exposes `GET /health`, `GET /webhook` for Meta verification, and `POST /webhook` for signed WhatsApp events. The local test suite verifies signature validation, challenge verification, response delivery through a fake channel, and duplicate-message protection. Real startup requires `WHATSAPP_TOKEN`, `PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, and a readable `company.xlsx` file.

For local setup, copy [`.env.example`](./.env.example) to `.env`, install [the requirements](./requirements.txt), and run the no-network smoke test:

```bash
cp .env.example .env
pip install -r requirements.txt
python scripts/smoke_test.py
```

The real local launcher is `python scripts/run_webhook.py`; it refuses to start when the required WhatsApp credentials or company data are missing.

### Graphical control center

The Flask server now serves a responsive Arabic control center at `/dashboard`. It includes an overview with live SQLite counts, channel status, conversations, unified data sources, integrations, and a dedicated API settings page. The interface supports light and dark themes and remembers the selected theme.

The API settings form is intentionally safe for a repository-based deployment: secret fields are saved only in the current browser for preview and are never sent back to the server or committed to Git. For real operation, copy the values into the server's `.env` file, then restart the application. The dashboard does not expose secret values through `/api/dashboard/summary`.

The **Data** page is operational rather than a mockup. It reads the current
product catalog from the configured company data and lets an authorized
operator add a product through `POST /api/dashboard/products`. New records are
stored in the SQLite database, become available to the running customer agent
immediately, and are loaded again when the agent restarts. When
`MANAGEMENT_AUTH_TOKEN` is configured, product creation requires the same
management token.

The same page also supports bulk entry through `POST /api/dashboard/products/import`.
Paste a JSON array of products, or an object with a `data`/`records` array;
valid rows are saved and invalid rows are reported without stopping the import.

External data files can be uploaded from the same page in CSV, XLSX, or XLSM
format through `POST /api/dashboard/products/import-file`. Uploads are limited
to 10 MB, parsed in memory, validated, and stored as normalized product rows;
the original file is not committed or retained by the application. The file must
contain a product name and numeric price; category, stock, and description are
optional. Products saved in SQLite can be deleted from the table through
`DELETE /api/dashboard/products/<id>`; the deletion also removes the product
from the running agent.

The Data page also accepts company policy and FAQ knowledge files through
`POST /api/dashboard/policies/import-file`. Use CSV, XLSX, or XLSM with either
`السؤال` and `الإجابة` columns or `title` and `content` columns; `التصنيف` or
`category` is optional. The records are stored in `company_policy_data` and
included in the grounded context sent to the selected model. This is live
context, not fine-tuning. The dashboard provides a **تدريب النموذج على بيانات
السياسات** button that validates and registers a completed policy-context
preparation run in `policy_training_runs`, then displays the record count and
completion signal. Since Ollama and OpenAI-compatible APIs do not expose a
common fine-tuning operation through this application, the button does not
claim to modify model weights.

The page does not claim that a source is connected merely because its card is
visible. It reports zero records as unconnected and can synchronize a real
JSON source when the server is configured with `DATA_API_URL` (the endpoint may
return an array, or an object containing `data`/`records`):

```env
DATA_API_URL=https://your-data-service.example/v1/products
DATA_API_KEY_ENV=COMPANY_DATA_API_KEY
DATA_API_TIMEOUT=20
COMPANY_DATA_API_KEY=keep-this-only-in-the-runtime-environment
```

Use **مزامنة المصدر** on the Data page. The response records are validated for
product name and numeric price, stored in SQLite, and made available to the
running agent. API keys are read only from the server environment.

### Telegram

The same customer agent can reply through Telegram. Create a bot with BotFather, set `TELEGRAM_BOT_TOKEN`, and choose a long random `TELEGRAM_WEBHOOK_SECRET`. The application accepts Telegram updates at `POST /telegram/webhook` and validates the `X-Telegram-Bot-Api-Secret-Token` header before processing them.

```env
TELEGRAM_BOT_TOKEN=123456:replace_me
TELEGRAM_WEBHOOK_SECRET=replace_with_a_long_random_secret
```

After deploying the application at an HTTPS URL, register the webhook:

```bash
curl -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  -d "url=https://your-domain.example/telegram/webhook" \
  -d "secret_token=$TELEGRAM_WEBHOOK_SECRET"
```

WhatsApp and Telegram can be enabled together. Both channels use the same customer agent, database, duplicate-message protection, reviewable order drafts, and support-ticket tools. Telegram text messages are limited to the Bot API's 4096-character message size when sent.

Company product data must include `Product Name` and `Price`; `Stock`, `Category`, `Updated`, and `Description` are optional. The validator rejects empty product names and invalid or negative prices. To create a separate local sample workbook without overwriting a real file, run `python scripts/create_sample_company.py`; it creates [sample_company.xlsx](./sample_company.xlsx).

## Unified Data Layer

`app/data/manager.py` and `app/data/connectors.py` provide the unified data layer. They normalize rows, documents, OCR text, transcripts, and API objects into `UnifiedRecord` objects that retain source, type, structured fields, metadata, confidence, and stable IDs. The connectors support Excel, CSV, JSON, SQLite, MySQL, PDF, DOCX, images, audio, video, and JSON HTTP APIs.

Examples:

```python
from app.data.manager import DataSourceManager

manager = DataSourceManager()
manager.ingest_file("products.xlsx", data_type="product")
manager.ingest_file("menu.jpg", data_type="menu", ocr=my_ocr_function)
manager.ingest_file("customer_call.wav", transcriber=my_transcriber)
manager.ingest_api("https://example.test/products", data_type="product", headers={"Authorization": "Bearer ..."})
results = manager.search("السعر والمنتجات")
```

OCR and speech-to-text are deliberately injected adapters. This keeps the core package usable without heavyweight model downloads and prevents the system from claiming that an image or audio file is searchable when no extractor has been configured. API ingestion accepts JSON objects, arrays, or a `data`/`records` array and is read-only.

## Development, tests, and operational limits

Install runtime and development dependencies with:
```bash
python -m pip install -r requirements-dev.txt
pytest -q
python scripts/smoke_test.py
```
GitHub Actions runs the same `pytest -q` and no-network smoke test on pushes and pull requests. Tests use temporary SQLite databases and fakes; they do not call WhatsApp, Ollama, MySQL, or any external API.

Company search is a dependency-light lexical hybrid: Arabic diacritic removal and common-letter normalization are combined with token overlap, exact-phrase boosting, and TF-IDF cosine ranking. It is not an embedding system and does not claim semantic vector retrieval. `CustomerAgent` passes the highest-ranked records to Ollama for grounded answers when Ollama is healthy; if Ollama is unavailable or errors, it returns a safe deterministic fallback.

`create_support_ticket` and `save_order_draft` persist to SQLite tables (`support_tickets` and `order_drafts`) with review status and UTC timestamps. Both always return `approval_required=true`; neither confirms an order or performs payment. Pass an explicit `database` path in integrations, or use `DATABASE` for the default local path.

Audit details are sanitized before storage: secret/token/password/API-key fields and payment/card/bank fields are redacted, and long string values are truncated. This is a logging safeguard, not a substitute for encryption or access control.

Management roles remain restricted by routing policy. If `MANAGEMENT_AUTH_TOKEN` is non-empty, a matching token must also be supplied to `AgentOrchestrator.dispatch(..., actor_role="manager", auth_token=...)`; a role string alone is rejected. Keep the token only in the runtime environment and never commit it. The Flask server also provides authenticated, read-only management health and answer endpoints when `MANAGEMENT_API_ENABLED=true`.

Ollama, WhatsApp Cloud API, Google Sheets, and MySQL are optional runtime integrations. Real credentials, customer data, and production service availability are required for those integrations; the local tests intentionally do not validate network connectivity. Review all drafts and tickets with a human before taking business action.
