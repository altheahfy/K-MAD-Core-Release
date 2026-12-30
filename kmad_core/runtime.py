"""Foreground single-instance loopback HTTP reader. See Design r0.3."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import socket
import sys
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .cognition import read_cognition
from .instance import load_instance_record, verify_instance
from .wire import decode_json, encode_json, error_payload


@dataclass(frozen=True)
class Configuration:
    state_root: Path
    instance_id: str
    port: int
    module: str
    attribute: str
    kwargs: dict


def load_config(path: Path) -> Configuration:
    if not path.is_absolute():
        raise ValueError("config path must be absolute")
    data = decode_json(path.read_bytes())
    if not isinstance(data, dict) or set(data) != {
            "schemaVersion", "stateRoot", "instanceId", "bind", "port", "adapter"}:
        raise ValueError("invalid config fields")
    if type(data["schemaVersion"]) is not int or data["schemaVersion"] != 1:
        raise ValueError("unsupported config schema")
    if type(data["stateRoot"]) is not str:
        raise ValueError("stateRoot must be an absolute directory")
    root = Path(data["stateRoot"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("stateRoot must be an existing absolute directory")
    if type(data["instanceId"]) is not str or not re.fullmatch(
            r"[a-z0-9]+(-[a-z0-9]+)*", data["instanceId"]):
        raise ValueError("instanceId required")
    if data["bind"] != "127.0.0.1":
        raise ValueError("only 127.0.0.1 bind is supported")
    if type(data["port"]) is not int or not 1 <= data["port"] <= 65535:
        raise ValueError("explicit port 1..65535 required")
    spec = data["adapter"]
    if not isinstance(spec, dict) or set(spec) != {"module", "attribute", "kwargs"}:
        raise ValueError("explicit adapter specification required")
    if type(spec["module"]) is not str or not all(
            part.isidentifier() for part in spec["module"].split(".")):
        raise ValueError("module must be a dotted identifier")
    if (type(spec["attribute"]) is not str or not spec["attribute"].isidentifier()
            or spec["attribute"].startswith("_")):
        raise ValueError("attribute must be one public identifier")
    if not isinstance(spec["kwargs"], dict):
        raise ValueError("kwargs object required")
    return Configuration(root.resolve(), data["instanceId"], data["port"],
                         spec["module"], spec["attribute"], spec["kwargs"])


def acquire_adapter(config):
    # Operator-selected trusted local code, not discovery or a security sandbox.
    sys.dont_write_bytecode = True
    constructor = getattr(importlib.import_module(config.module), config.attribute)
    if not callable(constructor):
        raise ValueError("adapter constructor is not callable")
    adapter = constructor(**config.kwargs)
    if not callable(getattr(adapter, "load", None)):
        raise ValueError("adapter.load must be callable")
    for name in ("definition_source", "component_id"):
        value = getattr(adapter, name, None)
        if not isinstance(value, str) or not value:
            raise ValueError("adapter identity missing")
    return adapter


class CognitionHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, format, *args):
        # Avoid echoing request-controlled content or canonical data.
        pass

    def _send(self, status, body, *, allow=False):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if allow:
            self.send_header("Allow", "GET")
        self.end_headers()
        # HEAD never sends a body, even when refused.
        if getattr(self, "command", None) != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self._send(code, encode_json(error_payload("INVALID_REQUEST", "Request refused")))

    def _error(self, status, code):
        self._send(status, encode_json(error_payload(code, "Request refused")),
                   allow=status == 405)

    def _boundary(self):
        if self.request_version not in ("HTTP/1.0", "HTTP/1.1"):
            self._error(400, "INVALID_REQUEST")
            return False
        hosts = self.headers.get_all("Host", [])
        lengths = self.headers.get_all("Content-Length", [])
        if (hosts != ["127.0.0.1:" + str(self.server.server_port)]
                or len(lengths) > 1 or self.headers.get_all("Transfer-Encoding")
                or (lengths and not re.fullmatch(r"0+", lengths[0]))):
            self._error(400, "INVALID_REQUEST")
            return False
        if self.headers.get_all("Origin") is not None:
            self._error(403, "ORIGIN_REFUSED")
            return False
        return True

    def do_GET(self):
        if not self._boundary():
            return
        # Compare the original request-target: the stdlib normalizes leading //.
        target = self.requestline.split()[1]
        if target != "/v1/cognition":
            self._error(404, "NOT_FOUND")
            return
        result = read_cognition(self.server.state_root, self.server.instance_id,
                                self.server.adapter)
        self._send(result.status, result.body)

    def _unsupported(self):
        if self._boundary():
            self._error(405, "METHOD_NOT_ALLOWED")

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self._unsupported
        raise AttributeError(name)


class CognitionServer(HTTPServer):
    allow_reuse_address = False
    allow_reuse_port = False

    def __init__(self, port, state_root, instance_id, adapter):
        self.state_root = Path(state_root)
        self.instance_id = instance_id
        self.adapter = adapter
        super().__init__(("127.0.0.1", port), CognitionHandler, bind_and_activate=False)
        try:
            if os.name == "nt":
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.server_bind()
            self.server_activate()
        except BaseException:
            self.server_close()
            raise

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read one established K-MAD instance")
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        adapter = acquire_adapter(config)
        load_instance_record(config.state_root)
        verify_instance(config.state_root, config.instance_id, definition_adapter=adapter)
        initial = read_cognition(config.state_root, config.instance_id, adapter)
        if initial.status not in (200, 409):
            raise ValueError(json.loads(initial.body)["error"]["code"])
        payload = json.loads(initial.body)
        with CognitionServer(config.port, config.state_root, config.instance_id, adapter) as server:
            print(json.dumps({"event": "READY", "instanceId": config.instance_id,
                              "url": f"http://127.0.0.1:{server.server_port}/v1/cognition",
                              "currentness": payload["currentness"],
                              "mismatch": payload["binding"]["mismatch"]}), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0
    except Exception as exc:
        print(f"Runtime startup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
