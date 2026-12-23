"""模型协议和身份验证的离线测试。仅回调测试使用本机环回端口。"""
import http.client
import io
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from companion import model_auth as login
from companion.api_profiles import Endpoint
from companion.model_http import ModelError, RequestError, Stopped, Transfer, events
from companion.models import (GOOGLE, OPENAI, catalogue, connect, local_only, recent,
                              request_body, stream_text)


class TransportTests(unittest.TestCase):
    def test_sse(self):
        raw = (': ping\r\nevent: step.delta\r\ndata: {"piece":\r\ndata: "你好"}\r\n\r\n'
               'data: {"piece":"。"}\n\ndata: [DONE]\n\ndata: invalid\n\n')
        self.assertEqual(list(events(io.BytesIO(raw.encode()), Transfer().check)),
                         [{"piece": "你好"}, {"piece": "。"}])

    def test_bad_frames(self):
        for raw in (b"data: not-json", b"data: []", b"data: " + b"x" * 262144):
            with self.assertRaises(ModelError) as error:
                list(events(io.BytesIO(raw), Transfer().check))
            self.assertNotIn("not-json", str(error.exception))

    def test_cancel_before_sending(self):
        transfer = Transfer()
        transfer.sock = Mock()
        transfer.cancel()
        transfer.sock.shutdown.assert_called_once()
        with self.assertRaises(Stopped):
            transfer.fetch(OPENAI, "/")

    @patch("companion.model_http.http.client.HTTPSConnection")
    def test_only_service_hosts_and_no_redirects(self, client):
        transfer = Transfer()
        with self.assertRaises(ModelError):
            transfer.fetch("example.invalid", "/")
        client.assert_not_called()
        response = client.return_value.getresponse.return_value.__enter__.return_value
        response.status = 302
        with self.assertRaises(RequestError) as error:
            transfer.fetch(GOOGLE, "/")
        self.assertEqual(error.exception.status, 302)
        response.read.assert_not_called()
        client.return_value.request.assert_called_once()
        client.return_value.close.assert_called_once()

    @patch("companion.model_http.http.client.HTTPSConnection")
    def test_network_error_redaction(self, client):
        client.return_value.connect.side_effect = OSError("confidential")
        with self.assertRaises(ModelError) as result:
            Transfer().fetch(OPENAI, "/")
        self.assertNotIn("confidential", str(result.exception))


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.transfer = Transfer()
        self.vault = Mock()
        self.vault.load.return_value = dict(key="test-only", access_token="access", refresh_token="rotating",
                                            models={"gpt-demo": "Demo"}, expires=time.time() + 999)

    def reply(self, provider, incoming, emit=lambda _: None):
        self.transfer.stream = Mock(return_value=(item for item in incoming))
        return stream_text(self.transfer, self.vault, provider,
                           "gemini-demo" if provider == "gemini" else "gpt-demo",
                           [("一", "二")], "三", emit)

    def test_chatgpt_and_openai(self):
        for provider, auth in (("chatgpt", "Bearer access"), ("openai", "Bearer test-only")):
            output = []
            answer = self.reply(provider, [
                dict(type="response.created"), dict(type="response.output_text.delta", delta="早"),
                dict(type="response.output_text.delta", delta="安"), dict(type="response.completed")
            ], output.append)
            self.assertEqual((answer, output), ("早安", ["早", "安"]))
            host, path, headers, data = self.transfer.stream.call_args.args
            if provider == "openai":
                self.assertEqual(host, Endpoint.parse("https://api.openai.com/v1", "responses"))
                host, path = host.authority, host.prefix + path
            self.assertEqual((host, path, headers), (OPENAI, "/v1/responses", {"Authorization": auth}))
            self.assertTrue(data["stream"])
            self.assertFalse(data["store"])
            self.assertEqual(data["input"], [dict(role="user", content="一"),
                             dict(role="assistant", content="二"), dict(role="user", content="三")])
            self.assertNotIn("tools", data)

    def test_gemini(self):
        answer = self.reply("gemini", [
            dict(event_type="step.start", index=0, step={"type": "thought"}),
            dict(event_type="step.delta", index=0, delta={"type": "text", "text": "hidden"}),
            dict(event_type="step.start", index=1, step={"type": "model_output"}),
            dict(event_type="step.delta", index=1, delta={"type": "text", "text": "回答"}),
            dict(event_type="interaction.completed", interaction={"status": "completed"})])
        self.assertEqual(answer, "回答")
        host, path, headers, data = self.transfer.stream.call_args.args
        self.assertEqual(host, Endpoint.parse("https://generativelanguage.googleapis.com/v1beta", "gemini"))
        host, path = host.authority, host.prefix + path
        self.assertEqual((host, path, headers["x-goog-api-key"]), (GOOGLE, "/v1beta/interactions", "test-only"))
        self.assertNotIn("Authorization", headers)
        self.assertEqual([t["type"] for t in data["input"]], ["user_input", "model_output", "user_input"])
        self.assertEqual([t["content"][0]["text"] for t in data["input"]], ["一", "二", "三"])
        self.assertTrue(data["stream"])
        self.assertFalse(data["store"])

    def test_incomplete(self):
        for finish in ([], [dict(type="response.failed", error="sensitive")],
                       [dict(type="response.completed", response=dict(status="incomplete"))]):
            with self.assertRaises(ModelError) as result:
                self.reply("openai", [dict(type="response.output_text.delta", delta="片段")] + finish)
            self.assertNotIn("sensitive", str(result.exception))
        with self.assertRaises(ModelError):
            self.reply("gemini", [dict(event_type="interaction.completed")])

    def test_no_unknown_plan_model(self):
        self.vault.load.return_value["models"] = {}
        with self.assertRaises(ModelError):
            self.reply("chatgpt", [])
        self.transfer.stream.assert_not_called()

    def test_catalogue(self):
        self.transfer.fetch = Mock(side_effect=[
            {"models": [dict(visibility="list", slug="gpt-demo", display_name="Demo"),
                        dict(visibility="hidden", slug="hidden")]},
            {"data": [dict(id="gpt-test"), dict(id="gpt-image-test")]},
            {"models": [dict(name="models/gemini-t", displayName="Gemini T"),
                        dict(name="models/gemini-embed"), dict(name="models/another")]}])
        record = self.vault.load.return_value
        self.assertEqual(catalogue(self.transfer, "chatgpt", record), {"gpt-demo": "Demo"})
        self.assertEqual(catalogue(self.transfer, "openai", record), {"gpt-test": "gpt-test"})
        self.assertEqual(catalogue(self.transfer, "gemini", record), {"gemini-t": "Gemini T"})

    def test_failed_key_does_not_replace_saved_key(self):
        self.transfer.fetch = Mock(side_effect=RequestError(401))
        with self.assertRaises(ModelError):
            connect(self.transfer, self.vault, "gemini", key="sk-" + "x" * 20)
        self.transfer.fetch.assert_not_called()
        with self.assertRaises(RequestError):
            connect(self.transfer, self.vault, "gemini", key="test-only-value")
        self.vault.save.assert_not_called()

    def test_private_inputs_and_context_limit(self):
        for example in ("添加任务 学习 = 论文", "我的待办", "记住 书单 = 一本书", "我的学习时间是多少？",
                        "把学习时间改成每周五小时", "你记得什么", "生成接续便签", "我叫 Milo"):
            self.assertTrue(local_only(example), example)
        for example in ("你好", "我好累", "继续上个话题", "解释下刚才的例子"):
            self.assertFalse(local_only(example), example)
        pairs = [(str(i), "answer") for i in range(8)]
        self.assertEqual(recent(pairs), pairs[-6:])
        self.assertEqual(recent([("a", "x" * 12000), ("b", "y")]), [("b", "y")])
        self.assertEqual(len(request_body("openai", "gpt-demo", [], "hello")["input"]), 1)


class LoginTests(unittest.TestCase):
    def test_loopback_login_and_returning_client(self):
        for existing in ("", "issued"):
            with ThreadPoolExecutor(1) as pool:
                def launch(url):
                    params = parse_qs(urlsplit(url).query)
                    self.assertEqual(params["client_id"], [existing or login.DYNAMIC])
                    self.assertEqual(params["code_challenge_method"], ["S256"])
                    self.assertEqual("agent_name_hint" in params, not existing)
                    redirect = urlsplit(params["redirect_uri"][0])
                    self.assertEqual(redirect.hostname, "127.0.0.1")

                    def reply():
                        statuses = []
                        for state in ("incorrect", params["state"][0]):
                            client = http.client.HTTPConnection("127.0.0.1", redirect.port, timeout=4)
                            query = dict(state=state, code="simulated")
                            if not existing:
                                query["client_id"] = "issued"
                            client.request("GET", redirect.path + "?" + urlencode(query))
                            response = client.getresponse()
                            statuses.append(response.status)
                            response.read()
                            client.close()
                        return statuses

                    self.callback = pool.submit(reply)
                    self.nonce = params["nonce"][0]
                    return True

                transfer = Transfer()
                transfer.deadline = time.monotonic() + 5
                form, nonce = login.authorize(transfer, "test-host", existing, launch)
                self.assertEqual(self.callback.result(), [400, 200])
                self.assertEqual(nonce, self.nonce)
                self.assertEqual(form["client_id"], "issued")
                self.assertEqual(form["code"], "simulated")
                self.assertNotIn("client_secret", form)

    def test_id_token_and_scope(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        transfer = Mock()
        transfer.fetch.return_value = {"keys": [dict(jwk, kid="demo")]}
        claims = dict(iss=login.ISSUER, sub="subject", nonce="nonce", aud="issued",
                      iat=int(time.time()), exp=int(time.time()) + 600)
        token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "demo"})
        self.assertEqual(login.validate_id(transfer, token, "issued", "nonce"), "subject")
        for audience, nonce in (("another", "nonce"), ("issued", "wrong")):
            with self.assertRaises(ModelError):
                login.validate_id(transfer, token, audience, nonce)
        transfer.fetch.return_value = {"scope": "openid profile email"}
        with self.assertRaisesRegex(ModelError, "订阅用量"):
            login.exchange(transfer, dict(client_id="issued"), {}, "nonce")

    def test_refresh_rotate_revoke(self):
        transfer, vault = Transfer(), Mock()
        vault.load.return_value = dict(client="issued", scope=login.SCOPE, refresh_token="old",
                                       access_token="previous", host="id", expires=0)
        transfer.fetch = Mock(return_value=dict(refresh_token="updated", access_token="new",
                                               token_type="Bearer", expires_in=2000))
        updated = login.credentials(transfer, vault, "chatgpt")
        form = transfer.fetch.call_args.kwargs["form"]
        self.assertEqual((form["refresh_token"], form["client_id"]), ("old", "issued"))
        self.assertNotIn("scope", form)
        self.assertEqual(updated["refresh_token"], "updated")
        vault.save.assert_called_once_with("chatgpt", updated)
        vault.load.return_value = updated
        transfer.fetch.return_value = {}
        login.disconnect(transfer, vault, "chatgpt")
        self.assertEqual(transfer.fetch.call_args.kwargs["form"]["token"], "updated")
        vault.save.assert_called_with("chatgpt", {"host": "id"})

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_local_encryption(self):
        with TemporaryDirectory() as tmp:
            vault = login.Vault(Path(tmp))
            record = {"key": "temporary-test-credential"}
            vault.save("gemini", record)
            saved = vault.directory / "gemini.bin"
            self.assertNotIn(record["key"].encode(), saved.read_bytes())
            self.assertEqual(vault.load("gemini"), record)
            saved.write_bytes(b"damaged")
            with self.assertRaises(ModelError):
                vault.load("gemini")


if __name__ == "__main__":
    unittest.main()
