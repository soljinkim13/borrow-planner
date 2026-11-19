import os
from pathlib import Path
from threading import Lock
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException

from .agent import run_chat
from .schemas import ChatRequest, ChatResponse
from .tools import Providers


def create_app(mode=None):
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)
    selected = mode or os.getenv("BILLYEOGAYO_MODE", "demo")
    if selected not in {"demo", "live"}:
        raise ValueError("BILLYEOGAYO_MODE에는 demo 또는 live를 지정해 주세요.")

    app = FastAPI(title="빌려가요 · 대여 계획 Agent", version="0.2.0")
    providers = Providers(selected, eshare_enabled=os.getenv("ESHARE_ENABLED", "false").lower() == "true")
    sessions = {}
    lock = Lock()

    @app.get("/health")
    def health():
        return {"status": "ok", "data_mode": selected}

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(request: ChatRequest):
        session_id = request.session_id or uuid4().hex
        with lock:
            previous = sessions.get(session_id)
        result = run_chat(providers, request, session_id, previous or {})
        with lock:
            if sessions.get(session_id) is not previous:
                raise HTTPException(409, "같은 세션의 다른 요청이 먼저 반영됐습니다. 다시 시도해 주세요.")
            sessions[session_id] = result.conditions.model_dump(exclude_none=True)
        return result

    return app


app = create_app()
