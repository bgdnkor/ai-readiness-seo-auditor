"""Zero-SDK stdio MCP Server for AI Readiness, llms.txt, Schema & Technical SEO Auditor.

Implements Model Context Protocol JSON-RPC 2.0 over stdin/stdout so Claude Desktop,
Cursor, Windsurf, Cline, and MCP-compatible agents can audit domains directly.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import auditor  # noqa: E402

SERVER_INFO = {"name": "ai-readiness-seo-auditor", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "audit_website",
        "description": (
            "Audit a single website or domain for AI search readiness (llms.txt, llms-full.txt, "
            "GPTBot/ClaudeBot/PerplexityBot robots.txt policy), JSON-LD Schema, security headers, "
            "and technical SEO issues. Returns seoScore and aiReadinessScore (0-100)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Domain or full URL to audit (e.g. stripe.com or https://supabase.com)",
                }
            },
            "required": ["url"],
        },
    },
    {
        "name": "audit_websites_bulk",
        "description": (
            "Bulk audit up to 50 domains/URLs concurrently for llms.txt adoption, AI bot robots.txt "
            "access matrix, Schema.org JSON-LD, and technical SEO scores."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of domains or URLs (max 50 per call).",
                },
                "maxConcurrency": {
                    "type": "integer",
                    "default": 8,
                    "minimum": 1,
                    "maximum": 20,
                },
            },
            "required": ["urls"],
        },
    },
    {
        "name": "generate_llms_txt",
        "description": (
            "Audit a website and generate a clean, llmstxt.org-compliant 100/100 starter /llms.txt "
            "markdown file (no plugin bloat or UTF-8 BOM)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Domain or full URL to generate an /llms.txt draft for.",
                }
            },
            "required": ["url"],
        },
    },
]


async def handle_request(msg: dict) -> dict | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if name == "audit_website":
                url = str(args.get("url", "")).strip()
                if not url:
                    raise ValueError("Missing required argument: url")
                rows = await auditor.run([url], conc=1)
                payload = rows[0]
            elif name == "audit_websites_bulk":
                urls = [str(u).strip() for u in (args.get("urls") or []) if str(u).strip()][:50]
                if not urls:
                    raise ValueError("Missing required argument: urls")
                conc = max(1, min(int(args.get("maxConcurrency", 8)), 20))
                payload = await auditor.run(urls, conc=conc)
            elif name == "generate_llms_txt":
                url = str(args.get("url", "")).strip()
                if not url:
                    raise ValueError("Missing required argument: url")
                rows = await auditor.run([url], conc=1)
                draft = auditor.generate_llms_txt_draft(rows[0])
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": draft}],
                        "isError": False,
                    },
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


async def serve_stdio() -> None:
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin)

    while True:
        raw = await reader.readline()
        if not raw:
            break
        line = raw.decode("utf-8", "ignore").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            resp = await handle_request(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(serve_stdio())
