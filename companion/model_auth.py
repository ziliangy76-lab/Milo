"""Milo 独立的 Windows 凭证存储和 Sign in with ChatGPT 桌面授权。"""
import base64
import hashlib
import json
import os
import secrets
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt

from .api_profiles import API_ID
from .model_http import ModelError, RequestError

AUTH = "auth.openai.com"
ISSUER = "https://" + AUTH
RESOURCE = "https://api.openai.com/v1"
TOKEN = "/api/accounts/oauth/token"
DYNAMIC = "dynamic_agent_client"
SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PROVIDERS = {"chatgpt": "ChatGPT", "openai": "OpenAI API", "gemini": "Gemini"}


class Vault:
    """每个提供商一份 DPAPI 密文，明文不经过 WebChannel 或临时文件。"""
    def __init__(self, directory):
        self.directory = directory / "cloud"

    def path(self, provider):
        if provider != "chatgpt" and not API_ID.fullmatch(provider):
            raise ModelError("无效的连接标识。")
        return self.directory / (provider + ".bin")

    def profiles(self):
        if not self.directory.is_dir():
            return []
        return sorted(p.stem for p in self.directory.glob("*.bin")
                      if API_ID.fullmatch(p.stem) and p.is_file())

    def remove_profile(self, provider):
        if not API_ID.fullmatch(provider):
            raise ModelError("无效的 API 服务。")
        try:
            self.path(provider).unlink()
        except OSError:
            raise ModelError("无法移除该服务，请检查本机文件权限。") from None

    def load(self, provider):
        file = self.path(provider)
        if not file.is_file():
            return {}
        try:
            import win32crypt
            raw = win32crypt.CryptUnprotectData(file.read_bytes(), provider.encode(), None, None, 1)[1]
            return json.loads(raw)
        except Exception:
            raise ModelError("Windows 无法解锁本机的连接信息，请在原账户中打开。") from None

    def save(self, provider, data):
        file = self.path(provider)
        try:
            import win32crypt
            encrypted = win32crypt.CryptProtectData(json.dumps(data).encode(), "Milo",
                                                     provider.encode(), None, None, 1)
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.directory, delete=False) as f:
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, file)
        except Exception:
            raise ModelError("无法安全保存连接。请检查 Windows 账户和目录权限。") from None


class Callback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # 回调路径含授权码。

    def setup(self):
        self.request.settimeout(1.5)
        super().setup()

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/auth/callback" or self.headers.get("Host") != self.server.address:
            self.send_error(404)
            return
        fields = parse_qs(url.query, keep_blank_values=True)
        if any(len(v) != 1 for v in fields.values()) or fields.get("state") != [self.server.state]:
            self.send_error(400)
            return
        self.server.result = {k: v[0] for k, v in fields.items()}
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Milo 已收到登录结果。请关闭本页，返回桌宠查看连接状态。".encode())


class LocalListener(HTTPServer):
    allow_reuse_address = False

    def handle_error(self, *args):
        pass  # 不把浏览器请求写入标准错误流。


def authorize(transfer, host_id, existing="", launch=webbrowser.open):
    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with LocalListener(("127.0.0.1", 0), Callback) as listener:
        listener.address = f"127.0.0.1:{listener.server_port}"
        listener.timeout, listener.state, listener.result = .25, state, None
        redirect = "http://" + listener.address + "/auth/callback"
        query = dict(client_id=existing or DYNAMIC, ext_agent_host_id=host_id, response_type="code",
                     redirect_uri=redirect, scope=SCOPE, resource=RESOURCE, state=state, nonce=nonce,
                     code_challenge_method="S256", code_challenge=challenge)
        if not existing:
            query["agent_name_hint"] = "Milo"
        if not launch(ISSUER + "/api/accounts/authorize?" + urlencode(query)):
            raise ModelError("无法打开系统浏览器，请检查默认浏览器。")
        while listener.result is None:
            transfer.check()
            listener.handle_request()
        result = listener.result

    if "error" in result or not result.get("code"):
        raise ModelError("没有完成登录授权。你也可以继续使用本机模式。")
    client = result.get("client_id", existing)
    if not client or client == DYNAMIC or (existing and existing != client):
        raise ModelError("登录标识不匹配，请重新连接。")
    return dict(grant_type="authorization_code", client_id=client, code=result["code"],
                code_verifier=verifier, redirect_uri=redirect, resource=RESOURCE), nonce


def validate_id(transfer, token, client, nonce):
    keys = transfer.fetch(AUTH, "/.well-known/jwks.json")
    try:
        kid = jwt.get_unverified_header(token)["kid"]
        key = next(k for k in keys["keys"] if k.get("kid") == kid and k["kty"] == "RSA"
                   and k.get("use", "sig") == "sig" and k.get("alg", "RS256") == "RS256")
        claims = jwt.decode(token, jwt.PyJWK.from_dict(key, algorithm="RS256").key, algorithms=["RS256"],
                            audience=client, issuer=ISSUER,
                            options={"require": ["sub", "iss", "exp", "iat", "aud", "nonce"]})
        if (not claims["sub"] or claims["nonce"] != nonce
                or claims.get("azp", client) != client):
            raise ValueError()
        return claims["sub"]
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError, KeyError, StopIteration):
        raise ModelError("无法核验 OpenAI 的登录身份，本次连接未保存。") from None


def exchange(transfer, form, previous, nonce=None):
    try:
        reply = transfer.fetch(AUTH, TOKEN, form=form)
    except RequestError as exc:
        if exc.status in (400, 401, 403):
            raise ModelError("ChatGPT 授权已失效，请重新登录。") from None
        raise
    scopes = reply.get("scope", previous.get("scope", "") if nonce is None else "")
    if not {"resource.invoke", "chatgpt.tokens.use.direct"} <= set(scopes.split()):
        raise ModelError("未获得订阅用量权限。请重新登录并允许 Milo 使用你的 ChatGPT 套餐。")
    if (not reply.get("access_token") or not reply.get("refresh_token")
            or reply.get("token_type", "").lower() != "bearer" or not reply.get("expires_in")):
        raise ModelError("授权信息不完整，请重新登录。")
    data = dict(previous, access_token=reply["access_token"], refresh_token=reply["refresh_token"],
                scope=scopes, expires=time.time() + int(reply["expires_in"]))
    if nonce is not None:
        subject = validate_id(transfer, reply.get("id_token", ""), form["client_id"], nonce)
        if previous.get("subject", subject) != subject:
            raise ModelError("登录账户不一致，请先断开原来的账户。")
        data.update(subject=subject, client=form["client_id"])
    return data


def sign_in(transfer, vault):
    previous = vault.load("chatgpt")
    if not previous.get("host"):
        previous["host"] = uuid.uuid4().urn
        vault.save("chatgpt", previous)
    form, nonce = authorize(transfer, previous["host"], previous.get("client", ""))
    updated = exchange(transfer, form, previous, nonce)
    vault.save("chatgpt", updated)
    return updated


def credentials(transfer, vault, provider):
    data = vault.load(provider)
    if provider == "chatgpt":
        if not data.get("refresh_token"):
            raise ModelError("请先登录 ChatGPT。")
        if data["expires"] <= time.time() + 60:
            form = dict(grant_type="refresh_token", client_id=data["client"],
                        refresh_token=data["refresh_token"], resource=RESOURCE)
            data = exchange(transfer, form, data)
            vault.save(provider, data)
    elif not data.get("key") and not data.get("base_url"):
        raise ModelError("请先在模型中心配置密钥。")
    return data


def disconnect(transfer, vault, provider):
    data = vault.load(provider)
    notice = "已移除本机凭证。"
    if provider == "chatgpt" and data.get("refresh_token"):
        form = dict(token=data["refresh_token"], token_type_hint="refresh_token",
                    client_id=data["client"])
        for attempt in range(2):
            try:
                transfer.fetch(AUTH, "/api/accounts/oauth/revoke", form=form)
                break
            except ModelError:
                if attempt == 0 and not transfer.stop.wait(.6):
                    continue
                notice = "本机已退出，未确认远端撤销。请在 ChatGPT 的登录连接中检查 Milo。"
    vault.save(provider, {"host": data["host"]} if provider == "chatgpt" and "host" in data else {})
    return notice
