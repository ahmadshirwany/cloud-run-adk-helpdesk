import json
import time

_started = {}


def _key(ctx):
    return (ctx.invocation_id, ctx.function_call_id)

def _write(tool,ctx,status):
    start = _started.pop(_key(ctx), None)
    print(json.dumps({
        "severity": "INFO" if status == "ok" else "ERROR",
        "event": "tool_call",
        "agent": ctx.agent_name,
        "tool": tool.name,
        "status": status,
        "latency_ms": round((time.perf_counter() - start) * 1000) if start else None,
        "request_id": ctx.invocation_id,
    }), flush=True)


def before_tool(tool, args, tool_context):
    _started[_key(tool_context)] = time.perf_counter()


def after_tool(tool, args, tool_context, tool_response):
    failed = isinstance(tool_response, dict) and (
        tool_response.get("isError") or tool_response.get("error")
    )
    _write(tool, tool_context, "error" if failed else "ok")


def tool_error(tool, args, tool_context, error):
    _write(tool, tool_context, "error")


LOG_TOOLS = {
    "before_tool_callback": before_tool,
    "after_tool_callback": after_tool,
    "on_tool_error_callback": tool_error,
}