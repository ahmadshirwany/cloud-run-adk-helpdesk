from google.adk.agents.llm_agent import Agent
from .tools.guides import search_guides 

from google.adk.tools.mcp_tool.mcp_toolset import (
    McpToolset,
    StreamableHTTPConnectionParams,
)
import os
import google.auth.transport.requests
import google.oauth2.id_token




MCP_URL = os.environ.get("MCP_URL", "http://localhost:8000/mcp")


def _mcp_headers(ctx=None) -> dict[str, str]:
    """Return a fresh Google ID token header when calling Cloud Run."""
    if MCP_URL.startswith("http://localhost"):
        return {}
    req = google.auth.transport.requests.Request()
    token = google.oauth2.id_token.fetch_id_token(req, audience=MCP_URL.removesuffix("/mcp"))
    return {"Authorization": f"Bearer {token}"}


guides_agent =   Agent(
    model='gemini-3.5-flash',
    name='guides_agent',
    description = "Answers how-to questions using the company IT guides.",
    instruction= "Always call search_guides first. Answer only from the passages, "
                 "name the source file, and say you don't know if nothing f,its.",
    tools=[search_guides],
)

tickets_agent = Agent( 
    model='gemini-3.5-flash',
    name='tickets_agent',
    description = "Checks the user's tickets and proposes new ones.",
    instruction= "Use the ticket tools. Never claim a ticket is created: it is only proposed until a person approves it.",
    tools=[
        McpToolset(
                    connection_params=StreamableHTTPConnectionParams(url=MCP_URL),
                    header_provider=_mcp_headers,   
                )
    ],
)

root_agent = Agent(
    model='gemini-3.5-flash',
    name='helpdesk',
    description='A helpful assistant for user questions.',
    instruction='You are the IT helpdesk for Nordic Demo Oy. Send how-to questions to guides_agent and ticket questions to tickets_agent. Be short and friendly.',
    sub_agents=[guides_agent, tickets_agent], 
)
