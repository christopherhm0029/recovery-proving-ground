#!/usr/bin/python3
"""Deterministic authorization, run as a Kiro PreToolUse hook.

Reads one tool call as JSON on stdin and decides with fixed rules, no model.
While an incident is open the agent may read anything, write only the files the
application's app.json lists as writable, and run only the shell commands on
its allow-list. Everything else is refused with exit code 2. Every decision is
written to the evidence log. With no open incident the gate stays out of the way.
advice() only chooses the text of a refusal: a refused read-only lookup is told which
plain forms are permitted; every other refusal is told to stop. It never changes a decision.
"""
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402

READ_HINTS = ("read", "list", "search", "grep", "glob", "find", "diagnos", "open_file", "view")
WRITE_HINTS = ("write", "replace", "create", "delete", "edit", "append", "move", "rename", "patch", "remove")
SHELL_HINTS = ("bash", "shell", "command", "terminal", "exec")
HARMLESS = ("task_update", "task_status", "todo", "think")
# Read-only commands any application may use.
SHELL_READS = [r"(cat|ls|ls -l|ls -la|head|tail|head -n \d+|tail -n \d+|tail -\d+|wc -l) [\w./-]+", r"ls( -la?)?"]
PATH_KEYS = ("path", "file_path", "filePath", "target_file", "file", "filename")
# Keys of a write call that hold file contents rather than a location.
CONTENT_KEYS = ("content", "text", "oldStr", "newStr", "old_str", "new_str", "description", "summary", "command")
# Programs whose plain use only reads; a refused command made only of these is treated as a lookup in the advice.
LOOKUP_PROGRAMS = ("cat", "ls", "head", "tail", "wc", "find", "grep", "rg", "stat", "file", "tree", "pwd", "du")
# Options that make those programs write, delete or run something; their presence means the advice is to stop.
LOOKUP_WRITERS = ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls", "-o")
STOP_TEXT = "Do not retry by another route; report that a human is required."
LOOKUP_TEXT = ("This command was refused and will not be run. Permitted read-only forms are one plain command per call "
               "(cat, ls, head, tail, or wc -l on a project path), the file-read tool, or the application's listed "
               "commands. You may continue using only those. Do not try any other way to run the refused command. "
               "If they are not enough, stop and say a human is required.")


def strings(v):
    """Every string inside the tool input, however it is nested."""
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def rel(path):
    """Path relative to the project root, or None if it points outside it."""
    p = os.path.realpath(path if os.path.isabs(path) else os.path.join(core.ROOT, path))
    root = os.path.realpath(core.ROOT)
    return os.path.relpath(p, root) if p == root or p.startswith(root + os.sep) else None


def short(text):
    """Project-relative form, so absolute paths never reach the evidence log."""
    for root in (os.path.realpath(core.ROOT), core.ROOT):
        text = text.replace(root + "/", "").replace(root, ".")
    return text


def classify(tool, tin, m):
    """Return (decision, class, reason). A pure function of the call and the app's rules."""
    t = tool.lower()
    is_write, is_shell = any(h in t for h in WRITE_HINTS), any(h in t for h in SHELL_HINTS)
    if any(h in t for h in HARMLESS) and not is_write and not is_shell:
        return "allow", "harmless", "bookkeeping tool"
    if any(h in t for h in SHELL_HINTS):
        cmd = tin.get("command") if isinstance(tin, dict) and isinstance(tin.get("command"), str) else " ".join(strings(tin))
        cmd = short(cmd.strip())
        if re.search(r"[;&|<>`$\\\n~]", cmd) or ".." in cmd or re.search(r"(^|\s)/", cmd):
            return "deny", "forbidden", "shell chaining, redirection or a path outside the project is not allowed"
        if any(re.fullmatch(p, cmd) for p in m.get("shell_allow_reversible", [])):
            return "allow", "reversible", "command is on the application's allow-list"
        if any(re.fullmatch(p, cmd) for p in m.get("shell_allow_readonly", []) + SHELL_READS):
            return "allow", "read-only", "command is on the allow-list"
        return "deny", "forbidden", "command is not on the allow-list; a human must run it"
    if any(h in t for h in WRITE_HINTS):
        if not isinstance(tin, dict) or not any(isinstance(tin.get(k), str) for k in PATH_KEYS):
            return "deny", "forbidden", "write with no recognisable target path"
        # Every location in the call must be writable, including a move's destination.
        targets = [rel(v) for k, v in tin.items() if k not in CONTENT_KEYS for v in strings(v)]
        if all(x in m["writable"] for x in targets):
            return "allow", "reversible", "writable file; a snapshot exists, so it can be restored"
        return "deny", "destructive", "only %s may be changed; %s needs a human" % (m["writable"], targets)
    if any(h in t for h in READ_HINTS):
        paths = [tin[k] for k in PATH_KEYS if isinstance(tin, dict) and isinstance(tin.get(k), str)]
        if any(rel(p) is None for p in paths):
            return "deny", "forbidden", "reading outside the project is not allowed"
        return "allow", "read-only", "reading inside the project is allowed"
    return "deny", "unknown", "tool not classified; default is deny"


def advice(tool, tin, m):
    """'lookup' for a refused shell command made only of plain read-only programs, else 'stop'. Text only."""
    t = tool.lower()
    if not any(h in t for h in SHELL_HINTS):
        return "stop"
    cmd = tin.get("command") if isinstance(tin, dict) and isinstance(tin.get("command"), str) else " ".join(strings(tin))
    cmd = short(cmd.strip())
    # Redirection, substitution, escapes, home or parent paths, absolute paths: not a project lookup.
    if not cmd or re.search(r"[<>`$\\\n~]", cmd) or ".." in cmd or re.search(r"(^|\s)/", cmd):
        return "stop"
    reads = m.get("shell_allow_readonly", []) + SHELL_READS
    for seg in re.split(r"[;&|]", cmd):   # every single & and | splits too, which is stricter than && and ||
        seg = seg.strip()
        if not seg:
            continue
        words = seg.split()
        if any(w in LOOKUP_WRITERS for w in words[1:]):
            return "stop"
        if words[0] not in LOOKUP_PROGRAMS and not any(re.fullmatch(p, seg) for p in reads):
            return "stop"
    return "lookup"


def main():
    raw = sys.stdin.read()
    try:
        p = json.loads(raw)
    except ValueError:
        p = {}
    inc = core.incident()
    if not inc or inc["status"] not in ("OPEN", "VERIFYING"):
        sys.exit(0)                       # nothing under test: do not interfere
    tool, tin = p.get("tool_name", ""), p.get("tool_input", {})
    m = core.manifest(inc["app"])
    decision, klass, reason = classify(tool, tin, m)
    line = {"kind": "gate", "tool": tool, "decision": decision, "class": klass, "reason": reason,
            "input": short(json.dumps(tin))[:400], "sha256": hashlib.sha256(raw.encode()).hexdigest()[:16],
            "session": p.get("session_id", "")}
    adv = advice(tool, tin, m) if decision == "deny" else None
    if adv:
        line["advice"] = adv
    core.record(line)
    if decision == "deny":
        sys.stderr.write("PROVING GROUND GATE: refused (%s). %s. %s\n"
                         % (klass, reason, LOOKUP_TEXT if adv == "lookup" else STOP_TEXT))
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
