#!/usr/bin/env python3
"""Passes changed settings on to Open WebUI, which stores its own copy at the first start and then ignores ours.

    settings.py URL STATE_FILE       reads $CTX and $EXTRA_TOOLS
Only a setting that changed since the last start is sent, so choices made in Open WebUI stay.
"""
import json, os, sys, urllib.request

url, state = sys.argv[1:3]
wanted = {"threshold": int(os.environ.get("CTX") or 32768) * 3 // 4, "extra_tools": os.environ.get("EXTRA_TOOLS") == "yes"}
try:
    with open(state) as f:
        before = json.load(f)
except (OSError, ValueError):
    before = {}


def call(path, body=None, token=""):
    request = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


if wanted != before:
    token = call("/api/v1/auths/signin", {"email": "", "password": ""})["token"]
    if wanted["threshold"] != before.get("threshold"):
        config = call("/api/v1/chats/config", token=token)
        call("/api/v1/chats/config", {**config, "CONTEXT_COMPACTION_TOKEN_THRESHOLD": wanted["threshold"],
                                      "CONTEXT_COMPACTION_TOKEN_CAP": None}, token)
    if wanted["extra_tools"] != before.get("extra_tools"):
        config = call("/api/v1/configs/models", token=token)
        meta = config.get("DEFAULT_MODEL_METADATA") or {}
        meta["builtinTools"] = {**(meta.get("builtinTools") or {}), **dict.fromkeys(("knowledge", "skills"), wanted["extra_tools"])}
        call("/api/v1/configs/models", {**config, "DEFAULT_MODEL_METADATA": meta}, token)
    with open(state, "w") as f:
        json.dump(wanted, f)
