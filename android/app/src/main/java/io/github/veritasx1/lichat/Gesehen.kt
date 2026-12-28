package io.github.veritasx1.lichat

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle

/**
 * Does [seen] for whatever changes in [keys], but only while LiChat is on the screen and not locked; what changed meanwhile follows
 * on coming back. A plain LaunchedEffect runs in the background as well: what came with the conversation left open counted as read
 * although nobody had seen it (28.12.).
 */
@Composable
internal fun WhileLookedAt(vararg keys: Any?, seen: suspend () -> Unit) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val now by rememberUpdatedState(seen)
    LaunchedEffect(lifecycle, *keys) { lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { if (!AppLock.locked.value) now() } }
}
