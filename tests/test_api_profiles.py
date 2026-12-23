"""通用服务、地址隔离和本机端到端测试。全程不访问外网。"""
import json
import sys
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from companion.api_profiles import Endpoint, ModelError, PRESETS, api_config, safe_models
from companion.model_auth import Vault
from companion.model_http import RequestError, Transfer
from companion.models import catalogue, route, stream_text


@contextmanager
def simulated_service():
    received = []

    class Service(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, mime="application/json"):
            raw = data.encode()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            received.append((self.path, self.headers, None))
            if self.path == "/no-list/models":
                self.send_error(404)
            elif self.path == "/other/models":
                self.send_response(302)
                self.send_header("Location", "/v1/models")
                self.end_headers()
            else:
                self.reply('{"data":[{"id":"org/project:latest"},{"id":"other/model"}]}')

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers, payload))
            if self.path.endswith("/chat/completions"):
                if self.path.startswith("/no-list"):
                    self.reply('{"choices":[{"message":{"content":"非流式答复"},"finish_reason":"stop"}]}')
                elif self.path.startswith("/bad"):
                    self.reply('data: {"choices":[{"delta":{"content":"不完整"}}]}\n\n', "text/event-stream")
                else:
                    self.reply('data: {"choices":[{"delta":{"reasoning_content":"不显示"}}]}\n\n'
                               'data: {"choices":[{"delta":{"content":"测试"}}]}\n\n'
                               'data: {"choices":[{"delta":{"content":"成功"}}]}\n\ndata: [DONE]\n\n',
                               "text/event-stream")
            elif self.path.endswith("/responses"):
                self.reply('data: {"type":"response.output_text.delta","delta":"回复"}\n\n'
                           'data: {"type":"response.completed"}\n\n', "text/event-stream")
            elif self.path.endswith("/interactions"):
                self.reply('data: {"event_type":"step.start","index":0,"step":{"type":"model_output"}}\n\n'
                           'data: {"event_type":"step.delta","index":0,"delta":{"type":"text","text":"原生"}}\n\n'
                           'data: {"event_type":"interaction.completed"}\n\n', "text/event-stream")
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), Service) as server:
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port), received
        finally:
            server.shutdown()
            thread.join(3)


class ProfileTests(unittest.TestCase):
    def test_presets_and_old_profiles(self):
        for identifier, (name, protocol, base) in PRESETS.items():
            if identifier != "custom":
                self.assertEqual(Endpoint.parse(base + "/", protocol).url, base)
        for identifier in ("openai", "gemini"):
            config = api_config(identifier, {"key": "simulated"})
            self.assertEqual(config["base_url"], PRESETS[identifier][2])
            self.assertNotIn("key", config)

    def test_urls_and_identity(self):
        url = Endpoint.parse("https://LOCALHOST:8177/v1/chat/completions/", "chat")
        self.assertEqual(url.url, "https://localhost:8177/v1")
        self.assertTrue(Endpoint.parse("http://[::1]:3333", "chat").local)
        for invalid in ("", "http://example.org", "http://localhost.company", "http://127.0.0.1:0",
                        "https://x.net:88888", "https://user@localhost", "https://a?key=something",
                        "https://x.net/v1#fragment", "https://x.net/responses", "file:///temp",
                        "https://x.net/%2e%2e", "https://good/../bad", "https://x.net/\nheader",
                        "https://x.net//foo", "https://x.net/sk-" + "a" * 21):
            with self.subTest(invalid=invalid), self.assertRaises(ModelError):
                Endpoint.parse(invalid, "chat")
        with self.assertRaises(ModelError):
            api_config("chatgpt", dict(base_url=url.url, protocol="chat"))
        with self.assertRaises(ModelError):
            api_config("new", dict(name="sk-" + "a" * 32, base_url=url.url, protocol="chat"))
        with self.assertRaises(ModelError):
            route("new", {"base_url": "https://api.example.com/v1", "protocol": "chat"})

    def test_filtered_choices(self):
        choices = safe_models({"org/name:15b": "示例", "<script>": "html",
                               "bad-model": "secret-value", "sk-" + "a" * 32: "hidden"}, "secret-value")
        self.assertEqual(choices, {"org/name:15b": "示例"})

    def test_chatgpt_cannot_be_redirected(self):
        address, suffix, protocol, headers = route(
            "chatgpt", {"access_token": "fake", "base_url": "https://example.invalid", "protocol": "chat"})
        self.assertEqual((address, suffix, protocol), ("api.openai.com", "/v1", "responses"))
        self.assertIn("Authorization", headers)
        with self.assertRaises(ModelError):
            stream_text(Transfer(), Mock(), "chatgpt", "m", [], "test", print, draft={})
        with self.assertRaises(ModelError):
            Transfer().fetch(Endpoint.parse("http://127.0.0.1", "chat"), "/oauth", form={"test": 0})

    @patch("companion.model_http.http.client.HTTPSConnection")
    def test_prefixed_https(self, connection):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status, response.read.return_value = 200, b'{"data":[{"id":"qwen-max"}]}'
        config = dict(protocol="chat", base_url=PRESETS["qwen"][2], key="fake-test-value")
        self.assertIn("qwen-max", catalogue(Transfer(), "new", config))
        connection.assert_called_once_with("dashscope.aliyuncs.com", timeout=12)
        self.assertEqual(connection.return_value.request.call_args.args[:2],
                         ("GET", "/compatible-mode/v1/models"))

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_isolated_profiles_and_old_files(self):
        with TemporaryDirectory() as tmp:
            vault = Vault(Path(tmp))
            legacy = {"key": "temp-legacy", "model": "gpt-test"}
            vault.save("openai", legacy)
            old = vault.path("openai").read_bytes()
            first, second = "api_" + "0" * 32, "api_" + "1" * 32
            for identifier in (first, second):
                vault.save(identifier, {"name": identifier, "key": "only-test-" + identifier})
                self.assertNotIn(b"only-test", vault.path(identifier).read_bytes())
            self.assertEqual(set(vault.profiles()), {first, second, "openai"})
            with self.assertRaises(ModelError):
                vault.remove_profile("../../cloud/openai")
            with self.assertRaises(ModelError):
                vault.remove_profile("chatgpt")
            vault.remove_profile(first)
            self.assertEqual(vault.load(second)["key"], "only-test-" + second)
            self.assertEqual(vault.load("openai"), legacy)
            self.assertEqual(old, vault.path("openai").read_bytes())


class LoopbackTests(unittest.TestCase):
    def run_chat(self, data, turns=()):
        output = []
        reply = stream_text(Transfer(), None, "new", "org/project:latest", turns, "你好",
                            output.append, draft=data)
        self.assertEqual("".join(output), reply)
        return reply

    def test_two_endpoints_and_headers(self):
        with simulated_service() as (base, log):
            primary = dict(base_url=base + "/v1", protocol="chat", key="one-demo-key")
            self.assertIn("org/project:latest", catalogue(Transfer(), "new", primary))
            self.assertEqual(self.run_chat(primary, [("first", "second")]), "测试成功")
            self.assertEqual(log[0][0], "/v1/models")
            self.assertEqual(log[1][0], "/v1/chat/completions")
            self.assertEqual(log[1][1]["Authorization"], "Bearer one-demo-key")
            self.assertTrue(log[1][2]["stream"])
            messages = log[1][2]["messages"]
            self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
            self.assertEqual([m["content"] for m in messages[1:]], ["first", "second", "你好"])
            other = dict(base_url=base + "/to/app", protocol="responses", key="second-demo-key")
            self.assertEqual(self.run_chat(other), "回复")
            self.assertEqual(log[-1][0], "/to/app/responses")
            self.assertEqual(log[-1][1]["Authorization"], "Bearer second-demo-key")
            self.assertEqual(len(log[-1][2]["input"]), 1)
            native = dict(base_url=base + "/v1beta", protocol="gemini", key="google-demo-key")
            self.assertEqual(self.run_chat(native), "原生")
            self.assertIsNone(log[-1][1].get("Authorization"))
            self.assertEqual(log[-1][1]["x-goog-api-key"], "google-demo-key")

    def test_manual_model_no_key_json_and_redirect(self):
        with simulated_service() as (base, log):
            config = dict(base_url=base + "/no-list", protocol="chat")
            with self.assertRaises(RequestError):
                catalogue(Transfer(), "new", config)
            self.assertEqual(self.run_chat(config), "非流式答复")
            self.assertIsNone(log[-1][1].get("Authorization"))
            with self.assertRaises(RequestError) as error:
                catalogue(Transfer(), "new", dict(config, base_url=base + "/other"))
            self.assertEqual(error.exception.status, 302)
            self.assertEqual(len(log), 3)
            with self.assertRaisesRegex(ModelError, "连接中断"):
                self.run_chat(dict(config, base_url=base + "/bad"))


if __name__ == "__main__":
    unittest.main()
