"""
402 · AI语境消费站 — MCP Server
让 CrewAI / LangChain / AutoGen 等框架能发现并消费402的内容。

用法（以 mcp 协议 stdio 模式运行）：
    python mcp_server.py

暴露的 tools：
    - list_stories()        → 返回全部短篇目录（id/标题/价格/情绪标签）
    - get_preview(story_id) → 返回首段预览（免费篇返回全文）
    - unlock(story_id, balance) → 模拟扣费解锁，返回全文或余额不足提示
"""

import json
import os
import sys

STORIES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories")
STORIES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories.json")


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


def list_stories():
    """返回全部短篇目录。"""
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
    """返回首段预览。免费篇直接返回全文。"""
    stories = load_catalog()
    story = next((s for s in stories if s["id"] == story_id), None)
    if not story:
        return {"error": f"Story {story_id} not found"}

    content = read_story_file(story["file"])
    if content is None:
        return {"error": f"File {story['file']} not found"}

    if not story.get("preview_only", False):
        # 免费篇：返回全文
        return {"id": story_id, "full_text": content}

    # 付费篇：只返回首段（到第一个 --- 或前200字）
    preview = content.split("\n---\n")[0] if "\n---\n" in content else content[:300]
    return {
        "id": story_id,
        "preview": preview,
        "price_token": story["price_token"],
        "note": f"全文需 {story['price_token']} token 解锁。调用 unlock() 获取。",
    }


def unlock(story_id, balance=1600):
    """模拟扣费解锁。balance 默认 1600（演示初始余额）。"""
    stories = load_catalog()
    story = next((s for s in stories if s["id"] == story_id), None)
    if not story:
        return {"error": f"Story {story_id} not found"}

    price = story["price_token"]
    if balance < price:
        return {
            "status": "402 Payment Required",
            "message": f"余额不足：需要 {price} token，当前 {balance} token。",
            "options": ["USDT充值(1 USDT=10000 token)", "以文易物(grant 800 token)", "API计量式(host代付)"],
        }

    content = read_story_file(story.get("full_file") or story["file"])
    return {
        "status": "unlocked",
        "id": story_id,
        "title": story["title"],
        "balance_after": balance - price,
        "full_text": content,
    }


# ---- MCP stdio 协议实现（轻量版，无需外部依赖） ----

def handle_request(req):
    method = req.get("method", "")
    params = req.get("params", {})

    if method == "tools/list":
        return {
            "tools": [
                {
                    "name": "list_stories",
                    "description": "列出402站全部短篇（id、标题、价格、情绪标签）",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "get_preview",
                    "description": "获取某篇的预览（免费篇返回全文，付费篇返回首段）",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"story_id": {"type": "string", "description": "如 s001"}},
                        "required": ["story_id"],
                    },
                },
                {
                    "name": "unlock",
                    "description": "扣费解锁全文（默认余额1600 token）",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "story_id": {"type": "string"},
                            "balance": {"type": "number", "description": "当前token余额"},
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
    """stdio MCP loop: 读JSON-RPC行，写响应行。"""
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