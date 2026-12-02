"""Family face recognition (face-recognition; docs/vision/design.md).

- Caregivers store the faces their browser found in a person's family photos, and see which
  photos are used (`/patients/{id}/faces`, `/patients/{id}/family/{mid}/faces`).
- The elder's phone downloads who it can recognise (`/me/faces`): names, relations and vectors,
  never photos. Matching happens on the phone; camera pictures never reach the server.
Photos are referred to by their photo id (as in `/patients/{id}/family/{mid}/photos/{photo_id}`).
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from app.deps import CurrentCaregiver, CurrentPatient, DbSession, Now, ensure_patient_access
from app.models import FamilyMember, User
from app.schemas import FacePersonOut, FaceRowOut, FaceVectorOut, MemberFacesIn, MyFacesOut
from app.services import faces, family
from app.services.faces import FaceError, FaceIn

router = APIRouter(tags=["faces"])


def _photo_id(file_name: str) -> str:
    return file_name.removesuffix(".jpg")


def _elder(db: Session, caregiver: User, patient_id: int) -> User:
    ensure_patient_access(db, caregiver, patient_id)
    patient = db.get(User, patient_id)
    assert patient is not None
    return patient


def _row(r: object) -> FaceRowOut:
    out = FaceRowOut.model_validate(r)
    return out.model_copy(update={"photo": _photo_id(out.photo)})


@router.get("/patients/{patient_id}/faces", response_model=list[FaceRowOut])
def list_faces(patient_id: int, caregiver: CurrentCaregiver, db: DbSession) -> list[FaceRowOut]:
    """Which family photos are used for the camera (no vectors)."""
    _elder(db, caregiver, patient_id)
    return [_row(r) for r in faces.rows_for(db, patient_id)]


@router.put("/patients/{patient_id}/family/{member_id}/faces", response_model=list[FaceRowOut])
def put_member_faces(
    patient_id: int, member_id: int, body: MemberFacesIn, caregiver: CurrentCaregiver, db: DbSession, now: Now
) -> list[FaceRowOut]:
    """Replace one person's faces with what the caregiver's browser found in their usable photos."""
    patient = _elder(db, caregiver, patient_id)
    member = db.get(FamilyMember, member_id)
    if member is None or member.patient_id != patient_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family member not found")
    items = [FaceIn(photo=f"{f.photo}.jpg", vector=f.vector, quality=f.quality) for f in body.faces]
    try:
        rows = faces.replace_member(db, patient, member, body.model, items, now)
    except FaceError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc) else status.HTTP_409_CONFLICT if "off" in str(exc) else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    return [_row(r) for r in rows]


@router.get("/me/faces", response_model=MyFacesOut)
def my_faces(patient: CurrentPatient, db: DbSession) -> MyFacesOut:
    """The elder's phone: everyone it can recognise, with their faces as vectors."""
    if not faces.enabled(patient):
        return MyFacesOut(enabled=False, people=[])
    by_member: dict[int, list[FaceVectorOut]] = {}
    for r in faces.rows_for(db, patient.id):
        by_member.setdefault(r.member_id, []).append(FaceVectorOut(model=r.model, vector=faces.unpack(r.vector)))
    people = [
        FacePersonOut(member_id=m.id, name=m.name, relation=m.relation, faces=by_member[m.id])
        for m in family.members_for(db, patient.id)
        if m.id in by_member
    ]
    return MyFacesOut(enabled=True, people=people)
