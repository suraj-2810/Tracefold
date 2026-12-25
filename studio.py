"""Optional local chat bridge for a single Tracefold review."""

import argparse
import http.client
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import tracefold

HOST = "127.0.0.1"
RUNTIMES = {
    "ollama": ("/api/tags", "/api/chat"),
    "compatible": ("/v1/models", "/v1/chat/completions"),
}
TASKS = {
    "summary": "Write a short release briefing for the project owner.",
    "retest": "Suggest a prioritized checklist for verifying fixes and closing evidence gaps.",
}
MAX_RESPONSE = 2 * 1024 * 1024


class ModelError(Exception):
    """Messages suitable for display without exposing a runtime's response body."""


def review_stats(data):
    """Only computed counts and fixed labels can cross the model boundary."""
    cases, issues = data["cases"], data["issues"]
    failed = [i for i in issues if i["status"] == "Fail"]
    return {
        "cases": {
            name: sum(case["status"] == status for case in cases)
            for name, status in (
                ("passed", "Pass"),
                ("failed", "Fail"),
                ("unverified", "Untested"),
            )
        },
        "open_findings": {
            level: sum(i["severity"] == level for i in failed)
            for level in tracefold.SEV
        },
        "baseline_available": data["baseline"] is True,
        "fixed_findings": sum(i["state"] == "Fixed" for i in issues),
        "regressions": sum(i["state"] == "Regression" for i in issues),
    }


def request_json(port, path, body=None):
    # A direct connection ignores proxy settings and never follows redirects.
    conn = http.client.HTTPConnection(HOST, port, timeout=120 if body else 5)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request(
                "POST", path, json.dumps(body), {"Content-Type": "application/json"}
            )
        response = conn.getresponse()
        if response.status != 200:
            raise ModelError(
                f"Runtime returned HTTP {response.status}. Check the runtime, port and model."
            )
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ModelError("Runtime response exceeds 2 MiB.")
        return json.loads(raw.decode("utf-8"))
    except TimeoutError:
        raise ModelError(
            "Local runtime timed out. Check model loading or try a smaller model."
        ) from None
    except (OSError, http.client.HTTPException):
        raise ModelError(
            f"Cannot reach 127.0.0.1 on port {port}. Start the local server and check its port."
        ) from None
    except (ValueError, RecursionError):
        raise ModelError(
            "Runtime did not return valid JSON. Check the selected API."
        ) from None
    finally:
        conn.close()


def discover(runtime, port):
    response = request_json(port, RUNTIMES[runtime][0])
    field, key = ("models", "name") if runtime == "ollama" else ("data", "id")
    if not isinstance(response, dict) or not isinstance(response.get(field), list):
        raise ModelError("Unexpected model list. Check the selected API.")
    names = set()
    for item in response[field]:
        if (
            not isinstance(item, dict)
            or item.get("remote_host")
            or item.get("remote_model")
        ):
            continue
        name = item.get(key)
        if (
            isinstance(name, str)
            and name.strip()
            and len(name) <= 256
            and name.isprintable()
            and not name.lower().endswith((":cloud", "-cloud"))
        ):
            names.add(name)
    if not names:
        raise ModelError(
            "No local models found. Add a chat model in your runtime, then reconnect."
        )
    return sorted(names, key=str.casefold)


def generate(runtime, port, model, task, stats):
    if task not in TASKS or model not in discover(runtime, port):
        raise ModelError("Reconnect and select an available model and task.")
    prompt = (
        TASKS[task]
        + " Use only these access review counts. Findings can group multiple cases. "
        "Unverified cases cannot demonstrate a fix. Do not invent causes, evidence or names. "
        "Use plain text, at most 120 words.\n" + json.dumps(stats)
    )
    response = request_json(
        port,
        RUNTIMES[runtime][1],
        {
            "model": model,
            "stream": False,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    try:
        result = response if runtime == "ollama" else response["choices"][0]
        message = result["message"]
        content = message["content"]
        if (
            message.get("tool_calls")
            or message.get("function_call")
            or not isinstance(content, str)
            or not content.strip()
            or len(content) > 6000
        ):
            raise ValueError
        content.encode("utf-8")
        return content.strip()
    except (KeyError, IndexError, TypeError, ValueError):
        raise ModelError(
            "Expected a plain text draft of up to 6,000 characters. Try another chat model."
        ) from None


def studio_page(data):
    web = tracefold.BASE / "web"
    extra = (web / "studio.html").read_text(encoding="utf8")
    script = (web / "studio.js").read_text(encoding="utf8")
    html = tracefold.make_report(data).replace(
        "connect-src 'none'", "connect-src 'self'", 1
    )
    return html.replace(
        "</body>", f"{extra}<script data-studio>{script}</script></body>"
    )


class Studio(ThreadingHTTPServer):
    def __init__(self, data):
        self.stats = review_stats(data)
        self.page = studio_page(data).encode("utf-8")
        self.prefix = f"/{secrets.token_urlsafe(24)}/"
        super().__init__((HOST, 0), Handler)
        self.host = f"{HOST}:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.url = self.origin + self.prefix


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass  # Keep the session URL out of access logs.

    def respond(self, status, payload):
        html = isinstance(payload, bytes)
        body = payload if html else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type", "text/html; charset=utf-8" if html else "application/json"
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if (
            self.headers.get("Host") != self.server.host
            or self.path != self.server.prefix
        ):
            return self.respond(404, {})
        self.respond(200, self.server.page)

    def do_POST(self):
        server = self.server
        if (
            self.headers.get("Host") != server.host
            or self.headers.get("Origin") != server.origin
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("X-Tracefold") != "studio"
        ):
            return self.respond(403, {})
        if self.path not in (server.prefix + "models", server.prefix + "draft"):
            return self.respond(404, {})
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 4096:
                raise ValueError
            params = json.loads(self.rfile.read(length))
            runtime, port = params["runtime"], params["port"]
            if (
                runtime not in RUNTIMES
                or type(port) is not int
                or not 1024 <= port <= 65535
                or port == server.server_port
            ):
                raise ValueError
            if self.path.endswith("/models"):
                result = {"models": discover(runtime, port), "stats": server.stats}
            else:
                result = {
                    "text": generate(
                        runtime, port, params["model"], params["task"], server.stats
                    )
                }
        except (KeyError, TypeError, ValueError, RecursionError):
            return self.respond(
                400, {"error": "Choose a runtime and a port from 1024 to 65535."}
            )
        except ModelError as error:
            return self.respond(502, {"error": str(error)})
        self.respond(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "results",
        nargs="?",
        type=Path,
        help="Trusted results.json (default: Juniper Ledger demo)",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening it"
    )
    args = parser.parse_args()
    try:
        data = (
            json.loads(args.results.read_text(encoding="utf8"))
            if args.results
            else tracefold.evaluate(tracefold.BASE / "examples/ledger")
        )
        if (
            not isinstance(data["scope"]["assets"], list)
            or not isinstance(data["cases"], list)
            or not data["cases"]
            or not isinstance(data["issues"], list)
            or not isinstance(data["counts"], dict)
        ):
            raise ValueError
        with Studio(data) as server:
            print(f"Open {server.url}  (Ctrl+C to stop)", flush=True)
            if not args.no_browser:
                webbrowser.open(server.url)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, TypeError, KeyError, RecursionError):
        parser.error("Expected a Tracefold results.json file.")
    except OSError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
