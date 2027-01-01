"""The server is out of order: a sentence with a way out, never „Service Unavailable (503)“ (5c5a0aab)."""

import http.server
import threading
import unittest

from lichat.account import TROUBLE, LiChatError, Server


class Trouble(unittest.TestCase):
    def setUp(self):
        test = self

        class Answer(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(test.status)
                self.end_headers()
                self.wfile.write(test.body)

            def log_message(self, *_):
                pass
        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Answer)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def said(self, status, body):
        self.status, self.body = status, body
        with self.assertRaises(LiChatError) as caught:
            Server(f"http://127.0.0.1:{self.httpd.server_port}").call("GET", "/v1/devices")
        self.assertEqual(caught.exception.status, status)
        return str(caught.exception)

    def test_no_answer_of_ours(self):
        for status in (500, 502, 503, 504):
            self.assertEqual(self.said(status, b"<html>Bad</html>"), TROUBLE)
        self.assertEqual(self.said(500, '{"error": "Fehler im Server"}'.encode()), TROUBLE)

    def test_what_our_server_says_stays(self):
        self.assertEqual(self.said(503, '{"error": "gerade warten zu viele Geräte"}'.encode()), "Server: gerade warten zu viele Geräte (503)")
        self.assertEqual(self.said(404, '{"error": "unbekannt"}'.encode()), "Server: unbekannt (404)")
        self.assertEqual(self.said(404, b""), "Server: Not Found (404)")


if __name__ == "__main__":
    unittest.main()
