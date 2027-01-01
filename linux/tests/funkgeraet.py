"""A Meshtastic radio in the house's network, as far as LiChat talks to it: enough of the protocol for tests. The real firmware
is tried in tests/meshtastic. Two of them with the same air hear each other."""
import socket
import threading


def varint(n):
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def number(field, value):
    return varint(field << 3) + varint(value)


def fixed(field, value):
    return varint(field << 3 | 5) + value.to_bytes(4, "little")


def data(field, value):
    return varint(field << 3 | 2) + varint(len(value)) + value


def fields(message):
    out, at = {}, 0

    def read():
        nonlocal at
        value = shift = 0
        while True:
            byte, at = message[at], at + 1
            value, shift = value | (byte & 127) << shift, shift + 7
            if byte < 128:
                return value
    while at < len(message):
        tag = read()
        if tag & 7 == 0:
            out[tag >> 3] = read()
        else:
            length = read() if tag & 7 == 2 else 4
            out[tag >> 3], at = message[at:at + length], at + length
    return out


class Radio:
    def __init__(self, air, region=3):
        self.air, self.region, self.nr, self.client, self.passed = air, region, len(air) + 101, None, 0
        air.append(self)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.where = f"127.0.0.1:{self.server.getsockname()[1]}"
        threading.Thread(target=self.run, daemon=True).start()

    def say(self, message):
        client = self.client
        if client:
            try:
                client.sendall(b"DEBUG | log\r\n\x94\xc3" + len(message).to_bytes(2, "big") + message)
            except OSError:
                pass

    def run(self):
        while True:
            try:
                self.client, _ = self.server.accept()
            except OSError:
                return
            line = self.client.makefile("rb")
            try:
                while (byte := line.read(1)):
                    if byte != b"\x94" or line.read(1) != b"\xc3":
                        continue
                    self.told(fields(line.read(int.from_bytes(line.read(2), "big"))))
            except ConnectionResetError:
                pass          # LiChat hung up with something unread: gone, as any other end; the radio takes the next
            self.client = None

    def told(self, message):
        if 3 in message:
            self.say(data(3, number(1, self.nr)))
            self.say(data(5, data(6, number(1, 1) + number(7, self.region))))
            self.say(number(7, message[3]))
        elif 1 in message:
            packet = fields(message[1])
            heard = [r for r in self.air if r is not self and r.client]
            for radio in heard:
                radio.passed += 1
                radio.say(data(2, fixed(1, self.nr) + data(4, packet[4])))
            self.say(data(2, fixed(1, self.nr) + data(4, number(1, 5) + data(2, number(3, 0 if heard else 5)) + b"\x35" + packet[6])))

    def close(self):
        self.server.close()
        try:
            self.client.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass          # nobody there, or gone already
