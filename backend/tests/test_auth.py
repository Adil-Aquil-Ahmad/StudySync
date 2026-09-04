from tests.conftest import signup


def test_signup_creates_student_and_enrollment(client):
    token = signup(client)
    assert token

    response = client.get("/students/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Test Student"
    assert len(body["enrollments"]) == 1
    assert body["enrollments"][0]["course"] == "B.Tech CSE"
    assert body["enrollments"][0]["semester"] == 4


def test_signup_duplicate_email_conflict(client):
    signup(client, email="dup@example.com")
    response = client.post(
        "/auth/signup",
        json={
            "name": "Another",
            "email": "dup@example.com",
            "password": "password123",
            "course": "B.Tech CSE",
            "year": 1,
            "semester": 1,
            "academic_year": "2026-27",
        },
    )
    assert response.status_code == 409


def test_login_wrong_password_returns_401(client):
    signup(client, email="wrongpass@example.com")
    response = client.post(
        "/auth/login", json={"email": "wrongpass@example.com", "password": "not-the-password"}
    )
    assert response.status_code == 401


def test_password_is_hashed_not_plaintext(client, db_session):
    signup(client, email="hashcheck@example.com")
    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == "hashcheck@example.com").first()
    assert student.password_hash != "password123"
    assert student.password_hash.startswith("$argon2")


def test_students_me_requires_auth(client):
    response = client.get("/students/me")
    assert response.status_code == 403
