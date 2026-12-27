"""Content packs: one account's books and everything prepared from them, in one file.

A pack is made on a computer that can afford the work (uploading and splitting the
books, filling the question bank, generating quizzes, papers and concept maps) and
loaded on a weaker one that then needs no AI key for any of it.

The file is a zip:
    manifest.json   what is inside, for showing before loading
    data.json       the rows, table by table, with their original ids
    books/<id>.pdf  each book's PDF, by its original subject id

Only content travels. Attempts, progress, study sessions, chats and the search index
stay behind: the index is rebuilt from the chapter text on arrival.

    python -m app.services.pack_service export --email a@b.c --out class6.studysync-pack [--skip-subject 17]
    python -m app.services.pack_service import class6.studysync-pack
"""
from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import Date, DateTime, Table, and_, or_, select
from sqlalchemy.orm import Session

from app.core.database import Base

PACK_FORMAT = 1
PACK_SUFFIX = ".studysync-pack"

# In dependency order. Each table's rows are the ones that point at rows already taken.
PACK_TABLES = [
    "student",
    "daily_study_goal",
    "student_enrollment",
    "subject",
    "syllabus_topic",
    "bank_question",
    "knowledge_concept",
    "quiz",
    "question",
    "question_paper",
    "question_paper_topic",
    "past_paper_question",
]


def _table(name: str) -> Table:
    import app.models  # noqa: F401  (registers every table)

    return Base.metadata.tables[name]


def _pack_fks(table: Table) -> list[tuple[str, str]]:
    """(column, referenced table) for the foreign keys that stay inside the pack."""
    return [
        (fk.parent.name, fk.column.table.name)
        for fk in table.foreign_keys
        if fk.column.table.name in PACK_TABLES and fk.column.table.name != table.name
    ]


def _primary_key(table: Table) -> str | None:
    keys = [c.name for c in table.primary_key.columns]
    return keys[0] if len(keys) == 1 and keys[0] == "id" else None


def _plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def collect(db: Session, student_id: int, skip_subjects: set[int] | None = None) -> dict[str, list[dict]]:
    """Every pack row belonging to one student, table by table."""
    taken: dict[str, set] = {}
    data: dict[str, list[dict]] = {}
    for name in PACK_TABLES:
        table = _table(name)
        query = select(table)
        if name == "student":
            query = query.where(table.c.id == student_id)
        else:
            links = [(col, ref) for col, ref in _pack_fks(table) if ref in taken]
            if not links:
                continue
            # A row comes along when something it points at did, and nothing it points
            # at was left behind.
            some = or_(*[table.c[col].in_(taken[ref]) for col, ref in links])
            none_left = and_(*[or_(table.c[col].is_(None), table.c[col].in_(taken[ref])) for col, ref in links])
            query = query.where(some, none_left)
            if name == "subject" and skip_subjects:
                query = query.where(table.c.id.notin_(skip_subjects))
        rows = [dict(row._mapping) for row in db.execute(query)]
        data[name] = [{k: _plain(v) for k, v in row.items()} for row in rows]
        key = _primary_key(table)
        if key:
            taken[name] = {row[key] for row in rows}
    return data


def summarize(data: dict[str, list[dict]]) -> dict:
    topics_by_subject: dict[int, int] = {}
    for topic in data.get("syllabus_topic", []):
        topics_by_subject[topic["subject_id"]] = topics_by_subject.get(topic["subject_id"], 0) + 1
    student = (data.get("student") or [{}])[0]
    return {
        "account": {"name": student.get("name"), "email": student.get("email")},
        "books": [
            {"name": s["name"], "grade": s.get("grade"), "chapters": topics_by_subject.get(s["id"], 0)}
            for s in data.get("subject", [])
        ],
        "counts": {
            "chapters": len(data.get("syllabus_topic", [])),
            "bank_questions": len(data.get("bank_question", [])),
            "quizzes": len(data.get("quiz", [])),
            "quiz_questions": len(data.get("question", [])),
            "papers": len(data.get("question_paper", [])),
            "concepts": len(data.get("knowledge_concept", [])),
        },
    }


def export_pack(db: Session, email: str, out_path: Path, skip_subjects: set[int] | None = None) -> dict:
    from app.models.student import Student

    student = db.query(Student).filter(Student.email == email).first()
    if student is None:
        raise ValueError(f"No account with the email {email}.")
    data = collect(db, student.id, skip_subjects)
    manifest = {"format": PACK_FORMAT, "created": datetime.now().isoformat(timespec="seconds"), **summarize(data)}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as pack:
        pack.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        pack.writestr("data.json", json.dumps(data, ensure_ascii=False))
        for subject in data.get("subject", []):
            path = subject.get("file_path")
            if path and Path(path).is_file():
                # PDFs are already compressed; storing them is as small and much faster.
                pack.write(path, f"books/{subject['id']}.pdf", compress_type=zipfile.ZIP_STORED)
    return manifest


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


def read_manifest(path: Path) -> dict:
    with zipfile.ZipFile(path) as pack:
        manifest = json.loads(pack.read("manifest.json"))
    if manifest.get("format") != PACK_FORMAT:
        raise ValueError("This content pack was made by a different version of StudySync.")
    return manifest


def _typed(table: Table, row: dict) -> dict:
    out = {}
    for name, value in row.items():
        if name not in table.c:
            continue  # a column this version no longer has
        column_type = table.c[name].type
        if isinstance(value, str) and isinstance(column_type, DateTime):
            value = datetime.fromisoformat(value)
        elif isinstance(value, str) and isinstance(column_type, Date):
            value = date.fromisoformat(value)
        out[name] = value
    return out


@dataclass
class ImportResult:
    student_id: int
    email: str
    created_account: bool
    added: dict[str, int] = field(default_factory=dict)
    skipped_books: list[str] = field(default_factory=list)
    moved_to: str | None = None  # the class the student moved up to, if the pack did that


def import_pack(db: Session, path: Path, books_dir: Path, desktop_lock: dict | None = None) -> ImportResult:
    """Load a pack. An account with the pack's email is reused, and a book it already
    has (same name and grade) is left as it is, so loading a pack twice adds nothing.

    `desktop_lock`, on a desktop install, replaces the pack's study-lock settings with
    this machine's parent PIN and daily minutes."""
    read_manifest(path)
    with zipfile.ZipFile(path) as pack:
        data: dict[str, list[dict]] = json.loads(pack.read("data.json"))

        ids: dict[str, dict] = {name: {} for name in PACK_TABLES}
        result: ImportResult | None = None
        for name in PACK_TABLES:
            table = _table(name)
            key = _primary_key(table)
            fks = _pack_fks(table)
            added = 0
            for row in data.get(name, []):
                old_id = row.get(key) if key else None

                if name == "student":
                    existing = db.execute(select(table.c.id).where(table.c.email == row["email"])).scalar()
                    if existing is not None:
                        ids[name][old_id] = existing
                        result = ImportResult(existing, row["email"], created_account=False)
                        continue

                values = _typed(table, row)
                if key:
                    values.pop(key, None)
                # Re-point foreign keys at the new rows; a row whose parent was not
                # loaded (a book that was already here) is not loaded either.
                orphan = False
                for column, ref in fks:
                    if values.get(column) is None:
                        continue
                    new = ids[ref].get(values[column])
                    if new is None:
                        orphan = True
                        break
                    values[column] = new
                if orphan:
                    continue

                if name == "daily_study_goal":
                    if db.execute(select(table.c.id).where(table.c.student_id == values["student_id"])).scalar():
                        continue
                    if desktop_lock:
                        values.update(desktop_lock)
                if name == "student_enrollment":
                    # A pack for a later class (Class 7 after Class 6) moves the student up;
                    # an older one only adds history and never moves them back down.
                    from app.models.enrollment import StudentEnrollment
                    from app.services import enrollment_service

                    known = db.query(StudentEnrollment).filter_by(student_id=values["student_id"]).all()
                    match = next((e for e in known if enrollment_service.same_class(values, e)), None)
                    current = enrollment_service.active(db, values["student_id"])
                    moves_up = bool(values.get("active")) and enrollment_service.is_ahead(values, current)
                    if match is not None:
                        if moves_up:
                            for e in known:
                                e.active = e is match
                            db.flush()
                            result.moved_to = match.label
                        continue
                    if moves_up:
                        for e in known:
                            e.active = False
                        db.flush()
                        result.moved_to = StudentEnrollment(**{k: v for k, v in values.items() if k in
                                                               ("education_level", "grade", "course", "year",
                                                                "semester")}).label
                    else:
                        values["active"] = False
                if name == "subject":
                    same = select(table.c.id).where(
                        table.c.student_id == values["student_id"],
                        table.c.name == values["name"],
                        table.c.grade == values.get("grade"),
                    )
                    if db.execute(same).scalar():
                        result.skipped_books.append(values["name"])
                        continue
                    values["file_path"] = None

                inserted = db.execute(table.insert().values(**values))
                added += 1
                if key:
                    new_id = inserted.inserted_primary_key[0]
                    ids[name][old_id] = new_id
                    if name == "student":
                        result = ImportResult(new_id, row["email"], created_account=True)
                    if name == "subject" and f"books/{old_id}.pdf" in pack.namelist():
                        books_dir.mkdir(parents=True, exist_ok=True)
                        target = books_dir / f"book_{new_id}.pdf"
                        with pack.open(f"books/{old_id}.pdf") as source, open(target, "wb") as out:
                            shutil.copyfileobj(source, out)
                        db.execute(table.update().where(table.c.id == new_id).values(file_path=str(target)))
            if result is not None:
                result.added[name] = added

    if result is None:
        raise ValueError("This content pack has no account in it.")
    if desktop_lock and result.created_account and not data.get("daily_study_goal"):
        goal = _table("daily_study_goal")
        db.execute(goal.insert().values(student_id=result.student_id, enforced=1, require_quiz=1, **desktop_lock))
    db.commit()

    # The search index is built from the chapter text rather than carried.
    try:
        from app.services import rag_service

        rag_service.sync_index(db, result.student_id)
    except Exception:
        db.rollback()
    return result


def desktop_lock_settings() -> dict | None:
    """This machine's study-lock defaults, on a desktop install."""
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.studysync_desktop_pin_hash:
        return None
    return {
        "unlock_code_hash": settings.studysync_desktop_pin_hash,
        "required_minutes": settings.studysync_default_minutes,
        "timezone": settings.studysync_timezone or "UTC",
    }


def main() -> None:
    from app.api.routes.books import BOOK_STORAGE_DIR
    from app.core.database import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    out = sub.add_parser("export")
    out.add_argument("--email", required=True)
    out.add_argument("--out", required=True, type=Path)
    out.add_argument("--skip-subject", type=int, action="append", default=[])
    into = sub.add_parser("import")
    into.add_argument("pack", type=Path)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.command == "export":
            print(json.dumps(export_pack(db, args.email, args.out, set(args.skip_subject)), ensure_ascii=False, indent=2))
        else:
            result = import_pack(db, args.pack, BOOK_STORAGE_DIR, desktop_lock_settings())
            print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
