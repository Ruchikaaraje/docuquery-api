from unittest.mock import MagicMock, patch
import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
from apps.documents.models import Document

@pytest.fixture
def api_client():
    cache.clear()
    return APIClient()

@pytest.fixture
def user_a(db):
    return User.objects.create_user(username="alice", password="Password123")

@pytest.fixture
def user_b(db):
    return User.objects.create_user(username="bob", password="Password123")

@pytest.mark.django_db
def test_auth_register_and_login(api_client):
    res = api_client.post(
        "/api/v1/auth/register/",
        {"username": "newuser", "email": "new@test.com", "password": "Password123"},
        format="json",
    )
    assert res.status_code == 201

    login_res = api_client.post(
        "/api/v1/auth/login/",
        {"username": "newuser", "password": "Password123"},
        format="json",
    )
    assert login_res.status_code == 200
    assert "access" in login_res.data

@pytest.mark.django_db
def test_document_upload_rejects_non_pdf(api_client, user_a):
    api_client.force_authenticate(user=user_a)
    bad_file = SimpleUploadedFile("notes.txt", b"hello world", content_type="text/plain")

    res = api_client.post("/api/v1/documents/", {"file": bad_file}, format="multipart")
    assert res.status_code == 400
    assert "Only PDF files are supported." in str(res.data)

@pytest.mark.django_db
def test_multi_tenant_document_isolation(api_client, user_a, user_b):
    Document.objects.create(
        owner=user_a,
        title="Alice Secret.pdf",
        file=SimpleUploadedFile("secret.pdf", b"%PDF-1.4 fake", content_type="application/pdf"),
    )

    api_client.force_authenticate(user=user_b)
    res = api_client.get("/api/v1/documents/")
    assert res.status_code == 200
    assert len(res.data) == 0  # Bob cannot see Alice's document

@pytest.mark.django_db
@patch("apps.rag.services.has_valid_gemini_key", return_value=True)
@patch("apps.rag.services.get_gemini_client")
@patch("apps.rag.services.search_user_chunks")
def test_rag_answer_and_response_caching(mock_search, mock_gemini, mock_key, api_client, user_a):
    mock_search.return_value = [
        {"title": "policy.pdf", "page": 2, "text": "Employees get 20 days of annual leave.", "score": 0.92}
    ]
    mock_ai_instance = MagicMock()
    mock_ai_instance.models.generate_content.return_value.text = "Employees get 20 days of leave [Source: policy.pdf, Page 2]."
    mock_gemini.return_value = mock_ai_instance

    api_client.force_authenticate(user=user_a)

    # First call -> Hits LLM, cached=False
    res1 = api_client.post("/api/v1/rag/ask/", {"question": "How many leave days?"}, format="json")
    assert res1.status_code == 200
    assert res1.data["cached"] is False
    assert "20 days" in res1.data["answer"]

    # Second identical call -> Served from cache, cached=True
    res2 = api_client.post("/api/v1/rag/ask/", {"question": "How many leave days?"}, format="json")
    assert res2.status_code == 200
    assert res2.data["cached"] is True
    assert mock_ai_instance.models.generate_content.call_count == 1  # LLM called only once

@pytest.mark.django_db
@patch("apps.rag.services.has_valid_gemini_key", return_value=True)
@patch("apps.rag.services.get_gemini_client")
@patch("apps.rag.services.search_user_chunks")
def test_rag_graceful_fallback_on_llm_error(mock_search, mock_gemini, mock_key, api_client, user_a):
    mock_search.return_value = [
        {"title": "guide.pdf", "page": 1, "text": "Reset password via settings.", "score": 0.88}
    ]
    mock_ai_instance = MagicMock()
    mock_ai_instance.models.generate_content.side_effect = RuntimeError("API Quota Exceeded")
    mock_gemini.return_value = mock_ai_instance

    api_client.force_authenticate(user=user_a)
    res = api_client.post("/api/v1/rag/ask/", {"question": "How to reset password?"}, format="json")

    assert res.status_code == 200
    assert res.data["fallback"] is True
    assert len(res.data["citations"]) == 1
