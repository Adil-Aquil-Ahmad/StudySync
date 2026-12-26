# PyInstaller spec for the desktop server (desktop_server.py).
# Build:  pyinstaller studysync-server.spec   ->  dist/studysync-server/
# One folder rather than one file: a one-file build unpacks itself on every launch,
# which would add seconds to every Windows sign-in.
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + ["sqlalchemy.dialects.sqlite", "argon2", "multipart", "email_validator"]
)

a = Analysis(
    ["desktop_server.py"],
    pathex=["."],
    datas=[("alembic", "alembic"), ("alembic.ini", ".")],
    hiddenimports=hiddenimports,
    excludes=["pytest", "pytest_asyncio", "tkinter", "psycopg2"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="studysync-server",
    console=False,  # no terminal window flashing up at sign-in
)
coll = COLLECT(exe, a.binaries, a.datas, name="studysync-server")
