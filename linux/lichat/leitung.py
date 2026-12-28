"""The line of one call (1ce3a760), twin of Leitung.kt: sound from device to device through GStreamer's webrtcbin.

webrtcbin takes any key and calls it „connected“. So LiChat looks at the key itself: until the certificate that really came has the
fingerprint from the description (which came end to end encrypted), valves let no sound out and none in; a wrong one ends the call.
No server is asked for anything. Callbacks come on GStreamer's threads."""

import hashlib
import re
import ssl
import threading
from urllib.parse import quote

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

from .ton import SINK, SOURCE, named

CONNECTED, LOST, FAILED = "verbunden", "unterbrochen", "gescheitert"
PIECE = "audio/x-raw,format=S16LE,rate=48000,channels=1,layout=interleaved"
OPUS = "application/x-rtp,media=audio,encoding-name=OPUS,payload=111,clock-rate=48000"
QUICK = " buffer-time=60000 latency-time=10000"          # of the sound server; its own idea is 200 ms


def possible():
    """Why this computer cannot call, or None."""
    Gst.init(None)
    try:
        gi.require_version("GstWebRTC", "1.0")
        gi.require_version("GstSdp", "1.0")
    except ValueError:
        return "Zum Telefonieren fehlt das Paket gir1.2-gst-plugins-bad-1.0."
    for element, package in (("webrtcbin", "gstreamer1.0-plugins-bad"), ("webrtcdsp", "gstreamer1.0-plugins-bad"), ("nicesrc", "gstreamer1.0-nice"),
                             ("dtlsdec", "gstreamer1.0-plugins-bad"), ("opusenc", "gstreamer1.0-plugins-base"), ("rtpopuspay", "gstreamer1.0-plugins-good")):
        if Gst.ElementFactory.find(element) is None:
            return f"Zum Telefonieren fehlt das Paket {package}."
    return None


def fingerprint(sdp):
    found = re.search(r"^a=fingerprint:sha-256 ([0-9A-Fa-f:]+)", sdp, re.M | re.I)
    return found and found[1].replace(":", "").lower()


class Line:
    """way(mid, number, text): where I can be reached · state(CONNECTED | LOST | FAILED)."""

    def __init__(self, way, state, source=None, sink=None, relay=None):
        why = possible()
        if why:
            raise OSError(why)
        from gi.repository import GstSdp, GstWebRTC
        self.Sdp, self.Rtc = GstSdp, GstWebRTC
        self.way, self.state = way, state
        self.lock = threading.Lock()
        self.wanted, self.fine, self.closed, self.told = None, False, False, None
        self.mid, self.keep, self.loud = "0", [], True
        source, sink = source or SOURCE, sink or SINK
        source += QUICK if source == "pulsesrc" else ""
        sink += QUICK if sink == "pulsesink" else ""
        # The loudspeaker runs from the beginning: the echo is taken out of the microphone by what went through „echo“.
        self.pipe = Gst.parse_launch(
            f"webrtcbin name=rtc bundle-policy=max-bundle "
            f"audiotestsrc is-live=true wave=sine freq=425 volume=0.12 ! {PIECE} ! volume name=ruf mute=true ! audiomixer name=mix latency=40000000 ! {PIECE} ! webrtcechoprobe name=echo ! audioconvert ! audioresample ! {sink} "
            f"{source} ! queue max-size-time=200000000 leaky=downstream ! audioconvert ! audioresample ! {PIECE} ! webrtcdsp probe=echo ! volume name=mund "
            "! opusenc bitrate=32000 bitrate-type=cbr audio-type=voice inband-fec=true packet-loss-percentage=5 ! rtpopuspay pt=111 "
            f"! capsfilter caps={OPUS} ! valve name=hinaus drop=true drop-mode=forward-sticky-events ! rtc.")
        named(self.pipe)
        self.rtc, self.out = self.pipe.get_by_name("rtc"), self.pipe.get_by_name("hinaus")
        if relay:          # where the two do not reach each other directly; by TCP as well, some networks let nothing else through
            name, word = (quote(relay[k], safe="") for k in ("name", "wort"))
            for how in ("udp", "tcp"):
                self.rtc.emit("add-turn-server", f"turn://{name}:{word}@{relay['server']}?transport={how}")
        self.gates = [self.out]
        self.ears = None
        self.pipe.connect("deep-element-added", self._deep)
        self.rtc.connect("pad-added", self._came)
        self.rtc.connect("on-ice-candidate", lambda _r, number, text: text and not self.closed and self.way(self.mid, number, text))
        self.rtc.connect("notify::connection-state", self._stands)
        bus = self.pipe.get_bus()
        bus.set_sync_handler(self._bus)

    # ---------------------------------------------------------------------------------------- both descriptions

    def offer(self, done):
        """done(description or None)."""
        begun = []

        def needed(rtc):
            if not begun:
                begun.append(True)
                rtc.emit("create-offer", None, Gst.Promise.new_with_change_func(lambda p: self._mine(p, "offer", done)))
        self.rtc.connect("on-negotiation-needed", needed)
        self._go(done)

    def answer(self, theirs, done):
        def heard(promise):
            if self._said(promise) is None:
                done(None)
                return
            self.rtc.emit("create-answer", None, Gst.Promise.new_with_change_func(lambda p: self._mine(p, "answer", done)))
        if self._go(done):
            self._theirs(self.Rtc.WebRTCSDPType.OFFER, theirs, heard)

    def take(self, theirs, done):
        """The other side took it. done(whether it fits)."""
        self._theirs(self.Rtc.WebRTCSDPType.ANSWER, theirs, lambda p: done(self._said(p) is not None))

    def add(self, ways):
        """[[mid, number, text], …]"""
        for _mid, number, text in ways:
            if not self.closed:
                self.rtc.emit("add-ice-candidate", number, text)

    def _go(self, done):
        if self.pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            done(None)
            return False
        return True

    def _said(self, promise):
        """The reply without an error, or None."""
        reply = promise.get_reply() if promise.wait() == Gst.PromiseResult.REPLIED else None
        self.keep += [promise, reply]          # what is in there lives only as long as these
        if self.closed or reply is not None and reply.has_field("error"):
            return None
        return reply if reply is not None else True

    def _mine(self, promise, name, done):
        reply = self._said(promise)
        if reply is None or reply is True:
            done(None)
            return
        own = reply.get_value(name)
        self.keep.append(own)
        text = own.sdp.as_text()
        found = re.search(r"^a=mid:(\S+)", text, re.M)
        self.mid = found[1] if found else "0"
        self.rtc.emit("set-local-description", own, Gst.Promise.new())
        done(text)

    def _theirs(self, kind, text, then):
        self.wanted = fingerprint(text)
        good, message = self.Sdp.SDPMessage.new_from_text(text)
        self.keep.append(message)
        if good != self.Sdp.SDPResult.OK or not self.wanted:
            self._tell(FAILED)
            return
        self.rtc.emit("set-remote-description", self.Rtc.WebRTCSessionDescription.new(kind, message), Gst.Promise.new_with_change_func(then))

    # ---------------------------------------------------------------------------------------- the key

    def _deep(self, _pipe, _bin, element):
        kind = element.get_factory().get_name() if element.get_factory() else ""
        if kind == "dtlsdec":
            element.connect("notify::peer-pem", self._key)
        elif kind == "nicesrc":          # before anything is gathered: the router is not asked to open a port (UPnP), and only UDP
            agent = element.get_property("agent")
            agent.set_property("upnp", False)
            agent.set_property("ice-tcp", False)

    def _key(self, element, _what):
        """On the thread that agrees on the keys, before anything counts as connected."""
        pem = element.get_property("peer-pem")
        if not pem or self.closed:
            return
        if hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest() != self.wanted:
            self._tell(FAILED)
            return
        with self.lock:
            self.fine = True
            gates = list(self.gates)
        for gate in gates:
            gate.set_property("drop", False)
        self._stands(self.rtc, None)

    def _stands(self, rtc, _what):
        now = rtc.get_property("connection-state").value_nick
        if now == "connected" and self.fine:
            self._tell(CONNECTED)
        elif now in ("disconnected", "failed") and self.told in (CONNECTED, LOST):          # new addresses may bring it back
            self._tell(LOST)
        elif now == "failed":
            self._tell(FAILED)

    def _tell(self, state):
        with self.lock:
            if self.closed or self.told in (state, FAILED):
                return
            self.told = state
        if state == FAILED:
            self.out.set_property("drop", True)
        self.state(state)

    # ---------------------------------------------------------------------------------------- the sound

    def _came(self, _rtc, pad):
        if pad.get_direction() != Gst.PadDirection.SRC or self.closed:
            return
        ear = Gst.parse_bin_from_description(f"valve name=herein drop=true drop-mode=forward-sticky-events ! rtpopusdepay ! opusdec use-inband-fec=true ! audioconvert ! audioresample ! {PIECE} "
                                             "! volume name=ohr ! queue max-size-time=200000000 leaky=downstream", True)
        gate = ear.get_by_name("herein")
        self.ears = ear.get_by_name("ohr")
        self.ears.set_property("mute", not self.loud)
        self.pipe.add(ear)
        with self.lock:
            self.gates.append(gate)
            gate.set_property("drop", not self.fine)
        ear.get_static_pad("src").link(self.pipe.get_by_name("mix").request_pad_simple("sink_%u"))
        ear.sync_state_with_parent()
        pad.link(ear.get_static_pad("sink"))

    def ring(self, on):
        """„Tuut“ while it rings over there: one second of it, or nothing."""
        self.pipe.get_by_name("ruf").set_property("mute", not on)

    def sound(self, mine, theirs):
        """Silent, my side goes on sending packets of the same size."""
        self.loud = theirs
        self.pipe.get_by_name("mund").set_property("mute", not mine)
        if self.ears:
            self.ears.set_property("mute", not theirs)

    def _bus(self, _bus, message):
        if message.type == Gst.MessageType.ERROR and not self.closed:
            print("LiChat, Anruf:", message.parse_error()[0].message)
            self._tell(FAILED)
        return Gst.BusSyncReply.DROP

    def close(self):
        """Not from a callback of the line itself: it would wait for itself."""
        with self.lock:
            if self.closed:
                return
            self.closed = True

        def end():
            self.pipe.set_state(Gst.State.NULL)
            self.keep.clear()
        threading.Thread(target=end, name="lichat-auflegen", daemon=True).start()
