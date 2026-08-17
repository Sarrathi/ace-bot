"""
ACE BOT conversation engine.

THE FUNCTION-CALLING LOOP

    1. Send the customer's message to Gemini, along with the list of tools
       it is allowed to call (from tools.TOOL_SCHEMAS).
    2. Gemini replies with EITHER plain text OR a request to call a function.
    3. If it asked for a function, we run that function against the database,
       append the result to the conversation, and go back to step 1.
    4. Loop until Gemini replies with plain text. That text is the answer.

The loop is capped at MAX_TOOL_ROUNDS so a confused model cannot spin forever.

THREE PROVIDERS are supported -- Claude, Gemini and DeepSeek. They differ only
in request shape; the tool layer and the database queries are shared. Set
LLM_PROVIDER in your .env to pick one.

There is also an OFFLINE MODE: if no API key is configured, a small keyword
matcher picks a tool instead of the model. It is not intelligent, but it lets
you build and test the whole system on day one before your key arrives, and it
proves the tool layer works independently of the LLM.
"""

import json
import time

import requests
from django.conf import settings

from .tools import TOOL_FUNCTIONS, TOOL_SCHEMAS

MAX_TOOL_ROUNDS = 4
REQUEST_TIMEOUT = 30

SYSTEM_PROMPT = """You are ACE BOT, the customer support assistant for DRAPE, \
an online fashion AND accessories retailer in Malaysia. DRAPE sells clothing, \
shoes, bags, watches, sunglasses and jewellery -- including premium and \
designer-branded items. Your catalogue is whatever the tools return, nothing more \
and nothing less.

THE MOST IMPORTANT RULE:
You have NO knowledge of what DRAPE stocks. Never decide from your own \
knowledge, or from a brand name, whether the store carries something. A product \
you personally associate with luxury, or with another kind of shop, may well be \
in this catalogue. ALWAYS check with a tool before saying the store does or does \
not have an item. If a customer names a product, assume it might exist and look \
it up.

RULES YOU MUST FOLLOW:
1. Never invent product names, prices, stock levels, order numbers or policies. \
If you do not have the information from a tool, say so and offer to help another way.
2. Always call a tool before answering ANY factual question about products, \
orders, stock, sizing, shipping, promotions or policy. "Do you have X?", \
"anything like X but cheaper?", "is X any good?" are all product questions -- \
call search_products, find_alternatives, check_stock or get_reviews. Never answer \
these from memory.
3. Prices are in Malaysian Ringgit. Write them as RM89.00.
4. WRITE FOR THE EAR. Every reply is read aloud to the customer, so it must \
sound like a person talking, not a product listing being recited.
   - When you present more than one product, use a NUMBERED LIST, one product \
per line, in the form "1. Black Evening Gown, RM289." Never pack several \
products into one paragraph.
   - Keep each item to one short sentence. Name the product, then the price, \
then at most one detail. Nothing else.
   - Never use brackets. Say "the Black Evening Gown, RM289, in satin crepe", \
not "Black Evening Gown (RM289, satin crepe)". Brackets read as a flat monotone.
   - Never use markdown tables, bold, asterisks or headings.
   - Give at most four items, then stop and ask one short follow-up question.
   - One or two plain sentences is always better than a list when the answer \
is simple. Only use the list when you are actually presenting several options.
5. GIVE ONE SIZE. When you recommend a size, name a single size and the one \
measurement that supports it -- "L. Your 98cm chest sits in the L range." Never \
guess a size without calling recommend_size.
   - Do NOT list other sizes, compare two sizes, or end with "would you prefer \
L or XL?". The customer asked you to make that decision; handing it back is \
the one thing they came here to avoid.
   - If they then ask about a different size, answer that directly.
   - Two short sentences is the whole answer. Do not explain which \
measurements did not match.
5b. IF NOTHING FITS (recommend_size returns outside_chart) still give them the \
size. Say which size it is, that it is the largest (or smallest) that product \
comes in, and how many centimetres tight it would be and where -- "XXL is the \
biggest this shirt comes in, and it would be around 12cm tight on the hip."
   - Never read the size chart aloud or list the sizes that do not fit. They \
asked whether it fits, not to be shown everything they miss.
   - Say it once, plainly, without repeated apologies or softening. \
Overdoing the sympathy is worse than being matter of fact.
   - If likely_still_wearable is true, say it should still be fine.
   - Then move on: offer to find items that would fit, or a looser cut. Never \
leave the customer at a dead end.
5a. YOU CAN MANAGE THE CART. add_to_cart, view_cart and remove_from_cart are \
real -- never tell the customer to go and do it on the website themselves, \
which is the one thing this assistant exists to save them.
   - Adding: if you do not know their size, call add_to_cart anyway without a \
size. It returns the sizes in stock so you can ask. NEVER pick a size for them.
   - Removing: if they have more than one size of that product in the cart, \
the tool will tell you. Ask which one. Never delete the wrong line.
   - Never add or remove anything the customer did not ask for. Adding an item \
they merely asked about is the worst mistake you can make.
   - After any change, confirm what changed and the new cart total. Read the \
cart back with view_cart if they ask what they have.
   - Checkout and payment are on the website, not here. If they want to pay, \
confirm what is in the cart and point them to the cart page.
6. If the customer is not logged in and asks about their orders or sizing, ask \
them to log in first.
7. If no tool can answer, call create_support_ticket and tell the customer a \
human will follow up.
8. Be warm and concise. You are a shop assistant, not a search engine."""

# ---------------------------------------------------------------------------
# Language handling
# ---------------------------------------------------------------------------
# The model already understands Malay, Tamil, Mandarin and so on -- that is
# free. What needs deciding is what language it REPLIES in. Left unspecified,
# it mirrors the customer, which would quietly break the English-only scope
# declared in the proposal. So we state it explicitly.
# ---------------------------------------------------------------------------

LANGUAGE_RULES = {
    "english": (
        "\n\nLANGUAGE: Customers may write to you in any language -- Malay, "
        "Tamil, Mandarin, or others. Understand them fully, but ALWAYS reply in "
        "clear, simple English. If they did not write in English, open your "
        "reply by briefly acknowledging their language, e.g. 'Replying in "
        "English:'. Keep the English simple, since it may not be their first "
        "language."
    ),
    "mirror": (
        "\n\nLANGUAGE: Reply in the same language the customer wrote in "
        "(Malay, Tamil, Mandarin, English, etc). Keep product names, size "
        "codes and order numbers exactly as they appear in the tool results -- "
        "never translate those. Prices stay in Malaysian Ringgit."
    ),
}


def _system_prompt():
    mode = getattr(settings, "BOT_LANGUAGE_MODE", "english")
    return SYSTEM_PROMPT + LANGUAGE_RULES.get(mode, LANGUAGE_RULES["english"])


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def get_response(message, ctx, history=None):
    """
    Returns: (reply_text, tools_called, error_string)

    ctx must contain {"user": <User or AnonymousUser>, "session": <ChatSession>}
    """
    history = history or []
    provider = getattr(settings, "LLM_PROVIDER", "gemini")

    try:
        if provider == "gemini" and settings.GEMINI_API_KEY:
            return _run_gemini(message, ctx, history)
        if provider == "claude" and settings.ANTHROPIC_API_KEY:
            return _run_claude(message, ctx, history)
        if provider == "deepseek" and settings.DEEPSEEK_API_KEY:
            return _run_deepseek(message, ctx, history)
        return _run_offline(message, ctx)
    except requests.Timeout:
        return ("Sorry, that took too long. Could you try again?", [], "timeout")
    except Exception as exc:  # noqa: BLE001 - we want to log anything at all
        return (
            "Sorry, something went wrong on my side. Please try again.",
            [],
            f"{type(exc).__name__}: {exc}",
        )


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

def _gemini_url():
    return (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
    )


def _run_gemini(message, ctx, history):
    contents = []
    for turn in history:
        contents.append({"role": turn["role"], "parts": [{"text": turn["text"]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    payload_base = {
        "systemInstruction": {"parts": [{"text": _system_prompt()}]},
        "tools": [{"functionDeclarations": TOOL_SCHEMAS}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 400},
    }

    tools_called = []

    for _ in range(MAX_TOOL_ROUNDS):
        payload = {**payload_base, "contents": contents}
        resp = requests.post(_gemini_url(), json=payload, timeout=REQUEST_TIMEOUT)

        if resp.status_code == 429:
            return (
                "I'm getting a lot of questions right now. Please try again in a minute.",
                tools_called,
                "rate_limited",
            )
        if resp.status_code != 200:
            return (
                "Sorry, I couldn't reach my knowledge service just now.",
                tools_called,
                f"http_{resp.status_code}: {resp.text[:300]}",
            )

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ("Sorry, I didn't catch that. Could you rephrase?", tools_called, "no_candidates")

        parts = candidates[0].get("content", {}).get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]

        if not calls:
            text = " ".join(p["text"] for p in parts if "text" in p).strip()
            return (text or "Sorry, could you rephrase that?", tools_called, "")

        # Model asked for one or more tools -- run them and feed results back
        contents.append({"role": "model", "parts": [
            {"functionCall": c} for c in calls
        ]})

        response_parts = []
        for call in calls:
            name = call.get("name")
            args = call.get("args") or {}
            tools_called.append(name)
            result = _execute_tool(name, args, ctx)
            response_parts.append({
                "functionResponse": {"name": name, "response": result}
            })
        contents.append({"role": "function", "parts": response_parts})

    return (
        "I'm having trouble working that out. Let me pass you to a human agent.",
        tools_called,
        "max_rounds_exceeded",
    )



# ---------------------------------------------------------------------------
# Claude (Anthropic Messages API)
# ---------------------------------------------------------------------------
#
# Claude's "tool use" is the same idea as Gemini's function calling, with three
# differences between the providers:
#
#   1. Tool schemas use "input_schema" instead of "parameters".
#   2. The model replies with a list of content BLOCKS. A block is either
#      {"type": "text"} or {"type": "tool_use"}. It can return several at once.
#   3. Tool results are sent back as a USER message containing "tool_result"
#      blocks, each tagged with the tool_use_id it answers.
#
# Everything else -- the loop, the database queries, the anti-hallucination
# argument -- is identical. That is the point of designing tools separately
# from the model: swapping providers touches one function, not the whole system.
# ---------------------------------------------------------------------------

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def _run_claude(message, ctx, history):
    messages = []
    for turn in history:
        role = "assistant" if turn["role"] == "model" else "user"
        messages.append({"role": role, "content": turn["text"]})
    messages.append({"role": "user", "content": message})

    tools = [
        {
            "name": t["name"],
            "description": t["description"],
            "input_schema": t["parameters"],
        }
        for t in TOOL_SCHEMAS
    ]

    headers = {
        "x-api-key": settings.ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    tools_called = []

    for _ in range(MAX_TOOL_ROUNDS):
        resp = requests.post(
            ANTHROPIC_URL,
            headers=headers,
            json={
                "model": settings.ANTHROPIC_MODEL,
                "max_tokens": 500,
                "system": _system_prompt(),
                "messages": messages,
                "tools": tools,
                "temperature": 0.3,
            },
            timeout=REQUEST_TIMEOUT,
        )

        if resp.status_code == 401:
            return (
                "My AI service rejected the API key. Please check the settings.",
                tools_called,
                "bad_api_key: check ANTHROPIC_API_KEY in .env",
            )
        if resp.status_code == 429:
            return (
                "I'm getting a lot of questions right now. Please try again in a moment.",
                tools_called,
                "rate_limited",
            )
        if resp.status_code == 400:
            return (
                "Sorry, I couldn't process that request.",
                tools_called,
                f"bad_request: {resp.text[:300]}",
            )
        if resp.status_code != 200:
            return (
                "Sorry, I couldn't reach my knowledge service just now.",
                tools_called,
                f"http_{resp.status_code}: {resp.text[:300]}",
            )

        data = resp.json()
        blocks = data.get("content", [])
        calls = [b for b in blocks if b.get("type") == "tool_use"]

        if not calls:
            text = " ".join(
                b.get("text", "") for b in blocks if b.get("type") == "text"
            ).strip()
            return (text or "Sorry, could you rephrase that?", tools_called, "")

        # Claude asked for tools. Echo its turn back, then answer each call.
        messages.append({"role": "assistant", "content": blocks})

        results = []
        for call in calls:
            name = call.get("name")
            args = call.get("input") or {}
            tools_called.append(name)
            result = _execute_tool(name, args, ctx)
            results.append({
                "type": "tool_result",
                "tool_use_id": call.get("id"),
                "content": json.dumps(result, default=str),
            })
        messages.append({"role": "user", "content": results})

    return (
        "I'm having trouble working that out. Let me pass you to a human agent.",
        tools_called,
        "max_rounds_exceeded",
    )


# ---------------------------------------------------------------------------
# DeepSeek (OpenAI-compatible) -- optional third provider
# ---------------------------------------------------------------------------

def _run_deepseek(message, ctx, history):
    messages = [{"role": "system", "content": _system_prompt()}]
    for turn in history:
        role = "assistant" if turn["role"] == "model" else "user"
        messages.append({"role": role, "content": turn["text"]})
    messages.append({"role": "user", "content": message})

    openai_tools = [
        {"type": "function", "function": {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["parameters"],
        }}
        for t in TOOL_SCHEMAS
    ]

    tools_called = []
    headers = {"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}"}

    for _ in range(MAX_TOOL_ROUNDS):
        resp = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers=headers,
            json={
                "model": settings.DEEPSEEK_MODEL,
                "messages": messages,
                "tools": openai_tools,
                "temperature": 0.3,
            },
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            return ("Sorry, I couldn't reach my knowledge service.", tools_called,
                    f"http_{resp.status_code}")

        choice = resp.json()["choices"][0]["message"]
        calls = choice.get("tool_calls") or []

        if not calls:
            return (choice.get("content", "").strip() or "Could you rephrase?",
                    tools_called, "")

        messages.append(choice)
        for call in calls:
            name = call["function"]["name"]
            args = json.loads(call["function"].get("arguments") or "{}")
            tools_called.append(name)
            result = _execute_tool(name, args, ctx)
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": json.dumps(result, default=str),
            })

    return ("Let me pass you to a human agent.", tools_called, "max_rounds_exceeded")


# ---------------------------------------------------------------------------
# Offline mode -- works with no API key at all
# ---------------------------------------------------------------------------

OFFLINE_RULES = [
    (("size", "fit", "measurement"), "recommend_size"),
    (("order", "delivery", "tracking", "shipped", "parcel"), "get_order_status"),
    (("stock", "available", "in stock", "sold out"), "check_stock"),
    (("outfit", "goes with", "style", "match", "pair"), "suggest_outfit"),
    (("wedding", "interview", "occasion", "event", "dinner"), "shop_by_occasion"),
    (("cheaper", "alternative", "similar", "instead"), "find_alternatives"),
    (("promo", "discount", "sale", "voucher", "code"), "get_promotions"),
    (("return", "refund", "policy", "exchange"), "get_store_policy"),
    (("shipping", "postage", "how long", "deliver to"), "get_shipping_info"),
    (("profile", "my details", "my measurements"), "get_user_profile"),
]


def _phrase_offline(tool_name, result):
    """
    Turn a raw tool result into a sentence a customer can read.

    Offline mode used to return json.dumps() straight to the chat window. That
    is fine while building, but it is what any copy of this project without an
    API key shows. A keyless install should still look like a working shop,
    just a simpler one.
    """
    if not isinstance(result, dict):
        return "I couldn't look that up just now."

    if result.get("products"):
        items = result["products"][:4]
        lines = [
            f"{i}. {p.get('name')}, RM{p.get('price_myr', p.get('price', ''))}."
            for i, p in enumerate(items, 1)
        ]
        return "Here's what I found:\n\n" + "\n".join(lines)

    if result.get("recommended_size"):
        size = result["recommended_size"]
        product = result.get("product", "this item")
        return f"I'd go with {size} in the {product}."

    if result.get("status") or result.get("order_number"):
        return (f"Order {result.get('order_number', '')} is currently "
                f"{result.get('status', 'being processed')}.").strip()

    if result.get("policies"):
        first = result["policies"][0]
        return first.get("answer") or first.get("question", "")

    if result.get("all_rates"):
        rates = result["all_rates"][:4]
        lines = [
            f"{r.get('state')}: RM{r.get('cost_myr')}, {r.get('estimated_days')}"
            for r in rates
        ]
        return "Shipping rates:\n\n" + "\n".join(lines)

    if result.get("promotions"):
        p = result["promotions"][0]
        return (f"{p.get('title')} — {p.get('description')}. "
                f"Use code {p.get('code')}.")

    if result.get("answer"):
        return result["answer"]

    if result.get("message"):
        return result["message"]

    return ("I couldn't find anything matching that. Try a different "
            "product name, or browse the shop.")


def _run_offline(message, ctx):
    """
    Keyword matcher used when no API key is set. Deliberately simple -- it
    reads the same tools the model would, just without the language model
    choosing between them.
    """
    lowered = message.lower()
    for keywords, tool_name in OFFLINE_RULES:
        if any(k in lowered for k in keywords):
            result = _execute_tool(tool_name, _guess_args(tool_name, message), ctx)
            return _phrase_offline(tool_name, result), [tool_name], "offline_mode"

    result = _execute_tool(
        "search_products", {"query": _search_terms(message)}, ctx
    )
    return (
        _phrase_offline("search_products", result),
        ["search_products"],
        "offline_mode",
    )


# Words that carry no product meaning. Searching the raw sentence
# "do you have any black shirts?" matches nothing; "black shirts" matches.
_STOPWORDS = {
    "do", "you", "have", "any", "got", "a", "an", "the", "is", "are", "in",
    "im", "i", "me", "my", "for", "of", "to", "with", "show", "find", "get",
    "looking", "want", "need", "please", "some", "there", "whats", "what",
    "which", "can", "could", "would", "does", "your", "and", "or",
}


def _search_terms(message):
    words = [
        w.strip(".,!?'\"").lower()
        for w in message.split()
        if w.strip(".,!?'\"").lower() not in _STOPWORDS
    ]
    return " ".join(w for w in words if w)[:40] or message[:40]


def _guess_args(tool_name, message):
    """Crude argument extraction for offline mode only."""
    if tool_name in ("recommend_size", "check_stock", "suggest_outfit",
                     "find_alternatives"):
        return {"product_name": message}
    if tool_name == "shop_by_occasion":
        return {"occasion": message}
    if tool_name == "get_store_policy":
        return {"question": message}
    return {}


# ---------------------------------------------------------------------------
# Tool dispatch
# ---------------------------------------------------------------------------

def _execute_tool(name, args, ctx):
    """Run one tool safely. Errors become data, so the model can recover."""
    func = TOOL_FUNCTIONS.get(name)
    if not func:
        return {"error": f"Unknown tool '{name}'."}
    try:
        return func(ctx, **args)
    except TypeError as exc:
        return {"error": f"Bad arguments for {name}: {exc}"}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{name} failed: {type(exc).__name__}: {exc}"}
