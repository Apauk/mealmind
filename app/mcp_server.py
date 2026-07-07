"""
MealMind MCP Server — exposes domain-specific tools via stdio transport.

Tools:
  1. get_pantry_items       — List all items in the user's pantry
  2. add_pantry_item        — Add an item to the pantry
  3. remove_pantry_item     — Remove an item from the pantry
  4. get_dietary_preferences — Retrieve stored dietary preferences
  5. generate_grocery_list  — Generate a grocery list from a meal plan
"""

import mcp.server.stdio
import mcp.types as mcp_types
from mcp.server import Server

# ---------------------------------------------------------------------------
# MCP Server setup
# ---------------------------------------------------------------------------
server = Server("mealmind-mcp")

# In-memory state (shared within one server process)
_pantry: list[str] = []
_dietary_preferences: list[str] = []


# ---------------------------------------------------------------------------
# Tool Definitions
# ---------------------------------------------------------------------------


@server.list_tools()
async def list_tools() -> list[mcp_types.Tool]:
    return [
        mcp_types.Tool(
            name="get_pantry_items",
            description="List all items currently stored in the user's kitchen pantry.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        mcp_types.Tool(
            name="add_pantry_item",
            description="Add an ingredient or item to the user's pantry inventory.",
            inputSchema={
                "type": "object",
                "properties": {
                    "item": {
                        "type": "string",
                        "description": "The name of the ingredient to add (e.g. 'chicken breast', 'broccoli').",
                    }
                },
                "required": ["item"],
            },
        ),
        mcp_types.Tool(
            name="remove_pantry_item",
            description="Remove an ingredient or item from the user's pantry inventory.",
            inputSchema={
                "type": "object",
                "properties": {
                    "item": {
                        "type": "string",
                        "description": "The name of the ingredient to remove.",
                    }
                },
                "required": ["item"],
            },
        ),
        mcp_types.Tool(
            name="get_dietary_preferences",
            description="Retrieve the user's current dietary preferences and restrictions (e.g. vegetarian, gluten-free).",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        mcp_types.Tool(
            name="generate_grocery_list",
            description=(
                "Generate an optimized grocery shopping list based on a meal plan. "
                "Cross-references the pantry to avoid suggesting items already available."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "meal_plan": {
                        "type": "string",
                        "description": "The proposed meal plan text to extract ingredients from.",
                    }
                },
                "required": ["meal_plan"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(
    name: str, arguments: dict
) -> list[mcp_types.TextContent | mcp_types.ImageContent | mcp_types.EmbeddedResource]:
    if name == "get_pantry_items":
        if not _pantry:
            result = "The pantry is currently empty."
        else:
            items = "\n".join(f"  - {item}" for item in _pantry)
            result = f"Current pantry inventory:\n{items}"
        return [mcp_types.TextContent(type="text", text=result)]

    elif name == "add_pantry_item":
        item = arguments.get("item", "").strip()
        if not item:
            return [
                mcp_types.TextContent(
                    type="text", text="Error: item name cannot be empty."
                )
            ]
        if item.lower() not in [i.lower() for i in _pantry]:
            _pantry.append(item)
            return [
                mcp_types.TextContent(
                    type="text",
                    text=f"Added '{item}' to the pantry. Pantry now has {len(_pantry)} items.",
                )
            ]
        return [
            mcp_types.TextContent(
                type="text", text=f"'{item}' is already in the pantry."
            )
        ]

    elif name == "remove_pantry_item":
        item = arguments.get("item", "").strip()
        original_len = len(_pantry)
        _pantry[:] = [i for i in _pantry if i.lower() != item.lower()]
        if len(_pantry) < original_len:
            return [
                mcp_types.TextContent(
                    type="text", text=f"Removed '{item}' from the pantry."
                )
            ]
        return [
            mcp_types.TextContent(
                type="text", text=f"'{item}' was not found in the pantry."
            )
        ]

    elif name == "get_dietary_preferences":
        if not _dietary_preferences:
            return [
                mcp_types.TextContent(
                    type="text", text="No dietary preferences set yet."
                )
            ]
        prefs = ", ".join(_dietary_preferences)
        return [
            mcp_types.TextContent(type="text", text=f"Dietary preferences: {prefs}")
        ]

    elif name == "generate_grocery_list":
        meal_plan = arguments.get("meal_plan", "")
        # Simple heuristic: extract capitalized words as potential ingredients
        # In a real system this would use NLP or a structured recipe database
        common_ingredients = [
            "chicken",
            "beef",
            "salmon",
            "eggs",
            "milk",
            "butter",
            "flour",
            "rice",
            "pasta",
            "broccoli",
            "spinach",
            "tomatoes",
            "onion",
            "garlic",
            "potatoes",
            "carrots",
            "peppers",
            "mushrooms",
            "cheese",
            "olive oil",
            "salt",
            "pepper",
            "lemon",
            "avocado",
            "beans",
        ]
        pantry_lower = [p.lower() for p in _pantry]
        needed = [
            ing
            for ing in common_ingredients
            if ing in meal_plan.lower() and ing not in pantry_lower
        ]
        if not needed:
            result = "Great news! Your pantry appears to have everything needed for this meal plan."
        else:
            items = "\n".join(f"  - {ing.title()}" for ing in needed)
            result = f"Grocery list (items not in pantry):\n{items}"
        return [mcp_types.TextContent(type="text", text=result)]

    else:
        return [mcp_types.TextContent(type="text", text=f"Unknown tool: {name}")]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
async def main():
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
