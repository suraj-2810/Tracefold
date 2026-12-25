"""Exercise both model APIs against an in-process loopback fixture."""

import http.client
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import studio
import tracefold


class Runtime(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.server.requests.append((self.path, None))
        if self.path == "/api/tags":
            self.reply(
                {
                    "models": [
                        {"name": "demo:7b"},
                        {"name": "custom:latest"},
                        {"name": "demo:cloud"},
                        {"name": "remote", "remote_host": "example.org"},
                        {"name": "demo:7b"},
                    ]
                }
            )
        elif self.path == "/v1/models":
            self.reply({"data": [{"id": "studio-local"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body))
        result = {"message": {"content": self.server.content}}
        if self.path == "/api/chat":
            self.reply(result)
        elif self.path == "/v1/chat/completions":
            self.reply({"choices": [result]})
        else:
            self.send_error(404)


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tracefold.evaluate(tracefold.BASE / "examples/ledger")
        cls.runtime = ThreadingHTTPServer((studio.HOST, 0), Runtime)
        cls.app = studio.Studio(cls.data)
        for server in (cls.runtime, cls.app):
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def setUp(self):
        self.runtime.requests = []
        self.runtime.content = "Review unverified cases."
        self.params = {"runtime": "ollama", "port": self.runtime.server_port}
        self.headers = {
            "Origin": self.app.origin,
            "Content-Type": "application/json",
            "X-Tracefold": "studio",
        }

    def call(self, route="models", **params):
        conn = http.client.HTTPConnection(studio.HOST, self.app.server_port, timeout=5)
        self.addCleanup(conn.close)
        conn.request(
            "POST",
            self.app.prefix + route,
            json.dumps(self.params | params),
            self.headers,
        )
        response = conn.getresponse()
        return response.status, json.loads(response.read())

    def test_offline_and_studio_are_separate(self):
        html = tracefold.make_report(self.data)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn('id="studio"', html)
        self.assertIn(b"connect-src 'self'", self.app.page)
        self.assertIn(b'id="studio"', self.app.page)
        self.assertEqual(self.runtime.requests, [])

    def test_model_selection_and_preview(self):
        status, result = self.call()
        self.assertEqual(status, 200)
        self.assertEqual(result["models"], ["custom:latest", "demo:7b"])
        self.assertEqual(
            result["stats"]["cases"], {"passed": 173, "failed": 6, "unverified": 1}
        )
        self.assertEqual(sum(result["stats"]["open_findings"].values()), 5)
        self.assertEqual(self.runtime.requests, [("/api/tags", None)])
        status, draft = self.call(
            "draft", task="summary", model="demo:7b", prompt="hidden input"
        )
        self.assertEqual((status, draft), (200, {"text": self.runtime.content}))
        path, payload = self.runtime.requests[-1]
        self.assertEqual(path, "/api/chat")
        self.assertEqual(payload["model"], "demo:7b")
        self.assertFalse(payload["stream"])
        prompt = payload["messages"][0]["content"]
        self.assertEqual(json.loads(prompt.splitlines()[-1]), result["stats"])
        for field in (
            "hidden input",
            "Juniper",
            "billing-api",
            "EV-",
            "Demo analyst",
            "LAB-042",
        ):
            self.assertNotIn(field, prompt)
        self.assertNotIn("modelDraft", self.data)

    def test_compatible_api(self):
        self.params["runtime"] = "compatible"
        self.assertEqual(self.call()[1]["models"], ["studio-local"])
        status, result = self.call("draft", task="retest", model="studio-local")
        self.assertEqual((status, result["text"]), (200, self.runtime.content))
        path, payload = self.runtime.requests[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertIn("checklist", payload["messages"][0]["content"])

    def test_session_boundaries(self):
        self.assertEqual(self.call("../models")[0], 404)
        original = self.headers.copy()
        for key in ("Host", "Origin", "Content-Type", "X-Tracefold"):
            self.headers = original | {key: "invalid"}
            self.assertEqual(self.call()[0], 403)
        self.assertEqual(self.runtime.requests, [])

    def test_reject_invalid_endpoint(self):
        for port in (True, 80, 65536, self.app.server_port, "example.com"):
            self.assertEqual(self.call(port=port)[0], 400)
        self.assertEqual(self.call(runtime="other")[0], 400)
        self.assertEqual(self.runtime.requests, [])

    def test_no_generation_for_missing_or_remote_models(self):
        for name in ("unlisted", "demo:cloud", "remote"):
            self.assertEqual(self.call("draft", task="summary", model=name)[0], 502)
        self.assertTrue(all(body is None for _, body in self.runtime.requests))

    def test_reject_invalid_drafts(self):
        for content in ("", None, "a" * 6001, {"content": "other"}):
            self.runtime.content = content
            status, result = self.call("draft", task="summary", model="demo:7b")
            self.assertEqual(status, 502)
            self.assertNotIn("text", result)

    def test_draft_cannot_invoke_tools(self):
        message = {"content": "Sample", "tool_calls": [{"name": "fake"}]}
        with patch(
            "studio.request_json",
            side_effect=[{"models": [{"name": "demo:7b"}]}, {"message": message}],
        ):
            status, result = self.call("draft", task="summary", model="demo:7b")
            self.assertEqual(status, 502)
            self.assertNotIn("text", result)

    def test_bad_runtime(self):
        with patch("studio.request_json", return_value={"error": "private failure"}):
            status, result = self.call()
            self.assertEqual(status, 502)
            self.assertNotIn("private failure", str(result))
        with (
            patch("http.client.HTTPConnection.request", side_effect=TimeoutError),
            self.assertRaisesRegex(studio.ModelError, "timed out"),
        ):
            studio.discover("ollama", self.runtime.server_port)
