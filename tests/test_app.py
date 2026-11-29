import json
import unittest

from app import JsonStreamParser, app, split_long_command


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


class CommandSplittingTests(unittest.TestCase):
    def test_short_command_is_unchanged(self):
        self.assertEqual(split_long_command("осмотреться"), ["осмотреться"])
        self.assertEqual(split_long_command("say привет"), ["say привет"])

    def test_long_say_is_split_by_bytes(self):
        body = "Привет, это очень длинное сообщение для чата гигахруща " * 12
        parts = split_long_command("say " + body)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part.encode("utf-8")) <= 220 for part in parts))
        self.assertTrue(all(part.startswith("say ") for part in parts))
        self.assertEqual("".join(part[4:] for part in parts), body)

    def test_long_non_say_command_is_not_split(self):
        command = "осмотреть " + "предмет" * 100
        self.assertEqual(split_long_command(command), [command])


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
