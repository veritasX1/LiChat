#!/usr/bin/env python3
"""lichat-server with real containers, but without an internet address (b752e926): sudo python3 tools/server-einfach-probe.py <empty folder> <command …>

  sudo python3 tools/server-einfach-probe.py /srv/lichat-probe einrichten       address: probe.example.org
  … status · sichern · zurueckspielen · anrufe an|aus · einladen · aktualisieren (--zurueck)
  … neue-fassung        a next version to update to, from the same files
  … neue-fassung-kaputt server|weiterleitung|caddy        one in which this part does not start
  … bausteine-kaputt server|weiterleitung|caddy           as alte-bausteine, and what „aktualisieren“ builds for the same version does not start
  … alte-bausteine      older ones under the server, Caddy and the relay: the next „aktualisieren“ has to renew all three
  … aufraeumen          containers, networks, images named lichat-… and the folder

Everything goes through lichat-server as it is. Only what needs the internet or touches the computer is another here:
– the source is this checkout, committed, with made-up versions from v9.0.0 on
– containers are published at 127.0.0.1 only, Caddy listens there only and makes its certificate itself
– no systemd, no command in /usr/local, nothing to install: the log and those files lie in <folder>/rechner
The name leads to 127.0.0.1 inside this program alone; /etc/hosts stays as it is."""

import importlib.machinery
import importlib.util
import re
import shutil
import socket
import ssl
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "probe.example.org"
MARK = "probe-von-lichat"
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("lichat_server_cli", str(ROOT / "lichat-server"))
cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("lichat_server_cli", loader))
sys.modules["lichat_server_cli"] = cli
loader.exec_module(cli)


def git(folder, *words):
    return subprocess.run(("git", "-c", f"safe.directory={folder}", "-c", "user.name=Probe", "-c", "user.email=probe@example.org", "-C", str(folder), *words),
                          check=True, stdout=subprocess.PIPE).stdout.decode()


def source(place):
    """A repository of its own with what is committed here, and its Caddyfile for a computer without an address."""
    place.mkdir(parents=True)
    packed = subprocess.run(("git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), "archive", "HEAD", "lichat-server", "deploy", "server"), check=True, stdout=subprocess.PIPE).stdout
    subprocess.run(("tar", "-x", "-C", str(place)), input=packed, check=True)
    file = place / "deploy/einfach/Caddyfile"
    text = re.sub(r"\n\tacme_ca [^\n]*", "\n\tlocal_certs\n\tskip_install_trust\n\tdefault_bind 127.0.0.1", file.read_text())
    assert "default_bind 127.0.0.1" in text
    file.write_text(text)
    git(place, "init", "-q")
    commit(place, "v9.0.0")


def commit(place, tag):
    (place / "deploy/einfach/probe").write_text(tag + "\n")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", tag)
    git(place, "tag", tag)


def spoil(place, part):
    """Built and checked it is fine, only running it fails."""
    if part == "server":
        file, change = "server/wsgi.py", lambda text: "raise SystemExit('Probe: kaputt')\n" + text
    elif part == "weiterleitung":
        file, change = "deploy/weiterleitung/start.sh", lambda text: "#!/bin/sh\nexit 1\n"
    elif part == "caddy":                      # the port the server has already
        file, change = "deploy/einfach/Caddyfile", lambda text: text + "\nhttp://127.0.0.1:8440 {\n\trespond 404\n}\n"
    else:
        raise SystemExit("Was? server, weiterleitung oder caddy")
    (place / file).write_text(change((place / file).read_text()))


def spoil_same(place, copy, tag, part):
    """The version that is running, now with a fault in its source."""
    git(place, "checkout", "-q", "--detach", tag)
    spoil(place, part)
    git(place, "commit", "-q", "-a", "-m", f"{tag} kaputt")
    git(place, "tag", "-f", tag)
    git(place, "checkout", "-q", "-")
    git(copy, "fetch", "-q", "-f", "--tags", "origin")


class Here(cli.Computer):
    def run(self, *command, **how):
        if command[0] in ("systemctl", "apt-get"):
            print(f"    [Probe: {' '.join(command[:3])} ausgelassen]")
            return command[0] == "systemctl", b""
        if command[0] == "docker":
            command = [re.sub(r"^(\d+:\d+/(udp|tcp))$", r"127.0.0.1:\1", word) for word in command]
            for before, word in zip(command, command[1:]):
                if before == "-p" and not word.startswith("127.0.0.1:"):
                    raise SystemExit(f"Probe abgebrochen: {word} wäre von außen erreichbar")
        return super().run(*command, **how)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    folder, words = Path(argv[0]).resolve(), argv[1:]
    begin = words == ["einrichten"] and not folder.exists()
    if begin:
        for name in (cli.SERVER, cli.HTTPS, cli.RELAY):
            if subprocess.run(("docker", "container", "inspect", name), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                raise SystemExit(f"Es gibt schon einen Container {name}. Die Probe ändert nichts daran.")
        folder.mkdir(mode=0o755)
        (folder / MARK).touch()
        source(folder / "github")
    if not (folder / MARK).exists():
        raise SystemExit(f"{folder} hat diese Probe nicht angelegt.")
    if words[0] in ("neue-fassung", "neue-fassung-kaputt"):
        last = max(map(cli.number, git(folder / "github", "tag", "-l").split()))
        broken = words[0].endswith("kaputt")
        if broken:
            spoil(folder / "github", " ".join(words[1:]))
        commit(folder / "github", f"v9.0.{last[2] + 1}")
        if broken:
            git(folder / "github", "revert", "--no-commit", "HEAD")           # the one after it is fine again
        print(f"Jetzt gibt es 9.0.{last[2] + 1}" + (f", darin startet {words[1]} nicht." if broken else "."))
        return 0
    if words == ["aufraeumen"]:
        for name in (cli.SERVER, cli.HTTPS, cli.RELAY):
            subprocess.run(("docker", "rm", "-f", name))
        subprocess.run(("docker", "network", "rm", "lichat", cli.RELAY))
        listed = subprocess.run(("docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"), stdout=subprocess.PIPE).stdout.decode().split()
        for image in listed:
            if re.fullmatch(rf"({cli.SERVER}|{cli.RELAY}):9\.0\.\d+", image):
                subprocess.run(("docker", "image", "rm", image))
        shutil.rmtree(folder)
        print(f"Geholt und noch da: {cli.CADDY}, caddy:2.9-alpine, python und debian. Weg damit: docker image rm …")
        return 0

    look = socket.getaddrinfo
    cli.socket.getaddrinfo = lambda name, *a, **k: look("127.0.0.1" if name == NAME else name, *a, **k)
    own = folder / "server/https/caddy/pki/authorities/local/root.crt"
    trusted = ssl.create_default_context
    cli.ssl.create_default_context = lambda *a, **k: trusted(cafile=str(own)) if own.exists() else trusted()
    checks = cli.check_name
    cli.check_name = lambda name, found: checks(name, ["8.8.8.8"] if name == NAME else found)
    cli.REPO = str(folder / "github")
    computer = Here(folder / "rechner")
    runtime = cli.Runtime(folder / "server", computer)
    if words[0] in ("alte-bausteine", "bausteine-kaputt"):
        if words[0] == "bausteine-kaputt":
            spoil_same(folder / "github", folder / "server/quelle", f"v{runtime.settings['LICHAT_FASSUNG']}", " ".join(words[1:]))
        version = runtime.settings["LICHAT_FASSUNG"]
        def older(image, line):
            assert runtime.docker("build", "-q", "-t", image, "-", stdin=f"FROM {image}\n{line}\n".encode())[0], image
        older(runtime.image(version), "LABEL lichat.basis=alt")
        assert runtime.create(version) and runtime.answers()
        assert runtime.docker("pull", "-q", "caddy:2.9-alpine")[0] and runtime.create_https("caddy:2.9-alpine")
        if runtime.relays:
            older(f"{cli.RELAY}:{version}", "USER root\nRUN echo '# alt' >> /weiter/start.sh\nUSER weiter")
            assert runtime.create_relay(f"{cli.RELAY}:{version}", runtime.settings["LICHAT_WEITERLEITUNG_GEHEIMNIS"])
        print("Untergeschoben. Jetzt: aktualisieren")
        return 0
    return cli.main(words, folder / "server", runtime, None, computer)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
