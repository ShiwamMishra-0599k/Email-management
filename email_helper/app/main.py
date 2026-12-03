"""The web server. It does three jobs:

1. Shows the web page (the files in `static/`).
2. Hands the page the fictional sample emails.
3. Runs any email the page sends through the LangGraph workflow and returns the result.

Nothing is saved to disk and email text is never written to the logs.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict, defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .brains import GeminiBrain, RulesBrain
from .graph import build_graph, run
from .schemas import EmailIn, EmailResult, Step
from .settings import load_settings

HERE = Path(__file__).resolve().parent.parent
settings = load_settings()

rules = RulesBrain(settings)
rules_graph = build_graph(rules, rules)
ai_graph = build_graph(GeminiBrain(settings), rules) if settings.ai_enabled else None

app = FastAPI(title="AI Email Helper", docs_url="/api/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

# A small memory of recent answers, so showing the same email twice doesn't spend AI quota again.
_cache: OrderedDict[str, EmailResult] = OrderedDict()
_CACHE_SIZE = 300
# Timestamps of recent AI requests per visitor, for the hourly limit.
_recent: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def _key(email: EmailIn, mode: str) -> str:
    return hashlib.sha256(json.dumps([mode, email.sender, email.subject, email.body]).encode()).hexdigest()


def _visitor(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def _allow_ai(visitor: str) -> bool:
    now = time.time()
    with _lock:
        q = _recent[visitor]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= settings.max_ai_requests_per_ip:
            return False
        q.append(now)
        return True


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(HERE / "static" / "index.html")


@app.get("/health", include_in_schema=False)
def health() -> dict:
    return {"ok": True}


@app.get("/api/status")
def status() -> dict:
    return {
        "mode": "ai" if ai_graph else "rules",
        "model": settings.gemini_model if ai_graph else None,
        "agency": settings.agency_name,
    }


@app.get("/api/samples")
def samples() -> dict:
    return json.loads((HERE / "data" / "sample_emails.json").read_text(encoding="utf-8"))


@app.post("/api/process", response_model=EmailResult)
def process(email: EmailIn, request: Request) -> EmailResult:
    mode = "ai" if ai_graph else "rules"
    key = _key(email, mode)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]

    if ai_graph and _allow_ai(_visitor(request)):
        result = run(ai_graph, email, "ai")
    else:
        result = run(rules_graph, email, "rules")
        if ai_graph:  # AI is configured, but this visitor used up the demo's hourly AI allowance.
            result.steps.insert(
                0,
                Step(name="Demo limit", detail="Hourly AI limit reached, so backup rules were used", status="warning"),
            )
            return result  # don't cache: the AI should answer next time

    with _lock:
        if result.engine == "ai" or mode == "rules":
            _cache[key] = result
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return result
