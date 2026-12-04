"""Core logic for the Small Shop Helper.

Everything lives here: the SQLite store, stock keeping, the plain-words
order parser, the bill maker, low stock alerts, and the customer question
answerer. The CLI (shop.py) and the web API (app.py) are thin wrappers
around these functions.

Units: every item is priced and stocked in one base unit: kg, litre, or
piece. Orders written in g or ml are converted to the base unit before
billing, so "500 g sugar" bills exactly half the per-kg price.
"""

import re
import sqlite3

# ---------------------------------------------------------------- units

# word -> (base unit, multiplier into the base unit)
UNITS = {
    "kg": ("kg", 1.0), "kilo": ("kg", 1.0), "kilos": ("kg", 1.0),
    "kilogram": ("kg", 1.0), "kilograms": ("kg", 1.0),
    "g": ("kg", 0.001), "gram": ("kg", 0.001), "grams": ("kg", 0.001),
    "gm": ("kg", 0.001), "gms": ("kg", 0.001),
    "litre": ("litre", 1.0), "litres": ("litre", 1.0),
    "liter": ("litre", 1.0), "liters": ("litre", 1.0), "l": ("litre", 1.0),
    "ml": ("litre", 0.001),
    "piece": ("piece", 1.0), "pieces": ("piece", 1.0),
    "pc": ("piece", 1.0), "pcs": ("piece", 1.0),
    "packet": ("piece", 1.0), "packets": ("piece", 1.0),
    "pack": ("piece", 1.0), "packs": ("piece", 1.0),
    "dozen": ("piece", 12.0),
}

BASE_UNITS = ("kg", "litre", "piece")

DEFAULT_THRESHOLDS = {"kg": 5.0, "litre": 3.0, "piece": 10.0}


def base_unit_for(word):
    """Return (base unit, multiplier) for a unit word, or (None, None)."""
    if not word:
        return None, None
    return UNITS.get(word.strip().lower(), (None, None))


def fmt_qty(qty):
    """Format a quantity without trailing zeroes: 2.0 -> '2', 0.5 -> '0.5'."""
    if abs(qty - round(qty)) < 1e-9:
        return str(int(round(qty)))
    return ("%.3f" % qty).rstrip("0").rstrip(".")


def money(amount):
    return round(amount + 1e-9, 2)


# ---------------------------------------------------------------- database

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    price REAL NOT NULL,
    unit TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 0,
    threshold REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS facts (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


DEMO_ITEMS = [
    # name, price per base unit, base unit, opening stock, low stock threshold
    ("Rice", 60.0, "kg", 50.0, 10.0),
    ("Sugar", 45.0, "kg", 30.0, 8.0),
    ("Tea Powder", 280.0, "kg", 5.0, 1.0),
    ("Milk", 55.0, "litre", 20.0, 5.0),
    ("Sunflower Oil", 140.0, "litre", 15.0, 4.0),
    ("Bread", 30.0, "piece", 10.0, 4.0),
    ("Eggs", 6.0, "piece", 60.0, 12.0),
]

DEMO_FACTS = {
    "name": "Sharma General Store",
    "timings": "We are open from 8 in the morning to 10 at night, on all days.",
    "address": "Our shop is at 12, MG Road, near the bus stand.",
    "delivery": "Yes, we deliver within 3 km on orders above Rs 200.",
    "payment": "We accept cash, UPI, and cards.",
    "offers": "This week we have 5% off on all orders above Rs 1000.",
    "phone": "+91 98200 00000",
}


def seed_demo(conn):
    """Reset the database and load the demo shop."""
    conn.execute("DELETE FROM items")
    conn.execute("DELETE FROM facts")
    for name, price, unit, qty, threshold in DEMO_ITEMS:
        conn.execute(
            "INSERT INTO items (name, price, unit, quantity, threshold)"
            " VALUES (?, ?, ?, ?, ?)",
            (name, price, unit, qty, threshold),
        )
    for key, value in DEMO_FACTS.items():
        conn.execute("INSERT INTO facts (key, value) VALUES (?, ?)", (key, value))
    conn.commit()


# ---------------------------------------------------------------- stock

def add_item(conn, name, price, unit_word, quantity=0.0, threshold=None):
    """Add a new item, or update price/unit if it already exists."""
    base, _ = base_unit_for(unit_word)
    if base is None:
        raise ValueError("unknown unit: %s (use kg, litre, or piece)" % unit_word)
    if threshold is None:
        threshold = DEFAULT_THRESHOLDS[base]
    existing = get_item(conn, name)
    if existing:
        conn.execute(
            "UPDATE items SET price = ?, unit = ?, threshold = ? WHERE id = ?",
            (price, base, threshold, existing["id"]),
        )
        if quantity:
            conn.execute(
                "UPDATE items SET quantity = quantity + ? WHERE id = ?",
                (quantity, existing["id"]),
            )
    else:
        conn.execute(
            "INSERT INTO items (name, price, unit, quantity, threshold)"
            " VALUES (?, ?, ?, ?, ?)",
            (name.strip(), price, base, quantity, threshold),
        )
    conn.commit()
    return get_item(conn, name)


def get_item(conn, name):
    row = conn.execute(
        "SELECT * FROM items WHERE name = ? COLLATE NOCASE", (name.strip(),)
    ).fetchone()
    return row


def _name_variants(query):
    """Singular/plural variants of a name, for fuzzy matching."""
    q = query.strip().lower()
    variants = {q}
    if q.endswith("ies") and len(q) > 3:
        variants.add(q[:-3] + "y")
    if q.endswith("es") and len(q) > 2:
        variants.add(q[:-2])
    if q.endswith("s") and len(q) > 1:
        variants.add(q[:-1])
    variants.add(q + "s")
    variants.add(q + "es")
    return variants


def find_item(conn, query):
    """Find a stock item from a loosely written name.

    Tries, in order: exact name, singular/plural variants, a stock name
    that contains the query, and a query that contains the stock name.
    Returns the row or None. Unknown items are never guessed.
    """
    if not query or not query.strip():
        return None
    row = get_item(conn, query)
    if row:
        return row
    rows = conn.execute("SELECT * FROM items ORDER BY name").fetchall()
    variants = _name_variants(query)
    for row in rows:
        if row["name"].lower() in variants:
            return row
    q = query.strip().lower()
    for row in rows:
        if q in row["name"].lower():
            return row
    for row in rows:
        if row["name"].lower() in q:
            return row
    return None


def list_stock(conn):
    return conn.execute("SELECT * FROM items ORDER BY name").fetchall()


def _change_stock(conn, name, qty, unit_word, sign):
    item = find_item(conn, name)
    if item is None:
        raise ValueError("item not found in stock: %s" % name)
    if unit_word:
        base, mult = base_unit_for(unit_word)
        if base is None:
            raise ValueError("unknown unit: %s" % unit_word)
        if base != item["unit"]:
            raise ValueError(
                "%s is stocked in %s, not %s" % (item["name"], item["unit"], base)
            )
        delta = qty * mult
    else:
        delta = qty
    new_qty = item["quantity"] + sign * delta
    if new_qty < -1e-9:
        raise ValueError(
            "only %s %s of %s in stock" % (fmt_qty(item["quantity"]),
                                           item["unit"], item["name"])
        )
    conn.execute("UPDATE items SET quantity = ? WHERE id = ?",
                 (max(new_qty, 0.0), item["id"]))
    conn.commit()
    return get_item(conn, item["name"])


def stock_in(conn, name, qty, unit_word=None):
    return _change_stock(conn, name, qty, unit_word, +1)


def stock_out(conn, name, qty, unit_word=None):
    return _change_stock(conn, name, qty, unit_word, -1)


def low_stock_alerts(conn):
    """Items whose stock has fallen to or below their alert threshold."""
    return conn.execute(
        "SELECT * FROM items WHERE quantity <= threshold ORDER BY name"
    ).fetchall()


# ---------------------------------------------------------------- facts / Q&A

def set_fact(conn, key, value):
    conn.execute(
        "INSERT INTO facts (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key.strip().lower(), value.strip()),
    )
    conn.commit()


def get_fact(conn, key):
    row = conn.execute("SELECT value FROM facts WHERE key = ?",
                       (key.strip().lower(),)).fetchone()
    return row["value"] if row else None


def list_facts(conn):
    return conn.execute("SELECT * FROM facts ORDER BY key").fetchall()


# question keywords -> fact key, checked in order
QUESTION_ROUTES = [
    (("deliver", "delivery"), "delivery"),
    (("open", "close", "closing", "timing", "timings", "when"), "timings"),
    (("where", "address", "located", "location", "reach", "directions"),
     "address"),
    (("pay", "payment", "upi", "card", "cash", "online payment"), "payment"),
    (("offer", "offers", "discount", "sale", "deal", "deals"), "offers"),
    (("phone", "contact", "call", "number", "whatsapp"), "phone"),
    (("name",), "name"),
]


def answer_question(conn, question):
    """Answer a customer question from the stored shop facts, in one line."""
    q = " %s " % re.sub(r"[^a-z0-9 ]", " ", question.lower())
    for keywords, key in QUESTION_ROUTES:
        if any((" %s " % kw) in q or q.strip().startswith(kw) for kw in keywords):
            fact = get_fact(conn, key)
            if fact:
                return fact
    phone = get_fact(conn, "phone")
    if phone:
        return ("Sorry, I do not have that information yet. "
                "Please call us at %s and we will help you." % phone)
    return "Sorry, I do not have that information yet. Please ask at the shop."


# ---------------------------------------------------------------- billing

_QTY = r"(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)"


def _to_float(text):
    text = text.replace(" ", "")
    if "/" in text:
        top, bottom = text.split("/", 1)
        return float(top) / float(bottom)
    return float(text)


def parse_order(text):
    """Split a plain-words order into (quantity, unit word, item name) parts.

    Accepts "2 kg rice, 3 litre milk and 500 g sugar", "rice 2 kg",
    and bare "2 rice" (the item's own unit is used).
    """
    parts = []
    segments = re.split(r",|\band\b", text)
    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        m = re.match(r"^%s\s*([a-zA-Z]*)\s+(.+)$" % _QTY, segment)
        if m:
            qty = _to_float(m.group(1))
            unit_word = m.group(2) or None
            name = m.group(3).strip()
            parts.append((qty, unit_word, name))
            continue
        m = re.match(r"^(.+?)\s+%s\s*([a-zA-Z]*)$" % _QTY, segment)
        if m:
            name = m.group(1).strip()
            qty = _to_float(m.group(2))
            unit_word = m.group(3) or None
            parts.append((qty, unit_word, name))
            continue
        parts.append((1.0, None, segment))
    return parts


def make_bill(conn, order_text):
    """Build an itemized bill from a plain-words order and reduce stock.

    Returns a dict: lines (each with item, qty_text, unit_price, base_unit,
    amount), total, and problems (unknown or short items, never billed
    silently).
    """
    lines = []
    problems = []
    total = 0.0
    for qty, unit_word, name_query in parse_order(order_text):
        item = find_item(conn, name_query)
        if item is None:
            problems.append("Not in stock list: %s (not billed)" % name_query)
            continue
        if unit_word:
            base, mult = base_unit_for(unit_word)
            if base is None:
                problems.append("Unknown unit in '%s %s %s' (not billed)"
                                % (fmt_qty(qty), unit_word, name_query))
                continue
            if base != item["unit"]:
                problems.append("%s is sold per %s, not per %s (not billed)"
                                % (item["name"], item["unit"], base))
                continue
            base_qty = qty * mult
            qty_text = "%s %s" % (fmt_qty(qty), unit_word)
        else:
            base_qty = qty
            qty_text = "%s %s" % (fmt_qty(qty), item["unit"])
        billed_qty = base_qty
        if item["quantity"] <= 0:
            problems.append("%s is out of stock (not billed)" % item["name"])
            continue
        if item["quantity"] < base_qty - 1e-9:
            billed_qty = item["quantity"]
            problems.append(
                "Only %s %s of %s in stock; billed %s %s"
                % (fmt_qty(item["quantity"]), item["unit"], item["name"],
                   fmt_qty(billed_qty), item["unit"]))
        amount = money(billed_qty * item["price"])
        total = money(total + amount)
        lines.append({
            "item": item["name"],
            "qty_text": qty_text,
            "base_qty": billed_qty,
            "unit_price": item["price"],
            "base_unit": item["unit"],
            "amount": amount,
        })
        conn.execute("UPDATE items SET quantity = quantity - ? WHERE id = ?",
                     (billed_qty, item["id"]))
    conn.commit()
    return {"lines": lines, "total": total, "problems": problems}


def format_bill(bill, shop_name=None):
    out = []
    if shop_name:
        out.append("BILL - %s" % shop_name)
    out.append("-" * 46)
    for line in bill["lines"]:
        out.append("%-16s %-10s Rs %8.2f"
                   % (line["item"], line["qty_text"], line["amount"]))
    out.append("-" * 46)
    out.append("%-27s Rs %8.2f" % ("TOTAL", bill["total"]))
    for problem in bill["problems"]:
        out.append("Note: %s" % problem)
    return "\n".join(out)
