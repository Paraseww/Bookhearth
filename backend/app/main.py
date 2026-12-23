"""FastAPI application: middleware, static mounts and router wiring."""
import asyncio
import contextlib
import os
import shutil

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import deps  # noqa: F401  (creates storage dirs and service singletons)
from app.auth import current_user, owns_path_book
from app.config import CORS_ORIGINS, FRONTEND_OUT_DIR, SECURE_COOKIES, SESSION_SECRET, SESSIONS_DIR
from app.routers import ai, audio, auth, books, listen, reading, settings


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    """Starts the listening worker; stops it on shutdown. Sessions live in memory only, so part files left
    from an earlier run can never be asked for again: they are removed first."""
    shutil.rmtree(SESSIONS_DIR, ignore_errors=True)
    worker = asyncio.create_task(deps.listening.run())
    try:
        yield
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker
        deps.user_ai.close()


app = FastAPI(
    lifespan=lifespan,
    title="Intelligent PDF-to-Audiobook API",
    description=(
        "Universal AI Gateway with OpenMaus-style dynamic model routing, "
        "Neural Voice Synthesis, and Cinematic Full-Cast Audio."
    ),
    version="3.5.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Holds only the short-lived Google sign-in handshake (state), not the signed-in session.
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="echo_oauth",
    max_age=600,
    same_site="lax",
    https_only=SECURE_COOKIES,
)

for _module in (auth, settings, audio, listen):
    app.include_router(_module.router)
for _module in (books, ai, reading):
    app.include_router(_module.router, dependencies=[Depends(current_user), Depends(owns_path_book)])

_FRONTEND_MISSING_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Echo API</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 4rem auto; padding: 0 1rem;">
  <h1>Echo API is running</h1>
  <p>Frontend not built: run <code>npm run build</code> in <code>frontend/</code>
     or use the dev server on <a href="http://localhost:3000">:3000</a>.</p>
  <p>API documentation: <a href="/docs">/docs</a></p>
</body>
</html>"""

# Serve the Next.js static export when present (single-server mode)
if os.path.exists(FRONTEND_OUT_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_OUT_DIR, html=True), name="echo-frontend")
else:

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def fallback_home():
        return HTMLResponse(_FRONTEND_MISSING_HTML)
