"""A stand-in for xAI's Grok program, used only by the test suite.

Copies what the real one (1.0.116) prints. Signed in = the file ``auth.json`` exists in GROK_HOME; its text is the plan.
"""
import json
import os
import sys
import time

HOME = os.environ["GROK_HOME"]
STATE = os.path.join(HOME, "auth.json")
SIGNED_OUT = "Not logged in. Run `grok login`."


def there(name):
    return os.path.exists(os.path.join(HOME, name))


def agent():
    """The program's own talk with other programs: only the greeting and the question about the plan."""
    with open(os.path.join(HOME, "asked"), "a") as f:
        f.write("x")
    for line in sys.stdin:
        ask = json.loads(line)
        reply = {"result": {"protocolVersion": 1}}
        if ask["method"] == "_x.ai/billing":
            if there("offline"):
                reply = {"error": {"code": -32000, "message": "error sending request"}}
            elif not os.path.exists(STATE):
                reply = {"error": {"code": -32000, "message": "Authentication required"}}
            else:
                with open(STATE) as f:
                    plan = f.read().strip() or "SuperGrok"
                reply = {"result": {"subscription_tier": plan, "config": {
                    "creditUsagePercent": 100.0 if there("used-up") else 41.0,
                    "currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY", "end": "2099-01-01T09:59:04.047+00:00"}}}}
        print(json.dumps({"jsonrpc": "2.0", "method": "_x.ai/notice", "params": {}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": ask["id"], **reply}), flush=True)
    return 0


def login():
    print("Docs: https://evil.example.com/accounts.x.ai")
    print("To sign in, open this URL in your browser:\n\n  https://accounts.x.ai/oauth2/device?user_code=GT6H-68GQ\n\n"
          "Confirm this code in your browser:\n\n  GT6H-68GQ\n\nWaiting for authorization...", flush=True)
    for _ in range(600):  # the reader approves on the company's page: the test makes one of these files
        if there("approve"):
            with open(os.path.join(HOME, "approve")) as f, open(STATE, "w") as out:
                out.write(f.read())
            print("Signed in")
            return 0
        if there("refuse"):
            print("Error: access denied", file=sys.stderr)
            return 1
        time.sleep(0.02)
    return 1


def fail(message):
    print(json.dumps({"type": "error", "message": message}))
    print(f"Error: {message}", file=sys.stderr)
    return 1


def answer(args):
    if not os.path.exists(STATE):
        return fail(SIGNED_OUT)
    with open(args[args.index("--prompt-file") + 1], encoding="utf-8") as f:
        prompt = f.read()
    # The real one keeps every conversation on the disk.
    for folder in ("sessions/work/s-1",):
        os.makedirs(os.path.join(HOME, folder), exist_ok=True)
    for name in ("sessions/session_search.sqlite", "sessions/work/s-1/chat_history.jsonl"):
        with open(os.path.join(HOME, name), "w", encoding="utf-8") as f:
            f.write(prompt)
    for word, message in (
            ("FAIL-LIMIT", "You've reached your usage limit for now. Try again later."),
            ("FAIL-WEEK", "You hit your weekly limit."), ("FAIL-CREDITS", "You have run out of credits"),
            ("FAIL-NET", "error sending request for url"), ("FAIL-AUTH", SIGNED_OUT),
            ("FAIL-PLAN", "[plan_required] not available for free users. Please upgrade to Pro."),
            ("FAIL-REFUSE", "API error (status 403 Forbidden): permission-denied: I'm sorry, I can't help with that request."),
            ("OLD-PROGRAM", "unexpected argument '--prompt-file' found"), ("FAIL-OTHER", "something odd")):
        if word in prompt:
            return fail(message)
    pictures = []
    for folder, _dirs, files in os.walk(os.getcwd()):
        for name in sorted(files):
            if name.endswith(".jpg"):
                with open(os.path.join(folder, name), "rb") as f:
                    pictures.append(f.read().decode("latin-1"))
    text = json.dumps({"args": args, "prompt": prompt, "home": HOME, "cwd": os.getcwd(), "images": pictures,
                       "env": {k: v for k, v in os.environ.items() if k.startswith(("GROK_", "XAI_", "CURSOR_"))}})
    stop = next((s for s in ("refusal", "max_tokens") if f"STOP-{s}" in prompt), "end_turn")
    print(json.dumps({"type": "result", "text": text, "stopReason": stop, "session_id": "s-1", "is_error": False,
                      "usage": {"input_tokens": 40, "cache_read_input_tokens": 60, "output_tokens": 7}}))
    return 0


def main():
    args = sys.argv[1:]
    if args == ["agent", "--no-leader", "stdio"]:
        return agent()
    if args == ["login", "--device-auth"]:
        return login()
    if args == ["logout"]:
        if os.path.exists(STATE):
            os.remove(STATE)
        return 0
    if "--prompt-file" in args:
        return answer(args)
    print("unknown command", args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
