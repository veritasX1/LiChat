package io.github.veritasx1.lichat

import android.content.Context
import android.media.AudioAttributes
import io.github.veritasx1.lichat.core.CallRelay
import io.github.veritasx1.lichat.core.CallWay
import org.webrtc.DataChannel
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.audio.JavaAudioDeviceModule

/** The line of one call (1ce3a760): sound from device to device. Everything is told back on some thread of its own. */
interface Leitung {
    enum class State { Connected, Lost, Failed }

    /** My description to call with; null: it did not work. */
    fun offer(done: (String?) -> Unit)
    /** … and to take [theirs] with. */
    fun answer(theirs: String, done: (String?) -> Unit)
    /** The other side took it. */
    fun take(theirs: String, done: (Boolean) -> Unit)
    fun add(ways: List<CallWay>)
    /** [mine]: my microphone, [theirs]: what comes from there. */
    fun sound(mine: Boolean, theirs: Boolean)
    fun close()
}

/** WebRTC (io.github.webrtc-sdk, Google's libwebrtc). It encrypts by itself (DTLS-SRTP) and refuses any key but the one whose fingerprint
 *  stands in the description – that came end to end encrypted, so nobody in between can put in one of theirs. No server is asked for
 *  anything but [relay], the caller's own server, and only it helps where the two do not reach each other directly. */
class WebRtc(context: Context, relay: CallRelay?, private val way: (CallWay) -> Unit, private val state: (Leitung.State) -> Unit) : Leitung {
    companion object {
        @Volatile private var ready = false
        private fun prepare(context: Context) = synchronized(this) {
            if (!ready) PeerConnectionFactory.initialize(PeerConnectionFactory.InitializationOptions.builder(context.applicationContext).createInitializationOptions())
            ready = true
        }

        /** Opus with a steady rate: packets that grow and shrink would tell something about what is said. */
        fun steady(sdp: String): String {
            val number = Regex("^a=rtpmap:(\\d+) opus/48000", setOf(RegexOption.MULTILINE, RegexOption.IGNORE_CASE)).find(sdp)?.groupValues?.get(1) ?: return sdp
            return sdp.replace(Regex("^a=fmtp:$number .*$", RegexOption.MULTILINE), "a=fmtp:$number minptime=20;useinbandfec=1;cbr=1;usedtx=0;maxaveragebitrate=32000")
        }
    }

    private val module: JavaAudioDeviceModule
    private val factory: PeerConnectionFactory
    private val source: org.webrtc.AudioSource
    private val track: org.webrtc.AudioTrack
    private val line: PeerConnection
    @Volatile private var closed = false

    init {
        prepare(context)
        module = JavaAudioDeviceModule.builder(context.applicationContext)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .createAudioDeviceModule()
        factory = PeerConnectionFactory.builder().setAudioDeviceModule(module).createPeerConnectionFactory()
        val setup = PeerConnection.RTCConfiguration(listOfNotNull(relay?.let { PeerConnection.IceServer.builder(listOf("udp", "tcp").map { how -> "turn:${it.server}?transport=$how" }).setUsername(it.name).setPassword(it.word).createIceServer() })).apply {
            sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
            bundlePolicy = PeerConnection.BundlePolicy.MAXBUNDLE
            rtcpMuxPolicy = PeerConnection.RtcpMuxPolicy.REQUIRE
            tcpCandidatePolicy = PeerConnection.TcpCandidatePolicy.DISABLED
            continualGatheringPolicy = PeerConnection.ContinualGatheringPolicy.GATHER_CONTINUALLY          // another network in the middle of it
        }
        line = factory.createPeerConnection(setup, object : PeerConnection.Observer {
            override fun onIceCandidate(c: IceCandidate) { if (!closed) way(CallWay(c.sdpMid.orEmpty(), c.sdpMLineIndex, c.sdp)) }
            override fun onConnectionChange(now: PeerConnection.PeerConnectionState) {
                if (!closed) when (now) {
                    PeerConnection.PeerConnectionState.CONNECTED -> state(Leitung.State.Connected)
                    PeerConnection.PeerConnectionState.DISCONNECTED -> state(Leitung.State.Lost)
                    PeerConnection.PeerConnectionState.FAILED -> state(Leitung.State.Failed)
                    else -> Unit
                }
            }
            override fun onSignalingChange(p0: PeerConnection.SignalingState?) {}
            override fun onIceConnectionChange(p0: PeerConnection.IceConnectionState?) {}
            override fun onIceConnectionReceivingChange(p0: Boolean) {}
            override fun onIceGatheringChange(p0: PeerConnection.IceGatheringState?) {}
            override fun onIceCandidatesRemoved(p0: Array<out IceCandidate>?) {}
            override fun onAddStream(p0: MediaStream?) {}
            override fun onRemoveStream(p0: MediaStream?) {}
            override fun onDataChannel(p0: DataChannel?) {}
            override fun onRenegotiationNeeded() {}
        }) ?: error("keine Leitung")
        source = factory.createAudioSource(MediaConstraints())
        track = factory.createAudioTrack("ton", source)
        line.addTrack(track, listOf("anruf"))
    }

    private fun only(kind: String) = MediaConstraints().apply { if (kind == "offer") mandatory.add(MediaConstraints.KeyValuePair("OfferToReceiveVideo", "false")) }

    private open inner class Step(val failed: () -> Unit) : SdpObserver {
        override fun onCreateSuccess(d: SessionDescription) {}
        override fun onSetSuccess() {}
        override fun onCreateFailure(why: String?) { if (!closed) { android.util.Log.w("LiChat", "Anruf: $why"); failed() } }
        override fun onSetFailure(why: String?) = onCreateFailure(why)
    }

    private fun mine(done: (String?) -> Unit) = object : Step({ done(null) }) {
        override fun onCreateSuccess(d: SessionDescription) {
            val own = SessionDescription(d.type, steady(d.description))
            if (!closed) line.setLocalDescription(object : Step({ done(null) }) { override fun onSetSuccess() { done(own.description) } }, own)
        }
    }

    override fun offer(done: (String?) -> Unit) = line.createOffer(mine(done), only("offer"))
    override fun answer(theirs: String, done: (String?) -> Unit) = line.setRemoteDescription(object : Step({ done(null) }) {
        override fun onSetSuccess() { if (!closed) line.createAnswer(mine(done), only("answer")) }
    }, SessionDescription(SessionDescription.Type.OFFER, theirs))
    override fun take(theirs: String, done: (Boolean) -> Unit) = line.setRemoteDescription(object : Step({ done(false) }) { override fun onSetSuccess() = done(true) }, SessionDescription(SessionDescription.Type.ANSWER, theirs))
    override fun add(ways: List<CallWay>) { if (!closed) for (w in ways) line.addIceCandidate(IceCandidate(w.mid, w.line, w.text)) }
    override fun sound(mine: Boolean, theirs: Boolean) {
        if (closed) return
        track.setEnabled(mine); module.setSpeakerMute(!theirs)          // silent, but packets of the same size go on (setMicrophoneMute would stop them)
    }
    override fun close() {
        if (closed) return
        closed = true
        // never from a callback of the line itself: it would wait for itself
        Thread({ runCatching { line.dispose(); source.dispose(); factory.dispose(); module.release() } }, "LiChat-Auflegen").start()
    }
}
