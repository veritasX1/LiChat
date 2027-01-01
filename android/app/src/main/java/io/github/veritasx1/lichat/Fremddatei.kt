package io.github.veritasx1.lichat

import android.content.Context
import android.net.Uri
import io.github.veritasx1.lichat.core.FILE_GONE
import io.github.veritasx1.lichat.core.FILE_TROUBLE
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NO_RIGHTS
import io.github.veritasx1.lichat.core.saidOf
import java.io.InputStream

/** The one way to what another app holds (e723d841): when it does not open, the words say why and what helps. FremddateiTest looks that nobody else opens it. */
fun Context.opened(uri: Uri): InputStream = try { contentResolver.openInputStream(uri) ?: throw LiChatException(FILE_GONE) }
    catch (e: SecurityException) { throw LiChatException(NO_RIGHTS) }
    catch (e: IllegalArgumentException) { throw LiChatException(FILE_GONE) }          // so says the phone's own provider of what was deleted
    catch (e: IllegalStateException) { throw LiChatException(FILE_TROUBLE) }

fun Context.bytesOf(uri: Uri): ByteArray = opened(uri).use { it.readBytes() }

/** Why [uri] is not to be read. Not on the main thread. */
fun Context.whyUnread(uri: Uri): String = try { opened(uri).use { it.read() }; FILE_TROUBLE } catch (e: Exception) { saidOf(e) }
