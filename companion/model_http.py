"""套餐登录和用户指定的 API 地址分开处理。每个后台操作独享一个可取消的连接。"""
import http.client
import json
import socket
import ssl
from contextlib import contextmanager, suppress
from threading import Event
from time import monotonic
from urllib.parse import urlencode


from .api_profiles import Endpoint, ModelError


class Stopped(ModelError):
    def __init__(self):
        super().__init__("已停止。")


class RequestError(ModelError):
    def __init__(self, status):
        self.status = status
        super().__init__({
            400: "服务商未接受请求，请检查模型是否支持文本对话。",
            401: "凭证无效或已过期，请重新登录或更新密钥。",
            403: "当前账户没有权限，请检查模型、地区和授权范围。",
            404: "找不到该模型或接口，请刷新列表后重选。",
            429: "已达到用量或频率限制，请检查用量，稍后再试。",
        }.get(status, f"模型服务暂时不可用（HTTP {status}），请稍后重试。"))


def decode(raw):
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ModelError("无法识别服务响应。") from None
    if not isinstance(data, dict):
        raise ModelError("模型响应格式异常。")
    return data


def events(response, check, *, signal_done=False):
    """按 SSE 帧解码 UTF-8，忽略注释和心跳，拒绝无界帧。"""
    data = []
    size = 0
    while True:
        check()
        line = response.readline(262145)
        size += len(line)
        if size > 262144:
            raise ModelError("服务返回的数据过长。")
        if not line or line in (b"\r\n", b"\n"):
            if data:
                payload = b"\n".join(data)
                if payload == b"[DONE]":
                    if signal_done:
                        yield {"_done": True}
                    return
                yield decode(payload)
            if not line:
                return
            size, data = 0, []
        elif line.startswith(b"data:"):
            data.append(line[5:].lstrip(b" ").rstrip(b"\r\n"))


class Transfer:
    def __init__(self):
        self.stop = Event()
        self.sock = None
        self.deadline = monotonic() + 300

    def check(self):
        if self.stop.is_set():
            raise Stopped()
        if monotonic() > self.deadline:
            raise ModelError("连接超时，请稍后再试。")

    def cancel(self):
        self.stop.set()
        sock = self.sock
        if sock is not None:
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

    @contextmanager
    def request(self, host, path, *, headers=None, payload=None, form=None):
        secure = True
        if isinstance(host, Endpoint):
            if form is not None or not path.startswith("/") or path.startswith("//"):
                raise ModelError("该请求不能发送到自定义服务。")
            secure, path, host = host.secure, host.prefix + path, host.authority
        elif host not in ("auth.openai.com", "api.openai.com", "generativelanguage.googleapis.com"):
            raise ModelError("无效的服务地址。")
        self.check()
        meta = {"User-Agent": "MiloDesktop/1.4", **(headers or {})}
        body = None
        if form is not None:
            body = urlencode(form).encode()
            meta["Content-Type"] = "application/x-www-form-urlencoded"
        elif payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            meta["Content-Type"] = "application/json"
        connection = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        conn = connection(host, timeout=12)
        try:
            conn.connect()
            self.sock = conn.sock
            conn.sock.settimeout(50)
            self.check()
            conn.request("GET" if body is None else "POST", path, body, meta)
            with conn.getresponse() as response:
                if response.status != 200:  # 包括重定向，不向第二个地址转交凭证。
                    raise RequestError(response.status)
                yield response
        except (OSError, http.client.HTTPException) as exc:
            self.check()
            if isinstance(exc, ssl.SSLError):
                raise ModelError("安全连接失败，请检查网络和系统证书。") from None
            if isinstance(exc, TimeoutError):
                raise ModelError("服务响应超时，请稍后重试。") from None
            raise ModelError("网络连接失败，请检查网络后重试。") from None
        finally:
            self.sock = None
            conn.close()

    def fetch(self, host, path, **params):
        with self.request(host, path, **params) as response:
            raw = response.read(4_194_305)
            if len(raw) > 4_194_304:
                raise ModelError("响应超过大小限制。")
            return decode(raw) if raw else {}

    def stream(self, host, path, headers, payload):
        with self.request(host, path, headers={**headers, "Accept": "text/event-stream"},
                          payload=payload) as response:
            if response.getheader("Content-Type", "").split(";")[0].strip() == "application/json":
                yield decode(response.read(4_194_305))
            else:
                yield from events(response, self.check, signal_done=True)
