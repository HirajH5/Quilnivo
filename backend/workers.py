"""Workers AI REST adapter. Network access requires an explicit opt-in."""
import math
import os
import re

import httpx

from .config import DIMENSIONS, ServiceError, ai_enabled


def _run(model, payload):
    if not ai_enabled():
        raise ServiceError("Cloud AI is disabled. You can still inspect uploaded documents and tables.")
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/{model}"
    try:
        response = httpx.post(url, json=payload, timeout=90,
                              headers={"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"]})
        if response.status_code in (401, 403):
            raise ServiceError("Check the Cloudflare account ID and Workers AI Read and Edit permissions.")
        if response.status_code == 429:
            raise ServiceError("Workers AI rate limit reached. Try again later.")
        response.raise_for_status()
        body = response.json()
        if isinstance(body, dict) and body.get("success", True) and isinstance(body.get("result"), dict):
            return body["result"]
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceError("Workers AI request failed. Check the model and credentials.") from exc
    raise ServiceError("Unexpected Workers AI response.")


def embed(texts):
    vectors = []
    for start in range(0, len(texts), 16):
        batch = texts[start:start+16]
        data = _run("baai/bge-m3", {"text": batch}).get("data")
        if not isinstance(data, list) or len(data) != len(batch):
            raise ServiceError("Embedding count mismatch.")
        for vector in data:
            if (not isinstance(vector, list) or len(vector) != DIMENSIONS
                    or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector)):
                raise ServiceError("Invalid BGE-M3 embedding.")
            vectors.append(vector)
    return vectors


def generate(prompt):
    messages = [{"role": "user" if msg.type == "human" else "system", "content": msg.content}
                for msg in prompt.to_messages()]
    result = _run("google/gemma-4-26b-a4b-it",
                  {"messages": messages, "temperature": 0, "max_completion_tokens": 2400,
                   "chat_template_kwargs": {"enable_thinking": False}})
    try:
        answer = result.get("response") or result["choices"][0]["message"]["content"]
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S).strip()
        if answer:
            return answer
    except (KeyError, IndexError, TypeError):
        pass
    raise ServiceError("Gemma returned no usable response.")
