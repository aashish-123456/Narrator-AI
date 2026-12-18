"""Verify the Ollama integration before wiring it into the chatbot.

Exercises the two paths the chatbot actually depends on: a chat completion via
Ollama Cloud, and a FAISS round-trip on locally-produced embeddings.
"""
from __future__ import annotations

from llm_config import get_chat_llm, get_embeddings, provider_status

print("=" * 66)
print("PROVIDER STATUS")
print("=" * 66)
for role, info in provider_status().items():
    mark = "OK " if info["configured"] else "XX "
    print(f"  {mark} {role:<16} {info['provider']:<18} {info['model'] if 'model' in info else '-'}")

print()
print("=" * 66)
print("TEST 1 - chat completion (Ollama Cloud)")
print("=" * 66)
llm = get_chat_llm(temperature=0.0, max_tokens=200)
resp = llm.invoke(
    "A patient has HbA1c of 8.2%. In one sentence, is that above the "
    "typical target of 7.0%?"
)
print("  reply:", resp.content.strip()[:300])

print()
print("=" * 66)
print("TEST 2 - embeddings + FAISS round-trip (local Ollama)")
print("=" * 66)
from langchain_community.vectorstores import FAISS

emb = get_embeddings()
vec = emb.embed_query("diabetes")
print(f"  embedding dimension: {len(vec)}")

docs = [
    "Metformin is a first-line therapy for type 2 diabetes.",
    "Aspirin is used to reduce fever and inflammation.",
    "HbA1c above 7.0% indicates inadequate glycaemic control.",
]
store = FAISS.from_texts(docs, emb)
hit = store.similarity_search("What controls blood sugar?", k=1)[0]
print(f"  nearest doc: {hit.page_content}")

# The retrieved doc must be diabetes-related, not the aspirin one -- otherwise
# the embeddings are wired up but semantically useless.
assert "aspirin" not in hit.page_content.lower(), "retrieval returned an irrelevant doc"
print("  retrieval is semantically correct")

print()
print("ALL CHECKS PASSED - safe to wire into healthcare_chatbot1.py")
