#!/usr/bin/env python3
"""Runs one chat turn through Open WebUI the way the browser does, and prints what came back.

    tests/chat.py --fake                   start everything with a stand-in model and check the result (no GPU)
    tests/chat.py qwen36 "question"        ask a real model; needs WebUI-Local already running
Set START to the webui-local program for --fake (default: webui-local on PATH).
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, uuid

ROOT = os.path.dirname(os.path.abspath(__file__))
FEATURES = {"web_search": True, "code_interpreter": True}


def call(url, body=None, token=""):
    request = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or b"null")


def turn(web, model, text, limit=900, features=FEATURES):
    token = call(web + "/api/v1/auths/signin", {"email": "", "password": ""})["token"]
    user, answer, now = str(uuid.uuid4()), str(uuid.uuid4()), int(time.time())
    messages = {
        user: dict(id=user, parentId=None, childrenIds=[answer], role="user", content=text, models=[model], timestamp=now),
        answer: dict(id=answer, parentId=user, childrenIds=[], role="assistant", content="", model=model, done=False, timestamp=now)}
    chat = call(web + "/api/v1/chats/new", {"chat": dict(title="test", models=[model], messages=[],
                history=dict(messages=messages, currentId=answer))}, token)["id"]
    start = time.time()
    call(web + "/api/chat/completions", dict(model=model, messages=[{"role": "user", "content": text}], stream=True,
         chat_id=chat, id=answer, parent_id=user, user_message=messages[user], session_id="test", features=features), token)
    while time.time() - start < limit:
        reply = call(f"{web}/api/v1/chats/{chat}", token=token)["chat"]["history"]["messages"][answer]
        if reply.get("done") or reply.get("error"):
            break
        time.sleep(0.5)
    else:
        raise SystemExit(f"no finished reply after {limit} s: {reply}")
    reply["seconds"] = round(time.time() - start, 1)
    return reply


def show(reply):
    for status in reply.get("statusHistory", []):
        print("status:", status.get("description"))
    for item in reply.get("output", []):
        if item["type"] == "function_call":
            print("tool:  ", item["name"], str(item.get("arguments"))[:300])
        elif item["type"] == "function_call_output":
            print("result:", str(item.get("output"))[:300])
    print("reply: ", reply.get("content"), "\nerror: ", reply.get("error"), "\nusage: ", json.dumps(reply.get("usage")),
          "\ntook:  ", reply["seconds"], "s")


def fake():
    web, swap = 18082, 19293
    with tempfile.TemporaryDirectory() as data:
        log = data + "/requests.jsonl"
        with open(ROOT + "/../models.json") as f:
            preset = json.load(f)["qwen36"]
        os.makedirs(f"{data}/models/{preset['dir']}")
        for name in [*preset["model"], preset["draft"], preset["mmproj"]]:
            open(f"{data}/models/{preset['dir']}/{name}", "w").close()
        env = dict(os.environ, MODELS=data + "/models", WEBUI_LOCAL_CONFIG=data + "/none", GPU_GB="44", FAKE_LOG=log,
                   LLAMA_SERVER=ROOT + "/fake_model.py")
        server = subprocess.Popen([os.environ.get("START", "webui-local"), data + "/state", str(web), str(swap)],
                                  env=env, stdout=subprocess.PIPE, text=True)
        try:
            line = server.stdout.readline()
            assert line.startswith("Ready"), line
            reply = turn(f"http://127.0.0.1:{web}", "qwen36", "what time is it?", 90)
            show(reply)
            with open(log) as f:
                first = json.loads(f.readline())
            tools = {t["function"]["name"]: len(json.dumps(t)) for t in first["tools"]}
            print(f"{len(tools)} tools, {sum(tools.values())} characters:", tools)
            system = [m["content"] for m in first["messages"] if m["role"] == "system"]
            print("system prompt characters:", sum(map(len, system)))
            assert reply["content"].strip().endswith("all done")
            assert reply["usage"]["predicted_per_second"] == 40.0, "no reply speed"
            assert any(s["description"].startswith("Loaded qwen36 in") for s in reply["statusHistory"])
            assert {"search_web", "fetch_url", "execute_code", "delegate_task", "create_tasks"} <= set(tools)
            assert not any("image" in t or "terminal" in t for t in tools)
            page = urllib.request.urlopen(f"http://127.0.0.1:{swap}/load-times").read().decode()
            assert "qwen36" in page, "no load time recorded"
            print("OK")
        finally:
            server.terminate()
            server.wait(30)


if __name__ == "__main__":
    if sys.argv[1:] == ["--fake"]:
        fake()
    elif len(sys.argv) == 3:
        show(turn(os.environ.get("WEB", "http://127.0.0.1:8082"), *sys.argv[1:]))
    else:
        raise SystemExit(__doc__)
