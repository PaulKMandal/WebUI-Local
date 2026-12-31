#!/usr/bin/env python3
"""Checks automatic and manual compacting: tests/compact.py MODEL, with the app started with a low COMPACT_AT."""
import os, sys, time, uuid
from chat import call

WEB, model = os.environ.get("WEB", "http://127.0.0.1:8082"), sys.argv[1]
token = call(WEB + "/api/v1/auths/signin", {"email": "", "password": ""})["token"]
messages, last, chat = {}, None, None
for n in range(5):
    user, answer = str(uuid.uuid4()), str(uuid.uuid4())
    text = f"Message {n + 1}. Remember the number {n + 11}. Answer with one short sentence. /no_think " + "The sky is blue. " * 80
    messages[user] = dict(id=user, parentId=last, childrenIds=[answer], role="user", content=text, models=[model], timestamp=int(time.time()))
    if last:
        messages[last]["childrenIds"] = [user]
    messages[answer] = dict(id=answer, parentId=user, childrenIds=[], role="assistant", content="", model=model, done=False, timestamp=int(time.time()))
    body = {"chat": dict(title="compact test", models=[model], messages=[], history=dict(messages=messages, currentId=answer))}
    chat = call(f"{WEB}/api/v1/chats/{chat}" if chat else WEB + "/api/v1/chats/new", body, token)["id"]
    path, at = [], user
    while at:
        path.insert(0, {k: v for k, v in messages[at].items() if k in ("id", "role", "content", "output", "usage", "contextSummary")})
        at = messages[at]["parentId"]
    call(WEB + "/api/chat/completions", dict(model=model, messages=path, stream=True, chat_id=chat, id=answer, parent_id=user,
                                             user_message=messages[user], session_id="test"), token)
    for _ in range(120):
        messages = call(f"{WEB}/api/v1/chats/{chat}", token=token)["chat"]["history"]["messages"]
        if messages[answer].get("done") or messages[answer].get("error"):
            break
        time.sleep(0.5)
    last, usage = answer, messages[answer].get("usage") or {}
    print(f"message {n + 1}: context {usage.get('prompt_tokens')}, summaries {sum(bool(m.get('contextSummary')) for m in messages.values())}",
          messages[answer].get("error") or "", flush=True)
print("/compact:", call(f"{WEB}/api/v1/chats/{chat}/compact", {"model": model}, token))
