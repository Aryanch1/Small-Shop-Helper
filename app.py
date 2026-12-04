"""Small Shop Helper - web API (Flask).

Run:
    python shop.py seed        # once, to load the demo shop
    python app.py              # serves on http://127.0.0.1:5000

Endpoints:
    POST /bill   {"order": "2 kg rice, 1 litre milk"}  -> itemized bill
    POST /ask    {"question": "do you deliver"}        -> one-line answer
    GET  /stock                                        -> all stock
    GET  /alerts                                       -> low stock items
    GET  /health                                       -> {"status": "ok"}

The database defaults to shop.db next to this file; override with the
SHOP_DB environment variable.
"""

import os

from flask import Flask, jsonify, request

import store

app = Flask(__name__)
DB_PATH = os.environ.get(
    "SHOP_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "shop.db"))


def db():
    return store.connect(DB_PATH)


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/bill")
def bill():
    data = request.get_json(silent=True) or {}
    order = data.get("order", "")
    if not order.strip():
        return jsonify({"error": "send an order, for example "
                                 "{\"order\": \"2 kg rice\"}"}), 400
    conn = db()
    try:
        result = store.make_bill(conn, order)
    finally:
        conn.close()
    return jsonify(result)


@app.post("/ask")
def ask():
    data = request.get_json(silent=True) or {}
    question = data.get("question", "")
    if not question.strip():
        return jsonify({"error": "send a question"}), 400
    conn = db()
    try:
        answer = store.answer_question(conn, question)
    finally:
        conn.close()
    return jsonify({"question": question, "answer": answer})


@app.get("/stock")
def stock_list():
    conn = db()
    try:
        rows = [dict(row) for row in store.list_stock(conn)]
    finally:
        conn.close()
    return jsonify({"items": rows})


@app.get("/alerts")
def alerts():
    conn = db()
    try:
        rows = [dict(row) for row in store.low_stock_alerts(conn)]
    finally:
        conn.close()
    return jsonify({"alerts": rows})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
