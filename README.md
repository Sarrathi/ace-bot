# ACE BOT

**AI Chatbot for Customer Support in the Fashion E-Commerce Industry**
Sarrathi A/L Gunasekar · BIT20230901009 · Asia Metropolitan University

A Django fashion storefront with an AI assistant that answers questions about
products, sizing, orders, delivery and store policy — by **text or by voice**.

---

## Quick start (Windows)

**1. Install Python 3.12** from python.org.
⚠️ Tick **"Add python.exe to PATH"** on the first screen. Missing this causes most setup problems.

**2. Open this folder in VS Code**, then in the terminal:

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**3. Configure.** Copy `.env.example` to `.env`. Leave `DB_ENGINE` blank for now —
it will use SQLite, which needs zero setup.

**4. Create the database and demo data:**

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_data
python manage.py runserver
```

**5. Open http://127.0.0.1:8000** — the shop. And **/admin/** — the admin panel.

Demo logins (created by `seed_data`):

| User | Password | Measurements |
|---|---|---|
| `demo` | `demo12345` | chest 98cm → recommends **L** |
| `aisyah` | `demo12345` | chest 86cm → recommends **S** |

---

## Switching to XAMPP MySQL

1. Start **Apache** and **MySQL** in the XAMPP control panel
2. Open http://localhost/phpmyadmin → **New** → name it `acebot`, collation `utf8mb4_general_ci`
3. In `.env` set `DB_ENGINE=mysql`
4. `pip install mysqlclient` (if it fails on Windows, use `pip install pymysql` and tell me — a one-line change is needed)
5. `python manage.py migrate` then `python manage.py seed_data`

---

## Turning the AI on

Without a key the bot runs in **offline mode** — a keyword matcher picks a tool
and dumps the raw result. Useful for testing the plumbing, not intelligent.

Three providers are supported. Set `LLM_PROVIDER` in `.env` to one of them.

| Provider | Where to get a key | Cost |
|---|---|---|
| **`claude`** | [console.anthropic.com](https://console.anthropic.com/settings/keys) | Paid, but pennies on Haiku |
| `gemini` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Free tier, ~250 req/day |
| `deepseek` | platform.deepseek.com | Paid, cheap |

### Using Claude

```
LLM_PROVIDER=claude
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-haiku-4-5-20251001
```

Restart the server after editing `.env` — it's only read at startup.

**Which model:** `claude-haiku-4-5-20251001` is the default and is more than
enough here — the reasoning is simple (pick a tool, phrase the result), and it's
the cheapest. A full round of user testing costs well under a dollar. Switch to
`claude-sonnet-5` only if the bot picks the wrong tool too often.

**Why swapping providers is a one-function change:** the 13 tools, their
schemas and all the database queries are shared. Each provider only differs in
request shape — Claude uses `input_schema` and content blocks, Gemini uses
`parameters` and `functionCall` parts, DeepSeek follows the OpenAI format.
That separation is worth a paragraph in Chapter 3: it's evidence the
architecture isn't tied to one vendor.

---

## Project structure

```
acebot/
├── acebot/settings.py       Configuration (database, API keys)
├── store/
│   ├── models.py            Products, sizes, size charts, cart, orders, policies
│   ├── views.py             The 11 storefront pages
│   ├── admin.py             The admin panel (generated from models)
│   └── management/commands/seed_data.py
├── chatbot/
│   ├── tools.py             ★ The 13 tool functions the AI can call
│   ├── engine.py            ★ The function-calling loop
│   ├── views.py             /chat/send/, /chat/feedback/, /chat/rate/
│   └── models.py            ChatSession, ChatLog, SupportTicket
├── templates/               HTML pages
└── static/js/chatbot.js     ★ Chat widget + voice (mic in, Kokoro audio out)
```

★ = read these three files before your viva. They are the project.

---

## How the chatbot works

1. Customer asks a question (typed, or spoken → converted to text in the browser)
2. The message goes to Gemini **along with a list of tools it may call**
3. Gemini picks a tool → **your Python code runs a real database query**
4. The rows come back → Gemini turns them into a sentence
5. The answer is displayed and spoken aloud

**The bot has no product knowledge of its own.** Every factual claim it makes
came out of a database query. That is the defence against hallucination and the
central architectural argument of the project.

### The 13 tools

| Tool | Answers questions like |
|---|---|
| `search_products` | "show me black jeans under RM150" |
| `check_stock` | "do you have this in M?" |
| `find_alternatives` | "anything like this but cheaper?" |
| `compare_products` | "which is better, X or Y?" |
| `suggest_outfit` | "what goes with this shirt?" |
| `shop_by_occasion` | "I need something for a wedding" |
| `recommend_size` | "will this fit me?" |
| `get_user_profile` | "what are my saved measurements?" |
| `get_order_status` | "where is my order ACE-1000?" |
| `get_shipping_info` | "how long to Johor?" |
| `get_promotions` | "any discounts?" |
| `get_store_policy` | "what's your return policy?" |
| `get_wishlist` | "what's in my wishlist?" |
| `get_recently_viewed` | "what was that shirt I was looking at?" |
| `get_reviews` | "is this any good?", "does it run small?" |
| `recommend_from_history` | "what should I buy?" — uses past orders |
| `create_stock_alert` | "tell me when it's back in M" |
| `create_support_ticket` | escalation to a human |

All read-only except `create_support_ticket` and `create_stock_alert`, which
only **add** rows — they can never modify or delete existing data.

**Security note:** `get_order_status` is scoped to the logged-in user. A customer
cannot read someone else's order by guessing its number. This is tested.

---

## Your Chapter 4 data

Every conversation turn is logged to `ChatLog` with:

- response time in milliseconds
- which tools were called
- text vs voice input mode
- thumbs up/down from the user

Read it at **/admin/chatbot/chatlog/**. Select rows → *Export selected rows to CSV*
→ open in Excel for your results chapter.

Session-level satisfaction (1–5) is at **/admin/chatbot/chatsession/**.

---

## Known limitations (put these in your report)

- **Voice input requires Chrome or Edge.** Firefox has no `SpeechRecognition`.
  The mic button hides itself there; typing still works.
- English only.
- Free-tier API limits (~250 requests/day).
- No payment gateway — checkout records the order but takes no money.
- Outfit pairing uses category rules plus shared style tags, not a learned model.

---

## Before your demo — checklist

- [ ] XAMPP Apache + MySQL running
- [ ] `python manage.py runserver` running
- [ ] Using **Chrome** (for voice)
- [ ] Logged in as `demo` so sizing and orders work
- [ ] Microphone permission granted
- [ ] Pushed to GitHub

---

## Product photos

`seed_data` gives all 44 products real photos from a public demo CDN
(dummyjson.com), so the store looks like a store out of the box.

`python manage.py fetch_images` then downloads them into `media/products/` so
**the site works with no internet.** Run it once. The setup script does this
for you.

> **For your report:** these are placeholder photos from a public test API,
> used because this is an academic prototype with no real inventory. Say so in
> your limitations section — examiners respect it being declared.

To use your own photo instead: `/manage/products/` → Edit → **Image** → upload.
An uploaded file always beats the CDN URL.

## The two admin areas

| URL | What it is |
|---|---|
| **`/manage/`** | Your custom dashboard — sidebar, live stats, chat analytics. **Use this for your demo and screenshots.** |
| `/admin/` | Django's built-in admin. Deep editing, and CSV export of chat logs. Login page is themed to match. |

Both are staff-only. `/manage/` redirects non-staff away — this is tested.

## Catalogue structure

| Type | Categories | Size charts? |
|---|---|---|
| Apparel | Shirts, Tops, Dresses, Shoes | Yes — ACE BOT can size these |
| Accessories | Bags, Watches, Sunglasses, Jewellery | No — one size. The bot says so politely |

Accessories exist so outfit pairing has something to suggest: ask
*"what goes with the Black Evening Gown?"* and you get shoes, a bag and earrings.

---

## Engagement features

| Feature | Where | Notes for your report |
|---|---|---|
| **Post-chat questionnaire** | Chat widget, after 4 exchanges | 1–5 stars + free text → `ChatSession.satisfaction_rating`. **This is the qualitative half of your mixed-methods evaluation.** |
| **Wishlist** | Heart on product pages, `/wishlist/` | Bot reads it with `get_wishlist` |
| **Reviews** | Product pages | **Verified purchase only** — you can only review what you bought, once. Enforced in the view and tested |
| **Fit consensus** | Product pages | "72% of reviewers say this runs small" — feeds back into sizing advice |
| **Recently viewed** | Shop + product pages | Tracked per session, so guests get it too |
| **Stock alerts** | Sold-out products | Correctly checks *every colour* in a size before offering an alert |
| **Personal recommendations** | Ask the bot | Built from usual size, favourite categories and typical spend |

## Language

The model understands Malay, Tamil, Mandarin and others natively. What you
control is the **reply** language, via `BOT_LANGUAGE_MODE` in `.env`:

| Mode | Behaviour |
|---|---|
| `english` *(default)* | Understands any language, always answers in English. **Matches the English-only scope in your approved proposal.** |
| `mirror` | Answers in the customer's own language. Exceeds the stated scope — declare it as an enhancement if you enable it. |

Either way, product names, size codes and order numbers are never translated —
they come straight from the database.
