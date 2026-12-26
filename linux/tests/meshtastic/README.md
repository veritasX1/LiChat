# Meshtastic-Probe ohne Funkgerät

Zwei Knoten von `meshtasticd -s` (Simulation, geprüft mit 2.7.26) und dazwischen die „Luft“ (`luft.py`), darüber ein Gespräch zweier
LiChat-Konten (`gespraech.py`). Läuft in einem bwrap-Kasten ohne Netz: Quelltext unter `/lichat`, dieser Ordner unter `/p`, das
entpackte Paket `meshtasticd` samt Bibliotheken unter `/m`. Sendezeit und Reichweite sagt die Simulation nicht.
