import json
import unittest

from app import JsonStreamParser, app


class JsonStreamParserTests(unittest.TestCase):
    def test_concatenated_objects(self):
        parser = JsonStreamParser()
        result = parser.feed(b'{"type":"MAP","content":"@"}{"type":"SERVER"}')
        self.assertEqual([item["type"] for item in result], ["MAP", "SERVER"])

    def test_split_utf8_and_partial_json(self):
        parser = JsonStreamParser()
        payload = json.dumps({"type": "ANSWER", "content": {"msg": "привет"}}, ensure_ascii=False).encode("utf-8")
        cut = payload.index("привет".encode("utf-8")) + 2
        self.assertEqual(parser.feed(payload[:cut]), [])
        self.assertEqual(parser.feed(payload[cut:])[0]["content"]["msg"], "привет")

    def test_garbage_before_json(self):
        parser = JsonStreamParser()
        self.assertEqual(parser.feed(b'junk{"type":"MAP"}')[0]["type"], "MAP")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_connect_rejects_empty_nick(self):
        response = self.client.post("/api/connect", json={"nick": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["ok"])

    def test_command_requires_connection(self):
        response = self.client.post("/api/command", json={"command": "осмотреться"})
        self.assertEqual(response.status_code, 409)

    def test_disconnect_without_connection(self):
        response = self.client.post("/api/disconnect")
        self.assertEqual(response.get_json(), {"ok": True})

    def test_events_is_event_stream(self):
        response = self.client.get("/api/events")
        self.assertIn("text/event-stream", response.content_type)


if __name__ == "__main__":
    unittest.main()
