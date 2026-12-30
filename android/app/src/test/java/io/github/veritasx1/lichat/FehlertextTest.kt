package io.github.veritasx1.lichat

import android.system.ErrnoException
import android.system.OsConstants
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.ShutScreen
import java.io.FileNotFoundException
import java.io.IOException
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** 5c5a0aab: every error has a cause and a way on, never the system's own words. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-420dpi")
class FehlertextTest {
    @get:Rule val compose = createComposeRule()

    private fun system(number: Int, asMissing: Boolean = false): IOException {
        val cause = ErrnoException("open", number)
        return if (asMissing) FileNotFoundException("/data/geheim.txt: open failed").apply { initCause(cause) } else IOException("write failed", cause)
    }

    @Test fun fullIsNotUnreadable() {
        assertEquals(NO_SPACE, saidOf(system(OsConstants.ENOSPC)))
        assertEquals(NO_RIGHTS, saidOf(system(OsConstants.EACCES, asMissing = true)))
        assertEquals(FILE_GONE, saidOf(system(OsConstants.ENOENT, asMissing = true)))
        assertEquals(FILE_GONE, saidOf(FileNotFoundException("content://weg")))
        assertEquals(FILE_TROUBLE, saidOf(IOException("Stream closed")))
    }

    @Test fun theNetIsNoFile() {
        assertEquals(NO_HOST, saidOf(java.net.UnknownHostException("chat.example")))
        assertEquals(NO_TLS, saidOf(javax.net.ssl.SSLHandshakeException("x")))
        assertEquals(NO_WAY, saidOf(java.net.ConnectException("x")))
        assertEquals(NO_WAY, saidOf(java.net.SocketTimeoutException("x")))
    }

    @Test fun neverTheSystemsWords() {
        assertEquals("Sticker zu groß", saidOf(LiChatException("Sticker zu groß")))
        assertEquals(NO_MEMORY, saidOf(OutOfMemoryError("Failed to allocate a 67000032 byte allocation")))
        assertEquals(NOT_ALLOWED, saidOf(SecurityException("Permission Denial")))
        assertEquals(UNKNOWN_TROUBLE, saidOf(IllegalStateException("invalid literal")))
    }

    @Test fun whyTheAccountDoesNotOpen() {
        assertEquals(ACCOUNT_DAMAGED, notOpened(LiChatException("Daten beschädigt")))
        assertEquals(ACCOUNT_DAMAGED, notOpened(org.json.JSONException("x")))
        assertEquals(ACCOUNT_DAMAGED, notOpened(javax.crypto.AEADBadTagException()))
        assertEquals(NO_SPACE, notOpened(system(OsConstants.ENOSPC)))
        assertEquals(NO_MEMORY, notOpened(OutOfMemoryError()))
        // the key store refuses for a moment: nobody is told that something is broken
        assertEquals(ACCOUNT_RESTART, notOpened(LiChatException(SHUT)))
        assertEquals(ACCOUNT_RESTART, notOpened(java.security.UnrecoverableKeyException()))
    }

    @Test fun theReasonIsThereAtOnceAndTheTapIsAnswered() {
        compose.setContent { ShutScreen(ACCOUNT_DAMAGED) { ACCOUNT_RESTART } }
        compose.onNodeWithText(ACCOUNT_DAMAGED).assertIsDisplayed()
        compose.onNodeWithText("Noch einmal versuchen").performClick()
        compose.onNodeWithText("Das hat noch nicht geklappt. $ACCOUNT_RESTART").assertIsDisplayed()
    }

    @Test @Config(fontScale = 2f) fun everythingCanBeReachedWithLargeText() {
        compose.setContent { ShutScreen(ACCOUNT_DAMAGED) { ACCOUNT_DAMAGED } }
        compose.onNodeWithText("Noch einmal versuchen").performScrollTo().performClick()
        compose.onNodeWithText("Das hat noch nicht geklappt. $ACCOUNT_DAMAGED").performScrollTo().assertIsDisplayed()
    }

    /** Whoever deletes LiChat because of this text loses the account: both say so. */
    @Test fun nobodyIsSentIntoLosingTheAccount() {
        for (text in listOf(ACCOUNT_RESTART, ACCOUNT_DAMAGED)) assertEquals(text, true, "Ohne Sicherung wäre dein Konto dann weg." in text)
    }
}
