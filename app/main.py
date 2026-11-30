from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from pathlib import Path
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import auth, protected, ws
from app.core.config import settings
from app.core.limiter import limiter
from app.core.logging import setup_logging, logger

setup_logging()

INDEX_HTML = Path(__file__).parent / "templates" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting LetsMeet-WebRTC server")
    yield
    logger.info("Server shutting down")


app = FastAPI(
    title="LetsMeet API",
    description="Auth and WebSocket signaling for LetsMeet, a WebRTC video conferencing app.",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

allowed_origins = settings.get_allowed_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    # Browsers reject credentialed requests to a wildcard origin; auth uses Bearer headers anyway.
    allow_credentials=allowed_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(protected.router)
app.include_router(ws.router)


@app.get("/")
def home():
    return HTMLResponse(content=INDEX_HTML.read_text(encoding="utf-8"))
