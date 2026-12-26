"""A stand-in for OpenAI's Codex program, used only by the test suite.

Copies what the real one (0.180.0) prints. Signed in = the file ``signed-in`` exists in CODEX_HOME.
"""
import json
import os
import sys
import time

HOME = os.environ["CODEX_HOME"]
STATE = os.path.join(HOME, "signed-in")


def event(**data):
    print(json.dumps(data), flush=True)


def login(args):
    if args == ["status"]:
        if not os.path.exists(STATE):
            print("Not logged in", file=sys.stderr)
            return 1
        with open(STATE) as f:
            print(f.read().strip() or "Logged in using ChatGPT", file=sys.stderr)
        return 0
    if args == ["--device-auth"]:
        print("\nWelcome to Codex [v\x1b[90m0.180.0\x1b[0m]\n\n1. Open this link in your browser and sign in to your account")
        print("   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n")
        print("2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m\n   \x1b[94mABCD-EFGHJ\x1b[0m\n", flush=True)
    else:
        print("Docs: https://evil.example.com/auth.openai.com", file=sys.stderr)
        print("Starting local login server on http://localhost:1455.\nIf your browser did not open, navigate to this URL "
              "to authenticate:\n\nhttps://auth.openai.com/oauth/authorize?response_type=code&state=x\n",
              file=sys.stderr, flush=True)
    for _ in range(600):  # the reader approves on OpenAI's page: the test makes one of these files
        if os.path.exists(os.path.join(HOME, "approve")):
            open(STATE, "w").close()
            print("Successfully logged in", file=sys.stderr)
            return 0
        if os.path.exists(os.path.join(HOME, "refuse")):
            print("Error logging in: access denied", file=sys.stderr)
            return 1
        time.sleep(0.02)
    return 1


def fail(message):
    event(type="turn.started")
    event(type="error", message=message)
    event(type="turn.failed", error={"message": message})
    return 1


def execute(args):
    prompt = sys.stdin.read()
    if not os.path.exists(STATE):
        print("Error: Not logged in. Run `codex login` or set CODEX_API_KEY.", file=sys.stderr)
        return 1
    if "OLD-PROGRAM" in prompt:
        print("error: unexpected argument '--web-search' found", file=sys.stderr)
        return 2
    event(type="thread.started", thread_id="t")
    event(type="item.completed", item={"id": "0", "type": "error", "message": "only a warning", "severity": "warning"})
    if "FAIL-LIMIT" in prompt:
        return fail("You've hit your usage limit. Try again in 2 hours.")
    if "FAIL-NET" in prompt:
        return fail("stream disconnected before completion: error sending request for url")
    if "FAIL-AUTH" in prompt:
        return fail("Your access token could not be refreshed. Please log out and sign in again.")
    if "FAIL-FILTER" in prompt:
        return fail("This request was blocked by our content policy (content_filter).")
    if "FAIL-OTHER" in prompt:
        return fail("something odd")
    event(type="turn.started")
    images = [args[i + 1] for i, a in enumerate(args) if a == "-i"]
    answer = json.dumps({"args": args, "prompt": prompt, "home": HOME, "cwd": os.getcwd(),
                         "images": [open(p, "rb").read().decode("latin-1") for p in images],
                         "keys": [k for k in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN") if k in os.environ]})
    event(type="item.completed", item={"id": "1", "type": "agent_message", "text": "thinking aloud"})
    event(type="item.completed", item={"id": "2", "type": "agent_message", "text": answer})
    event(type="turn.completed", usage={"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 7})
    return 0


def app_server():
    """Answers one JSON line per request, like the real one; the limits come from the file ``limits``."""
    for line in sys.stdin:
        request = json.loads(line)
        if request.get("method") == "initialize":
            event(id=request["id"], result={"userAgent": "fake"})
        elif request.get("method") == "account/rateLimits/read":
            path = os.path.join(HOME, "limits")
            if os.path.exists(path):
                with open(path) as f:
                    event(id=request["id"], result={"rateLimits": json.load(f)})
            else:
                event(id=request["id"], error={"message": "not available"})
    return 0


def main():
    args = sys.argv[1:]
    if args == ["app-server"]:
        return app_server()
    if args[:1] == ["login"]:
        return login(args[1:])
    if args == ["logout"]:
        if os.path.exists(STATE):
            os.remove(STATE)
        return 0
    if args[:1] == ["exec"]:
        return execute(args[1:])
    print("unknown command", args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
