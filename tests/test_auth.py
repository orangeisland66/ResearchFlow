from conftest import auth


def test_token_revocation_and_invalid_login(client):
    headers = auth(client)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.get("/api/v1/documents").status_code == 401
    invalid = client.post(
        "/api/v1/auth/login", json={"email": "reader@example.com", "password": "incorrect-password"}
    )
    assert invalid.status_code == 401
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
