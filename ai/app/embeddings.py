"""Local multilingual embeddings through LangChain (no tokens, no data leaves the machine).

multilingual-e5 expects "query: " before a question and "passage: " before a stored text.
The model (~1.1 GB) is downloaded on first use into the Hugging Face cache.
"""
import os

EMBED_MODEL = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-base")

_model = None


def get_embedder():
    """Tests replace this function with a fake (see tests/test_store.py)."""
    global _model
    if _model is None:
        _use_local_copy_if_downloaded()
        from langchain_huggingface import HuggingFaceEmbeddings  # heavy import (torch): only when needed

        _model = HuggingFaceEmbeddings(
            model_name=EMBED_MODEL,
            encode_kwargs={"normalize_embeddings": True, "batch_size": 32},
        )
    return _model


def _use_local_copy_if_downloaded() -> None:
    """Once the model is in the local cache, never call huggingface.co again (no waiting on network retries)."""
    if "HF_HUB_OFFLINE" in os.environ:
        return
    try:
        from huggingface_hub import try_to_load_from_cache
        if isinstance(try_to_load_from_cache(EMBED_MODEL, "config.json"), str):
            os.environ["HF_HUB_OFFLINE"] = "1"
    except Exception:  # unknown cache layout: just go online as usual
        pass


def embed_passages(texts: list[str]) -> list[list[float]]:
    return get_embedder().embed_documents([f"passage: {t}" for t in texts]) if texts else []


def embed_query(question: str) -> list[float]:
    return get_embedder().embed_query(f"query: {question}")
