# VoiceCart

VoiceCart is an academic English, Telugu, and Hindi voice shopping assistant prototype. Product discovery uses a local fake product API backed by a replaceable JSON dataset. No Amazon or Flipkart credentials or external shopping API access are used. Payments, checkout, orders, and returns remain simulated in the prototype.

## What it does

- Shows a greeting, visible language selection, and a central voice Start button.
- Uses browser speech recognition that ends a turn after a pause. English, Telugu, and Hindi speech recognition and internet-backed spoken replies are supported. Say “switch to Hindi”, “switch to Telugu”, or “switch to English” to change language by voice. Typed input is always available.
- Uses Gemini for complex requests and tries a local Ollama model if Gemini is unavailable. Simple recommendations and explicit confirmations use local rules.
- Uses LangGraph to evaluate each result before continuing, asking for a choice, suggesting alternatives, or stopping.
- Saves and restores each account's conversation. Clear chat history removes messages but keeps that account's order, return, feedback, and preference records.
- Supports email/password accounts and Google sign-in, with separate customer and admin roles.
- Searches and compares products from the local JSON dataset through the fake product API; prepares demo checkout quotes, confirms demo purchases and returns, tracks demo orders, and collects feedback.

## How a request moves through VoiceCart

```mermaid
flowchart TD
    U[Voice or text] --> L[Load this shopper's conversation]
    L --> S[Correct speech when appropriate]
    S --> I[Supervisor identifies the shopping goal]
    I --> P[Planning agent checks the proposed tools]
    P --> A[Run one specialist]
    A --> R{Reflection agent checks the result}
    R -->|Verified product| A
    R -->|Missing item, budget or stock problem| B[Replanning agent]
    R -->|Several possible purchases| B
    B -->|Suggest alternatives or ask for a choice| A
    R -->|Answer or approval prompt| E[Reply and stop]
    I -->|Model unavailable| F[Recovery agent]
    A -->|Tool error| F
    F -->|Simple local search| P
    F -->|Retry a temporary read failure once| A
    F -->|Cannot safely continue| E
```

The supervisor proposes a goal and tools. The planner limits each turn to a supported shopping task. For example, a purchase can use **Catalog → Checkout**. The catalog checks pack size, stock and total price. Only a single eligible product ID can advance to a quote. The customer sees the product, quantity, total, delivery address and payment method before deciding.

An approval starts a separate turn. VoiceCart checks the original reply against the pending action for that customer and conversation. A conditional database update claims it once. A new shopping goal replaces the previous request and releases any unfinished quote. Clearing chat history removes messages only.

## Agents

| Agent | Responsibility |
| --- | --- |
| Transcript correction | Repair likely speech recognition errors while preserving approval replies |
| Supervisor | Interpret intent and propose the first action using recent conversation context |
| Planning | Check which steps the goal permits and carry forward budget, quantity and weight |
| Catalog | Search and compare products from the local fake API dataset |
| Recommendation | Rank up to three available options using this shopper's history and feedback |
| Checkout | Check stock, quantity, address and payment choice before preparing a five-minute quote |
| Confirmation | Resolve an explicitly accepted or declined purchase, return or deletion |
| Order tracking | Look up the signed-in shopper's orders and preview an order deletion |
| Returns | Check eligibility and prepare a confirmed return request |
| Feedback | Ask for and save a spoken or typed rating and optional comment |
| Clarification | Ask for missing or unclear information |
| Reflection | Evaluate specialist outcomes and product IDs before continuing |
| Replanning | Replace a blocked step with a request for clarification or related suggestions |
| Recovery | Retry safe reads or offer a limited local fallback when a service fails |

The graph allows at most two replans and one retry of a temporary catalog or recommendation failure per turn. It never automatically retries a write. It logs agent names, timing and decision reasons. The planning and reflection checks use application rules and structured results. A model cannot approve an order.

**Picks for you** ranks available items by the categories and product types in recent confirmed orders, then rating and price. It also checks recent low-rated feedback for explicit dislikes such as `avoid basmati`. With no shopping history the starting order is rating and price. Suggestions are computed locally. A suggested replacement always needs a new choice.

After a numbered recommendation, say `order the second one` to request a quote. When VoiceCart has already asked which item you want to order, `the second one`, `दूसरा वाला`, or `రెండోది` selects it. VoiceCart saves the displayed IDs, quantity, weight and budget with the conversation and rechecks the chosen item. It checks stock and reserves it in a single SQLite transaction. Selecting an option still requires a separate yes or no at the quote.

## Setup on Windows

Install dependencies with `uv`:

```powershell
uv venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
if (-not (Test-Path .env)) { New-Item -ItemType File -Path .env }
```

Add your Gemini API key to `.env` as `GEMINI_API_KEY`. Auto mode tries Gemini, then Ollama at `OLLAMA_BASE_URL` using `VOICECART_QWEN_MODEL` (default `qwen3.5:4b`). Set that variable to an empty value to select `VOICECART_JARVIS_MODEL` instead. Gemini has a 12-second timeout. Ollama uses a shorter planning prompt and a 45-second timeout to allow for CPU inference. If both providers fail, simple requests such as `show rice` can still use the local catalog.

### Firebase Authentication

Firebase Authentication manages email/password accounts and Google sign-in. The app verifies Firebase ID tokens with the Firebase Admin SDK before using the Firebase UID to scope conversations, preferences, and demo commerce records. Passwords are never stored by VoiceCart. The signed-in account's name, role and join date appear in the sidebar.

To connect a Firebase project:

1. Create a Firebase project and add a Web app. Enable **Email/Password** and **Google** under Authentication → Sign-in method, and add `localhost` under Authentication → Settings → Authorized domains.
2. Copy the Web app's API key, Auth domain, project ID, and app ID into `.env` as `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`, and `FIREBASE_APP_ID`.
3. Create a Firebase Admin service account key for local development and save the JSON file as `.firebase/service-account.json`. That folder is excluded from Git. Set `FIREBASE_SERVICE_ACCOUNT_PATH` if you save it elsewhere. For Google Cloud deployments, use Application Default Credentials instead of a downloaded key.
4. Set `VOICECART_ADMIN_EMAILS` to a comma-separated list of emails that should receive the admin role. Other users are customers. A verified Firebase custom claim `role=admin` also grants the admin role.
5. Restart the app with `uv run --no-sync --python .venv\Scripts\python.exe -m streamlit run app.py`.

Firebase's JavaScript SDK performs password and Google sign-in in the browser, then the server validates the returned ID token. Firebase Admin token verification requires project credentials; do not commit the service account JSON file. Firebase handles identity while SQLite continues to store VoiceCart conversations and demo commerce data.

## Local fake product API

Product search calls `FakeProductAPI`, a local API-shaped service that reads `data/products.json`. It supports product listing, keyword search, product lookup by ID, and paginated responses. Search results display the product image from the dataset when its URL is valid and reachable. The catalog adapter converts API responses into the product records used by the agents and demo checkout.

The current `data/products.json` contains the 116 products you supplied, with English `name`, Telugu `name_te`, and Hindi `name_hi`. Use this shape when adding or replacing records:

```json
{
  "products": [
    {
      "id": "item-001",
      "name": "Product name",
      "name_te": "తెలుగు product name",
      "name_hi": "हिंदी product name",
      "category": "Category",
      "price_inr": 499,
      "rating": 4.2,
      "stock": 10,
      "delivery_days": 3,
      "description": "Short description",
      "aliases": ["common search term", "తెలుగు పేరు"]
    }
  ]
}
```

Required fields are `id`, `name`, and `price_inr`. Add `stock` for checkout; products without it can still be searched, but cannot be ordered. `name_te`, `name_hi`, `category`, `rating`, `delivery_days`, `description`, and `aliases` are optional. Aliases can include alternate spellings or Telugu, Hindi, and English search terms. Search checks the names, category, subcategory, brand, description, tags, and aliases. Orders save an expected delivery date using the product's `delivery_days`; when that field is missing, the prototype estimates five calendar days. To use a different JSON file, set `VOICECART_PRODUCT_DATASET` in `.env`.

This is a local mock API, not a network server. Its small API interface is isolated from the agents, so a future HTTP API client can replace it without changing the shopping flow. Demo purchases use the prices and stock in the local dataset; no real purchase or payment occurs.

Start the app:

```powershell
uv run streamlit run app.py
```

The assistant uses Gemini Flash-Lite. Voice recognition works best in Chrome or Edge. It uses an internet-backed browser service; offline voice support is not included.

## Demo walkthrough

1. Choose English, Telugu, or Hindi and tap **Start**. The app speaks a greeting, then listens until a pause. You can also say “switch to Hindi”, “switch to Telugu”, or “switch to English”.
2. Set a demo delivery address in the sidebar. Select **Picks for you** or try `recommend rice under ₹800`, `₹800 तक चावल सुझाओ`, or `₹800 లోపు బియ్యం సూచించండి`.
3. Try `show rice`, `compare rice and millet`, or `order premium basmati rice`. Try `show jasmine rice` to see related suggestions if that variety is missing.
4. Review the quote and say/type `yes` to confirm or `no` to cancel.
5. The assistant returns the demo order ID and delivery status, then asks for a rating from 1 to 5 and an optional comment.
6. Try `track my order` or `return my order`; returns require eligibility and explicit confirmation.
7. The app restores chat history on later visits. **Clear chat history** preserves commerce records.

To simulate a declined payment, set `VOICECART_MOCK_PAYMENT_RESULT=declined` before launching Streamlit. Do not enter real card, bank, or UPI details.

## Agent checks

The tests create temporary SQLite databases and use the mock payment provider. Run the offline agent and Streamlit checks from the project folder in PowerShell.

```powershell
uv run python -m unittest discover -s tests -v
```

To include the configured model services and speech synthesis, use the following command. These checks send synthetic shopping requests and sample replies to the configured services and may consume API quota. Leave `VOICECART_LOCAL_TESTS` unset if Ollama is unavailable.

```powershell
$env:VOICECART_LIVE_TESTS = "1"
$env:VOICECART_LOCAL_TESTS = "1"
try {
    uv run python -m unittest discover -s tests -v
} finally {
    Remove-Item Env:VOICECART_LIVE_TESTS, Env:VOICECART_LOCAL_TESTS -ErrorAction SilentlyContinue
}
```

The UI tests use a synthetic customer session and a simulated browser transcript. They do not sign in to a real Firebase account or record a microphone. The live lifecycle check marks its temporary order as delivered before requesting a return.

## Project structure

```text
VoiceCart/
├── app.py
├── voicecart/
│   ├── agent/                 # LLM supervisor, LangGraph flow, and specialist agents
│   ├── config/                # Environment-backed settings
│   ├── domain/                # Typed domain values
│   ├── integrations/          # Local fake product API and mock payment adapter
│   ├── repositories/          # SQLite persistence
│   ├── schemas/               # Structured LLM outputs
│   ├── services/              # LLM, assistant, and commerce services
│   ├── speech/                # Text-to-speech adapter
│   └── ui/voice_component/     # Voice button, browser STT, and automatic listening
├── data/                      # Product dataset and local SQLite database
└── tests/                     # Offline, Streamlit and opt-in service checks
```

## Data and limits

SQLite stores chat text, pending confirmations, demo address, orders, returns, preferences, and submitted feedback. Voice recordings are not saved by VoiceCart. Clear chat history preserves pending confirmations and commerce records.

Product search and demo checkout use the local JSON dataset. Product prices and stock are illustrative and may be replaced with the dataset you provide. Payment, checkout, order status, and returns are simulated. Speech recognition and speech synthesis require internet access. Authentication and cloud model access also need connectivity.
