# Small Shop Helper

A simple, fully offline helper for tiny shop owners. It does the three jobs a
small shop does all day:

1. **Stock keeping** — add items with a price and quantity, record stock in
   and out, and get an alert when anything runs low.
2. **Customer questions** — store your shop facts once (timings, address,
   delivery, payment modes, offers) and common customer questions are answered
   from those facts in one polite line.
3. **Bill making** — type an order in plain words, like
   `2 kg rice, 3 litre milk, 500 g sugar`, and get an itemized bill with the
   total. Stock is reduced automatically.

## Who it helps

Kirana and general store owners, milk and vegetable sellers, home bakers, and
any one-person shop that currently keeps stock in a notebook and makes bills
on a calculator. No internet is needed, no account, no monthly fee. All data
stays on the shop's own computer in one small database file.

## Install

You need Python 3.9 or newer. The command line tool uses only the standard
library — nothing to install.

For the optional web API:

```bash
pip install -r requirements.txt
```

## How to use

### Try the demo shop instantly

```bash
python shop.py seed
```

This loads a demo shop (Sharma General Store) with 7 items and ready-made
shop facts:

```
Item                  Price    Stock   Alert at
Bread            Rs   30.00    10 piece       4 piece
Eggs             Rs    6.00    60 piece      12 piece
Milk             Rs   55.00    20 litre       5 litre
Rice             Rs   60.00    50 kg       10 kg
Sugar            Rs   45.00    30 kg        8 kg
Sunflower Oil    Rs  140.00    15 litre       4 litre
Tea Powder       Rs  280.00     5 kg        1 kg
```

### Keep stock

```bash
python shop.py add "Coffee Powder" 400 per kg --stock 2 --threshold 0.5
# Saved: Coffee Powder at Rs 400.00 per kg (stock 2 kg, alert at 0.5)

python shop.py stock-in "Rice" 10 kg
# Rice: stock is now 60 kg

python shop.py stock-out "Milk" 2 litre
python shop.py stock
```

Prices are kept per base unit: **kg**, **litre**, or **piece**. Quantities can
be written in kg or g, litre or ml — they are converted automatically.

### Make a bill from plain words

```bash
python shop.py bill "2 kg rice, 3 litre milk, 500 g sugar"
```

```
BILL - Sharma General Store
----------------------------------------------
Rice             2 kg       Rs   120.00
Milk             3 litre    Rs   165.00
Sugar            500 g      Rs    22.50
----------------------------------------------
TOTAL                       Rs   307.50
```

Note the sugar: it is priced per kg, and 500 g bills exactly half — Rs 22.50.
After billing, stock drops on its own (rice 50 → 48 kg, sugar 30 → 29.5 kg).

An item that is not in your stock list is **never silently priced**. It is
reported on the bill as a note and left out of the total:

```bash
python shop.py bill "1 kg rice, 2 kg unicorn dust"
```

```
BILL - Sharma General Store
----------------------------------------------
Rice             1 kg       Rs    60.00
----------------------------------------------
TOTAL                       Rs    60.00
Note: Not in stock list: unicorn dust (not billed)
```

If there is less stock than the order asks for, the bill covers what is
available and a note says so.

### Answer customer questions

First store your facts (the demo seed already has some):

```bash
python shop.py fact delivery "Yes, we deliver within 3 km."
python shop.py fact offers "This week: free delivery on orders above Rs 500."
python shop.py facts        # see everything stored
```

Then questions are answered from those facts, in one polite line:

```bash
python shop.py ask "do you deliver"
# Yes, we deliver within 3 km on orders above Rs 200.

python shop.py ask "what time do you open"
# We are open from 8 in the morning to 10 at night, on all days.

python shop.py ask "can I pay by UPI?"
# We accept cash, UPI, and cards.

python shop.py ask "any offers today"
# This week: free delivery on orders above Rs 500.
```

Questions about timings, address, delivery, payment, offers, and phone number
are understood. Anything else gets a polite reply asking the customer to call
the shop — an answer is never made up.

### Low stock alerts

Every item has an alert level. When stock falls to that level or below:

```bash
python shop.py alerts
# LOW STOCK ALERTS:
# - Bread: only 3 piece left (alert at 4)
```

### Web API (optional)

```bash
python app.py    # http://127.0.0.1:5000
```

| Endpoint | Body / result |
|---|---|
| `POST /bill` | `{"order": "2 kg rice, 1 litre milk"}` → lines, total, problems |
| `POST /ask` | `{"question": "do you deliver"}` → one-line answer |
| `GET /stock` | all items with price, stock, and alert level |
| `GET /alerts` | items at or below their alert level |
| `GET /health` | `{"status": "ok"}` |

The database file is `shop.db` by default. Use `--db PATH` on any command, or
set the `SHOP_DB` environment variable, to keep more than one shop or to put
the file somewhere safe for backup.

## How it works

1. **One database.** Everything — items, prices, stock, thresholds, and shop
   facts — lives in a single SQLite file (`shop.db`). Copying that one file
   backs up the whole shop.
2. **Base units.** Each item is priced and stocked in one base unit (kg,
   litre, or piece). Grams and millilitres in an order are converted to the
   base unit before billing, so a per-kg price always bills correctly for a
   500 g order.
3. **Order parsing.** The order text is split on commas and "and". Each part
   is read as quantity + unit + item name (`500 g sugar`), or item name +
   quantity + unit (`sugar 500 g`), or a bare count (`2 bread`). Fractions
   like `1/2 kg` work too.
4. **Careful name matching.** Item names are matched exactly first, then by
   singular/plural forms (so `breads` finds Bread, `egg` finds Eggs), then by
   partial names. If nothing matches, the item lands in the bill's notes —
   it is never guessed or priced.
5. **Billing and stock.** Each matched line is priced, the total is added up,
   and the billed quantity is taken out of stock in the same step. Short
   stock bills what is available and adds a note.
6. **Alerts.** An item appears in the alert list whenever its stock is at or
   below its own alert level, which is set per item.
7. **Question answering.** A customer question is matched by its keywords to
   one stored fact — delivery, timings, address, payment, offers, phone — and
   that fact is the whole answer. No fact, no invented answer: the reply
   politely gives the shop's phone number instead.

## Tests

```bash
python -m unittest discover -s tests -v
```

14 tests cover seeding, the exact sample bill total with unit conversion,
stock reduction after billing, short-stock and unknown-item handling, low
stock alerts, stock in/out, question answering, and the web API end to end.

## Project structure

```
small-shop-helper/
├── shop.py            # command line: seed, add, stock, bill, ask, alerts
├── store.py           # all logic: database, parser, billing, Q&A
├── app.py             # optional Flask web API
├── tests/
│   └── test_shop.py   # 14 tests
├── requirements.txt   # flask, only needed for app.py
├── LICENSE
└── README.md
```

## License

MIT. Copyright (c) 2026 Aryanmouli Cherupalli.
