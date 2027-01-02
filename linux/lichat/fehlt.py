"""What is missing on this computer, said the same everywhere, and the command that puts it right (for the window's offer)."""

FFMPEG = "Dafür fehlt auf diesem Rechner das Programm „ffmpeg“."
RADIO = "LiChat darf das Funkgerät am USB-Anschluss nicht benutzen."
_COPY = "Kopiere diesen Befehl, füge ihn im Programm „Terminal“ ein und drücke die Eingabetaste. "

# what was said → heading, what to do, command
HELP = {FFMPEG: ("Ein Programm fehlt noch", _COPY + "Danach versuch es noch einmal.", "sudo apt install ffmpeg"),
        RADIO: ("Das Funkgerät braucht eine Erlaubnis", _COPY + "Melde dich danach am Rechner ab und wieder an.", 'sudo usermod -aG dialout "$USER"')}
