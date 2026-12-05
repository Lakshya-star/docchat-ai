"""Automated pytest suite for DocChat AI (auth, docs, RAG, credits, payments)."""

import hashlib
import hmac
import json

from app.models.user import User
from app.services import llm_service, payment_service, rag_service


def make_minimal_pdf(text: str) -> bytes:
    """Build a valid single-page PDF in memory containing the given ASCII text."""
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream_content = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        (
            f"4 0 obj\n<< /Length {len(stream_content)} >>\nstream\n".encode("latin-1")
            + stream_content
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def register_and_login(client, name="Alice", email="alice@example.com", password="password123"):
    reg = client.post(
        "/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text

    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data["user"], headers


def test_health_and_frontend_served(test_env):
    client, _ = test_env
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected"}

    home = client.get("/")
    assert home.status_code == 200
    assert "DocChat AI" in home.text


def test_register_grants_5_credits_and_blocks_duplicate_email(test_env):
    client, _ = test_env
    user, headers = register_and_login(client)
    assert user["credits"] == 5

    # Duplicate email should fail cleanly
    dup = client.post(
        "/auth/register",
        json={"name": "Alice 2", "email": "alice@example.com", "password": "password123"},
    )
    assert dup.status_code == 400

    # Credit history should record +5 signup bonus
    history = client.get("/payments/credits-history", headers=headers)
    assert history.status_code == 200
    assert history.json()["credits_balance"] == 5
    assert history.json()["transactions"][0]["change"] == 5


def test_login_invalid_password_and_protected_me(test_env):
    client, _ = test_env
    _, headers = register_and_login(client)

    bad_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    unauth = client.get("/auth/me")
    assert unauth.status_code == 401

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"


def test_document_upload_validation_and_user_isolation(test_env, monkeypatch):
    client, _ = test_env
    _, alice_headers = register_and_login(client, "Alice", "alice@example.com")
    _, bob_headers = register_and_login(client, "Bob", "bob@example.com")

    # Deterministic offline embeddings (no Gemini network call needed in tests)
    monkeypatch.setattr(llm_service, "embed_texts", lambda texts: [[0.1, 0.2, 0.3] for _ in texts])

    # Non-PDF rejected
    bad_ext = client.post(
        "/documents/upload",
        headers=alice_headers,
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # Oversized >10 MB rejected
    big_bytes = b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024 + 10))
    too_big = client.post(
        "/documents/upload",
        headers=alice_headers,
        files={"file": ("huge.pdf", big_bytes, "application/pdf")},
    )
    assert too_big.status_code == 413

    # Valid PDF uploaded by Alice
    pdf_bytes = make_minimal_pdf("FastAPI is a fast Python web framework for building APIs.")
    upload = client.post(
        "/documents/upload",
        headers=alice_headers,
        files={"file": ("notes.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]
    assert upload.json()["chunk_count"] == 1

    # Bob cannot see or delete Alice's document
    bob_list = client.get("/documents", headers=bob_headers)
    assert bob_list.status_code == 200
    assert bob_list.json()["documents"] == []

    bob_delete = client.delete(f"/documents/{doc_id}", headers=bob_headers)
    assert bob_delete.status_code == 404

    # Alice can delete her own document and ChromaDB removes its vectors
    alice_delete = client.delete(f"/documents/{doc_id}", headers=alice_headers)
    assert alice_delete.status_code == 200
    collection = rag_service.get_chroma_collection()
    assert collection.count() == 0


def test_rag_chat_deducts_credit_and_blocks_when_zero(test_env, monkeypatch):
    client, session_local = test_env
    user, headers = register_and_login(client)

    monkeypatch.setattr(llm_service, "embed_texts", lambda texts: [[0.2, 0.4, 0.6] for _ in texts])
    monkeypatch.setattr(llm_service, "embed_query", lambda q: [0.2, 0.4, 0.6])
    monkeypatch.setattr(
        llm_service,
        "generate_answer",
        lambda question, context_chunks: f"From document: {context_chunks[0]}",
    )

    pdf_bytes = make_minimal_pdf("The final exam passing score is 40 percent.")
    upload = client.post(
        "/documents/upload",
        headers=headers,
        files={"file": ("syllabus.pdf", pdf_bytes, "application/pdf")},
    )
    doc_id = upload.json()["id"]

    # Ask a question -> succeeds and deducts 1 credit (5 -> 4)
    ask = client.post(
        "/chat/ask",
        headers=headers,
        json={"document_id": doc_id, "question": "What is the passing score?"},
    )
    assert ask.status_code == 200, ask.text
    body = ask.json()
    assert body["credits_remaining"] == 4
    assert "40 percent" in body["answer"]
    assert len(body["sources"]) == 1

    # Chat history should include the message
    hist = client.get(f"/chat/history/{doc_id}", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()["messages"]) == 1

    # Set user's credits to 0 and verify 402 INSUFFICIENT_CREDITS is returned
    db = session_local()
    db_user = db.query(User).filter(User.id == user["id"]).first()
    db_user.credits = 0
    db.commit()
    db.close()

    blocked = client.post(
        "/chat/ask",
        headers=headers,
        json={"document_id": doc_id, "question": "Can I still ask?"},
    )
    assert blocked.status_code == 402
    assert blocked.json()["detail"]["code"] == "INSUFFICIENT_CREDITS"


def test_payment_signature_verification_and_invalid_signature(test_env, monkeypatch):
    client, _ = test_env
    _, headers = register_and_login(client)

    monkeypatch.setattr(
        payment_service,
        "create_razorpay_order",
        lambda user_id, pack_id: (
            {"name": "Starter Pack", "credits": 20, "amount_paise": 4900},
            {"id": "order_test_001", "amount": 4900, "currency": "INR"},
        ),
    )

    order_resp = client.post(
        "/payments/create-order",
        headers=headers,
        json={"pack_id": "starter"},
    )
    assert order_resp.status_code == 200
    order_id = order_resp.json()["order_id"]

    # Invalid signature must fail with 400 and not add credits
    bad_verify = client.post(
        "/payments/verify",
        headers=headers,
        json={
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_test_001",
            "razorpay_signature": "tampered_signature",
        },
    )
    assert bad_verify.status_code == 400

    # Valid HMAC-SHA256 signature must add 20 credits (5 + 20 = 25)
    valid_sig = hmac.new(
        b"test_razorpay_secret",
        f"{order_id}|pay_test_001".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    good_verify = client.post(
        "/payments/verify",
        headers=headers,
        json={
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_test_001",
            "razorpay_signature": valid_sig,
        },
    )
    assert good_verify.status_code == 200
    assert good_verify.json()["credits_added"] == 20
    assert good_verify.json()["credits_remaining"] == 25
    assert good_verify.json()["already_processed"] is False


def test_double_payment_protection_and_webhook_idempotency(test_env, monkeypatch):
    client, _ = test_env
    _, headers = register_and_login(client)

    monkeypatch.setattr(
        payment_service,
        "create_razorpay_order",
        lambda user_id, pack_id: (
            {"name": "Pro Pack", "credits": 60, "amount_paise": 12900},
            {"id": "order_test_idem", "amount": 12900, "currency": "INR"},
        ),
    )

    client.post("/payments/create-order", headers=headers, json={"pack_id": "pro"})
    order_id = "order_test_idem"
    payment_id = "pay_test_idem"
    valid_sig = hmac.new(
        b"test_razorpay_secret",
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # First verify grants +60 credits (5 -> 65)
    first = client.post(
        "/payments/verify",
        headers=headers,
        json={
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": valid_sig,
        },
    )
    assert first.status_code == 200
    assert first.json()["credits_remaining"] == 65

    # Second verify with same payment must NOT grant credits again
    second = client.post(
        "/payments/verify",
        headers=headers,
        json={
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": valid_sig,
        },
    )
    assert second.status_code == 200
    assert second.json()["already_processed"] is True
    assert second.json()["credits_added"] == 0
    assert second.json()["credits_remaining"] == 65

    # Razorpay webhook payment.captured arriving afterward must also be idempotent
    webhook_payload = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {"entity": {"id": payment_id, "order_id": order_id}}
            },
        }
    ).encode("utf-8")
    webhook_sig = hmac.new(
        b"test_webhook_secret", webhook_payload, hashlib.sha256
    ).hexdigest()

    hook_resp = client.post(
        "/payments/webhook",
        content=webhook_payload,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": webhook_sig,
        },
    )
    assert hook_resp.status_code == 200
    assert hook_resp.json()["status"] == "already_paid"

    me = client.get("/auth/me", headers=headers)
    assert me.json()["credits"] == 65


def test_webhook_invalid_signature_and_payment_failed(test_env, monkeypatch):
    client, _ = test_env
    _, headers = register_and_login(client)

    monkeypatch.setattr(
        payment_service,
        "create_razorpay_order",
        lambda user_id, pack_id: (
            {"name": "Starter Pack", "credits": 20, "amount_paise": 4900},
            {"id": "order_fail_001", "amount": 4900, "currency": "INR"},
        ),
    )
    client.post("/payments/create-order", headers=headers, json={"pack_id": "starter"})

    failed_payload = json.dumps(
        {
            "event": "payment.failed",
            "payload": {
                "payment": {"entity": {"id": "pay_fail_001", "order_id": "order_fail_001"}}
            },
        }
    ).encode("utf-8")

    # Invalid webhook signature -> 400
    bad_hook = client.post(
        "/payments/webhook",
        content=failed_payload,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": "wrong_sig",
        },
    )
    assert bad_hook.status_code == 400

    # Valid webhook signature marks order as failed without adding credits
    good_sig = hmac.new(
        b"test_webhook_secret", failed_payload, hashlib.sha256
    ).hexdigest()
    good_hook = client.post(
        "/payments/webhook",
        content=failed_payload,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": good_sig,
        },
    )
    assert good_hook.status_code == 200
    assert good_hook.json()["status"] == "recorded_failure"

    history = client.get("/payments/history", headers=headers)
    assert history.json()["payments"][0]["status"] == "failed"
    me = client.get("/auth/me", headers=headers)
    assert me.json()["credits"] == 5


def test_packs_endpoint_and_chunking_overlap(test_env):
    client, _ = test_env
    resp = client.get("/payments/packs")
    assert resp.status_code == 200
    packs = {p["id"]: p for p in resp.json()["packs"]}
    assert packs["starter"]["credits"] == 20
    assert packs["starter"]["amount_inr"] == 49
    assert packs["pro"]["credits"] == 60
    assert packs["pro"]["amount_inr"] == 129
    assert packs["power"]["credits"] == 150
    assert packs["power"]["amount_inr"] == 249

    # Test 600-word text produces 2 overlapping chunks with 500-word chunk size & 50-word overlap
    sample_words = " ".join(f"w{i}" for i in range(600))
    chunks = rag_service.split_text_into_chunks(sample_words, chunk_size_words=500, overlap_words=50)
    assert len(chunks) == 2
    assert chunks[1].startswith("w450 ")


def test_chat_user_isolation(test_env, monkeypatch):
    client, _ = test_env
    _, alice_headers = register_and_login(client, "Alice", "alice@example.com")
    _, bob_headers = register_and_login(client, "Bob", "bob@example.com")

    monkeypatch.setattr(llm_service, "embed_texts", lambda texts: [[0.1, 0.2, 0.3] for _ in texts])

    pdf_bytes = make_minimal_pdf("Alice private document secret notes.")
    upload = client.post(
        "/documents/upload",
        headers=alice_headers,
        files={"file": ("secret.pdf", pdf_bytes, "application/pdf")},
    )
    doc_id = upload.json()["id"]

    # Bob cannot ask questions on Alice's document
    bob_ask = client.post(
        "/chat/ask",
        headers=bob_headers,
        json={"document_id": doc_id, "question": "What is in Alice's notes?"},
    )
    assert bob_ask.status_code == 404
