# LiChat server: Python standard library + gunicorn; cryptography signs what goes to other servers (verbund.py).
FROM python:3.12-slim
RUN pip install --no-cache-dir gunicorn==23.0.0 cryptography==50.0.0 && useradd --uid 1000 --create-home lichat
WORKDIR /app
COPY server/lichat_server /app/lichat_server
COPY server/wsgi.py server/gunicorn.conf.py /app/
# Unpacked with strict rights (umask 077) the files would be unreadable for the user below (Michelle 28.12.).
RUN chmod -R a+rX /app
USER lichat
ENV LICHAT_DATA=/daten
# No access log: paths hold user names and codes (server/gunicorn.conf.py).
# ONE worker: the doorbell (waiting fetches) and the limits live in the process. Many threads: every app keeps one
# waiting fetch open (GET /v1/messages?warten=50).
CMD ["gunicorn", "--workers", "1", "--worker-class", "gthread", "--threads", "128", "--timeout", "90", \
     "--bind", "0.0.0.0:8000", "wsgi:app"]
