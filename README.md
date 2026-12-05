# DocuQuery API — Multi-Tenant RAG Knowledge Assistant

A production-ready **Retrieval-Augmented Generation (RAG) REST API** built with **Django REST Framework**, **Qdrant Vector Search**, and **JWT Authentication**. Users can securely upload PDF documents, index them into isolated vector namespaces, and ask grounded natural-language questions with page-level source citations.

## Key Features
* **Multi-Tenant Isolation:** Strict user-level filtering at both the ORM level (owner=request.user) and Qdrant payload level (user_id), ensuring users can only query or delete their own documents.
* **JWT Authentication & Rate Limiting:** Stateless access/refresh token authentication (SimpleJWT) with per-user request throttling (30/minute).
* **Automated PDF Ingestion Pipeline:** Extracts text page-by-page using **PyMuPDF (itz)**, splits text into overlapping chunks with page metadata, generates 768-dimensional embeddings (Gemini 	ext-embedding-004 with deterministic local fallback), and indexes vectors into **Qdrant**.
* **Grounded Q&A with Citations & Caching:** Enforces anti-hallucination prompt rules with [Source: filename.pdf, Page X] citations, caches repeated queries (cached: true) to cut latency, and provides graceful extractive fallbacks when external LLM quotas are unavailable.
* **Automated Pytest Suite:** Unit and integration tests covering auth flows, file validation, tenant isolation, response caching, and LLM fallback behavior.

## Tech Stack
* **Backend:** Python 3.13, Django 5, Django REST Framework, SimpleJWT
* **Vector Database & Parsing:** Qdrant (qdrant-client), PyMuPDF (itz)
* **LLM & Embeddings:** Google Gemini API (google-genai) + Local Extractive Fallback
* **Testing & Deployment:** Pytest, pytest-django, Docker Compose

## Quickstart (Local Setup)
1. **Clone the repository & activate virtual environment:**
   \\\ash
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   \\\
2. **Configure environment variables:**
   Create a \.env\ file in the root directory:
   \\\env
   DEBUG=True
   SECRET_KEY=your-secret-key
   QDRANT_PATH=./qdrant_storage
   GEMINI_API_KEY=your-gemini-api-key # Optional: runs in local extractive mode if blank
   \\\
3. **Run migrations & start server:**
   \\\ash
   python manage.py migrate
   python manage.py runserver
   \\\
4. **Run automated tests:**
   \\\ash
   pytest -v
   \\\

## API Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| POST | /api/v1/auth/register/ | Public | Register a new user account |
| POST | /api/v1/auth/login/ | Public | Obtain JWT ccess and efresh tokens |
| GET / POST | /api/v1/documents/ | Bearer JWT | List user PDFs or upload & index a new PDF (max 10 MB) |
| DELETE | /api/v1/documents/<id>/ | Bearer JWT | Delete a user's document |
| POST | /api/v1/rag/ask/ | Bearer JWT | Ask a question over uploaded PDFs with citations & caching |
