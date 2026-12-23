"""三种文本协议共用本轮上下文。ChatGPT 套餐只走官方 Responses 接口。"""
import re
from contextlib import closing

from .api_profiles import MODEL_ID, PATHS, Endpoint, ModelError, api_config, safe_models, validate_key
from .model_auth import credentials, sign_in

OPENAI = "api.openai.com"
GOOGLE = "generativelanguage.googleapis.com"
PERSONA = ("你是 Milo，一位温柔灵动的桌面伙伴。用用户的语言自然交流，优先简明、具体地回答。"
           "你现在只能对话，没有读取桌面、文件、记忆库和待办，或操作电脑的能力。"
           "不要假装看到了未提供的信息，或把建议说成已经完成的动作。")


def route(provider, record):
    if provider == "chatgpt":
        return OPENAI, "/v1", "responses", {"Authorization": "Bearer " + record["access_token"]}
    profile = api_config(provider, record)
    protocol, key = profile["protocol"], record.get("key", "")
    endpoint = Endpoint.parse(profile["base_url"], protocol)
    validate_key(endpoint, key)
    headers = {}
    if key:
        headers = {"x-goog-api-key": key} if protocol == "gemini" else {"Authorization": "Bearer " + key}
    return endpoint, "", protocol, headers


def catalogue(transfer, provider, record):
    host, prefix, protocol, headers = route(provider, record)
    path = prefix + "/models" + ("?pageSize=1000" if protocol == "gemini" else "")
    data = transfer.fetch(host, path, headers=headers)
    if "error" in data:
        raise ModelError("获取模型列表失败，请检查地址和密钥，也可手填模型 ID。")
    choices = {}
    if provider == "chatgpt":
        for item in data.get("models", []):
            if item.get("visibility") == "list" and item.get("slug"):
                choices[item["slug"]] = item.get("display_name")
    else:
        listed = data.get("models") if protocol == "gemini" else data.get("data") or data.get("models")
        for item in listed or []:
            if isinstance(item, str):
                name = item
            elif isinstance(item, dict):
                name = item.get("id") or item.get("name") or item.get("model")
                methods = item.get("supportedGenerationMethods")
                if protocol == "gemini" and methods and not (
                        "generateContent" in methods or "createInteraction" in methods):
                    continue
            else:
                continue
            if not isinstance(name, str):
                continue
            if protocol == "gemini":
                if not name.startswith(("models/gemini", "gemini")):
                    continue
                name = name.removeprefix("models/")
            if re.search(r"image|embed|audio|tts|realtime|transcribe|speech|robotics|rerank|moderation",
                         name, re.I):
                continue
            choices[name] = item.get("displayName") if isinstance(item, dict) else name
    key = record.get("access_token" if provider == "chatgpt" else "key", "")
    models = safe_models(choices, key)
    if not models and provider == "chatgpt":
        raise ModelError("当前账户没有可用的 ChatGPT 文本模型。请检查套餐权限后刷新。")
    return models


def connect(transfer, vault, provider, *, key=None, login=False):
    if login:
        if provider != "chatgpt":
            raise ModelError("请使用 ChatGPT 登录入口。")
        data = sign_in(transfer, vault)
    elif key is not None:
        if provider not in ("openai", "gemini"):
            raise ModelError("请从模型中心添加 API 服务。")
        data = {"key": key}
    else:
        data = credentials(transfer, vault, provider)
    models = catalogue(transfer, provider, data)
    transfer.check()
    current = data.get("model", "")
    if current not in models:
        current = next(iter(models), "")
    vault.save(provider, dict(data, models=models, model=current))
    return "模型列表已更新。选择模型后点击「启用」。"


def request_body(protocol, model, turns, message):
    messages = [(role, value) for pair in turns for role, value in zip(("user", "assistant"), pair)]
    messages.append(("user", message))
    if protocol == "chat":
        return dict(model=model, stream=True, messages=[{"role": "system", "content": PERSONA}]
                    + [dict(role=r, content=t) for r, t in messages])
    body = dict(model=model, stream=True, store=False)
    if protocol == "gemini":
        body.update(system_instruction=PERSONA, input=[
            {"type": "user_input" if role == "user" else "model_output",
             "content": [{"type": "text", "text": value}]} for role, value in messages])
    else:
        body.update(instructions=PERSONA, input=[dict(role=r, content=t) for r, t in messages])
    return body


def chat_chunks(stream, check):
    """只展示第一条回答的正文。兼容仅发 [DONE]、仅发 stop 和非流式返回的服务。"""
    for event in stream:
        check()
        if event.get("error"):
            raise ModelError("对话服务返回错误，请检查模型、权限和用量。")
        if event.get("_done"):
            return
        for choice in event.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or choice.get("message") or {}
            text = delta.get("content") or delta.get("refusal")
            if text:
                yield text
            reason = choice.get("finish_reason")
            if reason == "stop" or ("message" in choice and not reason):
                return
            if reason:
                raise ModelError("模型提前结束了回复，本轮没有加入上下文。")
    raise ModelError("连接中断，回复不完整，本轮没有加入上下文。")


def native_chunks(protocol, stream, check):
    outputs = set()
    for event in stream:
        check()
        kind = event.get("event_type") if protocol == "gemini" else event.get("type")
        if event.get("error") or kind in ("error", "response.failed", "response.incomplete", "interaction.failed",
                                          "interaction.incomplete", "interaction.error"):
            raise ModelError("本次回复未完成，请检查模型、权限或用量后再试。")
        if kind in ("interaction.completed", "response.completed"):
            details = event.get("interaction" if protocol == "gemini" else "response") or {}
            if details.get("status", "completed") == "completed":
                return
            break
        if kind == "step.start" and event["step"]["type"] == "model_output":
            outputs.add(event["index"])
        if kind == "step.delta" and event.get("index") in outputs and event["delta"]["type"] == "text":
            yield event["delta"]["text"]
        elif kind in ("response.output_text.delta", "response.refusal.delta"):
            yield event["delta"]
    raise ModelError("连接中断，回复不完整，本轮没有加入上下文。")


def stream_text(transfer, vault, provider, model, turns, message, emit, *, draft=None):
    if provider == "chatgpt" and draft is not None:
        raise ModelError("订阅登录不能使用 API 配置。")
    data = credentials(transfer, vault, provider) if draft is None else draft
    if not MODEL_ID.fullmatch(model) or (provider == "chatgpt" and model not in data["models"]):
        raise ModelError("请在模型中心选择可用的模型。")
    host, prefix, protocol, headers = route(provider, data)
    if protocol == "gemini":
        headers["Api-Revision"] = "2026-05-20"
    body = request_body(protocol, model, turns, message)
    chunks, size = [], 0
    with closing(transfer.stream(host, prefix + PATHS[protocol], headers, body)) as stream:
        pieces = (chat_chunks(stream, transfer.check) if protocol == "chat" else
                  native_chunks(protocol, stream, transfer.check))
        for piece in pieces:
            if not isinstance(piece, str):
                raise ModelError("无法识别文本片段。")
            size += len(piece)
            if size > 48000:
                raise ModelError("回复过长，已停止接收。请缩小问题范围。")
            chunks.append(piece)
            emit(piece)
    transfer.check()
    answer = "".join(chunks).strip()
    if not answer:
        raise ModelError("没有收到可显示的文本，请换一个文本模型重试。")
    return answer


def local_only(message):
    """保留原有本机写入、管理和读取命令，绝不转发到云端。"""
    text = message.strip().rstrip("。！？!?").strip()
    return (text.startswith(("记住", "请记住", "新增任务", "添加任务", "新建任务", "任务", "我的待办",
                             "我叫", "我喜欢", "我更喜欢",
                             "查看任务", "查看待办", "我的记忆", "查记忆", "你记得", "你记住了"))
            or bool(re.fullmatch(r"我的.{1,30}(?:是多少|是什么|是啥|是多久|是几小时)", text))
            or bool(re.fullmatch(r"把.+(?:更正为|改成|改为|更新为).+", text, re.S))
            or text in ("帮助", "怎么用", "你能做什么", "使用帮助", "接着上次的做", "生成接续便签",
                        "生成便签", "保存进度", "整理待办", "导出便签", "待办列表", "待办"))


def recent(turns):
    """保留完整问答，不拼接本地回复、计时通知或中断的文本。"""
    result, remaining = [], 12000
    for question, answer in reversed(turns[-6:]):
        remaining -= len(question) + len(answer)
        if remaining < 0:
            break
        result.append((question, answer))
    return result[::-1]
