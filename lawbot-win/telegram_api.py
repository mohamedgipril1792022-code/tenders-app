# -*- coding: utf-8 -*-
"""Minimal Telegram Bot API client (no third-party packages)."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token=None, api_base=None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not self.token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set")
        self.base = (api_base or os.environ.get("TELEGRAM_API_BASE",
                                                "https://api.telegram.org")).rstrip("/")

    # ---------------------------------------------------------------- core
    def _call(self, method, params=None, timeout=70):
        url = "%s/bot%s/%s" % (self.base, self.token, method)
        data = json.dumps(params or {}).encode("utf-8")
        req = urllib.request.Request(url, data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise TelegramError("%s: %s %s" % (method, exc.code, body[:300]))
        except Exception as exc:
            raise TelegramError("%s: %s" % (method, exc))
        if not payload.get("ok"):
            raise TelegramError("%s: %s" % (method, payload.get("description")))
        return payload.get("result")

    # ------------------------------------------------------------- methods
    def get_updates(self, offset=None, timeout=0, limit=100):
        params = {"timeout": timeout, "limit": limit,
                  "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        return self._call("getUpdates", params, timeout=timeout + 20)

    def get_me(self):
        return self._call("getMe")

    def send_message(self, chat_id, text, reply_to=None, markdown=False):
        params = {"chat_id": chat_id, "text": text,
                  "disable_web_page_preview": True}
        if reply_to:
            params["reply_to_message_id"] = reply_to
            params["allow_sending_without_reply"] = True
        if markdown:
            params["parse_mode"] = "Markdown"
        return self._call("sendMessage", params)

    def send_chat_action(self, chat_id, action="typing"):
        try:
            return self._call("sendChatAction", {"chat_id": chat_id, "action": action})
        except TelegramError:
            return None

    def get_file(self, file_id):
        return self._call("getFile", {"file_id": file_id})

    def download_file(self, file_id, dest_path):
        info = self.get_file(file_id)
        path = info.get("file_path")
        if not path:
            raise TelegramError("getFile returned no file_path")
        url = "%s/file/bot%s/%s" % (self.base, self.token, path)
        with urllib.request.urlopen(url, timeout=180) as resp, open(dest_path, "wb") as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                fh.write(chunk)
        return dest_path, info

    def send_document(self, chat_id, path, caption=None, reply_to=None):
        boundary = "----lawbot%d" % os.getpid()
        parts = []

        def field(name, value):
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                          % (boundary, name, value)).encode("utf-8"))

        field("chat_id", chat_id)
        if caption:
            field("caption", caption)
        if reply_to:
            field("reply_to_message_id", reply_to)
        filename = os.path.basename(path)
        with open(path, "rb") as fh:
            blob = fh.read()
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"document\"; "
                      "filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n"
                      % (boundary, filename)).encode("utf-8"))
        parts.append(blob)
        parts.append(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
        body = b"".join(parts)
        url = "%s/bot%s/sendDocument" % (self.base, self.token)
        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "multipart/form-data; boundary=%s" % boundary})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise TelegramError("sendDocument: %s %s" % (exc.code, exc.read()[:300]))
        if not payload.get("ok"):
            raise TelegramError("sendDocument: %s" % payload.get("description"))
        return payload.get("result")
