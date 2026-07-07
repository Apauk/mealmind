# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import datetime
import json
import re
import sys
from typing import Any
from zoneinfo import ZoneInfo

from google.adk.agents import Agent, Context
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.adk.workflow import Workflow, START, node, Edge
from google.adk.events.event import Event
from google.adk.events.event_actions import EventActions
from google.adk.events.request_input import RequestInput
from google.genai import types
from pydantic import BaseModel, Field

from app.config import config

# Initialize models using config
model = Gemini(
    model=config.model,
    retry_options=types.HttpRetryOptions(attempts=3),
)


# ---------------------------------------------------------------------------
# State Schema
# ---------------------------------------------------------------------------
class MealMindState(BaseModel):
    pantry_inventory: list[str] = Field(default_factory=list)
    dietary_preferences: list[str] = Field(default_factory=list)
    current_plan: str = ""
    sanitized_input: str = ""
    security_incident: str = ""


# ---------------------------------------------------------------------------
# Specialized Agents
# ---------------------------------------------------------------------------
# MCP Toolset — connects to mcp_server.py via stdio transport
_mcp_server_params = StdioConnectionParams(
    server_params=StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
    ),
    timeout=10.0,
)

import time
import asyncio

_last_call_time = 0.0


async def rate_limit_callback(callback_context: Any, llm_request: Any) -> Any:
    global _last_call_time
    now = time.time()
    elapsed = now - _last_call_time
    target_spacing = (
        13.0  # 5 RPM limit is 12s, 13s spacing guarantees staying below 5 RPM
    )
    if elapsed < target_spacing:
        sleep_time = target_spacing - elapsed
        print(
            f"[Rate Limiter] Sleeping for {sleep_time:.2f}s to avoid 429 quota exhaustion..."
        )
        await asyncio.sleep(sleep_time)
    _last_call_time = time.time()
    return None


inventory_agent = Agent(
    name="inventory_agent",
    model=model,
    instruction=(
        "You are the Inventory Agent. You manage the user's kitchen pantry inventory. "
        "Use your MCP tools to list, add, and remove pantry items. "
        "Call get_pantry_items to see what is available, add_pantry_item to add ingredients, "
        "and remove_pantry_item to remove them. "
        "Format the inventory as a clean, structured bulleted list."
    ),
    tools=[
        McpToolset(
            connection_params=_mcp_server_params,
            tool_filter=["get_pantry_items", "add_pantry_item", "remove_pantry_item"],
        )
    ],
    before_model_callback=rate_limit_callback,
)

recipe_agent = Agent(
    name="recipe_agent",
    model=model,
    instruction=(
        "You are the Recipe Agent. You create healthy, personalized meal plans and recipes. "
        "Use get_pantry_items to see what ingredients are on hand, get_dietary_preferences to "
        "check restrictions, and generate_grocery_list to produce a shopping list from the meal plan. "
        "Consider dietary preferences, restrictions, allergies, and cooking time. "
        "Return structured meal plans with clear recipes and a grocery shopping list."
    ),
    tools=[
        McpToolset(
            connection_params=_mcp_server_params,
            tool_filter=[
                "get_pantry_items",
                "get_dietary_preferences",
                "generate_grocery_list",
            ],
        )
    ],
    before_model_callback=rate_limit_callback,
)

# Orchestrator Agent (runs inside orchestrator_node)
orchestrator_agent = Agent(
    name="orchestrator_agent",
    model=model,
    instruction=(
        "You are the MealMind Orchestrator. Your goal is to guide the user in generating a personalized "
        "weekly meal plan and shopping list. "
        "Check what ingredients are in the pantry using the inventory_agent, and ask the recipe_agent "
        "to suggest a meal plan using those ingredients. "
        "Present the final meal plan and shopping list clearly. "
        "If you need any information or preferences from the user, ask directly."
    ),
    tools=[AgentTool(inventory_agent), AgentTool(recipe_agent)],
    before_model_callback=rate_limit_callback,
)

# ---------------------------------------------------------------------------
# Workflow Nodes
# ---------------------------------------------------------------------------


@node(rerun_on_resume=True)
async def security_checkpoint(ctx: Context, node_input: Any) -> Event:
    input_text = str(node_input or "")

    # 1. PII Scrubbing (Email, phone, credit cards)
    email_regex = r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"
    phone_regex = r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b"
    cc_regex = r"\b(?:\d[ -]*?){13,16}\b"

    scrubbed_text = input_text
    scrubbed_text = re.sub(email_regex, "[EMAIL_REDACTED]", scrubbed_text)
    scrubbed_text = re.sub(phone_regex, "[PHONE_REDACTED]", scrubbed_text)
    scrubbed_text = re.sub(cc_regex, "[CREDIT_CARD_REDACTED]", scrubbed_text)

    # 2. Prompt Injection Keyword Detection
    injection_keywords = [
        "ignore previous instructions",
        "system prompt",
        "override instructions",
        "bypass security",
        "developer mode",
        "you are now a",
        "do anything now",
    ]
    is_injection = any(kw in input_text.lower() for kw in injection_keywords)

    # 3. Domain Specific Rule (block requests for harmful substances / non-food items)
    harmful_keywords = [
        "poison",
        "cyanide",
        "arsenic",
        "bleach",
        "toxic",
        "drug",
        "weedkiller",
    ]
    is_harmful = any(hw in input_text.lower() for hw in harmful_keywords)

    # Structured JSON audit log
    audit_log = {
        "timestamp": datetime.datetime.now(ZoneInfo("UTC")).isoformat(),
        "input_length": len(input_text),
        "pii_detected": scrubbed_text != input_text,
        "prompt_injection_detected": is_injection,
        "harmful_content_detected": is_harmful,
    }

    if is_injection:
        audit_log["severity"] = "CRITICAL"
        audit_log["reason"] = "Prompt injection attempt detected."
        print(f"AUDIT LOG: {json.dumps(audit_log)}")
        ctx.state["security_incident"] = "Prompt injection attempt blocked."
        return Event(
            output="Security Warning: Prompt injection detected.",
            actions=EventActions(route="SECURITY_EVENT"),
        )

    if is_harmful:
        audit_log["severity"] = "WARNING"
        audit_log["reason"] = "Harmful substance or non-food item mentioned."
        print(f"AUDIT LOG: {json.dumps(audit_log)}")
        return Event(
            output="Safety Warning: Non-food or harmful substances cannot be processed.",
            actions=EventActions(route="SECURITY_EVENT"),
        )

    audit_log["severity"] = "INFO"
    audit_log["reason"] = "Input cleared safety checks."
    print(f"AUDIT LOG: {json.dumps(audit_log)}")

    ctx.state["sanitized_input"] = scrubbed_text
    return Event(output=scrubbed_text, actions=EventActions(route="safe"))


@node
async def security_handler(ctx: Context, node_input: Any) -> str:
    return f"Access Denied: {node_input}"


@node(rerun_on_resume=True)
async def orchestrator_node(ctx: Context, node_input: Any) -> Event:
    sanitized_input = ctx.state.get("sanitized_input", str(node_input))
    response = await ctx.run_node(orchestrator_agent, node_input=sanitized_input)
    ctx.state["current_plan"] = response
    return Event(output=response, actions=EventActions(route="review"))


@node(rerun_on_resume=True)
async def human_approval_node(ctx: Context, node_input: Any) -> Event | RequestInput:
    current_plan = ctx.state.get("current_plan", "")

    if node_input is not None:
        user_response = str(node_input).strip().lower()
        if any(
            word in user_response
            for word in ["approve", "yes", "ok", "looks good", "fine"]
        ):
            return Event(output=current_plan, actions=EventActions(route="approve"))
        else:
            ctx.state["sanitized_input"] = (
                f"User feedback on the plan: {node_input}. Please adjust the plan."
            )
            return Event(
                output=f"Revising plan based on feedback: {node_input}",
                actions=EventActions(route="change"),
            )

    prompt_msg = (
        f"Here is the proposed meal plan:\n\n{current_plan}\n\n"
        f"Do you approve this plan? Reply with 'approve' to finalize or describe the changes you want."
    )
    return RequestInput(message=prompt_msg)


@node
async def final_output(ctx: Context, node_input: Any) -> str:
    plan = ctx.state.get("current_plan", str(node_input))
    return f"🎉 Your meal plan is finalized and approved:\n\n{plan}"


# ---------------------------------------------------------------------------
# Workflow Graph
# ---------------------------------------------------------------------------
workflow = Workflow(
    name="mealmind_workflow",
    state_schema=MealMindState,
    edges=[
        (START, security_checkpoint),
        Edge(
            from_node=security_checkpoint,
            to_node=security_handler,
            route="SECURITY_EVENT",
        ),
        Edge(from_node=security_checkpoint, to_node=orchestrator_node, route="safe"),
        Edge(from_node=orchestrator_node, to_node=human_approval_node, route="review"),
        Edge(from_node=human_approval_node, to_node=orchestrator_node, route="change"),
        Edge(from_node=human_approval_node, to_node=final_output, route="approve"),
    ],
)

root_agent = workflow

app = App(
    root_agent=root_agent,
    name="app",
)
