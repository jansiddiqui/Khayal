"""Family face recognition data (face-recognition; docs/vision/design.md sections 3–5).

The server never runs a model or sees a face crop. The caregiver's browser turns each clear,
single-face family photo into an embedding (a unit-length float vector) and stores it here; the
elder's phone downloads the vectors with names and relations and matches the camera picture on
the phone. Face data is biometric, so it has its own opt-in (`ConsentKind.face`), only possible
while family photos are on, with two confirmations recorded with the consent: the pictured family
members agreed, and a parent or guardian agreed for anyone under 18.

Deleting a photo, a person, the elder's account, or withdrawing face recognition or photos deletes
the matching embeddings straight away.
"""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Consent, ConsentKind, FaceEmbedding, FamilyMember, User

# Recorded in Consent.basis: what the caregiver confirmed when turning face recognition on.
FACE_BASIS = "members_agreed,guardian_for_minors"
FACE_POLICY_VERSION = "face-2026-12-draft-1"
# A person has at most 5 photos (services/family.py MAX_PHOTOS), so at most 5 faces.
MAX_FACES_PER_PERSON = 5
MIN_DIM, MAX_DIM = 64, 1024
_MODEL = re.compile(r"^[a-z0-9][a-z0-9._+-]{2,79}$")
_UNIT = 1e-3


class FaceError(ValueError):
    """A request the server can't accept (shown to the caregiver as the reason)."""


def enabled(patient: User) -> bool:
    return patient.face_enabled and patient.photos_enabled


def pack(vector: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack(blob: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(blob) // 4}f", blob))


def check_vector(vector: Sequence[float]) -> None:
    """Shape and value checks: the browser computed it, so this is all the server can verify."""
    if not MIN_DIM <= len(vector) <= MAX_DIM:
        raise FaceError("Face data has the wrong size.")
    if not all(math.isfinite(v) for v in vector):
        raise FaceError("Face data is not valid.")
    if abs(math.sqrt(sum(v * v for v in vector)) - 1.0) > _UNIT:
        raise FaceError("Face data is not valid.")


def delete_for_patient(db: Session, patient_id: int) -> int:
    return db.execute(delete(FaceEmbedding).where(FaceEmbedding.patient_id == patient_id)).rowcount or 0


def delete_for_member(db: Session, member_id: int) -> int:
    return db.execute(delete(FaceEmbedding).where(FaceEmbedding.member_id == member_id)).rowcount or 0


def delete_for_photo(db: Session, member_id: int, photo: str) -> int:
    return (
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.member_id == member_id, FaceEmbedding.photo == photo)).rowcount
        or 0
    )


def _withdraw(db: Session, patient_id: int, now: datetime) -> None:
    for c in db.scalars(
        select(Consent).where(Consent.patient_id == patient_id, Consent.kind == ConsentKind.face, Consent.withdrawn_at.is_(None))
    ):
        c.withdrawn_at = now


def turn_off(db: Session, patient: User, now: datetime) -> int:
    """Withdraw face recognition (also when photos are withdrawn): every embedding is deleted.
    The caller commits."""
    removed = delete_for_patient(db, patient.id)
    if patient.face_enabled:
        _withdraw(db, patient.id, now)
        patient.face_enabled = False
    return removed


def set_consent(
    db: Session,
    caregiver: User,
    patient: User,
    granted: bool,
    now: datetime,
    members_agreed: bool = False,
    guardian_for_minors: bool = False,
) -> int:
    """Opt in (needs photos on and both confirmations) or withdraw (deletes every embedding)."""
    removed = 0
    if granted and not patient.face_enabled:
        if not patient.photos_enabled:
            raise FaceError("Turn on family photos first.")
        if not (members_agreed and guardian_for_minors):
            raise FaceError("Please confirm both points before turning on face recognition.")
        db.add(
            Consent(
                user_id=caregiver.id, patient_id=patient.id, kind=ConsentKind.face, basis=FACE_BASIS,
                policy_version=FACE_POLICY_VERSION, granted_at=now,
            )
        )
        patient.face_enabled = True
    elif not granted:
        removed = turn_off(db, patient, now)
    db.commit()
    return removed


@dataclass(frozen=True)
class FaceIn:
    photo: str
    vector: list[float]
    quality: dict[str, Any] | None


def replace_member(db: Session, patient: User, member: FamilyMember, model: str, faces: Sequence[FaceIn], now: datetime) -> list[FaceEmbedding]:
    """A person's faces, all at once: what the caregiver's browser found in their usable photos.
    Photos it couldn't use are simply not in the list."""
    if not enabled(patient):
        raise FaceError("Face recognition is off for this person.")
    if member.patient_id != patient.id:
        raise FaceError("Family member not found")
    if not _MODEL.match(model):
        raise FaceError("Face data is not valid.")
    if len(faces) > MAX_FACES_PER_PERSON:
        raise FaceError("Too many faces for one person.")
    dims = {len(f.vector) for f in faces}
    if len(dims) > 1:
        raise FaceError("Face data has the wrong size.")
    for f in faces:
        if f.photo not in member.photo_paths:
            raise FaceError("Photo not found")
        check_vector(f.vector)
    delete_for_member(db, member.id)
    rows = [
        FaceEmbedding(
            patient_id=patient.id, member_id=member.id, photo=f.photo, model=model,
            vector=pack(f.vector), quality=f.quality, created_at=now,
        )
        for f in faces
    ]
    db.add_all(rows)
    db.commit()
    return rows


def rows_for(db: Session, patient_id: int) -> list[FaceEmbedding]:
    return list(db.scalars(select(FaceEmbedding).where(FaceEmbedding.patient_id == patient_id).order_by(FaceEmbedding.id)))
