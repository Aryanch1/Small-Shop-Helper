"""Tests for the Small Shop Helper.

Run from the project root:
    python -m unittest discover -s tests -v
or:
    python tests/test_shop.py
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))

import store  # noqa: E402


class ShopTestCase(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(self.db_path)
        self.conn = store.connect(self.db_path)
        store.seed_demo(self.conn)

    def tearDown(self):
        self.conn.close()
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)


class TestSeeding(ShopTestCase):
    def test_seed_loads_items_and_facts(self):
        items = store.list_stock(self.conn)
        self.assertEqual(len(items), len(store.DEMO_ITEMS))
        names = {row["name"] for row in items}
        self.assertIn("Rice", names)
        self.assertIn("Milk", names)
        self.assertEqual(store.get_fact(self.conn, "delivery"),
                         store.DEMO_FACTS["delivery"])

    def test_seed_is_repeatable(self):
        store.seed_demo(self.conn)
        self.assertEqual(len(store.list_stock(self.conn)),
                         len(store.DEMO_ITEMS))


class TestBilling(ShopTestCase):
    def test_sample_order_total_with_unit_conversion(self):
        bill = store.make_bill(self.conn,
                               "2 kg rice, 3 litre milk, 500 g sugar")
        # 2 kg rice at 60/kg = 120; 3 litre milk at 55/litre = 165;
        # 500 g sugar = 0.5 kg at 45/kg = 22.50
        self.assertEqual(bill["problems"], [])
        self.assertEqual(len(bill["lines"]), 3)
        amounts = {line["item"]: line["amount"] for line in bill["lines"]}
        self.assertEqual(amounts["Rice"], 120.00)
        self.assertEqual(amounts["Milk"], 165.00)
        self.assertEqual(amounts["Sugar"], 22.50)
        self.assertEqual(bill["total"], 307.50)

    def test_stock_reduces_after_billing(self):
        store.make_bill(self.conn, "2 kg rice, 3 litre milk, 500 g sugar")
        self.assertEqual(store.get_item(self.conn, "Rice")["quantity"], 48.0)
        self.assertEqual(store.get_item(self.conn, "Milk")["quantity"], 17.0)
        self.assertEqual(store.get_item(self.conn, "Sugar")["quantity"], 29.5)

    def test_unknown_item_is_reported_not_billed(self):
        bill = store.make_bill(self.conn, "2 kg rice, 1 kg unicorn dust")
        self.assertEqual(len(bill["lines"]), 1)
        self.assertEqual(bill["total"], 120.00)
        self.assertEqual(len(bill["problems"]), 1)
        self.assertIn("unicorn dust", bill["problems"][0])
        # the known item still billed and reduced
        self.assertEqual(store.get_item(self.conn, "Rice")["quantity"], 48.0)

    def test_plural_and_bare_quantity_forms(self):
        bill = store.make_bill(self.conn, "2 breads, eggs 6")
        self.assertEqual(bill["problems"], [])
        amounts = {line["item"]: line["amount"] for line in bill["lines"]}
        self.assertEqual(amounts["Bread"], 60.00)
        self.assertEqual(amounts["Eggs"], 36.00)

    def test_short_stock_bills_what_is_available_and_notes_it(self):
        bill = store.make_bill(self.conn, "50 litre milk")
        self.assertEqual(len(bill["lines"]), 1)
        self.assertEqual(bill["lines"][0]["amount"], 20 * 55.00)
        self.assertEqual(len(bill["problems"]), 1)
        self.assertIn("Only 20 litre of Milk", bill["problems"][0])
        self.assertEqual(store.get_item(self.conn, "Milk")["quantity"], 0.0)


class TestStockKeeping(ShopTestCase):
    def test_add_and_stock_in_out(self):
        store.add_item(self.conn, "Coffee Powder", 400, "kg",
                       quantity=2, threshold=0.5)
        item = store.stock_in(self.conn, "Coffee Powder", 500, "g")
        self.assertEqual(item["quantity"], 2.5)
        item = store.stock_out(self.conn, "coffee powder", 1, "kg")
        self.assertEqual(item["quantity"], 1.5)

    def test_low_stock_alert_fires_at_threshold(self):
        self.assertEqual(store.low_stock_alerts(self.conn), [])
        store.make_bill(self.conn, "7 bread")  # 10 - 7 = 3, threshold is 4
        alerts = {row["name"] for row in store.low_stock_alerts(self.conn)}
        self.assertIn("Bread", alerts)

    def test_stock_out_beyond_stock_is_an_error(self):
        with self.assertRaises(ValueError):
            store.stock_out(self.conn, "Rice", 999, "kg")


class TestQuestions(ShopTestCase):
    def test_ask_returns_stored_delivery_fact(self):
        answer = store.answer_question(self.conn, "do you deliver")
        self.assertEqual(answer, store.DEMO_FACTS["delivery"])

    def test_ask_timings_and_payment(self):
        self.assertEqual(store.answer_question(self.conn,
                                               "what time do you open"),
                         store.DEMO_FACTS["timings"])
        self.assertEqual(store.answer_question(self.conn,
                                               "can I pay by UPI?"),
                         store.DEMO_FACTS["payment"])

    def test_ask_unknown_question_falls_back_politely(self):
        answer = store.answer_question(self.conn,
                                       "do you sell train tickets")
        self.assertIn(store.DEMO_FACTS["phone"], answer)


class TestApi(unittest.TestCase):
    def test_api_bill_ask_stock_alerts(self):
        import app as webapp

        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(db_path)
        conn = store.connect(db_path)
        store.seed_demo(conn)
        conn.close()

        old = webapp.DB_PATH
        webapp.DB_PATH = db_path
        try:
            client = webapp.app.test_client()
            self.assertEqual(client.get("/health").json["status"], "ok")

            resp = client.post("/bill", json={
                "order": "2 kg rice, 3 litre milk, 500 g sugar"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json["total"], 307.50)

            resp = client.post("/ask", json={"question": "do you deliver"})
            self.assertEqual(resp.json["answer"],
                             store.DEMO_FACTS["delivery"])

            resp = client.get("/stock")
            names = {i["name"] for i in resp.json["items"]}
            self.assertIn("Rice", names)

            resp = client.get("/alerts")
            self.assertEqual(resp.json["alerts"], [])
        finally:
            webapp.DB_PATH = old
            if os.path.exists(db_path):
                os.unlink(db_path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
