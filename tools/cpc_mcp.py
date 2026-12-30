#!/usr/bin/env python3
"""MCP over stdio for the CPC kit: a bridge to CPCSyntaxError's own MCP server.

The emulator speaks MCP over HTTP (`make mcp`: http://127.0.0.1:6129/mcp, plain JSON replies, no
sessions). The other kits' MCP servers speak stdio; this bridge makes the CPC kit the same: one
JSON-RPC message per line on stdin, each POSTed to the emulator, its reply written as one line to
stdout. Standard library only.

    python3 tools/cpc_mcp.py            (the kit's .mcp.json starts it)
    CPC_MCP_URL=http://127.0.0.1:6130/mcp python3 tools/cpc_mcp.py   (make mcp MCP_PORT=6130)

Like the other kits' servers it starts without the emulator: `initialize` is answered here when
the emulator is not running yet, every other request then gets an error that says to start
`make mcp` in the kit. Once the emulator runs, everything goes through to it.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

URL = os.environ.get("CPC_MCP_URL", "http://127.0.0.1:6129/mcp")
NOT_RUNNING = ("CPCSyntaxError's MCP server is not running at %s - start it in the CPC kit with "
               "`make mcp` (MCP_HIDDEN=1 without a window), then try again." % URL)


def post(msg):
    """POSTs one JSON-RPC message (or batch); returns the reply as a Python value, or None for 202."""
    req = urllib.request.Request(URL, data=json.dumps(msg).encode(), method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read().decode("utf-8", "replace")
        if r.status == 202 or not body.strip():
            return None
        if r.headers.get("Content-Type", "").startswith("text/event-stream"):
            # not used by CPCSyntaxError today; take the data lines, in case it ever streams
            body = "".join(l[5:].strip() for l in body.splitlines() if l.startswith("data:"))
        return json.loads(body)


WATCH = {"type": "string", "description": "read:ADDR, write:ADDR or access:ADDR: stops when memory is read or written "
                                          "there (the same as watchpoint); clear and list take both kinds"}


BANK = {"type": "string", "enum": ["ram"], "description": "ram: only the RAM. Where a ROM lies over it now, the answer is an error: "
        "the emulator shows what the Z80 sees (writes always go to the RAM)"}
ROMS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "opt", "cpcse", "roms")
_roms = []


def roms():
    """every 16 KB ROM of the emulator's folder, read once: [bytes]"""
    if not _roms:
        try:
            for name in sorted(os.listdir(ROMS)):
                if name.lower().endswith((".rom", ".bin")):
                    with open(os.path.join(ROMS, name), "rb") as f:
                        d = f.read()
                    _roms.extend(d[i:i + 0x4000] for i in range(0, len(d) - 0x3FFF, 0x4000))
        except OSError:
            pass
    return _roms


def is_rom(seen):
    """Is this 16 KB of a ROM? The M4 changes some bytes of its own, so most of them have to be the same, not all."""
    return any(sum(a == b for a, b in zip(seen[::16], r[::16])) > 900 for r in roms())


def read_ram(msg, args):
    """read_memory with bank = ram. The emulator does not say which ROMs are switched on, so the whole 16 KB are read
    at once and compared with the ROMs."""
    def say(text, bad=False):
        return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {**({"isError": True} if bad else {}), "content": [{"type": "text", "text": text}]}}
    m = re.fullmatch(r"\s*(?:(?:\$|&|#|0x)([0-9a-f]{1,4})|(\d{1,5}))\s*", str(args.get("addr")), re.I)
    a, n = (int(m[1], 16) if m[1] else int(m[2])) if m else -1, int(args.get("length", 64))
    if args["bank"] != "ram" or not 0 <= a <= 0xFFFF or not 1 <= n <= 0x10000 - a:
        return say("error: bank: ram, with a number as addr, and a length that ends in the memory", True)
    if not roms():
        return say(f"error: no ROMs in {ROMS}: cannot tell them from the RAM", True)
    first, last = a & 0xC000, (a + n - 1) | 0x3FFF
    reply = post({**msg, "params": {"name": "read_memory", "arguments": {"addr": f"${first:04X}", "length": last - first + 1}}})
    result = (reply or {}).get("result", {})
    if result.get("isError") or not result.get("content"):
        return reply
    seen = bytes.fromhex(json.JSONDecoder().raw_decode(result["content"][0]["text"])[0]["data"])
    for page in (0x0000, 0xC000):
        if first <= page <= last and is_rom(seen[page - first:page - first + 0x4000]):
            return say(f"error: a ROM lies over ${page:04X}-${page + 0x3FFF:04X} right now: run on for a moment and pause again", True)
    data = seen[a - first:a - first + n]
    return say("\n".join(f"{a + i:04X}  {data[i:i + 16].hex(' ').upper()}" for i in range(0, n, 16)))


def ask(msg):
    """The emulator's reply, with the one thing the kits' other servers have and it has not: breakpoint's
    watch = write:ADDR. It becomes the emulator's own watchpoint; clear and list mean both kinds then."""
    params = msg.get("params") or {} if isinstance(msg, dict) else {}
    args = params.get("arguments") or {}
    if isinstance(msg, dict) and msg.get("method") == "tools/call" and params.get("name") == "read_memory" and args.get("bank") is not None:
        return read_ram(msg, args)
    if not isinstance(msg, dict) or (msg.get("method"), params.get("name")) != ("tools/call", "breakpoint"):
        reply = post(msg)
        if isinstance(msg, dict) and msg.get("method") == "tools/list" and reply:
            for t in reply.get("result", {}).get("tools", []):
                if t.get("name") == "breakpoint":
                    t.setdefault("inputSchema", {}).setdefault("properties", {}).setdefault("watch", WATCH)
                if t.get("name") == "read_memory":
                    t.setdefault("inputSchema", {}).setdefault("properties", {}).setdefault("bank", BANK)
        return reply

    def watchpoint(a):
        return post({**msg, "params": {"name": "watchpoint", "arguments": a}})

    action = args.get("action")
    if args.get("watch") is not None and action in ("add", "remove"):
        kind, _, addr = str(args["watch"]).partition(":")
        mode = {"read": "r", "write": "w", "access": "rw"}.get(kind.strip().lower())
        if not mode or not addr.strip():
            return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"isError": True, "content": [
                {"type": "text", "text": "error: watch: read:ADDR, write:ADDR or access:ADDR"}]}}
        return watchpoint({"action": action, "addr": addr.strip(), **({"mode": mode} if action == "add" else {})})
    reply = post(msg)
    if action in ("clear", "list") and reply and not reply.get("result", {}).get("isError"):
        more = watchpoint({"action": action})
        reply["result"]["content"] += [c for c in (more or {}).get("result", {}).get("content", [])]
    return reply


def send(obj):
    sys.stdout.write(json.dumps(obj, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def error(msg_id, text, code=-32000):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}


def local_initialize(msg):
    """The emulator is not up yet: answer initialize so the client can connect."""
    version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
    return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {
        "protocolVersion": version,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "cpcse (stdio bridge, emulator not running)", "version": "1"},
        "instructions": NOT_RUNNING}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send(error(None, "not JSON: " + line[:80], -32700))
            continue
        single = isinstance(msg, dict)
        try:
            reply = ask(msg)
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            if single and "id" in msg:
                send(local_initialize(msg) if msg.get("method") == "initialize"
                     else error(msg.get("id"), NOT_RUNNING))
            elif not single:
                errs = [error(m.get("id"), NOT_RUNNING) for m in msg if isinstance(m, dict) and "id" in m]
                if errs:
                    send(errs)
            continue                    # a notification without the emulator: nothing to answer
        except ValueError as e:
            if single and "id" in msg:
                send(error(msg.get("id"), "the emulator's reply was not JSON: %s" % e))
            continue
        if reply is not None:
            send(reply)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
