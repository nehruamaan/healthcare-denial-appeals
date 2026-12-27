"""Gemini free-tier client: throttle (RPM/TPM), backoff, token preflight, per-call usage.

Latency reported is API time only (throttle waits excluded)."""
from __future__ import annotations
import os, time, json, collections
import httpx2
from dataclasses import dataclass
from google import genai
from google.genai import types, errors

class QuotaTooSmall(Exception): ...
class DailyQuotaExhausted(Exception): ...


@dataclass
class CallResult:
    text: str
    prompt_tokens: int
    output_tokens: int
    thinking_tokens: int
    latency_s: float
    model: str
    attempts: int


class GeminiClient:
    def __init__(self, model: str | None = None, rpm: int | None = None, tpm: int | None = None):
        self.model = model or os.environ["GEMINI_MODEL"]
        self.rpm = rpm or int(os.environ.get("RPM", 5))
        self.tpm = tpm or int(os.environ.get("TPM", 250000))
        self.client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                                   http_options=types.HttpOptions(timeout=240_000))   # ms; a stalled connection becomes a retry
        self._calls: collections.deque = collections.deque()    # (t, tokens)

    def verify_model(self) -> None:
        names = {m.name.split("/")[-1] for m in self.client.models.list()}
        if self.model not in names:
            raise RuntimeError(f"{self.model} not in live model list")

    def count_tokens(self, system: str, user: str) -> int:
        r = self.client.models.count_tokens(model=self.model, contents=system + "\n\n" + user)
        return r.total_tokens

    def _wait(self, tokens: int) -> None:
        while True:
            now = time.time()
            while self._calls and now - self._calls[0][0] > 60:
                self._calls.popleft()
            used = sum(t for _, t in self._calls)
            if len(self._calls) < self.rpm and used + tokens <= self.tpm:
                return
            time.sleep(max(1.0, 60 - (now - self._calls[0][0]) + 0.5) if self._calls else 1.0)

    def generate(self, system: str, user: str, schema, max_retries: int = 6) -> CallResult:
        est = self.count_tokens(system, user)
        if est > self.tpm:
            raise QuotaTooSmall(f"{est} tokens > per-minute cap {self.tpm}")
        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=0.0, seed=7,
            response_mime_type="application/json", response_schema=schema, max_output_tokens=48000)
        delay = 20
        for attempt in range(1, max_retries + 1):
            self._wait(est)
            t0 = time.time()
            try:
                r = self.client.models.generate_content(model=self.model, contents=user, config=cfg)
            except (httpx2.HTTPError, OSError) as e:      # network reset/timeout: back off and retry
                print(f"  retry {attempt}/{max_retries}: {type(e).__name__}, waiting {delay}s", flush=True)
                time.sleep(delay); delay = min(delay * 2, 300); continue
            except errors.APIError as e:
                msg = str(e)
                if e.code == 429 and ("PerDay" in msg or "per day" in msg.lower()):
                    raise DailyQuotaExhausted(msg[:300])
                if e.code in (429, 500, 503, 504):
                    print(f"  retry {attempt}/{max_retries}: HTTP {e.code}, waiting {delay}s", flush=True)
                    self._calls.append((time.time(), est))
                    time.sleep(delay); delay = min(delay * 2, 300); continue
                raise
            lat = time.time() - t0
            self._calls.append((time.time(), est))
            u = r.usage_metadata
            return CallResult(r.text or "", u.prompt_token_count or 0, u.candidates_token_count or 0,
                              getattr(u, "thoughts_token_count", 0) or 0, lat, self.model, attempt)
        raise RuntimeError("retries exhausted")


class MockClient:
    """Deterministic stand-in for tests: returns a canned JSON string."""
    model = "mock"
    def __init__(self, responder): self.responder = responder
    def count_tokens(self, system, user): return (len(system) + len(user)) // 4
    def generate(self, system, user, schema, **kw):
        return CallResult(self.responder(system, user), 0, 0, 0, 0.0, "mock", 1)
