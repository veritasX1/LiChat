"""Wohin leitet sie weiter? Fragt für jede Adresse nach einer Erlaubnis (TURN, RFC 5766). sperren.py <turnserver>: startet eine eigene auf 127.0.0.1. sperren.py --gegen <adresse> --eigene <adresse des Containers>: gegen eine laufende."""
import argparse, base64, getpass, hashlib, hmac, ipaddress, os, secrets, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
GEHEIM, GEGEN = secrets.token_hex(32), "127.0.0.1"
MAGIC = 0x2112A442

def attr(kind, value): return struct.pack("!HH", kind, len(value)) + value + b"\0" * (-len(value) % 4)
class Client:
    def __init__(self, name=None, word=None, valid=3600):
        self.name = name or f"{int(time.time()) + valid}:{secrets.token_hex(4)}"
        self.word = word or base64.b64encode(hmac.new(GEHEIM.encode(), self.name.encode(), hashlib.sha1).digest()).decode()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.sock.settimeout(2); self.sock.connect((GEGEN, 3478)); self.realm = self.nonce = b""
    def ask(self, method, plain=b"", tries=2):
        signed, body = self.nonce != b"", plain
        tid = os.urandom(12)
        if signed: body += attr(6, self.name.encode()) + attr(0x14, self.realm) + attr(0x15, self.nonce)
        head = struct.pack("!HHI", method, len(body) + (24 if signed else 0), MAGIC) + tid
        packet = head + body
        if signed: packet += attr(8, hmac.new(hashlib.md5(f"{self.name}:{self.realm.decode()}:{self.word}".encode()).digest(), packet, hashlib.sha1).digest())
        self.sock.send(packet)
        try: reply = self.sock.recv(2000)
        except (TimeoutError, ConnectionError): return "keine Antwort", {}
        found, at = {}, 20
        while at + 4 <= len(reply): kind, size = struct.unpack_from("!HH", reply, at); found[kind] = reply[at + 4:at + 4 + size]; at += 4 + size + (-size % 4)
        if 9 in found:
            code = found[9][2] * 100 + found[9][3]
            if (code == 401 and not signed or code == 438) and 0x15 in found and tries: self.realm, self.nonce = found.get(0x14, self.realm), found[0x15]; return self.ask(method, plain, tries - 1)
            return code, found
        return "ja", found
    def allocate(self): return self.ask(3, attr(0x19, b"\x11\0\0\0"))
    def permit(self, ip):
        six = ":" in ip; raw = socket.inet_pton(socket.AF_INET6 if six else socket.AF_INET, ip); mask = struct.pack("!I", MAGIC) + b"\0" * 12
        if six: return self.ask(8, attr(0x12, struct.pack("!BBH", 0, 2, 53 ^ (MAGIC >> 16)) + raw))[0]
        return self.ask(8, attr(0x12, struct.pack("!BBH", 0, 1, 53 ^ (MAGIC >> 16)) + bytes(a ^ b for a, b in zip(raw, mask))))[0]

def free(port=3478):
    for kind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
        with socket.socket(socket.AF_INET, kind) as probe:
            try: probe.bind(("127.0.0.1", port))
            except OSError: sys.exit(f"Port {port} ist schon belegt, da läuft noch eine Weiterleitung")

def share(mbit):
    """What deploy/weiterleitung/start.sh leaves to one account."""
    return max(4, min(8, mbit * 2 // 5))

def check_all(own, mbit=20):
    good = True
    def check(what, got, want): nonlocal good; fine = got == want; good &= fine; print("ok    " if fine else f"FALSCH (erwartet {want})", what, "→", got)
    check("ohne gültiges Kennwort", Client(word="falsch").allocate()[0], 401); check("abgelaufener Zugang", Client(valid=-60).allocate()[0], 401)
    one = Client(); check("Zugang", one.allocate()[0], "ja"); check(f"andere Seite des Anrufs ({own})", one.permit(own), "ja")
    beside = str(ipaddress.ip_address(own) + 1); door = str(ipaddress.ip_network(own + "/16", strict=False).network_address + 1)
    for ip in (beside, door, "127.0.0.1", "127.0.0.2", "192.0.2.1", "192.0.2.20", "198.51.100.1", "172.17.0.1", "172.18.0.1", "172.30.0.1", "172.30.0.2", "169.254.169.254", "100.64.0.1", "0.0.0.0", "1.1.1.1", "224.0.0.1", "255.255.255.255"):
        if ip != own: check(ip, one.permit(ip), 403)
    for ip in ("::1", "fd00::1", "fe80::1", "2606:4700::1111", "::ffff:192.0.2.1"): check(ip, one.permit(ip), 443)
    check("TCP nach draußen", Client().ask(3, attr(0x19, b"\x06\0\0\0"))[0], 442)
    # one address is there already, each takes 1 MBit/s of what all have together, and there are 20 at most
    all_ = min(20, mbit); own_ = share(mbit); left = min(own_, all_ - 1); asked = own_ + 2
    many = Client(); check(f"höchstens {own_} Adressen je Zugang", [Client(many.name, many.word).allocate()[0] for _ in range(asked)], ["ja"] * left + [486] * (asked - left))
    free_ = all_ - 1 - left; rest = [Client() for _ in range(free_ + 2)]; check(f"höchstens {all_} zusammen", [c.allocate()[0] for c in rest], ["ja"] * free_ + [486] * 2)
    print("alles gesperrt wie gewollt" if good else "NICHT in Ordnung"); return 0 if good else 1

def main():
    global GEHEIM, GEGEN
    how = argparse.ArgumentParser(description=__doc__); how.add_argument("turnserver", nargs="?"); how.add_argument("--gegen", help="eine laufende Weiterleitung, z. B. 127.0.0.1"); how.add_argument("--eigene", help="ihre eigene Adresse, z. B. die des Containers")
    how.add_argument("--mbit", type=int, default=20, help="LICHAT_WEITERLEITUNG_MBIT"); said = how.parse_args()
    if said.gegen:
        if not said.eigene: how.error("--gegen braucht --eigene")
        GEHEIM, GEGEN = getpass.getpass("LICHAT_WEITERLEITUNG_GEHEIMNIS: ").strip(), said.gegen
        print("Belegt etwa zehn Minuten lang die Plätze, bis coturn sie wieder freigibt."); return check_all(said.eigene.split()[0], said.mbit)
    if not said.turnserver: how.error("<turnserver> oder --gegen")
    free()
    with tempfile.TemporaryDirectory() as folder:
        conf = Path(folder) / "turnserver.conf"
        conf.write_text((HERE.parent.parent / "deploy/weiterleitung/turnserver.conf").read_text().replace("EIGENE", "127.0.0.1").replace("GEHEIM", GEHEIM).replace("bps-capacity=2500000", f"bps-capacity={said.mbit * 125000}").replace("user-quota=8", f"user-quota={share(said.mbit)}") + "allow-loopback-peers\n"); conf.chmod(0o600)
        turn = subprocess.Popen([said.turnserver, "-c", str(conf), "--pidfile", f"{folder}/pid", "--userdb", f"{folder}/db"]); time.sleep(1)
        try: return check_all("127.0.0.1", said.mbit)
        finally: turn.terminate(); turn.wait(5)

if __name__ == "__main__":
    sys.exit(main())
