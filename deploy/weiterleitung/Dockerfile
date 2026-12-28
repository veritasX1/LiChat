# Weiterleitung für Anrufe (docs/SERVER.md): nur coturn, sonst nichts. Baut mit dem Ordner deploy/weiterleitung.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends coturn && rm -rf /var/lib/apt/lists/* && useradd --uid 1000 --no-create-home weiter
COPY turnserver.conf start.sh /weiter/
RUN chmod -R a+rX /weiter && chmod 755 /weiter/start.sh
USER weiter
CMD ["/weiter/start.sh"]
