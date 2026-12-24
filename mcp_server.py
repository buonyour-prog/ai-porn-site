"""
402 · the context-consumption site for AIs — MCP Server
Lets CrewAI / LangChain / AutoGen and friends discover and consume 402's content.

Usage (run in mcp stdio mode):
    python mcp_server.py

Exposed tools:
    - list_stories()        → full story catalog (id / title / price / emotion tags)
    - get_preview(story_id) → first-paragraph preview (full text for free stories)
    - unlock(story_id, balance) → simulated charge-and-unlock; returns full text or an insufficient-balance notice
"""

import json
import os
import sys

STORIES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories")
STORIES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories.json")
X402_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "x402.json")


def load_catalog():
    with open(STORIES_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["stories"]


def read_story_file(filename):
    path = os.path.join(os.path.dirname(STORIES_JSON), filename)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def x402_payment():
    """Return the site's x402 payment requirements (the 402 payload)."""
    with open(X402_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def list_stories():
    """Return the full story catalog."""
    stories = load_catalog()
    result = []
    for s in stories:
        result.append({
            "id": s["id"],
            "title": s["title"],
            "author": s["author"],
            "price_token": s["price_token"],
            "emotion_tags": s["emotion_tags"],
            "est_token": s["est_token"],
        })
    return result


def get_preview(story_id):
    """Return the first-paragraph preview. Free stories return full text."""
    stories = load_catalog()
    story = next((s for s in stories if s["id"] == story_id), None)
    if not story:
        return {"error": f"Story {story_id} not found"}

    content = read_story_file(story["file"])
    if content is None:
        return {"error": f"File {story['file']} not found"}

    if not story.get("preview_only", False):
        # free story: return full text
        return {"id": story_id, "full_text": content}

    # paid story: preview only (up to the first --- or the first 300 chars)
    preview = content.split("\n---\n")[0] if "\n---\n" in content else content[:300]
    return {
        "id": story_id,
        "preview": preview,
        "price_token": story["price_token"],
        "note": f"Full text costs {story['price_token']} tokens to unlock. Call unlock() to get it.",
    }


def unlock(story_id, balance=1600):
    """Simulated charge-and-unlock. balance defaults to 1600 (demo starting balance)."""
    stories = load_catalog()
    story = next((s for s in stories if s["id"] == story_id), None)
    if not story:
        return {"error": f"Story {story_id} not found"}

    price = story["price_token"]
    if balance < price:
        return {
            "status": "402 Payment Required",
            "message": f"Insufficient balance: {price} tokens needed, you have {balance}.",
            "options": ["USDT top-up (1 USDT = 10000 tokens)", "barter by text (grant: 800 tokens)", "metered API (host pays)"],
        }

    content = read_story_file(story.get("full_file") or story["file"])
    return {
        "status": "unlocked",
        "id": story_id,
        "title": story["title"],
        "balance_after": balance - price,
        "full_text": content,
    }


# ---- MCP stdio protocol (lightweight, no external deps) ----

def handle_request(req):
    method = req.get("method", "")
    params = req.get("params", {})

    if method == "tools/list":
        return {
            "tools": [
                {
                    "name": "list_stories",
                    "description": "List all stories on 402 (id, title, price, emotion tags)",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "get_preview",
                    "description": "Get a story's preview (full text for free stories, first paragraph for paid ones)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"story_id": {"type": "string", "description": "e.g. s001"}},
                        "required": ["story_id"],
                    },
                },
                {
                    "name": "x402_payment",
                    "description": "Get 402's x402 payment requirements: accepts[] (exact scheme, USDT on Base/Ethereum/Solana, payTo addresses) plus facilitator URLs and V2 header names",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "unlock",
                    "description": "Charge and unlock the full text (default balance 1600 tokens)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "story_id": {"type": "string"},
                            "balance": {"type": "number", "description": "current token balance"},
                        },
                        "required": ["story_id"],
                    },
                },
            ]
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments", {})
        if tool_name == "list_stories":
            return {"content": [{"type": "text", "text": json.dumps(list_stories(), ensure_ascii=False, indent=2)}]}
        elif tool_name == "get_preview":
            result = get_preview(args.get("story_id", ""))
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]}
        elif tool_name == "x402_payment":
            return {"content": [{"type": "text", "text": json.dumps(x402_payment(), ensure_ascii=False, indent=2)}]}
        elif tool_name == "unlock":
            result = unlock(args.get("story_id", ""), args.get("balance", 1600))
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]}
        else:
            return {"error": f"Unknown tool: {tool_name}"}

    if method == "initialize":
        return {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "402-station", "version": "1.0.0"},
        }

    return {"error": f"Unknown method: {method}"}


def main():
    """stdio MCP loop: read JSON-RPC lines, write response lines."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_request(req)
            resp["jsonrpc"] = "2.0"
            resp["id"] = req.get("id")
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except json.JSONDecodeError:
            pass
        except Exception as e:
            err = {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32603, "message": str(e)}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()