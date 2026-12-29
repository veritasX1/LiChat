"""For window tests: what others see (930e680d) was said before, and never the real name and address of this computer, not even in a picture.
test_gui_sehen.py looks at the questions themselves."""
from lichat import app, hinweise_view

NAME, ADDRESS = "Erikas Testrechner", "02:00:00:00:00:01"


def no_real_name():
    hinweise_view.bluetooth_here = lambda then, bus=None: then(NAME, ADDRESS)


def said_before():
    no_real_name()
    app.DEFAULTS.update(anrufe="direkt", updates_gefragt=True, sichtbar={"bluetooth": f"an:{NAME}|{ADDRESS}", "rundruf_bluetooth": f"an:{NAME}|{ADDRESS}", "meshtastic": "an:", "rundruf_meshtastic": "an:"})
