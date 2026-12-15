import httpx
from langchain_openai import ChatOpenAI


def openai_compatible(
    base_url: str,
    model: str,
    max_tokens: int = 1024,
    timeout: float = 300,
    http_client: httpx.AsyncClient | None = None,
) -> ChatOpenAI:
    return ChatOpenAI(
        base_url=base_url,
        model=model,
        api_key="unused",
        temperature=0,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=0,
        http_async_client=http_client,
    )
