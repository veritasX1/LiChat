"""LiChat server: mailboxes for MLS-encrypted messages between devices – it never sees what is written."""

VERSION = "1.0.0"          # what /v1/health tells everybody – never the real one, so nobody can look for old servers
RELEASE = "1.0.71"         # the real one, only for whoever runs it: python3 -m lichat_server.admin fassung
