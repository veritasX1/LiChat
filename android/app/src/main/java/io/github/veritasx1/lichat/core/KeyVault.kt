package io.github.veritasx1.lichat.core

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal const val SHUT = "Der Schlüssel zu deinem Account ist gerade nicht erreichbar"

/** The device key (32 random bytes that seal state, chats and pictures). Never stored plainly: wrapped with an AES key
 *  in the Android Keystore that cannot leave the phone; on disk only key.wrapped. Tests use [Plain]. */
interface KeyVault {
    fun load(folder: File): ByteArray?
    /** Refuses where an account is: its key is never replaced. One left over from signing in that failed is. */
    fun create(folder: File): ByteArray

    fun free(folder: File) {
        if (File(folder, "account.json").exists()) throw LiChatException("Hier gibt es schon einen Account")
        folder.mkdirs()
    }

    /** Whole or not at all. */
    fun keep(file: File, data: ByteArray) {
        val fresh = File(file.path + ".neu")
        java.io.FileOutputStream(fresh).use { it.write(data); it.fd.sync() }
        if (!fresh.renameTo(file)) throw LiChatException("Schlüssel nicht gespeichert")
        settle(file.absoluteFile.parentFile!!)
    }

    object Keystore : KeyVault {
        private const val ALIAS = "lichat-geraeteschluessel"

        private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        private fun there(): SecretKey? = store().getKey(ALIAS, null) as? SecretKey

        /** Only for a new account: another one under the same name would make everything sealed so far unreadable. */
        private fun made(): SecretKey = there() ?: if (store().containsAlias(ALIAS)) throw LiChatException(SHUT) else
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).build())
            }.generateKey()

        override fun load(folder: File): ByteArray? {
            val file = File(folder, "key.wrapped").takeIf { it.exists() } ?: return null
            val data = file.readBytes()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, there() ?: throw LiChatException(SHUT), GCMParameterSpec(128, data, 0, 12))
            return cipher.doFinal(data, 12, data.size - 12)
        }

        override fun create(folder: File): ByteArray {
            free(folder)
            val key = ByteArray(32).also { SecureRandom().nextBytes(it) }
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, made())
            keep(File(folder, "key.wrapped"), cipher.iv + cipher.doFinal(key))
            return key
        }
    }

    /** For tests only: the key as a file (like lichat-cli). */
    object Plain : KeyVault {
        override fun load(folder: File) = File(folder, "key").takeIf { it.exists() }?.readBytes()
        override fun create(folder: File) = ByteArray(32).also { SecureRandom().nextBytes(it); free(folder); keep(File(folder, "key"), it) }
    }
}
