"""The line of one call (1ce3a760), twin of Leitung.kt: sound and pictures from device to device through GStreamer's webrtcbin.

webrtcbin takes any key and calls it „connected“. So LiChat looks at the key itself: until the certificate that really came has the
fingerprint from the description (which came end to end encrypted), valves let no sound out and none in; a wrong one ends the call.
No server is asked for anything. Callbacks come on GStreamer's threads.

The line for pictures is agreed on in every call and stays empty until somebody switches a camera on: no second round of descriptions."""

import atexit
import hashlib
import re
import ssl
import threading
import time
from urllib.parse import quote

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

from . import anrufbild  # noqa: E402
from .ton import SINK, SOURCE, named

CONNECTED, LOST, FAILED = "verbunden", "unterbrochen", "gescheitert"
PIECE = "audio/x-raw,format=S16LE,rate=48000,channels=1,layout=interleaved"
OPUS = "application/x-rtp,media=audio,encoding-name=OPUS,payload=111,clock-rate=48000"
VP8 = ("application/x-rtp,media=video,encoding-name=VP8,payload=96,clock-rate=90000,rtcp-fb-nack=true,rtcp-fb-nack-pli=true,rtcp-fb-ccm-fir=true,"
       "rtcp-fb-transport-cc=true,extmap-3=(string)http://www.ietf.org/id/draft-holmer-rmcat-transport-wide-cc-extensions-01")
SIZES = ((0, 320, 15), (250_000, 480, 24), (500_000, 640, 30), (1_300_000, 960, 30), (2_000_000, 1280, 30))          # from which bit rate on: how wide, how often
QUEUE = 100 * Gst.MSECOND          # that much later than before the packets arrive: they wait somewhere
LEAST, FIRST, MOST = 120_000, 700_000, 2_500_000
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


def possible_pictures():
    """Whether this computer can show and send pictures."""
    Gst.init(None)
    return all(Gst.ElementFactory.find(e) for e in ("vp8enc", "vp8dec", "rtpvp8pay", "rtpvp8depay", "appsink"))


def size_for(rate):
    """→ (width, pictures per second)"""
    return [(wide, often) for least, wide, often in SIZES if rate >= least][-1]


def rate_after(rate, lost, slower):
    """What to send from now on: [lost] – share of the packets, [slower] – they queue up somewhere on the way."""
    if lost > 0.1 or slower:
        rate *= 0.7 if lost <= 0.3 else 0.5
    elif lost < 0.02:
        rate *= 1.12
    return int(min(MOST, max(LEAST, rate)))


def fingerprint(sdp):
    found = re.search(r"^a=fingerprint:sha-256 ([0-9A-Fa-f:]+)", sdp, re.M | re.I)
    return found and found[1].replace(":", "").lower()


_running = set()                 # the lines whose threads still go


def end_all(seconds=4):
    """Python ends: nothing of GStreamer may call into it any more, or it crashes (6bb0fb6e: a picture of the camera came in between)."""
    ends = [line.close() for line in list(_running)]
    until = time.monotonic() + seconds
    for end in ends:
        end.join(max(0, until - time.monotonic()))


atexit.register(end_all)


class Line:
    """way(mid, number, text): where I can be reached · state(CONNECTED | LOST | FAILED) · pictures: (mine, theirs), each with sample()
    and clear(); None: a line for sound only · light(on): my camera gives pictures, or it failed and the call goes on."""

    def __init__(self, way, state, source=None, sink=None, relay=None, pictures=None, light=lambda _on: None):
        why = possible()
        if why:
            raise OSError(why)
        from gi.repository import GstSdp, GstWebRTC
        self.Sdp, self.Rtc = GstSdp, GstWebRTC
        self.way, self.state = way, state
        self.lock = threading.Lock()
        self.wanted, self.fine, self.closed, self.told = None, False, False, None
        self.mids, self.keep, self.loud = ["0"], [], True
        self.pictures, self.light, self.camera_on, self.rate = pictures, light, None, FIRST
        self.told_lost, self.queue, self.reports = 0.0, 0, 0          # since the last measure()
        source, sink = source or SOURCE, sink or SINK
        source += QUICK if source == "pulsesrc" else ""
        sink += QUICK if sink == "pulsesink" else ""
        # The loudspeaker runs from the beginning: the echo is taken out of the microphone by what went through „echo“.
        self.pipe = Gst.parse_launch(
            f"webrtcbin name=rtc bundle-policy=max-bundle "
            f"audiotestsrc is-live=true wave=sine freq=425 volume=0.12 ! {PIECE} ! volume name=ruf mute=true ! audiomixer name=mix latency=40000000 ! {PIECE} ! webrtcechoprobe name=echo ! audioconvert ! audioresample ! {sink} "
            f"{source} ! queue max-size-time=200000000 leaky=downstream ! audioconvert ! audioresample ! {PIECE} ! webrtcdsp probe=echo ! volume name=mund "
            "! opusenc bitrate=32000 bitrate-type=cbr audio-type=voice inband-fec=true packet-loss-percentage=5 ! rtpopuspay pt=111 "
            f"! capsfilter caps={OPUS} ! valve name=hinaus drop=true drop-mode=forward-sticky-events ! rtc.sink_0 "
            + (f"rtpvp8pay name=bild pt=96 picture-id-mode=15-bit ! capsfilter caps=\"{VP8}\" ! valve name=bilder drop=true drop-mode=forward-sticky-events ! rtc.sink_1" if pictures else ""))
        named(self.pipe)
        self.rtc, self.out = self.pipe.get_by_name("rtc"), self.pipe.get_by_name("hinaus")
        # The sound never waits for the pictures. They are shown as they come; held back to match late ones, up to three seconds, it did not fit into
        # the queue before the loudspeaker any more, and most of it was lost, even long after a busy moment. 0 would mean „without a limit“.
        self.rtc.get_by_name("rtpbin").set_property("max-ts-offset", 1)
        if relay:          # where the two do not reach each other directly; by TCP as well, some networks let nothing else through
            name, word = (quote(relay[k], safe="") for k in ("name", "wort"))
            for how in ("udp", "tcp"):
                self.rtc.emit("add-turn-server", f"turn://{name}:{word}@{relay['server']}?transport={how}")
        self.gates = [self.out]          # the pictures have one of their own: open only while the camera runs
        self.ears = None
        self.pipe.connect("deep-element-added", self._deep)
        self.rtc.connect("pad-added", self._came)
        self.rtc.connect("on-ice-candidate", lambda _r, number, text: text and not self.closed and self.way(self.mids[min(number, len(self.mids) - 1)], number, text))
        self.rtc.connect("notify::connection-state", self._stands)
        bus = self.pipe.get_bus()
        bus.set_sync_handler(self._bus)
        self.end = None
        _running.add(self)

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
        if self.pictures and self.pipe.set_state(Gst.State.PAUSED) != Gst.StateChangeReturn.FAILURE:
            pad = self.pipe.get_by_name("bild").get_static_pad("sink")          # webrtcbin describes only what it knows the kind of
            segment = Gst.Segment()
            segment.init(Gst.Format.TIME)
            for event in (Gst.Event.new_stream_start("bild"), Gst.Event.new_caps(Gst.Caps.from_string("video/x-vp8,profile=(string)0,width=640,height=360,framerate=30/1")), Gst.Event.new_segment(segment)):
                pad.send_event(event)
            self.pipe.get_by_name("rtc").get_static_pad("sink_1").get_property("transceiver").set_property("do-nack", True)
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
        self.mids = re.findall(r"^a=mid:(\S+)", text, re.M) or ["0"]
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
        elif kind == "rtpsession" and self.pictures:
            element.connect("notify::twcc-stats", self._reported)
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
        self._picture_gate()
        self._latency()
        self._stands(self.rtc, None)

    def _stands(self, rtc, _what):
        now = rtc.get_property("connection-state").value_nick
        if now == "connected" and self.fine:
            self._latency()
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
            self._picture_gate(shut=True)
        self.state(state)

    # ---------------------------------------------------------------------------------------- the sound

    def _came(self, _rtc, pad):
        if pad.get_direction() != Gst.PadDirection.SRC or self.closed:
            return
        if pad.get_current_caps() and pad.get_current_caps().get_structure(0).get_string("media") == "video":
            self._eye(pad)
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

    # ---------------------------------------------------------------------------------------- the pictures

    def _eye(self, pad):
        if not self.pictures:
            eye = Gst.parse_bin_from_description("valve name=herein drop=true ! fakesink sync=false async=false", True)
        else:
            eye = Gst.parse_bin_from_description("valve name=herein drop=true drop-mode=forward-sticky-events ! rtpvp8depay request-keyframe=true wait-for-keyframe=true ! vp8dec "
                                                 "! queue leaky=downstream max-size-buffers=2 ! videoconvert ! video/x-raw,format=RGBA ! appsink name=sicht sync=false async=false max-buffers=1 drop=true emit-signals=true", True)
            eye.get_by_name("sicht").connect("new-sample", self._seen, self.pictures[1])
        gate = eye.get_by_name("herein")
        self.pipe.add(eye)
        with self.lock:
            self.gates.append(gate)
            gate.set_property("drop", not self.fine)
        eye.sync_state_with_parent()
        pad.link(eye.get_static_pad("sink"))

    def _seen(self, sink, where):
        sample = sink.emit("pull-sample")
        if sample and not self.closed:
            where.sample(sample)
        return Gst.FlowReturn.OK

    def _mirror(self, sink, seen):
        flow = self._seen(sink, self.pictures[0])
        if not seen:
            seen.append(True)
            self.light(True)
        return flow

    def _picture_gate(self, shut=False):
        gate = self.pipe.get_by_name("bilder")
        if gate:
            gate.set_property("drop", shut or not self.fine or self.camera_on is None)

    def camera(self, on, which=None):
        """→ whether it is as wanted. Not from a callback of the line itself. Off means off: the device is let go."""
        if not self.pictures or self.closed:
            return not on
        old, self.camera_on = self.camera_on, None
        if old:
            self._picture_gate()
            old.set_locked_state(True)
            old.set_state(Gst.State.NULL)
            old.get_static_pad("src").unlink(self.pipe.get_by_name("bild").get_static_pad("sink"))
            self.pipe.remove(old)
            self.pictures[0].clear()
        if not on:
            return True
        wide, often = size_for(self.rate)
        new = Gst.parse_bin_from_description(
            f"{anrufbild.source(which)} ! videoconvert ! videorate name=oft drop-only=true max-rate={often} ! videoscale ! capsfilter name=gross caps=video/x-raw,format=I420,width={wide},pixel-aspect-ratio=1/1 ! tee name=t "
            f"t. ! queue leaky=downstream max-size-buffers=1 ! vp8enc deadline=1 cpu-used=8 threads=2 end-usage=cbr lag-in-frames=0 keyframe-max-dist=300 target-bitrate={self.rate} name=dichte ! identity name=aus "
            "t. ! queue leaky=downstream max-size-buffers=1 ! videoconvert ! video/x-raw,format=RGBA ! appsink name=ich sync=false async=false max-buffers=1 drop=true emit-signals=true", False)
        new.set_name("kamera")
        new.add_pad(Gst.GhostPad.new("src", new.get_by_name("aus").get_static_pad("src")))
        # a camera that fails says „that was all“, and after that the line would take no other
        new.get_static_pad("src").add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM, lambda _pad, info: Gst.PadProbeReturn.DROP if info.get_event().type == Gst.EventType.EOS else Gst.PadProbeReturn.OK)
        new.get_by_name("ich").connect("new-sample", self._mirror, [])
        self.pipe.add(new)
        new.get_static_pad("src").link(self.pipe.get_by_name("bild").get_static_pad("sink"))
        self.camera_on = new
        self._picture_gate()
        if new.sync_state_with_parent() and new.get_state(3 * Gst.SECOND)[0] != Gst.StateChangeReturn.FAILURE:
            return True
        self.camera(False)
        return False

    def _reported(self, session, _what):
        """Several times a second the other side says which packets came and when."""
        said = session.get_property("twcc-stats")
        if said:
            self.told_lost += said.get_value("packet-loss-pct") / 100
            self.queue += said.get_value("avg-delta-of-delta") * said.get_value("packets-recv")
            self.reports += 1

    def measure(self):
        """Every other second while the camera runs: smaller pictures where the way is narrow."""
        lost, queue, reports = self.told_lost, self.queue, self.reports
        self.told_lost, self.queue, self.reports = 0.0, 0, 0
        if self.camera_on and not self.closed and reports:
            self._way_is(lost / reports, queue > QUEUE)

    def _way_is(self, lost, slower):
        rate, cam = rate_after(self.rate, lost, slower), self.camera_on
        if rate == self.rate or not cam:
            return
        before, self.rate = size_for(self.rate), rate
        cam.get_by_name("dichte").set_property("target-bitrate", rate)
        wide, often = size_for(rate)
        if (wide, often) != before:
            cam.get_by_name("oft").set_property("max-rate", often)
            cam.get_by_name("gross").set_property("caps", Gst.Caps.from_string(f"video/x-raw,format=I420,width={wide},pixel-aspect-ratio=1/1"))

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
            if message.src and "/GstBin:kamera/" in message.src.get_path_string():          # its last words may come when it is already gone
                if self.camera_on:
                    self.light(False)
                return Gst.BusSyncReply.DROP
            self._tell(FAILED)
        elif message.type == Gst.MessageType.LATENCY and not self.closed:          # without it nothing is told back, and nobody can ask for a whole picture
            self._latency()
        return Gst.BusSyncReply.DROP

    def _latency(self):
        self.pipe.call_async(lambda pipe: None if self.closed else pipe.recalculate_latency())

    def close(self):
        """Not from a callback of the line itself: it would wait for itself. → the thread that lets go of everything"""
        def end():
            self.pipe.set_state(Gst.State.NULL)
            for one in self.pictures or ():
                one.clear()
            self.keep.clear()
            _running.discard(self)
        with self.lock:
            if not self.closed:
                self.closed, self.end = True, threading.Thread(target=end, name="lichat-auflegen", daemon=True)
                self.end.start()
            return self.end
