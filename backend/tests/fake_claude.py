"""A stand-in for the Claude Code program, used only by the test suite.

State (signed in or not) lives in the file named by FAKE_CLAUDE_STATE.
"""
import json
import os
import sys

# Like the real program: CLAUDE_CONFIG_DIR selects a separate sign-in.
CONFIG_DIR = os.environ.get("CLAUDE_CONFIG_DIR")
STATE = os.path.join(CONFIG_DIR, "signed-in") if CONFIG_DIR else os.environ["FAKE_CLAUDE_STATE"]
EMAIL = "second@example.com" if CONFIG_DIR else "reader@example.com"
PLAN = os.environ.get("FAKE_CLAUDE_PLAN") or ("max" if CONFIG_DIR else "pro")
GOOD_CODE = "GOODCODE-1234#state"


def signed_in():
    return os.path.exists(STATE)


def emit(result, streaming, code):
    """Like the real program: stream-json prints events line by line, json prints the result alone."""
    if streaming:
        print(json.dumps({"type": "system", "subtype": "init"}))
    print(json.dumps(result))
    return code


def main():
    args = sys.argv[1:]
    if args[:2] == ["auth", "status"]:
        if signed_in():
            print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": None if PLAN == "none" else PLAN,
                              "email": EMAIL}))
        else:
            print(json.dumps({"loggedIn": False}))
        return 0
    if args[:2] == ["auth", "login"]:
        print("Opening browser to sign in...")
        print("Docs: https://evil.example.com/claude.ai/login")
        print("If the browser didn't open, visit: https://claude.ai/oauth/authorize?code=true&client=x")
        print("Paste code here if prompted >", flush=True)
        code = sys.stdin.readline().strip()
        if code == GOOD_CODE:
            open(STATE, "w").close()
            print("Login successful.")
            return 0
        print("Invalid code.")
        return 1
    if args[:2] == ["auth", "logout"]:
        if signed_in():
            os.remove(STATE)
        return 0
    if "-p" in args:
        stdin = sys.stdin.read()
        if os.environ.get("FAKE_CLAUDE_STDIN"):
            with open(os.environ["FAKE_CLAUDE_STDIN"], "w", encoding="utf-8") as f:
                f.write(stdin)
        streaming = "--input-format" in args
        prompt = stdin
        images = 0
        if streaming:
            blocks = json.loads(stdin.splitlines()[0])["message"]["content"]
            images = sum(1 for b in blocks if b.get("type") == "image")
            prompt = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        if not signed_in():
            return emit({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}, streaming, 1)
        if "FAIL-LIMIT" in prompt:
            return emit({"type": "result", "is_error": True, "result": "Usage limit reached. Resets at 5pm."}, streaming, 1)
        if "FAIL-AUTH" in prompt:
            return emit({"type": "result", "is_error": True, "result": "Failed to authenticate: OAuth token revoked. Please log in again."}, streaming, 1)
        if "FILTER-BLOCK" in prompt:
            return emit({"type": "result", "is_error": True,
                         "result": "API Error: Output blocked by content filtering policy"}, streaming, 1)
        if "NO-RESULT" in prompt:
            if "STDERR" in prompt:
                print("boom from stderr", file=sys.stderr)
            print(json.dumps({"type": "system", "subtype": "init"}))
            return 1
        tokens = 10
        if "USAGE-" in prompt:
            tokens = int(prompt.split("USAGE-")[1].split()[0])
        answer = f"images={images}" if streaming else json.dumps({"args": args, "prompt": prompt, "email": EMAIL})
        return emit({"type": "result", "subtype": "success", "is_error": False, "result": answer,
                     "usage": {"input_tokens": tokens, "output_tokens": 3}, "total_cost_usd": 0.01,
                     "duration_ms": 5}, streaming, 0)
    print("unknown command", args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
