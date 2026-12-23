"""API 服务的配置、地址和模型校验。旧版连接在读取时补全默认字段。"""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


class ModelError(Exception):
    """可直接展示的固定提示，不包含服务端响应或凭证。"""


PRESETS = {
    "custom": ("自定义服务", "chat", ""),
    "openai": ("OpenAI API", "responses", "https://api.openai.com/v1"),
    "gemini": ("Gemini", "gemini", "https://generativelanguage.googleapis.com/v1beta"),
    "deepseek": ("DeepSeek", "chat", "https://api.deepseek.com"),
    "qwen": ("通义千问", "chat", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    "siliconflow": ("硅基流动", "chat", "https://api.siliconflow.cn/v1"),
    "local": ("本地模型", "chat", "http://127.0.0.1:11434/v1"),
}
PATHS = {"chat": "/chat/completions", "responses": "/responses", "gemini": "/interactions"}
SECRET = re.compile(r"(?:sk-|AIza|AQ\.)[A-Za-z0-9_-]{18,}|eyJ[\w-]{12,}\.[\w-]{12,}\.[\w-]{12,}")
MODEL_ID = re.compile(r"(?!.*(?:sk-|AIza|AQ\.|eyJ)[A-Za-z0-9_-]{18,})[A-Za-z0-9_][A-Za-z0-9:._/@+-]{0,199}")
API_ID = re.compile(r"(?:openai|gemini|api_[a-f0-9]{32})")


@dataclass(frozen=True)
class Endpoint:
    """任意 API 服务只接收自己的密钥。禁止用户信息、查询串和隐式重定向。"""
    url: str
    authority: str
    prefix: str
    secure: bool
    local: bool

    @classmethod
    def parse(cls, value, protocol):
        value = value.strip().rstrip("/")
        if protocol not in PATHS:
            raise ModelError("请选择支持的接口协议。")
        if not value:
            raise ModelError("请填写 Base URL，包括 https:// 或本机的 http://。")
        if (len(value) > 512 or not re.fullmatch(r"[A-Za-z0-9:/._~\[\]-]+", value)
                or SECRET.search(value)):
            raise ModelError("地址只需填写服务根路径，不要包含密钥、账号、参数或片段。")
        try:
            url = urlsplit(value)
            host, port = url.hostname, url.port
        except ValueError:
            raise ModelError("请检查服务地址与端口。") from None
        if (not host or port == 0 or url.netloc.endswith(":") or url.scheme not in ("http", "https")
                or not re.fullmatch(r"(?:[a-z0-9][a-z0-9.-]*|\[[0-9a-f:]+\])(?::\d+)?", url.netloc.lower())
                or any(part in (".", "..") for part in url.path.split("/")) or "//" in url.path):
            raise ModelError("服务地址无效。请检查协议、主机、端口和路径。")
        local = host in ("127.0.0.1", "::1", "localhost")
        if url.scheme == "http" and not local:
            raise ModelError("远程地址必须使用 HTTPS。只有本机回环地址可使用 HTTP。")
        prefix = url.path
        for suffix in (*PATHS.values(), "/models"):
            if prefix.endswith(suffix):
                if suffix not in (PATHS[protocol], "/models"):
                    raise ModelError("接口路径与所选协议不匹配。请填写服务的 Base URL。")
                prefix = prefix[:-len(suffix)]
                break
        authority = url.netloc.lower()
        return cls(f"{url.scheme}://{authority}{prefix}", authority, prefix, url.scheme == "https", local)


def api_config(identifier, fields):
    """校验 WebChannel 的可编辑字段。不会接收网页传来的密钥或历史模型列表。"""
    if identifier != "new" and not API_ID.fullmatch(identifier):
        raise ModelError("无效的连接标识。")
    default, protocol, base = PRESETS.get(identifier, ("", "", ""))
    name, protocol, base, model = (
        fields.get("name", default), fields.get("protocol", protocol),
        fields.get("base_url", base), fields.get("model", ""))
    if not all(isinstance(s, str) for s in (name, protocol, base, model)):
        raise ModelError("请检查连接配置。")
    endpoint = Endpoint.parse(base, protocol)
    name, model = name.strip() or endpoint.authority, model.strip()
    if len(name) > 40 or not name.isprintable() or SECRET.search(name) or "://" in name:
        raise ModelError("请使用 1 至 40 字的服务名称，勿填写地址或密钥。")
    if model and not MODEL_ID.fullmatch(model):
        raise ModelError("请填写有效的模型 ID，勿填写 API Key。")
    return dict(name=name, protocol=protocol, base_url=endpoint.url, model=model)


def binding(data):
    return data.get("base_url"), data.get("protocol")


def validate_key(endpoint, key):
    if not key and endpoint.local:
        return
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,2048}", key):
        raise ModelError("请在专用输入框填写该地址的密钥，不能包含空格或换行。")
    if ((endpoint.authority == "generativelanguage.googleapis.com" and key.startswith("sk-"))
            or (endpoint.authority == "api.openai.com" and key.startswith(("AIza", "AQ.")))):
        raise ModelError("密钥格式与服务商不匹配。请检查当前选择的服务商。")


def safe_models(choices, key=""):
    """服务端可能回显请求信息，只向界面提供安全的模型标识和标签。"""
    result = {}
    for name, label in choices.items():
        if not isinstance(name, str) or not MODEL_ID.fullmatch(name):
            continue
        label = label if isinstance(label, str) and label.isprintable() else name
        if (len(key) >= 8 and (key in name or key in label)) or key == name or key == label or SECRET.search(name + " " + label):
            continue
        result[name] = label[:100]
        if len(result) >= 500:
            break
    return result
