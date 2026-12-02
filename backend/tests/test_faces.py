"""Family face recognition (face-recognition; docs/vision/design.md sections 3–5)."""

import io
import json
import math
import zipfile
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FaceEmbedding

from tests.conftest import Register
from tests.test_family import Setup, image_bytes

DIM = 128


def unit(seed: int, dim: int = DIM) -> list[float]:
    raw = [math.sin(seed * 7.3 + i * 1.1) for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def turn_on(s: Setup, **confirm: bool) -> Any:
    body = {"kind": "face", "granted": True, "members_agreed": True, "guardian_for_minors": True, **confirm}
    return s.client.post(f"/api/patients/{s.pid}/consents", json=body, headers=s.cg)


def person_with_photos(s: Setup, n: int = 2, name: str = "Rahul") -> tuple[int, list[str]]:
    member = s.add(name)
    for _ in range(n):
        assert s.upload(member["id"], image_bytes(size=(600, 600))).status_code == 201
    photos = s.client.get(s.base, headers=s.cg).json()
    ids = next(m for m in photos if m["id"] == member["id"])["photos"]
    return member["id"], [p["id"] for p in ids]


def put_faces(s: Setup, member_id: int, photos: list[str], seed: int = 1, model: str = "sface-int8-2021dec+yunet-2023mar") -> Any:
    body = {"model": model, "faces": [{"photo": p, "vector": unit(seed + i), "quality": {"eye_px": 90}} for i, p in enumerate(photos)]}
    return s.client.put(f"{s.base}/{member_id}/faces", json=body, headers=s.cg)


def test_opt_in_needs_photos_and_both_confirmations(client: TestClient, register: Register) -> None:
    s = Setup(client, register)
    for missing in ({"members_agreed": False}, {"guardian_for_minors": False}):
        response = turn_on(s, **missing)
        assert response.status_code == 422 and "confirm" in response.json()["detail"]
    assert turn_on(s).status_code == 200
    patient = next(p for p in client.get("/api/patients", headers=s.cg).json() if p["id"] == s.pid)
    assert patient["face_enabled"] is True
    assert client.get("/api/auth/me", headers=s.patient).json()["face_enabled"] is True
    consent = next(c for c in client.get(f"/api/patients/{s.pid}/consents", headers=s.cg).json() if c["kind"] == "face")
    assert consent["basis"] == "members_agreed,guardian_for_minors" and consent["policy_version"].startswith("face-")

    # Without photos it can't be turned on.
    client.post(f"/api/patients/{s.pid}/consents", json={"kind": "face", "granted": False}, headers=s.cg)
    client.post(f"/api/patients/{s.pid}/consents", json={"kind": "photos", "granted": False}, headers=s.cg)
    assert turn_on(s).status_code == 422


def test_faces_are_stored_checked_and_served_to_the_elder_only(client: TestClient, register: Register) -> None:
    s = Setup(client, register)
    member_id, photos = person_with_photos(s)
    # Off: nothing can be stored, and the elder's phone gets nothing.
    assert put_faces(s, member_id, photos).status_code == 409
    assert client.get("/api/me/faces", headers=s.patient).json() == {"enabled": False, "people": []}

    assert turn_on(s).status_code == 200
    stored = put_faces(s, member_id, photos)
    assert stored.status_code == 200, stored.text
    assert [r["photo"] for r in stored.json()] == photos
    rows = client.get(f"/api/patients/{s.pid}/faces", headers=s.cg).json()
    assert len(rows) == 2 and "vector" not in rows[0] and rows[0]["quality"] == {"eye_px": 90}

    mine = client.get("/api/me/faces", headers=s.patient).json()
    assert mine["enabled"] is True
    [rahul] = mine["people"]
    assert rahul["name"] == "Rahul" and rahul["relation"] == "Grandson" and len(rahul["faces"]) == 2
    assert abs(sum(v * v for v in rahul["faces"][0]["vector"]) - 1) < 1e-4
    # Caregivers use the caregiver route; the elder can't write.
    assert client.get("/api/me/faces", headers=s.cg).status_code == 403
    assert client.put(f"{s.base}/{member_id}/faces", json={"model": "x" * 5, "faces": []}, headers=s.patient).status_code == 403

    # Replacing a person's faces replaces them all.
    assert put_faces(s, member_id, photos[:1], seed=9).status_code == 200
    assert len(client.get(f"/api/patients/{s.pid}/faces", headers=s.cg).json()) == 1


def test_bad_face_data_is_refused(client: TestClient, register: Register) -> None:
    s = Setup(client, register)
    member_id, photos = person_with_photos(s, n=1)
    turn_on(s)
    other_id, _ = person_with_photos(s, n=1, name="Meena")
    url = f"{s.base}/{member_id}/faces"
    not_unit = [v * 2 for v in unit(1)]
    for body, code in [
        ({"model": "sface", "faces": [{"photo": photos[0], "vector": not_unit}]}, 422),
        ({"model": "sface", "faces": [{"photo": photos[0], "vector": unit(1, dim=32)}]}, 422),
        ({"model": "sface", "faces": [{"photo": "a" * 32, "vector": unit(1)}]}, 404),
        ({"model": "Bad Model!", "faces": [{"photo": photos[0], "vector": unit(1)}]}, 422),
    ]:
        assert client.put(url, json=body, headers=s.cg).status_code == code, body["model"]
    # Another person's photo can't be used for this person.
    _, other_photos = person_with_photos(s, n=1, name="Ravi")
    assert put_faces(s, member_id, other_photos).status_code == 404
    assert client.put(f"{s.base}/999999/faces", json={"model": "sface", "faces": []}, headers=s.cg).status_code == 404
    assert other_id


def test_deleting_photos_people_or_consent_deletes_faces(client: TestClient, register: Register) -> None:
    s = Setup(client, register)
    turn_on(s)
    member_id, photos = person_with_photos(s, n=3)
    meena_id, meena_photos = person_with_photos(s, n=1, name="Meena")
    put_faces(s, member_id, photos)
    put_faces(s, meena_id, meena_photos, seed=20)
    count = lambda: len(client.get(f"/api/patients/{s.pid}/faces", headers=s.cg).json())  # noqa: E731
    assert count() == 4

    assert client.delete(f"{s.base}/{member_id}/photos/{photos[0]}", headers=s.cg).status_code == 200
    assert count() == 3
    assert client.delete(f"{s.base}/{meena_id}", headers=s.cg).status_code == 204
    assert count() == 2

    withdrawn = client.post(f"/api/patients/{s.pid}/consents", json={"kind": "face", "granted": False}, headers=s.cg)
    assert withdrawn.status_code == 200 and withdrawn.json()["deleted"] == 2
    assert count() == 0 and withdrawn.json()["patient"]["face_enabled"] is False

    # Withdrawing photos also ends face recognition.
    turn_on(s)
    put_faces(s, member_id, photos[1:])
    client.post(f"/api/patients/{s.pid}/consents", json={"kind": "photos", "granted": False}, headers=s.cg)
    assert count() == 0
    assert client.get("/api/auth/me", headers=s.patient).json()["face_enabled"] is False
    titles = [e["title"] for e in client.get(f"/api/patients/{s.pid}/timeline?days=1&kinds=settings", headers=s.cg).json()]
    assert "Consent given: Face recognition" in titles and "Consent withdrawn: Face recognition" in titles


def test_export_includes_faces_and_account_deletion_removes_them(client: TestClient, register: Register, db: Session) -> None:
    s = Setup(client, register)
    turn_on(s)
    member_id, photos = person_with_photos(s, n=1)
    put_faces(s, member_id, photos)
    export = client.get("/api/me/export", headers=s.cg)
    assert export.status_code == 200
    with zipfile.ZipFile(io.BytesIO(export.content)) as z:
        data = json.loads(z.read(next(n for n in z.namelist() if n.endswith(".json"))))
    [face] = data["elders"][0]["face_embeddings"]
    assert face["member_id"] == member_id and len(face["vector"]) == DIM

    deleted = client.post("/api/me/delete", json={"confirm": "DELETE", "password": "password123"}, headers=s.cg)
    assert deleted.status_code == 200, deleted.text
    assert db.scalar(select(func.count()).select_from(FaceEmbedding)) == 0
