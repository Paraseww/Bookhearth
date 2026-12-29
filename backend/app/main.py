"""FastAPI application: middleware, static mounts and router wiring."""
import asyncio
import contextlib
import os
import shutil

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import deps  # noqa: F401  (creates storage dirs and service singletons)
from app.auth import current_user, owns_path_book
from app.config import CORS_ORIGINS, FRONTEND_OUT_DIR, SESSIONS_DIR
from app.routers import ai, audio, books, listen, profile, reading, settings, storage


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
    title="Bookhearth",
    description="Reads books aloud. This server runs on the reader's own computer, behind Bookhearth's window.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _module in (settings, profile, storage, audio, listen):
    app.include_router(_module.router)
for _module in (books, ai, reading):
    app.include_router(_module.router, dependencies=[Depends(current_user), Depends(owns_path_book)])

_FRONTEND_MISSING_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Bookhearth API</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 4rem auto; padding: 0 1rem;">
  <h1>Bookhearth API is running</h1>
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
