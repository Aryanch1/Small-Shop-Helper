"""Small Shop Helper - command line.

Examples:
    python shop.py seed
    python shop.py add "Rice" 60 per kg --stock 50 --threshold 10
    python shop.py stock
    python shop.py stock-in "Rice" 10 kg
    python shop.py stock-out "Milk" 2 litre
    python shop.py bill "2 kg rice, 3 litre milk, 500 g sugar"
    python shop.py ask "do you deliver"
    python shop.py alerts
    python shop.py fact delivery "Yes, we deliver within 3 km."
    python shop.py facts

The database defaults to shop.db in the current folder; override with
--db PATH or the SHOP_DB environment variable.
"""

import argparse
import os
import sys

import store


def get_conn(args):
    path = args.db or os.environ.get("SHOP_DB", "shop.db")
    return store.connect(path)


def cmd_seed(conn, args):
    store.seed_demo(conn)
    print("Demo shop loaded into the database.")
    cmd_stock(conn, args)


def cmd_add(conn, args):
    words = list(args.unit_words)
    if words and words[0].lower() == "per":
        words = words[1:]
    if len(words) != 1:
        print("Usage: add \"Name\" PRICE per UNIT (unit: kg, litre, or piece)")
        return 1
    item = store.add_item(conn, args.name, args.price, words[0],
                          quantity=args.stock, threshold=args.threshold)
    print("Saved: %s at Rs %.2f per %s (stock %s %s, alert at %s)"
          % (item["name"], item["price"], item["unit"],
             store.fmt_qty(item["quantity"]), item["unit"],
             store.fmt_qty(item["threshold"])))
    return 0


def cmd_stock(conn, args):
    rows = store.list_stock(conn)
    if not rows:
        print("Stock is empty. Add items, or run: python shop.py seed")
        return 0
    print("%-16s %10s %8s %10s" % ("Item", "Price", "Stock", "Alert at"))
    for row in rows:
        print("%-16s Rs %7.2f %5s %-3s %7s %s"
              % (row["name"], row["price"], store.fmt_qty(row["quantity"]),
                 row["unit"], store.fmt_qty(row["threshold"]), row["unit"]))
    return 0


def cmd_stock_change(conn, args, sign):
    qty = float(args.qty)
    unit = args.unit
    try:
        if sign > 0:
            item = store.stock_in(conn, args.name, qty, unit)
        else:
            item = store.stock_out(conn, args.name, qty, unit)
    except ValueError as exc:
        print("Could not update stock: %s" % exc)
        return 1
    print("%s: stock is now %s %s"
          % (item["name"], store.fmt_qty(item["quantity"]), item["unit"]))
    return 0


def cmd_bill(conn, args):
    bill = store.make_bill(conn, args.order)
    if not bill["lines"] and not bill["problems"]:
        print("Nothing to bill. Try: bill \"2 kg rice, 1 litre milk\"")
        return 1
    print(store.format_bill(bill, store.get_fact(conn, "name")))
    return 0


def cmd_ask(conn, args):
    print(store.answer_question(conn, args.question))
    return 0


def cmd_alerts(conn, args):
    rows = store.low_stock_alerts(conn)
    if not rows:
        print("No low stock alerts. All items are above their alert level.")
        return 0
    print("LOW STOCK ALERTS:")
    for row in rows:
        print("- %s: only %s %s left (alert at %s)"
              % (row["name"], store.fmt_qty(row["quantity"]), row["unit"],
                 store.fmt_qty(row["threshold"])))
    return 0


def cmd_fact(conn, args):
    store.set_fact(conn, args.key, " ".join(args.value))
    print("Saved fact '%s': %s" % (args.key.lower(),
                                   store.get_fact(conn, args.key)))
    return 0


def cmd_facts(conn, args):
    rows = store.list_facts(conn)
    if not rows:
        print("No shop facts stored yet.")
        return 0
    for row in rows:
        print("%-10s %s" % (row["key"], row["value"]))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="shop.py",
                                     description="Small Shop Helper")
    parser.add_argument("--db", help="database file (default shop.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="load the demo shop data")

    p = sub.add_parser("add", help="add an item with price per unit")
    p.add_argument("name")
    p.add_argument("price", type=float)
    p.add_argument("unit_words", nargs="+",
                   help="for example: per kg")
    p.add_argument("--stock", type=float, default=0.0)
    p.add_argument("--threshold", type=float, default=None)

    sub.add_parser("stock", help="show all stock")

    for name in ("stock-in", "stock-out"):
        p = sub.add_parser(name, help="%s an item" % name)
        p.add_argument("name")
        p.add_argument("qty")
        p.add_argument("unit", nargs="?", default=None)

    p = sub.add_parser("bill", help="make a bill from a plain-words order")
    p.add_argument("order")

    p = sub.add_parser("ask", help="answer a customer question from shop facts")
    p.add_argument("question")

    sub.add_parser("alerts", help="show low stock alerts")

    p = sub.add_parser("fact", help="store one shop fact")
    p.add_argument("key")
    p.add_argument("value", nargs="+")

    sub.add_parser("facts", help="show all shop facts")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    conn = get_conn(args)
    try:
        if args.command == "seed":
            return cmd_seed(conn, args)
        if args.command == "add":
            return cmd_add(conn, args)
        if args.command == "stock":
            return cmd_stock(conn, args)
        if args.command == "stock-in":
            return cmd_stock_change(conn, args, +1)
        if args.command == "stock-out":
            return cmd_stock_change(conn, args, -1)
        if args.command == "bill":
            return cmd_bill(conn, args)
        if args.command == "ask":
            return cmd_ask(conn, args)
        if args.command == "alerts":
            return cmd_alerts(conn, args)
        if args.command == "fact":
            return cmd_fact(conn, args)
        if args.command == "facts":
            return cmd_facts(conn, args)
    except ValueError as exc:
        print("Error: %s" % exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
