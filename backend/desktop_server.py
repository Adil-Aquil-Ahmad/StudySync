"""StudySync server for the desktop app (Lite and Nemotron builds).

The Electron shell starts this process with everything it needs in environment
variables, so nothing about the student's machine is baked into the installer:

  DATABASE_URL          sqlite:///<app-data>/studysync.db
  STUDYSYNC_DATA_DIR    <app-data>/files       (uploaded books, answer photos)
  STUDYSYNC_PORT        free local port picked by the shell
  STUDYSYNC_STATIC_DIR  built web app (frontend/dist)
  GEMINI_API_KEY / GROQ_API_KEY / LOCAL_LLM_*   the student's own AI settings

The API is served under /api and the web app at /, from one local origin. The two
cannot share a root because API paths such as /books are also page addresses.
"""

import os
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

import mimetypes

# Windows reads file types from the registry, which often has no entry for .wasm; the
# browser then refuses pdf.js's image decoders and textbook photos do not render.
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".mjs")
from fastapi.staticfiles import StaticFiles

BACKEND_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _alembic_config():
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def init_database() -> str:
    """Create a fresh database from the models, or migrate an existing one.

    The early migrations alter constraints in ways SQLite cannot, so a new install is
    built straight from the models (which the test suite already exercises on SQLite)
    and stamped as current. Later migrations are written to be SQLite-safe.
    """
    from alembic import command
    from sqlalchemy import inspect

    import app.models  # noqa: F401 - registers every table on Base.metadata
    from app.core.database import Base, engine

    if "student" not in inspect(engine).get_table_names():
        Base.metadata.create_all(engine)
        command.stamp(_alembic_config(), "head")
        return "created"
    command.upgrade(_alembic_config(), "head")
    return "migrated"


def build_app(static_dir: Path | None) -> FastAPI:
    from app.main import app as api

    root = FastAPI(title="StudySync Desktop", docs_url=None, redoc_url=None, openapi_url=None)

    @root.get("/__health")
    def health() -> dict:
        return {"ok": True}

    root.mount("/api", api)

    if static_dir and (static_dir / "index.html").exists():
        assets = static_dir / "assets"
        if assets.exists():
            root.mount("/assets", StaticFiles(directory=assets), name="assets")
        index = static_dir / "index.html"

        @root.get("/{path:path}")
        def spa(path: str):
            # Real files (favicon, images) are served as-is; every other path is a page
            # of the single-page app.
            candidate = (static_dir / path).resolve()
            if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index)
    else:
        @root.get("/")
        def missing_frontend():
            return JSONResponse({"detail": "Web app not found - set STUDYSYNC_STATIC_DIR."}, status_code=500)

    return root


def _process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == still_active
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def watch_parent(pid: int, interval: float = 3.0) -> None:
    """Exit when the desktop shell is gone. Windows does not end child processes with
    their parent, so a shell ended from Task Manager would otherwise leave this server
    running - and the watchdog's relaunch would start another one."""
    import threading
    import time

    def loop() -> None:
        while True:
            time.sleep(interval)
            if not _process_alive(pid):
                os._exit(0)

    threading.Thread(target=loop, name="parent-watch", daemon=True).start()


def main() -> None:
    port = int(os.environ.get("STUDYSYNC_PORT", "8765"))
    static = os.environ.get("STUDYSYNC_STATIC_DIR")
    data_dir = os.environ.get("STUDYSYNC_DATA_DIR")
    if data_dir:
        Path(data_dir).mkdir(parents=True, exist_ok=True)

    parent = os.environ.get("STUDYSYNC_PARENT_PID")
    if parent and parent.isdigit():
        watch_parent(int(parent))

    state = init_database()
    print(f"[studysync] database {state}", flush=True)
    uvicorn.run(build_app(Path(static) if static else None), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
