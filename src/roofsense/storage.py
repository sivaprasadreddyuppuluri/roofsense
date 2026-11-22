"""Saving completed enquiries and reading them back for the account manager.

SQLAlchemy Core (tables + SQL expressions, no ORM): the same code runs on SQLite
today and e.g. PostgreSQL later - only DATABASE_URL changes.

Three tables: submissions (address, energy, contact) -> roofs -> faces. Each face
keeps the homeowner's values, where they came from, and Google's original values.
"""

import json
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, model_validator
from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    Date,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Insert,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    make_url,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from roofsense.contact import Contact
from roofsense.energy import EnergyProfile
from roofsense.models import GeocodedAddress, LatLng, SelectedRoof
from roofsense.roofs import can_continue


class StorageError(Exception):
    """The database can't be reached or written to."""


class DuplicateEmailError(Exception):
    """An enquiry with this email address already exists."""


class EnquiryStatus(StrEnum):
    """Where the account manager is with an enquiry."""

    NEW = "New"
    CONTACTED = "Contacted"
    QUOTE_SENT = "Quote sent"
    WON = "Won"
    LOST = "Lost"


class Submission(BaseModel):
    """Everything the homeowner entered, ready to save."""

    address: GeocodedAddress
    roofs: list[SelectedRoof]
    energy: EnergyProfile
    contact: Contact

    @model_validator(mode="after")
    def _has_roof(self) -> "Submission":
        if not can_continue(self.roofs):
            raise ValueError("A submission needs at least one roof face.")
        return self


# --- What the account manager reads back -----------------------------------------


class SavedFace(BaseModel):
    pitch_degrees: float | None
    azimuth_degrees: float | None
    area_m2: float
    source: str  # FaceSource value: Google, edited, added by you, drawn by you
    google_pitch_degrees: float | None
    google_azimuth_degrees: float | None
    google_area_m2: float | None
    latitude: float | None
    longitude: float | None


class SavedRoof(BaseModel):
    number: int  # as numbered on the homeowner's map
    google_building_id: str | None  # None: drawn by the homeowner
    imagery_quality: str | None  # Google's data quality: HIGH, MEDIUM, BASE
    imagery_date: date | None
    outline: list[LatLng] | None
    faces: list[SavedFace]


class SavedSubmission(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: str
    consent_text: str
    address: str
    latitude: float
    longitude: float
    location_type: str
    energy: EnergyProfile
    roofs: list[SavedRoof]
    status: EnquiryStatus
    notes: str  # the account manager's internal notes


class SubmissionOverview(BaseModel):
    """One line in the account manager's list of enquiries."""

    id: int
    created_at: datetime
    name: str
    email: str
    address: str
    roof_count: int
    total_area_m2: float
    status: EnquiryStatus


# --- Schema ------------------------------------------------------------------------

metadata = MetaData()
# sqlite_autoincrement: ids are never reused after a delete (SQLite would otherwise
# hand a deleted enquiry's id to the next one, and the admin view keys widget state
# by id). Other databases don't reuse ids anyway.

submissions = Table(
    "submissions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime, nullable=False),  # UTC
    Column("name", String(100), nullable=False),
    Column("email", String(254), nullable=False, unique=True),
    Column("consent_text", Text, nullable=False),
    Column("address", Text, nullable=False),
    Column("latitude", Float, nullable=False),
    Column("longitude", Float, nullable=False),
    Column("location_type", String(40), nullable=False),
    Column("household_size", Integer, nullable=False),
    Column("heating", Text, nullable=False),  # JSON list of {source, use}
    Column("heat_pump_plan", String(20)),
    Column("electric_car", String(40), nullable=False),
    Column("car_km_per_year", Integer),
    Column("battery_interest", String(20), nullable=False),
    Column("annual_kwh", Float),
    Column("price_ct_per_kwh", Float),
    # Maintained by the account manager.
    Column("status", String(20), nullable=False, default=EnquiryStatus.NEW.value),
    Column("notes", Text, nullable=False, default=""),
    sqlite_autoincrement=True,
)

roofs = Table(
    "roofs",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("submission_id", ForeignKey("submissions.id"), nullable=False),
    Column("number", Integer, nullable=False),
    Column("google_building_id", String(200)),
    Column("imagery_quality", String(20)),
    Column("imagery_date", Date),
    Column("outline", Text),  # JSON list of {latitude, longitude}
    sqlite_autoincrement=True,
)

faces = Table(
    "faces",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("roof_id", ForeignKey("roofs.id"), nullable=False),
    Column("number", Integer, nullable=False),
    Column("pitch_degrees", Float),
    Column("azimuth_degrees", Float),
    Column("area_m2", Float, nullable=False),
    Column("source", String(20), nullable=False),
    Column("drawn", Boolean, nullable=False),
    Column("google_pitch_degrees", Float),
    Column("google_azimuth_degrees", Float),
    Column("google_area_m2", Float),
    Column("latitude", Float),
    Column("longitude", Float),
    sqlite_autoincrement=True,
)

ENERGY_FIELDS = list(EnergyProfile.model_fields)


# --- Operations --------------------------------------------------------------------


def connect(database_url: str) -> Engine:
    """Open the database and create missing tables. Raises StorageError."""
    url = make_url(database_url)
    database = url.database
    if url.get_backend_name() == "sqlite" and database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)
    try:
        engine = create_engine(url)
        metadata.create_all(engine)
    except SQLAlchemyError as exc:
        raise StorageError("The database could not be opened.") from exc
    return engine


def save_submission(engine: Engine, submission: Submission, *, now: datetime) -> int:
    """Save everything in one transaction and return the new submission's id.

    Raises DuplicateEmailError if the email was used before, StorageError if the
    database fails. Either way nothing is saved.
    """
    try:
        with engine.begin() as conn:  # commits at the end, rolls back on error
            submission_id = _insert(
                conn, insert(submissions).values(_submission_row(submission, now))
            )
            for number, roof in enumerate(submission.roofs, start=1):
                roof_id = _insert(
                    conn, insert(roofs).values(_roof_row(submission_id, number, roof))
                )
                if roof.faces:
                    conn.execute(
                        insert(faces),
                        [_face_row(roof_id, n, f) for n, f in enumerate(roof.faces, 1)],
                    )
    except IntegrityError as exc:
        # The only unique column is the email.
        raise DuplicateEmailError(submission.contact.email) from exc
    except SQLAlchemyError as exc:
        raise StorageError("The enquiry could not be saved.") from exc
    return submission_id


def _insert(conn: Connection, statement: Insert) -> int:
    """Run one INSERT and return the new row's id.

    Uses inserted_primary_key rather than RETURNING, because not every database
    supports RETURNING (e.g. MySQL) and DATABASE_URL must stay swappable.
    """
    key = conn.execute(statement).inserted_primary_key
    if key is None:  # only for statements that don't insert a single row
        raise StorageError("The database did not return the new row's id.")
    return key[0]


def latest_submission_id(engine: Engine) -> int | None:
    with engine.connect() as conn:
        return conn.execute(select(func.max(submissions.c.id))).scalar()


def list_submissions(engine: Engine) -> list[SubmissionOverview]:
    """All enquiries, newest first, with their number of roofs and total roof area."""
    roof_area = (
        select(
            roofs.c.submission_id,
            func.count(func.distinct(roofs.c.id)).label("roof_count"),
            func.coalesce(func.sum(faces.c.area_m2), 0).label("total_area_m2"),
        )
        .join(faces, faces.c.roof_id == roofs.c.id, isouter=True)
        .group_by(roofs.c.submission_id)
        .subquery()
    )
    query = (
        select(
            submissions.c.id,
            submissions.c.created_at,
            submissions.c.name,
            submissions.c.email,
            submissions.c.address,
            submissions.c.status,
            func.coalesce(roof_area.c.roof_count, 0).label("roof_count"),
            func.coalesce(roof_area.c.total_area_m2, 0).label("total_area_m2"),
        )
        .join(roof_area, roof_area.c.submission_id == submissions.c.id, isouter=True)
        .order_by(submissions.c.created_at.desc(), submissions.c.id.desc())
    )
    with engine.connect() as conn:
        rows = conn.execute(query).mappings().all()
    return [
        SubmissionOverview(
            **dict(row) | {"created_at": row["created_at"].replace(tzinfo=UTC)}
        )
        for row in rows
    ]


def load_submission(engine: Engine, submission_id: int) -> SavedSubmission:
    """Raises LookupError if there is no such submission."""
    with engine.connect() as conn:
        row = (
            conn.execute(select(submissions).where(submissions.c.id == submission_id))
            .mappings()
            .first()
        )
        if row is None:
            raise LookupError(f"No submission with id {submission_id}.")
        roof_rows = (
            conn.execute(
                select(roofs)
                .where(roofs.c.submission_id == submission_id)
                .order_by(roofs.c.number)
            )
            .mappings()
            .all()
        )
        saved_roofs = []
        for roof in roof_rows:
            face_rows = (
                conn.execute(
                    select(faces)
                    .where(faces.c.roof_id == roof["id"])
                    .order_by(faces.c.number)
                )
                .mappings()
                .all()
            )
            saved_roofs.append(_saved_roof(roof, face_rows))

    return SavedSubmission(
        id=row["id"],
        created_at=row["created_at"].replace(tzinfo=UTC),
        name=row["name"],
        email=row["email"],
        consent_text=row["consent_text"],
        address=row["address"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        location_type=row["location_type"],
        energy=EnergyProfile(
            **{f: row[f] for f in ENERGY_FIELDS}
            | {"heating": json.loads(row["heating"])}
        ),
        roofs=saved_roofs,
        status=row["status"],
        notes=row["notes"],
    )


def update_enquiry(
    engine: Engine,
    submission_id: int,
    *,
    status: EnquiryStatus | None = None,
    notes: str | None = None,
) -> None:
    """Change the status and/or notes. Raises LookupError for an unknown id."""
    values = {}
    if status is not None:
        values["status"] = status.value
    if notes is not None:
        values["notes"] = notes.strip()
    if not values:
        return
    try:
        with engine.begin() as conn:
            result = conn.execute(
                update(submissions)
                .where(submissions.c.id == submission_id)
                .values(**values)
            )
    except SQLAlchemyError as exc:
        raise StorageError("The enquiry could not be updated.") from exc
    if result.rowcount == 0:
        raise LookupError(f"No submission with id {submission_id}.")


def delete_enquiry(engine: Engine, submission_id: int) -> None:
    """Delete an enquiry with its roofs and faces, in one transaction (AC15).

    Raises LookupError for an unknown id, StorageError if the database fails.
    """
    try:
        with engine.begin() as conn:  # all or nothing
            roof_ids = select(roofs.c.id).where(roofs.c.submission_id == submission_id)
            conn.execute(delete(faces).where(faces.c.roof_id.in_(roof_ids)))
            conn.execute(delete(roofs).where(roofs.c.submission_id == submission_id))
            result = conn.execute(
                delete(submissions).where(submissions.c.id == submission_id)
            )
    except SQLAlchemyError as exc:
        raise StorageError("The enquiry could not be deleted.") from exc
    if result.rowcount == 0:
        raise LookupError(f"No submission with id {submission_id}.")


# --- Row conversion ----------------------------------------------------------------


def _submission_row(submission: Submission, now: datetime) -> dict:
    a = submission.address
    return {
        "created_at": now.astimezone(UTC).replace(tzinfo=None),
        "name": submission.contact.name,
        "email": submission.contact.email,
        "consent_text": submission.contact.consent_text,
        "address": a.formatted_address,
        "latitude": a.latitude,
        "longitude": a.longitude,
        "location_type": a.location_type,
        **_energy_row(submission.energy),
    }


def _energy_row(energy: EnergyProfile) -> dict:
    row = energy.model_dump(mode="json")
    row["heating"] = json.dumps(row["heating"])
    return row


def _roof_row(submission_id: int, number: int, roof: SelectedRoof) -> dict:
    b = roof.building
    return {
        "submission_id": submission_id,
        "number": number,
        "google_building_id": b.id if b else None,
        "imagery_quality": b.imagery_quality if b else None,
        "imagery_date": b.imagery_date if b else None,
        "outline": (
            json.dumps([p.model_dump() for p in roof.outline]) if roof.outline else None
        ),
    }


def _face_row(roof_id: int, number: int, face) -> dict:
    o, c = face.original, face.center
    return {
        "roof_id": roof_id,
        "number": number,
        "pitch_degrees": face.pitch_degrees,
        "azimuth_degrees": face.azimuth_degrees,
        "area_m2": face.area_m2,
        "source": face.source.value,
        "drawn": face.drawn,
        "google_pitch_degrees": o.pitch_degrees if o else None,
        "google_azimuth_degrees": o.azimuth_degrees if o else None,
        "google_area_m2": o.area_m2 if o else None,
        "latitude": c.latitude if c else None,
        "longitude": c.longitude if c else None,
    }


def _saved_roof(roof, face_rows) -> SavedRoof:
    outline = (
        [LatLng(**p) for p in json.loads(roof["outline"])] if roof["outline"] else None
    )
    return SavedRoof(
        number=roof["number"],
        google_building_id=roof["google_building_id"],
        imagery_quality=roof["imagery_quality"],
        imagery_date=roof["imagery_date"],
        outline=outline,
        faces=[
            SavedFace(**{k: f[k] for k in SavedFace.model_fields}) for f in face_rows
        ],
    )
