# DocChat AI — Chat with Your Documents (with Paid Credits)

DocChat AI is a full-stack RAG (Retrieval-Augmented Generation) web application where users can sign up, upload PDF documents (notes, syllabi, or policy manuals), and ask questions answered strictly from their uploaded PDFs. Every new user receives **5 free credits**, and users can buy additional credit packs using **Razorpay (TEST mode only)**.

- **Live App (Render):** https://docchat-ai-z8s9.onrender.com
- **API Docs (Swagger):** https://docchat-ai-z8s9.onrender.com/docs

> **Important Note on Payments:** All payment flows in this project run strictly in **Razorpay TEST Mode**. No real money is charged.

---

## Features

- **JWT Authentication**: User registration, login, password hashing with `passlib`/`bcrypt`, and protected API routes.
- **PDF Upload & Management**: Upload PDFs (max 10 MB, validated by extension, MIME type, and `%PDF` magic bytes), view uploaded documents, and delete documents (removes both SQL metadata and ChromaDB vectors).
- **RAG Pipeline (Gemini + ChromaDB)**:
  - Extracts text with `pypdf`, splits into ~500-word overlapping chunks (50-word overlap).
  - Embeds chunks using Google Gemini and stores vectors in ChromaDB tagged with `document_id` and `user_id` metadata.
  - Retrieves the top 4 relevant chunks from the user's selected PDF only, answers strictly from context, and returns source excerpts alongside the answer.
  - LLM integration is isolated in [app/services/llm_service.py](app/services/llm_service.py) so Gemini can easily be swapped for OpenAI later.
- **Credits System**:
  - New users receive 5 free credits (`+5` logged in `credit_transactions`).
  - Each question deducts 1 credit atomically (`-1` logged in `credit_transactions`).
  - When credits reach `0`, `POST /chat/ask` returns `402 Payment Required` (`INSUFFICIENT_CREDITS`), prompting the frontend to show the Buy Credits screen.
- **Razorpay Payments (TEST Mode)**:
  - Credit packs defined in [app/config.py](app/config.py): **20 credits (₹49)**, **60 credits (₹129)**, **150 credits (₹249)**.
  - Backend order creation, HMAC-SHA256 Checkout signature verification, idempotent double-payment protection, and webhook handling (`payment.captured`, `payment.failed`).
- **Vanilla Frontend**: Clean HTML, CSS, and JavaScript (`fetch` API) pages for Login/Register, Dashboard, Chat, Buy Credits, and Payment/Credit History.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy |
| Database | SQLite (development), PostgreSQL (Render production) |
| Auth | JWT (`python-jose`), password hashing (`passlib` + `bcrypt`) |
| RAG & Vector DB | `pypdf`, ChromaDB, Google Gemini (`google-genai`) |
| Payments | Razorpay Python SDK & Checkout.js (**TEST mode**) |
| Frontend | Plain HTML, CSS, JavaScript (`fetch` API) |
| Testing & Tools | `pytest`, `httpx`, Postman (`postman_collection.json`) |

---

## Architecture Diagram

```mermaid
flowchart LR
    U[Browser: Plain HTML/CSS/JS] -->|JWT + REST| API[FastAPI Backend]
    API -->|Users, Docs, Chats, Payments, Credits| SQL[(SQLite / PostgreSQL)]
    API -->|Embed & Generate Answer| LLM[Google Gemini API]
    API -->|Store & Query Vectors| VDB[(ChromaDB)]
    U -->|Checkout Modal| RZP[Razorpay TEST Checkout]
    RZP -->|Signature & Webhook| API
```

---

## Project Structure

```text
├── app/
│   ├── main.py                  # FastAPI entry point, lifespan DB init, frontend mount
│   ├── config.py                # Env settings + CREDIT_PACKS config
│   ├── database.py              # SQLAlchemy engine (SQLite dev / PostgreSQL prod)
│   ├── models/                  # SQLAlchemy tables (users, documents, chat_messages, payments, credit_transactions)
│   ├── schemas/                 # Pydantic request & response validation
│   ├── routers/                 # auth, documents, chat, payments endpoints
│   ├── services/                # llm_service.py, rag_service.py, payment_service.py
│   └── utils/                   # security.py (JWT/bcrypt), file_validation.py
├── frontend/                    # Vanilla HTML/CSS/JS pages
├── tests/                       # Automated pytest suite (10 tests)
├── .env.example                 # Environment variable template
├── postman_collection.json      # Postman API testing collection
├── render.yaml                  # Render deployment blueprint
└── requirements.txt             # Python dependencies
```

---

## Local Setup Steps

1. **Create and activate a Python 3.11 virtual environment**
   ```bash
   python3.11 -m venv .venv
   source .venv/bin/activate   # On Windows: .venv\Scripts\activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and fill in:
   - `JWT_SECRET_KEY` (generate one with `python -c "import secrets; print(secrets.token_hex(32))"`)
   - `GEMINI_API_KEY` (from Google AI Studio)
   - `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` (from Razorpay Dashboard → **Test Mode**)

4. **Run the application**
   ```bash
   uvicorn app.main:app --reload
   ```
   - Web App: `http://127.0.0.1:8000`
   - Interactive API Docs (Swagger): `http://127.0.0.1:8000/docs`

---

## Environment Variables

| Variable | Description | Example / Default |
|---|---|---|
| `APP_NAME` | Application display name | `DocChat AI` |
| `DATABASE_URL` | SQLAlchemy DB connection string | `sqlite:///./docchat.db` |
| `JWT_SECRET_KEY` | Secret key for signing JWTs | *(32+ byte random hex)* |
| `JWT_ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token expiry duration | `60` |
| `GEMINI_API_KEY` | Google Gemini API key | `your-gemini-api-key` |
| `GEMINI_CHAT_MODEL` | Gemini model for answers | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | Gemini embedding model | `gemini-embedding-001` |
| `RAZORPAY_KEY_ID` | Razorpay **TEST** Key ID | `rzp_test_...` |
| `RAZORPAY_KEY_SECRET` | Razorpay **TEST** Key Secret | `...` |
| `RAZORPAY_WEBHOOK_SECRET` | Razorpay webhook signing secret | `...` |
| `CHROMA_PERSIST_DIR` | Local folder for ChromaDB storage | `./chroma_db` |

---

## API Endpoint List

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | No | Health & database connectivity check |
| `POST` | `/auth/register` | No | Create account + grant 5 free credits |
| `POST` | `/auth/login` | No | Authenticate and receive JWT token |
| `GET` | `/auth/me` | JWT | Get current user profile and credits |
| `POST` | `/documents/upload` | JWT | Upload PDF (max 10 MB), chunk & index in ChromaDB |
| `GET` | `/documents` | JWT | List current user's uploaded documents |
| `DELETE` | `/documents/{document_id}` | JWT | Delete document from SQL & ChromaDB |
| `POST` | `/chat/ask` | JWT | Ask a question (top 4 chunks, costs 1 credit) |
| `GET` | `/chat/history/{document_id}` | JWT | Get Q&A history for a document |
| `GET` | `/payments/packs` | No | List available credit packs & Razorpay Key ID |
| `POST` | `/payments/create-order` | JWT | Create Razorpay order and save `"created"` payment |
| `POST` | `/payments/verify` | JWT | Verify signature & idempotently add credits |
| `POST` | `/payments/webhook` | Signature | Handle `payment.captured` & `payment.failed` webhooks |
| `GET` | `/payments/history` | JWT | List current user's Razorpay payment orders |
| `GET` | `/payments/credits-history` | JWT | List credit balance and transaction ledger |

---

## Running Tests & Postman

### Automated `pytest` Suite
```bash
pytest -v
```
Tests run against an isolated temporary SQLite database and temporary ChromaDB directory (with Gemini and Razorpay calls mocked offline), covering auth, document validation, user isolation, RAG credit deduction, `402` out-of-credits behavior, Razorpay signature verification, webhook handling, and double-payment protection.

### Postman Collection
Import [postman_collection.json](postman_collection.json) into Postman. Running **Login**, **Upload PDF**, and **Create Razorpay Order** automatically saves `jwt_token`, `document_id`, and `order_id` to collection variables.

---

## Deploying to Render

1. Push this repository to GitHub (make sure `.env` is ignored by `.gitignore`).
2. In Render, click **New → Blueprint** and connect your repository (it reads [render.yaml](render.yaml)), or create a **Web Service** + **PostgreSQL** database manually:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Add your environment variables (`GEMINI_API_KEY`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `JWT_SECRET_KEY`, `DATABASE_URL`) in the Render dashboard.
4. *(Note for Render Free Tier)*: Attach a persistent disk for `CHROMA_PERSIST_DIR` if you want ChromaDB vectors to survive container restarts.

---

## Screenshots

### Login & Register
![Login & Register](docs/screenshots/login.png)

### Dashboard (PDF Upload & Documents List)
![Dashboard](docs/screenshots/dashboard.png)

### RAG Chat with Source Chunks
![Chat with Sources](docs/screenshots/chat.png)

### Buy Credits (Razorpay TEST Mode)
![Buy Credits](docs/screenshots/buy-credits.png)
