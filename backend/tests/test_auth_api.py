"""api/auth + api/sessions 集成测试：httpx ASGITransport + 临时 SQLite（无外部服务）。

注意：ASGITransport 不运行 lifespan，建表由 db_factory fixture 完成。
"""
import httpx
import pytest

from app.core.security import hash_password
from app.main import app


@pytest.fixture()
async def client(db_factory):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


async def _register(client, username="newuser", password="NewPass123"):
    return await client.post("/api/auth/register", json={"username": username, "password": password})


class TestRegister:
    @pytest.mark.asyncio
    async def test_register_success(self, client):
        resp = await _register(client)
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["username"] == "newuser"
        assert data["user"]["is_admin"] is False
        assert data["access_token"]

    @pytest.mark.asyncio
    async def test_duplicate_username_409(self, client):
        await _register(client, "duplicate")
        resp = await _register(client, "duplicate")
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_weak_password_rejected(self, client):
        resp = await _register(client, "weakpwd", password="12345678")  # 无字母
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_bad_username_charset(self, client):
        resp = await _register(client, "中文用户名!")
        assert resp.status_code == 422


class TestLogin:
    @pytest.mark.asyncio
    async def test_login_success_and_tokens(self, client):
        await _register(client, "loginuser")
        resp = await client.post("/api/auth/login", json={"username": "loginuser", "password": "NewPass123"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["access_token"] and data["refresh_token"]
        assert data["user"]["must_change_password"] is False

    @pytest.mark.asyncio
    async def test_wrong_password_401(self, client):
        await _register(client, "wrongpwd")
        resp = await client.post("/api/auth/login", json={"username": "wrongpwd", "password": "BadPass123"})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_nonexistent_user_401(self, client):
        resp = await client.post("/api/auth/login", json={"username": "ghost", "password": "Ghost1234"})
        assert resp.status_code == 401


class TestTokenLifecycle:
    @pytest.mark.asyncio
    async def test_me_requires_token(self, client):
        assert (await client.get("/api/auth/me")).status_code == 401

    @pytest.mark.asyncio
    async def test_refresh_rotates_and_old_valid_until_version_change(self, client):
        """刷新后新令牌可用；改密使旧 refresh 失效（token_version 机制）。"""
        await _register(client, "refreshuser")
        login = (await client.post("/api/auth/login", json={"username": "refreshuser", "password": "NewPass123"})).json()
        old_refresh = login["refresh_token"]
        access = login["access_token"]

        # refresh 轮换
        r = await client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
        assert r.status_code == 200
        new_payload = r.json()

        # 改密 -> token_version+1 -> 旧 refresh 失效
        chg = await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {access}"},
            json={"old_password": "NewPass123", "new_password": "Changed456"},
        )
        assert chg.status_code == 200
        r2 = await client.post("/api/auth/refresh", json={"refresh_token": new_payload["refresh_token"]})
        assert r2.status_code == 401, "改密后 refresh 必须失效"

    @pytest.mark.asyncio
    async def test_change_password_invalidates_old_access(self, client):
        await _register(client, "chguser")
        login = (await client.post("/api/auth/login", json={"username": "chguser", "password": "NewPass123"})).json()
        await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {login['access_token']}"},
            json={"old_password": "NewPass123", "new_password": "Changed456"},
        )
        me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {login['access_token']}"})
        assert me.status_code == 401

    @pytest.mark.asyncio
    async def test_change_password_wrong_old_400(self, client):
        await _register(client, "chg2")
        login = (await client.post("/api/auth/login", json={"username": "chg2", "password": "NewPass123"})).json()
        resp = await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {login['access_token']}"},
            json={"old_password": "WrongOld1", "new_password": "Changed456"},
        )
        assert resp.status_code == 400


class TestAdminForcePasswordChange:
    @pytest.mark.asyncio
    async def test_admin_must_change_password_guard(self, client, db_factory):
        async with db_factory() as db:
            from app.core.models import User

            db.add(User(username="adminx", password_hash=hash_password("Init1234"),
                        is_admin=True, must_change_password=True))
            await db.commit()

        login = (await client.post("/api/auth/login", json={"username": "adminx", "password": "Init1234"})).json()
        assert login["user"]["must_change_password"] is True
        # 未改密时访问业务接口 -> 403 PASSWORD_CHANGE_REQUIRED
        resp = await client.get("/api/sessions", headers={"Authorization": f"Bearer {login['access_token']}"})
        assert resp.status_code == 403
        assert resp.json()["detail"]["code"] == "PASSWORD_CHANGE_REQUIRED"
        # 改密后恢复
        await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {login['access_token']}"},
            json={"old_password": "Init1234", "new_password": "InitChanged1"},
        )
        login2 = (await client.post("/api/auth/login", json={"username": "adminx", "password": "InitChanged1"})).json()
        ok = await client.get("/api/sessions", headers={"Authorization": f"Bearer {login2['access_token']}"})
        assert ok.status_code == 200


class TestSessionScope:
    @pytest.mark.asyncio
    async def test_sessions_are_per_user(self, client):
        await _register(client, "u1")
        await _register(client, "u2")
        tok1 = (await client.post("/api/auth/login", json={"username": "u1", "password": "NewPass123"})).json()["access_token"]
        tok2 = (await client.post("/api/auth/login", json={"username": "u2", "password": "NewPass123"})).json()["access_token"]

        s = await client.post("/api/sessions", headers={"Authorization": f"Bearer {tok1}"}, json={})
        assert s.status_code == 200
        sid = s.json()["id"]

        # u2 访问 u1 的会话 -> 404（越权隔离）
        r = await client.get(f"/api/sessions/{sid}/messages", headers={"Authorization": f"Bearer {tok2}"})
        assert r.status_code == 404

        # u1 可访问
        r1 = await client.get(f"/api/sessions/{sid}/messages", headers={"Authorization": f"Bearer {tok1}"})
        assert r1.status_code == 200

    @pytest.mark.asyncio
    async def test_non_admin_cannot_access_admin_api(self, client):
        await _register(client, "normaluser")
        tok = (await client.post("/api/auth/login", json={"username": "normaluser", "password": "NewPass123"})).json()["access_token"]
        resp = await client.get("/api/admin/stats", headers={"Authorization": f"Bearer {tok}"})
        assert resp.status_code == 403
