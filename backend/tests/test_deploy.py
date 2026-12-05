"""Hosting support: database URL forms and the simple password sign-in."""
from app.core.config import get_settings, normalise_db_url


def test_database_url_forms():
    assert normalise_db_url("postgres://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert normalise_db_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_db_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


def test_no_password_means_open_demo_mode(client):
    assert client.get("/api/auth/mode").json()["mode"] == "none"
    assert client.get("/api/products").status_code == 200


def test_password_sign_in(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_password", "correct horse")
    monkeypatch.setattr(s, "app_secret", "test-secret")
    assert client.get("/api/auth/mode").json()["mode"] == "password"
    assert client.get("/api/health").status_code == 200  # health stays public
    assert client.get("/api/products").status_code == 401
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    token = client.post("/api/auth/login", json={"password": "correct horse"}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/products", headers=h).status_code == 200
    assert client.get("/api/products", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    monkeypatch.setattr(s, "app_secret", "rotated")  # changing the secret signs everyone out
    assert client.get("/api/products", headers=h).status_code == 401
