import base64
import hashlib
import hmac
import re
import secrets

SESSION_HOURS = 8
MAX_FAILURES = 5
LOCK_MINUTES = 15
MIN_PASSWORD = 10
USERNAME = re.compile(r"[a-z][a-z0-9._-]{2,39}")


class AuthError(ValueError):
    pass


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return base64.b64encode(salt).decode() + ":" + base64.b64encode(key).decode()


def password_matches(password: str, stored: str) -> bool:
    salt = base64.b64decode(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


NOBODY = hash_password(secrets.token_urlsafe(16))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(conn, username: str, password: str, role: str) -> None:
    username = username.strip().lower()
    if not USERNAME.fullmatch(username):
        raise AuthError("Use 3 to 40 small letters, digits, dots or dashes for the username, starting with a letter.")
    if not MIN_PASSWORD <= len(password) <= 200:
        raise AuthError(f"The password must have at least {MIN_PASSWORD} characters.")
    made = conn.execute(
        "insert into users (username, password_hash, role) values (%s, %s, %s) on conflict (username) do nothing returning id",
        (username, hash_password(password), role),
    ).fetchone()
    if made is None:
        raise AuthError("That username is taken.")


def create_first_users(conn, settings) -> None:
    for (username, password), role in ((settings.admin, "admin"), (settings.public, "public")):
        username = username.strip().lower()
        if conn.execute("select 1 from users where username = %s", (username,)).fetchone():
            continue
        if password in ("", "change-me"):
            raise RuntimeError(f"Set the {role} password in .env first. Running python make_env.py does this for you.")
        create_user(conn, username, password, role)


def login(conn, username: str, password: str) -> dict | None:
    user = conn.execute(
        "select *, coalesce(locked_until > now(), false) as locked from users where username = %s for update",
        (username.strip().lower(),),
    ).fetchone()
    correct = password_matches(password, user["password_hash"] if user else NOBODY)
    if user is None or user["locked"]:
        return None
    if not correct:
        conn.execute(
            """update users set
                   failed_logins = case when failed_logins + 1 >= %(max)s then 0 else failed_logins + 1 end,
                   locked_until = case when failed_logins + 1 >= %(max)s then now() + make_interval(mins => %(mins)s) end
               where id = %(id)s""",
            {"max": MAX_FAILURES, "mins": LOCK_MINUTES, "id": user["id"]},
        )
        return None
    token = secrets.token_urlsafe(32)
    conn.execute("update users set failed_logins = 0, locked_until = null where id = %s", (user["id"],))
    conn.execute("delete from sessions where expires_at < now()")
    conn.execute(
        "insert into sessions (token_hash, user_id, expires_at) values (%s, %s, now() + make_interval(hours => %s))",
        (token_hash(token), user["id"], SESSION_HOURS),
    )
    return {"token": token, "username": user["username"], "role": user["role"]}


def user_for(conn, token: str) -> dict | None:
    return conn.execute(
        """select u.id, u.username, u.role from sessions s join users u on u.id = s.user_id
           where s.token_hash = %s and s.expires_at > now()""",
        (token_hash(token),),
    ).fetchone()


def logout(conn, token: str) -> None:
    conn.execute("delete from sessions where token_hash = %s", (token_hash(token),))
