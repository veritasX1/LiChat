package io.github.veritasx1.lichat

import android.content.Context
import android.graphics.SurfaceTexture
import android.view.TextureView
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.webrtc.EglBase
import org.webrtc.EglRenderer
import org.webrtc.GlRectDrawer
import org.webrtc.VideoFrame
import org.webrtc.VideoSink
import java.util.concurrent.CopyOnWriteArraySet

/** One of the two pictures of a video call (1ce3a760): what comes in goes to whatever shows it at the moment. */
class Bild : VideoSink {
    companion object {
        /** One for all: the camera, the decoder and the screen share what lies on the graphics chip. Only made for the first call. */
        val egl: EglBase by lazy { EglBase.create() }
        private val main = android.os.Handler(android.os.Looper.getMainLooper())
    }

    /** Width and height as seen; null: no picture. */
    var shape by mutableStateOf<Pair<Int, Int>?>(null)
        private set
    private var last: Pair<Int, Int>? = null
    private val shown = CopyOnWriteArraySet<VideoSink>()

    override fun onFrame(frame: VideoFrame) {
        val now = frame.rotatedWidth to frame.rotatedHeight
        if (now != last) { last = now; main.post { shape = last } }
        for (one in shown) one.onFrame(frame)
    }
    fun clear() { last = null; main.post { shape = last } }
    internal fun add(sink: VideoSink) { shown += sink }
    internal fun remove(sink: VideoSink) { shown -= sink }
}

/** Shows [from], cut to the shape of the view. */
class Bildflaeche(context: Context, private val from: Bild) : TextureView(context), TextureView.SurfaceTextureListener, VideoSink {
    private var drawer: EglRenderer? = null

    init { surfaceTextureListener = this; isOpaque = false }

    override fun onFrame(frame: VideoFrame) { drawer?.onFrame(frame) }
    override fun onSurfaceTextureAvailable(surface: SurfaceTexture, w: Int, h: Int) {
        drawer = EglRenderer("LiChat-Bild").apply { init(Bild.egl.eglBaseContext, EglBase.CONFIG_PLAIN, GlRectDrawer()); createEglSurface(surface); setLayoutAspectRatio(w.toFloat() / maxOf(1, h)) }
        from.add(this)
    }
    override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, w: Int, h: Int) { drawer?.setLayoutAspectRatio(w.toFloat() / maxOf(1, h)) }
    override fun onSurfaceTextureUpdated(surface: SurfaceTexture) {}
    override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
        from.remove(this)
        val old = drawer ?: return true; drawer = null
        old.releaseEglSurface { surface.release() }; old.release()
        return false          // released above, once nobody draws on it any more
    }
}
