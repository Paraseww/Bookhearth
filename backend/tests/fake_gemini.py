"""A stand-in for Google's Antigravity program (agy), used only by the test suite.

Copies what the real one (1.6.4) prints. Signed in = its sign-in file exists; HOME is Echo's own folder for it.
"""
import base64
import json
import os
import sys
import time

HOME = os.environ["USERPROFILE"]
DATA = os.path.join(HOME, ".gemini", "antigravity-cli")
STATE = os.path.join(DATA, "antigravity-oauth-token")
LINK = ("https://accounts.google.com/o/oauth2/auth?client_id=1&redirect_uri=https%3A%2F%2Fantigravity.google%2Foauth-callback"
        "&response_type=code&state=s")


def there(name):
    return os.path.exists(os.path.join(HOME, name))


def note(name, text):
    with open(os.path.join(HOME, name), "a", encoding="utf-8") as f:
        f.write(text)


def usage():
    note("asked", "x")
    if there("offline"):
        print("Error: dial tcp: lookup cloudcode-pa.googleapis.com: no such host", file=sys.stderr)
        return 1
    if not os.path.exists(STATE):
        print("Error: Please sign in to view account usage. Launch the CLI without arguments to sign in.", file=sys.stderr)
        return 1

    def group(name, left):
        return {"name": name, "description": f"Models within this group: {name}", "buckets": [
            {"id": "5h", "window": "5h", "remaining_fraction": 1, "reset_time": "2098-01-01T00:00:00Z"},
            {"id": "weekly", "window": "weekly", "remaining_fraction": left, "reset_time": "2099-01-01T09:59:04Z"}]}

    print(json.dumps({"status": "SUCCESS", "response": "", "command": {"name": "usage", "data": {"groups": [
        group("Gemini Models", 0 if there("used-up") else 0.8), group("Claude Models", 0)]}}}))
    return 0


def login():
    print("Docs: https://evil.example.com/accounts.google.com")
    print(f"Open this URL to sign in:\n\n  {LINK}\n\nPaste the authorization code:", flush=True)
    code = sys.stdin.readline().strip()
    if code != "4/good-code":
        print(f"Error: invalid_grant for {code}", flush=True)
        return 1
    os.makedirs(DATA, exist_ok=True)
    with open(STATE, "w") as f:
        f.write("secret")
    return 0


def say(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def acp(args):
    note("tasks", "x")
    model, kept = "", None
    for line in sys.stdin:
        ask = json.loads(line)
        method, number, params = ask.get("method"), ask.get("id"), ask.get("params") or {}
        if method == "initialize":
            say({"id": number, "result": {"protocolVersion": 1}})
        elif method == "session/new":
            if not os.path.exists(STATE) or there("revoked"):
                say({"id": number, "error": {"code": -32000, "message": "Authentication required"}})
            else:
                say({"id": number, "result": {"sessionId": "s-1", "cwd": params["cwd"]}})
        elif method == "session/set_model":
            model = params["modelId"]
            say({"id": number, "result": {}})
        elif method == "session/prompt":
            prompt = "".join(b.get("text", "") for b in params["prompt"])
            for path in ("brain/id/transcript.jsonl", "conversations/id.db", "implicit/id.pb", "media_cas/1", "log/a.log",
                         "annotations/a", "presence/a.lock", "conversation_summaries.db", "cli.log"):
                full = os.path.join(DATA, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write(prompt)
            for word, text in (
                    ("FAIL-LIMIT", "RESOURCE_EXHAUSTED: You have exhausted your capacity on this model."),
                    ("FAIL-QUOTA", "Individual quota reached. Resets in 3h."),
                    ("FAIL-NET", "dial tcp: lookup host: no such host"), ("FAIL-AUTH", "Authentication required"),
                    ("FAIL-BANNED", "403 Forbidden: this service has been disabled in this account for violation of Terms of Service"),
                    ("FAIL-MODEL", "unknown model gemini-helium-low"), ("FAIL-OTHER", "something odd")):
                if word in prompt:
                    say({"id": number, "error": {"code": -32603, "message": text}})
                    break
            else:
                if "END-EARLY" in prompt:
                    return 1
                if "SLOW" in prompt:
                    time.sleep(30)
                if "ASK-ME" in prompt:
                    say({"id": 77, "method": "session/request_permission", "params": {"options": []}})
                    kept = json.loads(sys.stdin.readline())
                with open(os.path.join(DATA, "settings.json")) as f:
                    settings = json.load(f)
                with open(os.path.join(HOME, ".gemini", "config", "agents", "echo-helper.md")) as f:
                    agent = f.read()
                text = json.dumps({
                    "args": args, "prompt": prompt, "model": model, "cwd": os.getcwd(), "settings": settings, "agent": agent,
                    "images": [base64.b64decode(b["data"]).decode() for b in params["prompt"] if b["type"] == "image"],
                    "permission": kept, "env": {k: v for k, v in os.environ.items()
                                                if k.startswith(("GEMINI_", "GOOGLE_", "AGY_", "ANTIGRAVITY_"))}})
                say({"method": "session/update", "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "Hmm"}}}})
                for part in (text[:20], text[20:]):
                    say({"method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": part}}}})
                stop = next((s for s in ("refusal", "max_tokens") if f"STOP-{s}" in prompt), "end_turn")
                say({"id": number, "result": {"stopReason": stop, "usage": {
                    "inputTokens": 40, "cachedReadTokens": 60, "outputTokens": 7, "totalTokens": 107}}})
    return 0


def main():
    args = sys.argv[1:]
    if args == ["usage", "--json"]:
        return usage()
    if args == ["logout"]:
        if os.path.exists(STATE) and not there("logout-broken"):
            os.remove(STATE)
        return 0
    if args[:2] == ["acp", "--login"]:
        return login()
    if args[:1] == ["acp"]:
        return acp(args)
    print("unknown command", args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
