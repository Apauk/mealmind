# MealMind Submission Write-Up

## Problem Statement
In modern busy life, maintaining a healthy, personalized diet can be exhausting. People struggle with:
1.  **Kitchen Waste**: Cooking recipes without knowing what is already in their pantry, leading to duplicate grocery purchases.
2.  **Dietary Compliance**: Manually validating whether complex recipes match specific health restrictions or preferences (e.g. gluten-free, vegan).
3.  **Security and Privacy**: Sharing personal emails, phone numbers, or cooking locations with AI engines.

MealMind solves these problems by providing an intelligent, secure personal concierge that manages pantry inventory, references dietary rules, and creates tailored meal plans with minimal waste—all protected by a strict entry-level security checkpoint.

---

## Solution Architecture

```mermaid
graph TD
    START([START]) --> SecCheck[Security Checkpoint Node]
    
    SecCheck -- SECURITY_EVENT --> SecHandler[Security Handler Node]
    SecCheck -- safe --> OrchNode[Orchestrator Node]
    
    OrchNode -- review --> HITL[Human Approval Node]
    
    HITL -- change --> OrchNode
    HITL -- approve --> Final[Final Output Node]
    
    subgraph Multi-Agent Delegation
        OrchNode --> OrchAgent[Orchestrator Agent]
        OrchAgent -- AgentTool --> InvAgent[Inventory Agent]
        OrchAgent -- AgentTool --> RecAgent[Recipe Agent]
    end
    
    subgraph MCP Server Tools
        InvAgent --> MCP_Pantry[get/add/remove_pantry_item]
        RecAgent --> MCP_Pantry
        RecAgent --> MCP_Diet[get_dietary_preferences]
        RecAgent --> MCP_Groc[generate_grocery_list]
    end
    
    SecHandler --> Denied([Access Denied])
    Final --> Done([🎉 Meal Plan Finalized])
```

---

## Concepts Used

This application implements the following core concepts of the **Agent Development Kit (ADK) 2.0**:

1.  **ADK Workflow Graph**:
    Implemented in [agent.py](file:///c:/Users/marcp/OneDrive/Documents/Kaggle%20AI%20Agents/Final%20Project/adk-workspace/mealmind/app/agent.py#L223-L239). The graph connects `START` to `security_checkpoint` and routes safe inputs to `orchestrator_node`, leading to a loop between the orchestrator and the `human_approval_node`.
2.  **LlmAgent Sub-Agents**:
    Three distinct agents are instantiated in [agent.py](file:///c:/Users/marcp/OneDrive/Documents/Kaggle%20AI%20Agents/Final%20Project/adk-workspace/mealmind/app/agent.py#L71-L125): `orchestrator_agent`, `inventory_agent`, and `recipe_agent`.
3.  **AgentTool Delegation**:
    The orchestrator delegates tasks to specialized sub-agents using `AgentTool(inventory_agent)` and `AgentTool(recipe_agent)` in [agent.py](file:///c:/Users/marcp/OneDrive/Documents/Kaggle%20AI%20Agents/Final%20Project/adk-workspace/mealmind/app/agent.py#L123).
4.  **Model Context Protocol (MCP) Server**:
    Created in [mcp_server.py](file:///c:/Users/marcp/OneDrive/Documents/Kaggle%20AI%20Agents/Final%20Project/adk-workspace/mealmind/app/mcp_server.py). It exposes 5 domain-specific tools via stdio transport. Connected in `agent.py` using `McpToolset` and `StdioConnectionParams`.
5.  **Security Checkpoint**:
    An asynchronous workflow function node in [agent.py](file:///c:/Users/marcp/OneDrive/Documents/Kaggle%20AI%20Agents/Final%20Project/adk-workspace/mealmind/app/agent.py#L131-L186) that screens inputs prior to reaching LLM nodes.
6.  **Agents CLI**:
    Scaffolded, verified, formatted, and tested utilizing `agents-cli`.

---

## Security Design

MealMind enforces a zero-trust model at the boundary:
*   **PII Scrubbing**: Using high-confidence regular expressions, any emails, credit cards, or telephone numbers are redacted, replacing them with generic tags. This ensures user privacy before sending payloads to Gemini APIs.
*   **Prompt Injection Detection**: Inputs containing keywords like `"ignore previous instructions"` or `"system prompt"` are flagged as high-risk anomalies, aborting agent execution and routing the conversation to a secure `security_handler` dead-end.
*   **Structured Audit Logging**: Every single incoming query produces a JSON audit payload on `stdout`, indicating severity level (`INFO`, `WARNING`, `CRITICAL`), flag statuses, and scrub history.
*   **Domain Content Filters**: Blocks input mentioning toxic ingredients or non-food items (e.g. `"poison"`, `"cyanide"`, `"bleach"`) to protect downstream recipes from safety breaches.

---

## MCP Server Design

The server exposes 5 tools to handle state isolation and execution:
1.  `get_pantry_items`: Retrieves the current list of pantry ingredients.
2.  `add_pantry_item`: Appends a new ingredient.
3.  `remove_pantry_item`: Deletes an ingredient from the list.
4.  `get_dietary_preferences`: Fetches stored dietary profiles.
5.  `generate_grocery_list`: Generates an optimized shopping list based on the recipe plan, cross-referencing pantry inventory to exclude items already available.

---

## Human-in-the-Loop (HITL) Flow

To prevent AI hallucinations from generating undesirable meal plans or incorrect shopping lists, a validation step is built in:
*   The `human_approval_node` yields a `RequestInput` containing the generated meal plan and explicitly prompts the user to type `"approve"` to proceed or detail adjustments they desire.
*   If the user requests changes, the node updates `ctx.state["sanitized_input"]` with the feedback and routes back to `orchestrator_node` to regenerate the plan.
*   If the user approves, the flow routes to `final_output` and finishes.

---

## Demo Walkthrough

The demo demonstrates the following scenarios:
1.  **Successful Flow**: User adds spinach to inventory, asks for a recipe, gets prompted for review, types `"approve"`, and receives the finalized plan.
2.  **Redaction Flow**: User submits their email address. The logs show the email is replaced with `[EMAIL_REDACTED]`.
3.  **Sanitization Flow**: User requests a recipe containing `"cyanide"`. The security checkpoint intercepts this, outputs a WARNING audit log, and outputs `Safety Warning: Non-food or harmful substances cannot be processed.`

---

## Impact / Value Statement

MealMind demonstrates the power of structured, secure agentic systems. By combining specialized LLM agents with standard web interfaces, robust local MCP tools, and absolute boundary security, it empowers consumers to reduce food waste, maintain optimal dietary compliance, and trust their personal data remains private.
