#!/usr/bin/env python3
"""Gives a model small jobs that need several tools in a row, and checks the result instead of the wording.

    tests/agent.py MODEL [MODEL ...]      WEB=http://127.0.0.1:8082 is the running app
It creates notes whose titles start with "agent-test" and deletes them again.
"""
import datetime, os, re, sys, time
from chat import call, turn

WEB = os.environ.get("WEB", "http://127.0.0.1:8082")
LIMIT = int(os.environ.get("LIMIT", "600"))
token = call(WEB + "/api/v1/auths/signin", {"email": "", "password": ""})["token"]


def notes():
    found = {}
    for n in call(WEB + "/api/v1/notes/", token=token):
        full = call(f"{WEB}/api/v1/notes/{n['id']}", token=token)
        if full["title"].startswith("agent-test"):
            found[full["title"]] = (full["id"], ((full.get("data") or {}).get("content") or {}).get("md") or "")
    return found


def clean():
    import urllib.request
    for note, _ in notes().values():
        urllib.request.urlopen(urllib.request.Request(f"{WEB}/api/v1/notes/{note}/delete", method="DELETE",
                                                      headers={"Authorization": "Bearer " + token})).read()


def seed(title, text):
    call(WEB + "/api/v1/notes/create", {"title": title, "data": {"content": {"md": text}}}, token)


def budget():
    seed("agent-test expenses", "Trip costs in euros\n- train 128\n- hotel 342\n- food 97\n- museum 24")
    text = ('Find my note "agent-test expenses", add up all the costs, then create a new note titled '
            '"agent-test total" that contains the total. Then tell me the total.')
    return text, lambda reply: "591" in reply and "591" in notes().get("agent-test total", ("", ""))[1]


def date():
    day = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=100)).strftime("%Y-%m-%d")
    text = ('Work out which date it was exactly 100 days ago, using your time tools. Save it in a new note titled '
            '"agent-test date" in the form YYYY-MM-DD, and tell me the date.')
    return text, lambda reply: day in notes().get("agent-test date", ("", ""))[1]


def web():
    text = ("Fetch https://www.rfc-editor.org/rfc/rfc2549.txt and tell me who wrote it, in which month and year, "
            "and the number of the RFC it updates.")
    return text, lambda reply: "Waitzman" in reply and "1999" in reply and "1149" in reply


for model in sys.argv[1:]:
    for job in (budget, date, web):
        clean()
        text, check = job()
        started = time.time()
        try:
            reply = turn(WEB, model, text, LIMIT)
            ok = not reply.get("error") and check(reply.get("content") or "")
        except SystemExit as e:
            print(f"{model:14} {job.__name__:7} TIMEOUT {str(e)[:80]}", flush=True)
            continue
        tools = [o["name"] for o in reply.get("output", []) if o["type"] == "function_call"]
        usage = reply.get("usage") or {}
        print(f"{model:14} {job.__name__:7} {'ok  ' if ok else 'FAIL'} {time.time() - started:5.0f} s  "
              f"{usage.get('predicted_per_second', 0):5.1f} tok/s  context {usage.get('prompt_tokens')}  {' > '.join(tools)}", flush=True)
        if not ok:
            print("    ", re.sub(r"\s+", " ", str(reply.get("error") or reply.get("content")))[:400], flush=True)
    clean()
