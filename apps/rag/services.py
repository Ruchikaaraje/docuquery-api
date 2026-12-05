import hashlib
import math
import uuid
import fitz  # PyMuPDF
from django.conf import settings
from django.core.cache import cache
from google import genai
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, MatchValue, PointStruct, VectorParams

COLLECTION_NAME = "docuquery_chunks"
EMBEDDING_MODEL = "text-embedding-004"
GENERATION_MODEL = "gemini-2.5-flash"
VECTOR_SIZE = 768

def has_valid_gemini_key() -> bool:
    key = (settings.GEMINI_API_KEY or "").strip()
    return key.startswith("AIza")

def get_qdrant_client() -> QdrantClient:
    client = QdrantClient(path=settings.QDRANT_PATH)
    existing = [c.name for c in client.get_collections().collections]
    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
    return client

def get_gemini_client() -> genai.Client:
    return genai.Client(api_key=settings.GEMINI_API_KEY)

def _local_hash_embedding(text: str, dim: int = VECTOR_SIZE) -> list[float]:
    """Deterministic local bag-of-words hashing embedding (zero external API required)."""
    vec = [0.0] * dim
    words = [w.strip(".,!?;:()[]\"'").lower() for w in text.split() if len(w) > 2]
    if not words:
        return vec
    for word in words:
        idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]

def extract_and_chunk_pdf(file_path: str, chunk_size: int = 800, overlap: int = 150) -> tuple[int, list[dict]]:
    """Extracts text per page and splits into overlapping chunks with page metadata."""
    doc = fitz.open(file_path)
    page_count = len(doc)
    chunks = []

    for page_num in range(page_count):
        text = doc[page_num].get_text("text").strip()
        if not text:
            continue

        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append({
                    "text": chunk_text,
                    "page": page_num + 1,
                })
            start += chunk_size - overlap

    doc.close()
    return page_count, chunks

def embed_texts(texts: list[str]) -> list[list[float]]:
    """Uses Gemini embeddings if a valid AIza key is configured; otherwise uses local embeddings."""
    if has_valid_gemini_key():
        ai_client = get_gemini_client()
        response = ai_client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=texts,
        )
        return [item.values for item in response.embeddings]
    return [_local_hash_embedding(t) for t in texts]

def index_document(document) -> int:
    """Indexes a Document model instance into Qdrant with user_id isolation."""
    page_count, chunks = extract_and_chunk_pdf(document.file.path)
    if not chunks:
        document.page_count = page_count
        document.save(update_fields=["page_count"])
        return 0

    vectors = embed_texts([c["text"] for c in chunks])
    qdrant = get_qdrant_client()

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "user_id": document.owner.id,
                "document_id": document.id,
                "title": document.title,
                "page": chunk["page"],
                "text": chunk["text"],
            },
        )
        for chunk, vector in zip(chunks, vectors)
    ]

    qdrant.upsert(collection_name=COLLECTION_NAME, points=points)
    qdrant.close()

    document.page_count = page_count
    document.is_indexed = True
    document.save(update_fields=["page_count", "is_indexed"])
    return len(points)

def search_user_chunks(user_id: int, question: str, top_k: int = 4) -> list[dict]:
    """Searches Qdrant strictly filtered by user_id to enforce multi-tenant isolation."""
    query_vector = embed_texts([question])[0]
    qdrant = get_qdrant_client()

    results = qdrant.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="user_id",
                    match=MatchValue(value=user_id),
                )
            ]
        ),
        limit=top_k,
    )
    qdrant.close()

    return [
        {
            "title": hit.payload.get("title", "Unknown"),
            "page": hit.payload.get("page", 1),
            "text": hit.payload.get("text", ""),
            "score": round(hit.score, 4),
        }
        for hit in results.points
    ]

def answer_question_with_rag(user_id: int, question: str) -> dict:
    """Checks cache, retrieves context, generates grounded answer with citations, and handles fallbacks."""
    q_hash = hashlib.sha256(question.strip().lower().encode()).hexdigest()
    cache_key = f"rag_ans:{user_id}:{q_hash}"
    cached_response = cache.get(cache_key)
    if cached_response:
        cached_response["cached"] = True
        return cached_response

    chunks = search_user_chunks(user_id=user_id, question=question, top_k=4)
    if not chunks:
        return {
            "answer": "I could not find any relevant information in your uploaded documents to answer this question.",
            "citations": [],
            "cached": False,
        }

    citations = [
        {"title": c["title"], "page": c["page"], "score": c["score"]}
        for c in chunks
    ]

    # Local extractive mode when no external LLM API key is configured
    if not has_valid_gemini_key():
        top = chunks[0]
        answer_text = (
            f"Based on your document [Source: {top['title']}, Page {top['page']}]: "
            f"{top['text'][:450]}..."
        )
        result = {
            "answer": answer_text,
            "citations": citations,
            "mode": "local-extractive",
            "fallback": False,
            "cached": False,
        }
        cache.set(cache_key, result, timeout=3600)
        return result

    context_blocks = "\n\n".join(
        f"[Source: {c['title']}, Page {c['page']}]\n{c['text']}"
        for c in chunks
    )
    prompt = (
        "You are a precise document assistant. Answer the user's question ONLY using the provided context below.\n"
        "Rules:\n"
        "- Do NOT use outside knowledge or guess.\n"
        "- Cite your sources inline like [Source: filename.pdf, Page X].\n"
        "- If the context does not contain the answer, say: 'The provided documents do not contain enough information to answer this.'\n\n"
        f"CONTEXT:\n{context_blocks}\n\n"
        f"QUESTION: {question}\n"
        "ANSWER:"
    )

    try:
        ai_client = get_gemini_client()
        response = ai_client.models.generate_content(
            model=GENERATION_MODEL,
            contents=prompt,
        )
        answer_text = response.text.strip()
    except Exception as exc:
        return {
            "answer": "The AI generation service is temporarily unavailable. Here are the most relevant excerpts from your documents:",
            "citations": [
                {"title": c["title"], "page": c["page"], "score": c["score"], "excerpt": c["text"][:200] + "..."}
                for c in chunks
            ],
            "fallback": True,
            "error_detail": str(exc),
            "cached": False,
        }

    result = {
        "answer": answer_text,
        "citations": citations,
        "mode": "gemini-llm",
        "fallback": False,
        "cached": False,
    }

    cache.set(cache_key, result, timeout=3600)
    return result
