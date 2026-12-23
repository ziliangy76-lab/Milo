"""真实 Qt 气泡和模型面板，固定的离线服务响应，所有数据只进入临时目录。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from companion.model_http import Transfer
from companion.panels import CompanionUI
from companion.window import Pet
from tests.smoke_desktop import evaluate, preview
from tests.smoke_management import TestPanel
from tests.smoke_panels import control, until


def smoke(ui):
    ui.pet.setAttribute(Qt.WA_DontShowOnScreen)
    ui.pet.show()
    ui.open(focus=False)
    chat = ui.bubble
    until(lambda: chat.loaded, "Chat")
    QTest.qWait(180)
    control(chat, ".ml-open")
    until(lambda: ui.console and ui.console.loaded, "Model center")
    desk = ui.console
    QTest.qWait(650)
    assert ui.tab == "models" and control(desk, ".ml-name", "textContent") == "新建 API 服务"
    assert not control(desk, ".ml-zone", "hidden")
    preview(desk)
    requests = []

    def wait():
        QTest.qWait(120)
        until(lambda: not ui.busy and not ui.loading, "Worker timeout")
        QTest.qWait(90)

    def select(selector):
        control(desk, selector)
        wait()

    def send(value, wait_for=True):
        control(chat, ".xo-input", "value=" + json.dumps(value))
        control(chat, ".xo-send")
        if wait_for:
            wait()

    def stream(transfer, host, path, headers, payload):
        requests.append((host, payload))
        if "messages" in payload:
            yield {"choices": [{"delta": {"content": "通用协议"}, "finish_reason": None}]}
            yield {"choices": [{"delta": {}, "finish_reason": "stop"}]}
        elif "googleapis" in str(host):
            yield dict(event_type="step.start", step={"type": "model_output"}, index=0)
            yield dict(event_type="step.delta", index=0, delta=dict(type="text", text="Gemini 流式回复"))
            yield dict(event_type="interaction.completed")
        else:
            yield dict(type="response.output_text.delta", delta="正在回复")
            if payload["input"][-1]["content"] == "暂停测试":
                transfer.stop.wait(4)
                transfer.check()
            yield dict(type="response.output_text.delta", delta=" <b>第二段</b>")
            yield dict(type="response.completed")

    key = "temporary-testing-value"
    with patch.object(Transfer, "fetch", return_value={"models": [{"name": "models/gemini-demo"}],
                                                       "data": [{"id": "gpt-test"}]}), \
            patch.object(Transfer, "stream", stream), \
            patch("companion.model_panel.QInputDialog.getText", return_value=(key, True)), \
            patch("companion.model_panel.QMessageBox.question", return_value=QMessageBox.Yes), \
            patch("companion.work.WORK_PIPE", "Milo.test.models"):
        def fill(selector, value, event="input"):
            evaluate(desk, f"""(() => {{ const el = document.querySelector('{selector}');
                el.value = {json.dumps(value)}; el.dispatchEvent(new Event('{event}')); }})()""")
            QTest.qWait(80)

        def choose(preset):
            select(".ml-add")
            fill(".ml-preset", preset, "change")
            select(".ml-key")
            select(".ml-refresh")

        choose("gemini")
        select(".ml-save")
        gemini = ui.cloud.selected
        assert gemini.startswith("api_"), ui.cloud.notice
        preview(desk)
        assert key not in ui.snapshot() and key not in ui.snapshot("chat")
        assert not control(desk, ".ml-fields", "hidden"), ui.cloud.notice
        select(".ml-use")
        assert ui.cloud.active == gemini, ui.cloud.notice
        send("你好")
        assert ui.messages[-1][1] == "Gemini 流式回复"
        send("换个说法")
        assert len(requests[1][1]["input"]) == 3
        send("添加任务 学习 = 准备书本")
        send("我的待办")
        assert len(requests) == 2 and "准备书本" in ui.messages[-1][1]
        send("记住 学习时间 = 每周十五小时")
        send("我的学习时间是多少？")
        assert len(requests) == 2 and "十五小时" in ui.messages[-1][1]
        send("sk-" + "x" * 40)
        assert len(requests) == 2 and "已拦截" in ui.messages[-1][1]
        assert "x" * 40 not in ui.snapshot("chat")
        ui.cloud.vault.save("chatgpt", dict(refresh_token="mock", access_token=key,
                 expires=9999999999, models={"gpt-demo": "GPT · Demo"}, model="gpt-demo"))
        select(".xo-tmodels")
        select("[data-model=chatgpt]")
        select(".ml-use")
        assert not ui.cloud.history and ui.cloud.active == "chatgpt"
        send("我们之前说了什么")
        assert len(requests[-1][1]["input"]) == 1
        assert not evaluate(chat, "!!document.querySelector('.xo-answer b')")
        preview(desk)
        preview(chat)
        send("暂停测试", False)
        until(lambda: ui.cloud.partial, "No streaming content")
        control(chat, ".xo-send")
        wait()
        assert len(ui.cloud.history) == 1 and "已停止" in ui.messages[-1][1]
        select(".ml-toggle")
        send("只带这一条")
        assert not ui.cloud.history and len(requests[-1][1]["input"]) == 1
        select(".ml-test")
        assert "通过" in ui.cloud.notice
        assert len(requests[-1][1]["input"]) == 1
        assert requests[-1][1]["input"][-1]["content"] == "只回复 OK"
        choose("openai")
        select(".ml-save")
        openai = ui.cloud.selected
        select(".ml-use")
        assert ui.cloud.active == openai and ui.cloud.model == "gpt-test"
        select(".ml-toggle")
        send("新一轮")
        assert len(ui.cloud.history) == 1
        control(chat, ".ml-new")
        wait()
        assert not ui.cloud.history
        send("重新开始")
        assert len(requests[-1][1]["input"]) == 1
        select(".ml-disconnect")
        assert not ui.cloud.active and not ui.cloud.vault.load(openai)
        choose("deepseek")
        fill(".ml-alias", "备用服务")
        select(".ml-edit")
        fill(".ml-custom", "org/chat-model:latest")
        select(".ml-save")
        extra = ui.cloud.selected
        assert ui.cloud.vault.load(extra)["model"] == "org/chat-model:latest"
        select(".ml-use")
        send("你好，测试通用服务")
        assert ui.messages[-1][1] == "通用协议"
        assert requests[-1][0].url == "https://api.deepseek.com"
        assert requests[-1][1]["model"] == "org/chat-model:latest"
        preview(desk)
        fill(".ml-url", "https://example.invalid/v1")
        select(".ml-refresh")
        assert ui.cloud.failed and "密钥" in ui.cloud.notice
        select(".ml-save")
        assert ui.cloud.failed and ui.cloud.vault.load(extra)["base_url"] == "https://api.deepseek.com"
        select(f"[data-model={gemini}]")
        select(".ml-use")
        assert ui.cloud.active == gemini
        select(".xo-tmem")
        select("[data-do=settings]")
        select("[data-change=private]")
        assert not ui.cloud.active and ui.prefs["private"]
        sent = len(requests)
        send("无痕消息")
        assert len(requests) == sent
        assert key not in ui.snapshot() and key not in ui.snapshot("chat")
    print("Model center, stream, cancellation, context isolation, private mode and local commands passed.")


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as folder, patch("companion.panels.Panel", TestPanel):
        pet = Pet(activity=lambda: 0, tray=False)
        try:
            smoke(CompanionUI(pet, Path(folder)))
        finally:
            pet.shutdown()
            QTest.qWait(200)


if __name__ == "__main__":
    main()
