package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.security.SecureRandom

/*
 * Private messages with my own Mastodon account (3f187e40, docs/MASTODON-SCHNITTSTELLE.md). The twin of linux/lichat/masto.py.
 *
 * It stands beside the LiChat account and does not know it. Nothing here is end-to-end encrypted, and nothing ever goes over from one
 * net to the other. The app talks to my own provider only. What comes back is somebody else's text: MastoText.kt checks every field.
 */

/** What goes over the wire to one host. The key travels in the header only, and no redirect is ever followed. */
internal class MastoWire(val host: String, @Volatile var token: String? = null) {
    class Answer(val status: Int, val body: String, val next: String?, val wait: Long) {
        val json: JSONObject by lazy { runCatching { JSONObject(body) }.getOrDefault(JSONObject()) }
        val list: List<JSONObject> by lazy { runCatching { JSONArray(body) }.getOrNull().things() }
    }

    companion object {
        /** For tests only: „m.test“ → „http://127.0.0.1:3100“. */
        internal var stand: Map<String, String> = emptyMap()
        private const val MOST = 4 * 1024 * 1024
        fun base(host: String) = stand[host] ?: "https://$host"
        fun form(fields: Map<String, String>) = fields.entries.joinToString("&") { (k, v) -> URLEncoder.encode(k, "UTF-8") + "=" + URLEncoder.encode(v, "UTF-8") }
        fun read(stream: java.io.InputStream): String {
            val out = java.io.ByteArrayOutputStream(); val piece = ByteArray(16 * 1024); val end = System.nanoTime() + 60_000_000_000
            while (true) {
                val n = stream.read(piece); if (n < 0) break
                out.write(piece, 0, n)
                if (out.size() > MOST || System.nanoTime() > end) throw java.io.IOException("zu viel")
            }
            return out.toString("UTF-8")
        }
    }

    fun ask(method: String, path: String, body: JSONObject? = null, fields: Map<String, String>? = null, key: String? = null, raw: Pair<String, ByteArray>? = null): Answer {
        val connection = (URI(base(host) + path).toURL().openConnection() as HttpURLConnection).apply {
            requestMethod = method; connectTimeout = 15_000; readTimeout = if (raw != null) 60_000 else 20_000; instanceFollowRedirects = false
            setRequestProperty("Accept", "application/json")
            token?.let { setRequestProperty("Authorization", "Bearer $it") }
            key?.let { setRequestProperty("Idempotency-Key", it) }
        }
        try {
            val out = raw?.second ?: (body?.toString() ?: fields?.let(::form))?.toByteArray()
            if (out != null) {
                connection.setRequestProperty("Content-Type", raw?.first ?: if (body != null) "application/json" else "application/x-www-form-urlencoded")
                connection.doOutput = true
                if (raw != null) connection.setFixedLengthStreamingMode(out.size)          // goes out once, never a second time by itself
                connection.outputStream.use { it.write(out) }
            }
            val status = connection.responseCode
            val text = (if (status in 200..299) connection.inputStream else connection.errorStream)?.use { read(it) }.orEmpty()
            val next = connection.getHeaderField("Link")?.let { Regex("<[^>]*[?&]max_id=([A-Za-z0-9]{1,64})[^>]*>;\\s*rel=\"next\"").find(it) }?.groupValues?.get(1)
            val until = connection.getHeaderField("X-RateLimit-Reset")?.let(MastoStatus::time)
            return Answer(status, text, next, ((until ?: 0) - System.currentTimeMillis() / 1000).coerceIn(60, 3600))
        } catch (e: java.io.IOException) {
            throw unreachable(e).also { it.reason = "nicht_erreichbar" }
        } finally { connection.disconnect() }
    }

    /** The answer, or why not in a whole sentence. */
    fun call(method: String, path: String, body: JSONObject? = null, fields: Map<String, String>? = null, key: String? = null): Answer {
        val answer = ask(method, path, body, fields, key)
        if (answer.status !in 200..299) throw no(answer)
        return answer
    }

    fun no(answer: Answer): LiChatException = when (answer.status) {
        401 -> mastoWrong("abgemeldet", "Dein Mastodon-Account ist hier abgemeldet. Melde dich neu an.")
        404 -> mastoWrong("unbekannt", "Das gibt es dort nicht mehr.")
        429 -> mastoWrong("zu_oft", "Das waren gerade sehr viele Anfragen. Versuch es in ein paar Minuten noch einmal.").also { it.wait = answer.wait }
        in 500..599 -> mastoWrong("nicht_erreichbar", "Dein Mastodon-Server hat gerade eine Störung. Versuch es später noch einmal.")
        else -> mastoWrong("abgelehnt", "Dein Mastodon-Server hat das abgelehnt.")
    }.let { e -> LiChatException(e.message!!, detail = "${answer.status}", status = answer.status).also { it.reason = e.reason; it.wait = e.wait } }
}

/** A sign-in on its way to the browser. [url] is opened there, the answer goes to [Masto.finish]. */
class MastoLogin internal constructor(val url: String, val server: String, val typed: String)

class Masto private constructor(val folder: File, private val key: ByteArray) {
    internal val lock = Any()
    private val info: JSONObject = JSONObject(File(folder, "konto.json").readText())
    private val secret: JSONObject = JSONObject(String(unseal(key, SECRET, File(folder, "schluessel.bin").readBytes())))
    private val kept: JSONObject = File(folder, "gespraeche.bin").takeIf { it.exists() }?.let { JSONObject(String(unseal(key, CHATS, it.readBytes()))) } ?: JSONObject()
    val chats: JSONObject = kept.optJSONObject("gespraeche") ?: JSONObject().also { kept.put("gespraeche", it) }
    private val wire = MastoWire(info.getString("server"), secret.getString("token"))
    private val bilder = MastoAblage(folder, key) { synchronized(lock) { chats.keys().asSequence().toList().flatMap { cid ->
        chat(cid).optJSONArray("messages").things().flatMap { it.optJSONArray("anhaenge").things() }.map { it.words("lokal") }.filter { it.isNotEmpty() } + draftName(cid) }.toSet() } }
    // Android ended LiChat while it went out: it waits again
    init { for (cid in chats.keys()) for (m in chat(cid).optJSONArray("messages").things()) m.remove("unterwegs") }

    val server: String get() = info.getString("server")
    val me: MastoPerson = MastoPerson(info.getString("nummer"), info.getString("adresse"), info.optString("name"))
    /** What my own messages carry as „from“. */
    val username: String get() = me.address
    /** What was typed at the sign-in when somebody else is signed in now: to be asked about, else null. */
    val otherThanTyped: String? get() = info.optString("getippt").takeIf { it.isNotEmpty() && it != me.address.substringBefore('@') && it != me.address }
    /** The person has seen who is signed in and wants it. */
    fun confirmed() = synchronized(lock) { info.remove("getippt"); saveInfo() }
    val since: Long get() = info.optLong("seit")
    /** The stream stands, or the last question was answered; else what is wrong, as a sentence. */
    @Volatile var connected = false
        private set
    @Volatile var trouble: String? = null
        private set
    private fun now(on: Boolean, wrong: String? = null) { if (connected != on || trouble != wrong) { connected = on; trouble = wrong; onChange() } }
    val signedOut: Boolean get() = info.optBoolean("abgemeldet")
    private val domain get() = me.address.substringAfter('@')
    private val limit get() = info.optInt("grenze", 500)
    private val perLink get() = info.optInt("je_link", 23)
    @Volatile var onChange: () -> Unit = {}
    /** Mine that are on their way: what the stream tells of me waits until the answer has named its number. */
    private var sending = 0
    private val early = mutableListOf<MastoStatus>()

    companion object {
        private val SECRET = "LICHATM1".toByteArray()
        private val CHATS = "LICHATM2".toByteArray()
        private val LOGIN = "LICHATM3".toByteArray()
        const val BACK = "lichat://mastodon"
        private const val SCOPES = "read:statuses read:search read:notifications write:statuses write:conversations write:notifications write:blocks write:media"
        const val WARNING = "Bei Mastodon lässt sich der Zugriff nicht auf private Nachrichten beschränken. LiChat darf deshalb alle deine Beiträge und Mitteilungen lesen, in deinem Namen schreiben, Bilder hochladen und Accounts blockieren. Es nutzt das nur für private Nachrichten."
        const val ONLY_SENT = "Mastodon meldet nicht, ob eine Nachricht angekommen ist oder gelesen wurde. Deshalb steht hier nur „Gesendet“."
        const val NOT_PRIVATE = "Dein Server hat diese Nachricht nicht als private angenommen. LiChat hat sie gleich gelöscht, sie war aber möglicherweise öffentlich zu sehen."
        const val NO_MEDIA = "LiChat darf bei deinem Anbieter noch keine Bilder hochladen. Melde dich in den Einstellungen unter „Andere Netze und Funk“ von Mastodon ab und wieder an."
        const val NOBODY = "Dein Mastodon-Server kennt dort niemanden mehr. Es ist nichts angekommen."
        private const val AGAIN_S = 3600L
        private const val LOGIN_S = 3600L

        private const val LOOK_MANY = 20
        private const val LOOK_FEW = 5
        private fun nowS() = System.currentTimeMillis() / 1000
        private fun random(n: Int) = java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(ByteArray(n).also { SecureRandom().nextBytes(it) })
        private fun digest(text: String) = java.security.MessageDigest.getInstance("SHA-256").digest(text.toByteArray())
        private fun home(folder: File) = File(folder, "mastodon")
        private fun waiting(folder: File) = File(home(folder), "neu")

        /** The accounts signed in on this device. One that cannot be read is left alone, not deleted. */
        fun all(folder: File, vault: KeyVault): List<Masto> = home(folder).listFiles().orEmpty().filter { it.name != "neu" && File(it, "konto.json").exists() }.sortedBy { it.name }
            .mapNotNull { f -> runCatching { Masto(f, vault.load(f)!!) }.getOrNull() }

        /** The server behind an address: usually its own name, else what WebFinger names. → host and what it tells about itself. */
        private fun find(server: String, name: String): Pair<String, JSONObject> {
            fun about(host: String): JSONObject? = MastoWire(host).ask("GET", "/api/v2/instance").takeIf { it.status == 200 }?.json?.takeIf { it.words("domain").isNotEmpty() }
            var failed: LiChatException? = null
            try { about(server)?.let { return server to it } } catch (e: LiChatException) { failed = e }
            if (name.isNotEmpty()) runCatching {
                val told = MastoWire(server).ask("GET", "/.well-known/webfinger?resource=" + URLEncoder.encode("acct:$name@$server", "UTF-8"))
                val self = told.json.optJSONArray("links").things().first { it.words("rel") == "self" }.words("href")
                val host = mastoParse("https://" + URI(self).host).first
                if (host != server) about(host)?.let { return host to it }
            }
            throw failed ?: mastoWrong("kein_mastodon", "Unter dieser Adresse läuft kein Mastodon-Server, mit dem LiChat sprechen kann.")
        }

        /** Step one: asks the server about itself, introduces the app there and makes the address for the browser. */
        fun begin(folder: File, typed: String, vault: KeyVault, back: String = BACK): MastoLogin {
            val (server, name) = mastoParse(typed)
            val (host, about) = find(server, name)
            val wire = MastoWire(host)
            var scopes = "profile $SCOPES"
            fun register() = wire.ask("POST", "/api/v1/apps", JSONObject().put("client_name", "LiChat").put("redirect_uris", back).put("scopes", scopes))
            var app = register()
            if (app.status in setOf(400, 422)) { scopes = "read:accounts $SCOPES"; app = register() }           // before 4.3 there is no „profile“
            if (app.status !in 200..299) throw wire.no(app)
            val id = app.json.words("client_id"); val hidden = app.json.words("client_secret")
            if (id.isEmpty() || hidden.isEmpty()) throw mastoWrong("kein_mastodon", "Dieser Server hat unverständlich geantwortet.")
            val state = random(32); val proof = random(48)
            val url = MastoWire.base(host) + "/oauth/authorize?" + MastoWire.form(linkedMapOf("response_type" to "code", "client_id" to id, "redirect_uri" to back, "scope" to scopes,
                "state" to state, "code_challenge" to java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(digest(proof)), "code_challenge_method" to "S256"))
            val config = about.optJSONObject("configuration")
            val login = JSONObject().put("server", host).put("domain", about.words("domain").lowercase()).put("getippt", name).put("eingabe", typed.trim()).put("client_id", id).put("client_secret", hidden)
                .put("state", state).put("pruefwert", proof).put("zurueck", back).put("rechte", scopes).put("seit", nowS()).put("url", url)
                .put("strom", config?.optJSONObject("urls")?.words("streaming").orEmpty())
                .put("grenze", (config?.optJSONObject("statuses")?.optInt("max_characters", 500) ?: 500).coerceIn(1, 100_000))
                .put("je_link", (config?.optJSONObject("statuses")?.optInt("characters_reserved_per_url", 23) ?: 23).coerceIn(1, 1000))
                .put("bilder", config?.optJSONObject("statuses")?.optInt("max_media_attachments", 4)?.takeIf { it > 0 }?.coerceAtMost(MASTO_LINKS_MAX) ?: 4)
                .put("alt", config?.optJSONObject("media_attachments")?.optInt("description_limit", 1500)?.takeIf { it > 0 }?.coerceAtMost(1500) ?: 1500)
                .put("bild_groesse", config?.optJSONObject("media_attachments")?.optInt("image_size_limit", MastoBilder.BYTES_MAX)?.takeIf { it > 0 } ?: MastoBilder.BYTES_MAX)
            val at = waiting(folder); at.deleteRecursively()                   // a new try makes the one before invalid
            val sealing = vault.create(at)
            writePrivate(File(at, "anmeldung.bin"), seal(sealing, LOGIN, login.toString().toByteArray()))
            return MastoLogin(url, host, typed.trim())
        }

        private fun begun(folder: File, vault: KeyVault): JSONObject? {
            val file = File(waiting(folder), "anmeldung.bin").takeIf { it.exists() } ?: return null
            val login = runCatching { JSONObject(String(unseal(vault.load(waiting(folder))!!, LOGIN, file.readBytes()))) }.getOrNull()
            if (login == null || nowS() - login.optLong("seit") !in 0..LOGIN_S) { waiting(folder).deleteRecursively(); return null }
            return login
        }

        /** The sign-in that was begun and not finished: the browser was closed, or Android ended the app. */
        fun pending(folder: File, vault: KeyVault): MastoLogin? = begun(folder, vault)?.let { MastoLogin(it.getString("url"), it.getString("server"), it.getString("eingabe")) }

        fun cancel(folder: File) { waiting(folder).deleteRecursively() }

        /** Step two: the browser came back with [address]. Whatever does not carry my own sign is not from this sign-in and changes nothing. */
        fun finish(folder: File, address: String, vault: KeyVault): Masto {
            val login = begun(folder, vault) ?: throw mastoWrong("abgelehnt", "Diese Anmeldung ist nicht mehr gültig. Fang bitte noch einmal an.")
            val back = login.getString("zurueck")
            val given = if (address.substringBefore('?').trimEnd('/') != back.trimEnd('/')) emptyMap() else address.substringAfter('?', "").substringBefore('#').split('&').filter { '=' in it }
                .associate { it.substringBefore('=') to runCatching { java.net.URLDecoder.decode(it.substringAfter('='), "UTF-8") }.getOrDefault("") }
            if (!java.security.MessageDigest.isEqual(given["state"].orEmpty().toByteArray(), login.getString("state").toByteArray()))
                throw mastoWrong("abgelehnt", "Diese Antwort gehört nicht zu deiner Anmeldung.")
            if (given["error"] != null || given["code"].isNullOrEmpty())
                throw if (given["error"] in setOf(null, "access_denied")) mastoWrong("nicht_erlaubt", "Du hast LiChat den Zugriff nicht erlaubt. Du kannst es jederzeit noch einmal versuchen.")
                    else mastoWrong("abgelehnt", "Dein Mastodon-Server hat die Anmeldung abgelehnt.")
            val host = login.getString("server"); val wire = MastoWire(host)
            val token = wire.ask("POST", "/oauth/token", fields = linkedMapOf("grant_type" to "authorization_code", "code" to given.getValue("code"), "client_id" to login.getString("client_id"),
                "client_secret" to login.getString("client_secret"), "redirect_uri" to back, "code_verifier" to login.getString("pruefwert"))).also { if (it.status !in 200..299)
                    throw if (it.status == 429 || it.status >= 500) wire.no(it) else mastoWrong("abgelehnt", "Dein Mastodon-Server hat die Anmeldung abgelehnt. Fang bitte noch einmal an.") }.json.words("access_token")
            if (token.isEmpty()) throw mastoWrong("kein_mastodon", "Dieser Server hat unverständlich geantwortet.")
            wire.token = token
            try {
                val who = MastoStatus.person(wire.call("GET", "/api/v1/accounts/verify_credentials").json, login.getString("domain")) ?: throw mastoWrong("kein_mastodon", "Dieser Server hat unverständlich geantwortet.")
                val home = File(home(folder), digest("$host\n${who.number}").hex().take(16))
                val again = File(home, "konto.json").exists() && vault.load(home) != null            // the same account: what was here stays
                val before = if (again) JSONObject(File(home, "konto.json").readText()) else null
                val at = if (again) home else waiting(folder)
                val sealing = vault.load(at)!!
                val info = JSONObject().put("server", host).put("adresse", who.address).put("nummer", who.number).put("name", who.name).put("getippt", login.getString("getippt"))
                    .put("client_id", login.getString("client_id")).put("rechte", login.getString("rechte")).put("strom", login.getString("strom"))
                    .put("grenze", login.getInt("grenze")).put("je_link", login.getInt("je_link"))
                    .put("bilder", login.optInt("bilder", 4)).put("alt", login.optInt("alt", 1500)).put("bild_groesse", login.optInt("bild_groesse", MastoBilder.BYTES_MAX)).put("seit", before?.optLong("seit") ?: nowS())
                writePrivate(File(at, "schluessel.bin"), seal(sealing, SECRET, JSONObject().put("token", token).put("client_secret", login.getString("client_secret")).toString().toByteArray()))
                writePrivate(File(at, "konto.json"), info.toString(1).toByteArray())
                if (!again) {
                    File(at, "anmeldung.bin").delete()
                    home.deleteRecursively()
                    if (!at.renameTo(home)) throw LiChatException("Mastodon-Account nicht gespeichert")
                } else waiting(folder).deleteRecursively()
                return Masto(home, vault.load(home)!!)
            } catch (e: Exception) {                    // nobody would ever use this key again
                runCatching { revoke(wire, login.getString("client_id"), login.getString("client_secret")) }
                throw e
            }
        }

        private fun revoke(wire: MastoWire, id: String, hidden: String) {
            val said = wire.ask("POST", "/oauth/revoke", fields = mapOf("client_id" to id, "client_secret" to hidden, "token" to wire.token!!))
            if (said.status !in 200..299 && said.status !in setOf(401, 403)) throw wire.no(said)        // these two: it is not valid any more
        }

        /** The suggestions that come with the app (shared/mastodon/vorschlaege/mastodon-server.json): never asked for on the net. */
        fun servers(context: android.content.Context): List<String> = runCatching { JSONArray(context.assets.open("mastodon-server.json").use { String(it.readBytes()) }) }.getOrNull()
            ?.let { l -> (0 until l.length()).map { l.getString(it) } }.orEmpty()
    }

    // ------------------------------------------------------------------------------------------------ keeping

    private fun save() = writePrivate(File(folder, "gespraeche.bin"), seal(key, CHATS, kept.toString().toByteArray()))
    private fun saveInfo() = writePrivate(File(folder, "konto.json"), info.toString(1).toByteArray())
    fun chat(cid: String): JSONObject = chats.optJSONObject(cid) ?: throw LiChatException("Gespräch nicht gefunden")
    fun messages(cid: String): List<JSONObject> = synchronized(lock) { chats.optJSONObject(cid)?.optJSONArray("messages").things() }
    fun message(cid: String, mid: String): JSONObject? = messages(cid).firstOrNull { it.optString("mid") == mid }
    private fun people(chat: JSONObject) = chat.optJSONArray("teilnehmer").things().map { MastoPerson(it.getString("id"), it.getString("adresse"), it.optString("name")) }
    fun people(cid: String): List<MastoPerson> = synchronized(lock) { chats.optJSONObject(cid)?.let(::people).orEmpty() }
    private fun last(chat: JSONObject) = chat.getJSONArray("messages").things().mapNotNull { it.words("masto_id").ifEmpty { null } }.fold("") { a, b -> if (mastoNewer(b, a)) b else a }
    private fun setting(cid: String, name: String, value: Any?) = synchronized(lock) { chats.optJSONObject(cid)?.let { c -> if (value == null) c.remove(name) else c.put(name, value); save() }; Unit }

    /** Asks, and notices when my key is not valid any more – once more with verify_credentials before believing it. */
    private fun call(method: String, path: String, body: JSONObject? = null, key: String? = null, raw: Pair<String, ByteArray>? = null): MastoWire.Answer {
        if (signedOut) throw mastoWrong("abgemeldet", "Dein Mastodon-Account ist hier abgemeldet. Melde dich neu an.")
        val answer = wire.ask(method, path, body, key = key, raw = raw)
        if (answer.status == 401) {
            if (wire.ask("GET", "/api/v1/accounts/verify_credentials").status == 401) { synchronized(lock) { info.put("abgemeldet", true); saveInfo() }; onChange() }
            else throw mastoWrong("abgelehnt", "Dein Mastodon-Server hat das abgelehnt.")
        }
        if (answer.status !in 200..299) throw wire.no(answer)
        return answer
    }

    // ------------------------------------------------------------------------------------------------ what the screen asks

    /** The conversations to show, the newest first; what is only asked for stands in [requests]. */
    val visible: List<String> get() = shown { !it.has("anfrage") }
    val requests: List<String> get() = shown { it.has("anfrage") }
    private fun shown(which: (JSONObject) -> Boolean) = synchronized(lock) {
        chats.keys().asSequence().toList().filter { chat(it).let { c -> !c.has("geloescht") && which(c) } }.sortedByDescending { chat(it).let { c -> c.getJSONArray("messages").things().lastOrNull()?.optLong("at") ?: c.optLong("seit") } }
    }

    fun has(cid: String) = synchronized(lock) { chats.has(cid) }
    /** For the screen: nothing in it changes while it is drawn. */
    fun copied(cid: String): List<JSONObject> = synchronized(lock) { messages(cid).map { JSONObject(it.toString()) } }
    fun title(cid: String): String = synchronized(lock) { chats.optJSONObject(cid)?.words("title") }?.ifEmpty { people(cid).map { it.name.ifEmpty { it.address } }.sorted().joinToString(", ") }.orEmpty()

    /** „masto:max@b.example“ or me → the name to show. */
    fun display(from: String): String {
        if (from == username) return me.name.ifEmpty { me.address }
        val address = from.removePrefix("masto:")
        return synchronized(lock) { chats.keys().asSequence().toList().flatMap { people(chat(it)) } }.firstOrNull { it.address == address && it.name.isNotEmpty() }?.name ?: address
    }

    fun unread(cid: String): Int = synchronized(lock) {
        val chat = chats.optJSONObject(cid) ?: return 0
        val until = chat.words("gelesen_bis")
        chat.getJSONArray("messages").things().count { it.optString("from").startsWith("masto:") && !it.optBoolean("zurueckgerufen") && mastoNewer(it.words("masto_id"), until) } + if (chat.optBoolean("ungelesen")) 1 else 0        // the 1: something from before the sign-in
    }

    fun draft(cid: String): String = chats.optJSONObject(cid)?.words("entwurf").orEmpty()
    fun setDraft(cid: String, text: String) { if (draft(cid) != text) setting(cid, "entwurf", text.takeIf { it.isNotBlank() }) }
    fun draftReply(cid: String): String? = chats.optJSONObject(cid)?.words("entwurf_antwort")?.ifEmpty { null }
    fun setDraftReply(cid: String, mid: String?) { if (draftReply(cid) != mid?.ifEmpty { null }) setting(cid, "entwurf_antwort", mid?.ifEmpty { null }) }
    fun muted(cid: String) = chats.optJSONObject(cid)?.optBoolean("stumm") ?: false
    fun mute(cid: String, on: Boolean) = setting(cid, "stumm", on)
    fun archive(cid: String, on: Boolean) { if (on) setting(cid, "angeheftet", null); setting(cid, "archiviert", if (on) nowS() else null) }
    fun archived(cid: String) = chats.optJSONObject(cid)?.has("archiviert") ?: false
    fun quiet(cid: String) = muted(cid) || archived(cid)
    fun tone(cid: String): String? = (chats.optJSONObject(cid)?.opt("ton") as? String)?.ifEmpty { null }
    fun setTone(cid: String, tone: String?) = setting(cid, "ton", tone?.ifEmpty { null })
    fun pin(cid: String, on: Boolean) = setting(cid, "angeheftet", if (on) nowS() else null)
    fun pinned(): List<String> = synchronized(lock) { visible.filter { chat(it).has("angeheftet") && !archived(it) }.sortedBy { chat(it).optLong("angeheftet") } }
    /** Only here: at my provider and for the others it stays. Something newer brings it back, without what was before. */
    fun deleteChat(cid: String) = synchronized(lock) {
        val chat = chat(cid)
        chat.put("geloescht", nowS()).put("versteckt_bis", last(chat).let { l -> if (mastoNewer(chat.words("versteckt_bis"), l)) chat.words("versteckt_bis") else l }).also { it.getJSONArray("messages").things().forEach(::dropPictures) }.put("messages", JSONArray())
        bilder.drop(draftName(cid))
        for (gone in listOf("entwurf", "entwurf_antwort", "angeheftet", "ungelesen")) chat.remove(gone)
        save()
    }
    /** Where the message stands on the web, for „Im Browser öffnen“. */
    fun link(cid: String, mid: String): String? = message(cid, mid)?.words("seite")?.takeIf(::mastoWeb)
    fun room(cid: String, text: String): Int = mastoRoom(text.trim(), limit, perLink, people(cid).map { it.address })
    /** Why this would not go out, before anything is sent; null: it can. */
    fun wrong(cid: String, text: String, alone: Boolean = false): LiChatException? = try { fits(cid, text, alone); null } catch (e: LiChatException) { e }
    /** The same text without the @ of those who are not in this conversation: it names them and reaches nobody. */
    fun withoutStrangers(cid: String, text: String): String {
        var now = text
        repeat(50) { val there = strangers(cid, now); if (there.isEmpty()) return now; for (name in there) now = now.replace(name, name.drop(1)) }
        return now.replace("@", "")
    }
    val stopped: Boolean get() = kept.optBoolean("nicht_privat")
    fun strangers(cid: String, text: String): List<String> = mastoStrangers(text, people(cid).map { it.address } + me.address, domain)

    // ------------------------------------------------------------------------------------------------ taking in

    /** The conversation of this circle, made if there is none (under the lock). */
    private fun open(others: List<MastoPerson>): String {
        val cid = mastoCid(me.number, server, others.map { it.number })
        val chat = chats.optJSONObject(cid) ?: JSONObject().put("netz", MASTO_NET).put("title", "").put("roster", JSONObject()).put("removed", MASTO_NET).put("faeden", JSONObject()).put("seit", nowS())
            .put("messages", JSONArray()).also { chats.put(cid, it) }
        val before = people(chat).associateBy { it.number }
        chat.put("teilnehmer", JSONArray(others.sortedBy { it.number }.map { p -> JSONObject().put("id", p.number).put("adresse", p.address).put("name", p.name.ifEmpty { before[p.number]?.name.orEmpty() }) }))
        return cid
    }

    /** One status into its conversation (under the lock). [thread]: its number over there, when known. [fresh]: worth a notification. */
    private fun take(status: MastoStatus, thread: String? = null, fresh: Boolean = false, only: String? = null): List<News> {
        val target = mastoCid(me.number, server, status.others.map { it.number })
        if (only != null && target != only) return emptyList()
        val hidden = chats.optJSONObject(target)?.words("versteckt_bis").orEmpty()
        if (hidden.isNotEmpty() && !mastoNewer(status.id, hidden)) return emptyList()
        if (status.author.number == me.number && sending > 0 && find(status.id) == null) { early += status; return emptyList() }
        val cid = open(status.others)
        val chat = chat(cid); val list = chat.getJSONArray("messages").things()
        if (thread != null) chat.getJSONObject("faeden").let { f -> if (mastoNewer(status.id, f.words(thread))) f.put(thread, status.id) }
        val known = list.firstOrNull { it.words("masto_id") == status.id }
        if (known != null) {
            if (known.optBoolean("zurueckgerufen") || said(known) == said(status.message)) return emptyList()
            known.put("text", status.message.getString("text"))
            val now = status.message.optJSONArray("anhaenge").things().flatMap { listOf(it.words("url"), it.words("vorschau_url")) }
            for (a in known.optJSONArray("anhaenge").things()) for (old in listOf(a.words("url"), a.words("vorschau_url"))) if (old !in now) bilder.drop(old)
            for (k in listOf("hinweis", "anhaenge", "gekuerzt", "bearbeitet_am")) if (status.message.has(k)) known.put(k, status.message.get(k)) else known.remove(k)
            return listOf(News(cid, News.Kind.Edited, known.getString("from")))
        }
        chat.remove("geloescht")
        val message = status.message
        if (status.link.isNotEmpty()) message.put("seite", status.link)
        if (status.author.number == me.number) message.put("status", "gesendet")
        val news = mutableListOf<News>()
        if (status.replyTo.isNotEmpty()) {
            val told = list.firstOrNull { it.words("masto_id") == status.replyTo }
            if (told != null) message.put("bezug", status.replyTo)
            else if (status.author.number != me.number && fresh) find(status.replyTo)?.let { (other, _) -> elsewhere(other, status)?.let { news += News(other, News.Kind.System, text = it) } }
        }
        val all = (list + message).sortedWith { a, b -> compareValues(a.optLong("at"), b.optLong("at")).takeIf { it != 0 } ?: a.words("masto_id").let { x -> b.words("masto_id").let { y -> if (x.isEmpty() || y.isEmpty() || x == y) 0 else if (mastoNewer(x, y)) 1 else -1 } } }
        chat.put("messages", JSONArray(all))
        quotes(all)
        if (fresh && status.author.number != me.number) news += News(cid, News.Kind.Text, message.getString("from"), heading(message), message.getLong("at"))
        return news
    }

    /** A quote only when it does not refer to the line right above: over there every answer refers to something. */
    private fun quotes(all: List<JSONObject>) {
        val real = all.filter { !it.optBoolean("system") }
        real.forEachIndexed { i, m ->
            val told = m.words("bezug").takeIf { it.isNotEmpty() }?.let { id -> real.firstOrNull { it.words("masto_id") == id } }
            if (told == null || told.optBoolean("zurueckgerufen") || i > 0 && real[i - 1] === told) { if (m.has("bezug")) m.remove("antwort") }
            else m.put("antwort", JSONObject().put("mid", told.getString("mid")).put("from", told.getString("from")).put("text", heading(told).take(120)))
        }
    }

    /** Somebody answered with another circle of people: the old conversation says so, or one looks for the answer there. */
    private fun elsewhere(cid: String, status: MastoStatus): String? {
        val chat = chat(cid); val list = chat.getJSONArray("messages")
        if (list.things().any { it.words("woanders") == status.id }) return null
        val here = people(chat); val name = status.author.name.ifEmpty { status.author.address }
        fun names(all: List<MastoPerson>) = all.joinToString(", ") { it.name.ifEmpty { it.address } }
        val without = here.filter { p -> status.others.none { it.number == p.number } }; val plus = status.others.filter { p -> here.none { it.number == p.number } && p.number != status.author.number }
        val text = when { without.isNotEmpty() -> "$name hat ohne ${names(without)} geantwortet."; plus.isNotEmpty() -> "$name hat mit ${names(plus)} weitergeschrieben."; else -> return null } + " Die Nachricht steht in einem eigenen Gespräch."
        list.put(JSONObject().put("from", "").put("system", true).put("text", text).put("at", status.message.getLong("at")).put("woanders", status.id))
        return text
    }

    private fun said(m: JSONObject) = listOf(m.words("text"), m.words("hinweis"), m.optBoolean("gekuerzt"), m.optLong("bearbeitet_am"), m.optJSONArray("anhaenge")?.toString())

    private fun sentHere(id: String) = find(id)?.second?.has("versucht") == true

    private fun find(id: String): Pair<String, JSONObject>? { for (cid in chats.keys()) for (m in chat(cid).getJSONArray("messages").things()) if (m.words("masto_id") == id) return cid to m; return null }

    private fun status(told: JSONObject?) = told?.let { MastoStatus.of(it, me, server) }

    /** One entry of the list of conversations (under the lock). */
    private fun conversation(told: JSONObject, fresh: Boolean): List<News> {
        val status = status(told.optJSONObject("last_status")) ?: return emptyList()
        val news = take(status, told.words("id").ifEmpty { null }, fresh)
        val cid = mastoCid(me.number, server, status.others.map { it.number })
        chats.optJSONObject(cid)?.let { chat ->
            for ((p, new) in chat.getJSONArray("teilnehmer").things().associateWith { p -> told.optJSONArray("accounts").things().mapNotNull { MastoStatus.person(it, domain) }.firstOrNull { it.number == p.getString("id") } })
                if (new != null && new.name.isNotEmpty()) p.put("name", new.name)
            // Read somewhere else, or never seen here: what my provider says counts for everything up to this message.
            // But sending from here makes everything read over there, also what came just before and was never seen (Michelle 28.12.): then it says nothing.
            if (sentHere(status.id)) { if (!chat.has("gelesen_bis")) chat.put("gelesen_bis", "") }
            else if (last(chat) == status.id && !told.optBoolean("unread", true)) { chat.put("gelesen_bis", status.id); chat.remove("ungelesen") }
            else if (!chat.has("gelesen_bis")) { chat.put("gelesen_bis", if (fresh) "" else status.id); if (!fresh) chat.put("ungelesen", true) }
        }
        return news
    }

    /** What the provider has that this device does not: after the start, after every gap, and now and then. */
    fun fetch(): List<News> {
        val news = mutableListOf<News>()
        val first = !kept.has("stand"); val before = kept.words("stand")
        var page: String? = null; var newest = before; var pages = 0
        val gaps = mutableListOf<Pair<String, String>>()
        var old = false
        do {
            val answer = call("GET", "/api/v1/conversations?limit=40" + (page?.let { "&max_id=$it" } ?: ""))
            synchronized(lock) {
                for (told in answer.list) {
                    val status = status(told.optJSONObject("last_status"))
                    val id = told.optJSONObject("last_status")?.words("id").orEmpty()
                    if (mastoNewer(id, newest)) newest = id
                    if (!first && id.isNotEmpty() && !mastoNewer(id, before)) old = true
                    val gap = !first && status != null && status.replyTo.isNotEmpty() && (find(status.id) == null || mastoNewer(id, before) && sentHere(id))
                    news += conversation(told, fresh = !first && mastoNewer(id, before))
                    if (gap && status != null) gaps += mastoCid(me.number, server, status.others.map { it.number }) to status.id
                }
                save()
            }
            page = answer.next; pages++
        } while (page != null && !old && pages < 5)
        for ((cid, id) in gaps) news += context(cid, id, before)             // more than the last one may have come in between
        synchronized(lock) { kept.put("stand", newest); save() }
        news += askRequests(first)
        takeBack()          // what must not be public goes first
        resend()
        if (news.isNotEmpty() || first) onChange()
        return news
    }

    /** What stands around [id]. [before] null: it is old; then what came after it is left to the list, which tells of it as new. */
    private fun context(cid: String, id: String, before: String?): List<News> {
        val told = call("GET", "/api/v1/statuses/$id/context").json
        return synchronized(lock) {
            (told.optJSONArray("ancestors").things() + told.optJSONArray("descendants").things()).mapNotNull(::status)
                .filter { before != null || !mastoNewer(it.id, id) || find(it.id) != null }
                .flatMap { take(it, fresh = before != null && mastoNewer(it.id, before), only = cid) }.also { save() }
        }
    }

    /** The conversation as it is over there: opened, so everything of it is fetched, what was changed or taken back as well. */
    fun load(cid: String) {
        val threads = synchronized(lock) { chat(cid).optJSONObject("faeden")?.let { f -> f.keys().asSequence().toList().map { f.getString(it) } }.orEmpty() }
            .sortedWith { a, b -> if (mastoNewer(a, b)) -1 else if (a == b) 0 else 1 }.take(10)
        val seen = mutableSetOf<String>()
        for (id in threads) {
            val told = try { call("GET", "/api/v1/statuses/$id/context").json } catch (e: LiChatException) { if (e.reason == "unbekannt") continue else throw e }
            val all = told.optJSONArray("ancestors").things() + told.optJSONArray("descendants").things()
            seen += all.map { it.words("id") }
            synchronized(lock) { all.mapNotNull(::status).filter { !mastoNewer(it.id, id) || find(it.id) != null }.forEach { take(it, only = cid) } }
        }
        // Not in it: taken back, or only left out. Asked one by one, the newest first.
        val doubtful = messages(cid).filter { it.words("masto_id").let { id -> id.isNotEmpty() && id !in seen } && !it.optBoolean("zurueckgerufen") }.takeLast(10)
        for (m in doubtful) {
            val answer = wire.ask("GET", "/api/v1/statuses/" + m.getString("masto_id"))
            synchronized(lock) { if (answer.status == 404) back(m) else if (answer.status == 200) status(answer.json)?.let { take(it, only = cid) } }
        }
        synchronized(lock) { quotes(messages(cid)); save() }
        onChange()
    }

    /** One question for many posts: Mastodon from 4.3 on; found out anew whenever LiChat starts. */
    @Volatile internal var many = true; private set
    private val lookingOver = java.util.concurrent.atomic.AtomicBoolean()

    /** While the conversation is before someone's eyes: what was changed or taken back in its last messages. True: something was. New ones come by
     *  themselves; gone is only what the provider says is gone when asked for it alone (docs/MASTODON-SCHNITTSTELLE.md, 13). */
    fun lookOver(cid: String): Boolean {
        if (signedOut || !lookingOver.compareAndSet(false, true)) return false
        try {
            fun now() = messages(cid).map { it.toString() }
            val (numbers, before) = synchronized(lock) {
                if (chats.optJSONObject(cid)?.let { it.has("anfrage") || it.has("geloescht") } != false) return false
                messages(cid).filter { !it.optBoolean("zurueckgerufen") && !it.has("geloescht") }.map { it.words("masto_id") }.filter { it.isNotEmpty() }.takeLast(LOOK_MANY) to now()
            }
            if (numbers.isEmpty()) return false
            val found = mutableMapOf<String, MastoStatus>(); val gone = mutableSetOf<String>()
            if (many) {
                val answer = try { call("GET", "/api/v1/statuses?" + numbers.joinToString("&") { "id%5B%5D=$it" }) } catch (e: LiChatException) { if (e.status in setOf(400, 404, 405, 422)) null else throw e }
                if (answer == null || !answer.body.trimStart().startsWith("[")) many = false
                else answer.list.mapNotNull(::status).forEach { found[it.id] = it }
            }
            for (id in numbers.filter { it !in found }.takeLast(LOOK_FEW)) {
                val answer = try { call("GET", "/api/v1/statuses/$id") } catch (e: LiChatException) { if (e.status == 404) { gone += id; continue }; throw e }
                status(answer.json)?.takeIf { it.id == id }?.let { found[id] = it }
            }
            val changed = synchronized(lock) {
                if (!chats.has(cid) || chat(cid).has("geloescht")) return false
                for (m in messages(cid)) { val id = m.words("masto_id"); if (id in gone) back(m) else found[id]?.let { take(it, only = cid) } }
                quotes(messages(cid)); (now() != before).also { if (it) save() }
            }
            if (changed) onChange()
            return changed
        } finally { lookingOver.set(false) }
    }

    private fun back(m: JSONObject) { dropPictures(m); m.put("zurueckgerufen", true).put("text", ""); for (k in listOf("hinweis", "anhaenge", "gekuerzt", "antwort", "seite")) m.remove(k) }

    /** Seen here: my provider knows, the others never do. */
    fun read(cid: String) {
        if (unread(cid) == 0) return
        val threads = synchronized(lock) { val chat = chat(cid); chat.put("gelesen_bis", last(chat)); chat.remove("ungelesen"); save(); chat.optJSONObject("faeden")?.keys()?.asSequence()?.toList().orEmpty() }
        onChange()
        for (id in threads.takeLast(20)) try { call("POST", "/api/v1/conversations/$id/read") } catch (e: LiChatException) { if (e.reason != "unbekannt") throw e }
    }

    // ------------------------------------------------------------------------------------------------ requests

    /** Who I do not follow is filtered over there and stands in no list of conversations: asked for on its own. */
    private fun askRequests(first: Boolean): List<News> {
        val answer = try { call("GET", "/api/v1/notifications/requests?limit=40") } catch (e: LiChatException) { if (e.status in setOf(403, 404)) return emptyList() else throw e }
        return synchronized(lock) {
            val here = mutableSetOf<String>(); val news = mutableListOf<News>()
            for (told in answer.list) {
                val status = status(told.optJSONObject("last_status")) ?: continue
                val cid = mastoCid(me.number, server, status.others.map { it.number })
                val new = !chats.has(cid)
                if (!new && !chat(cid).has("anfrage") && !chat(cid).has("geloescht")) { take(status, fresh = true).let { news += it }; continue }
                take(status)
                val chat = chats.optJSONObject(cid)?.takeIf { !it.has("geloescht") } ?: continue
                here += cid
                if (!chat.has("anfrage") && !first) news += News(cid, News.Kind.Asked)
                chat.put("anfrage", told.words("id"))
            }
            for (cid in chats.keys().asSequence().toList()) if (chat(cid).has("anfrage") && cid !in here && answer.next == null) chats.remove(cid)       // answered somewhere else
            save(); news
        }
    }

    fun accept(cid: String) {
        val id = chat(cid).words("anfrage").ifEmpty { return }
        try { call("POST", "/api/v1/notifications/requests/$id/accept") } catch (e: LiChatException) { if (e.reason != "unbekannt") throw e }
        val last = synchronized(lock) { val chat = chat(cid); chat.remove("anfrage"); chat.put("gelesen_bis", last(chat)); save(); last(chat) }
        onChange()
        if (last.isNotEmpty()) runCatching { context(cid, last, null) }
        onChange()
    }

    /** It goes here and there. They hear nothing. */
    fun decline(cid: String) {
        val id = chat(cid).words("anfrage").ifEmpty { return }
        try { call("POST", "/api/v1/notifications/requests/$id/dismiss") } catch (e: LiChatException) { if (e.reason != "unbekannt") throw e }
        synchronized(lock) { chats.remove(cid); save() }
        onChange()
    }

    // ------------------------------------------------------------------------------------------------ people

    /** Somebody by the whole address; only exactly this one counts. */
    fun search(typed: String): MastoPerson {
        val (host, name) = mastoParse(typed)
        if (name.isEmpty()) throw mastoWrong("adresse", "Es fehlt der Name. Eine Adresse sieht so aus: @max@mastodon.example")
        val address = "$name@$host"
        if (address == me.address) throw mastoWrong("adresse", "Das ist deine eigene Adresse.")
        return call("GET", "/api/v2/search?type=accounts&resolve=true&limit=5&q=" + URLEncoder.encode("@$address", "UTF-8")).json.optJSONArray("accounts").things()
            .mapNotNull { MastoStatus.person(it, domain) }.firstOrNull { it.address == address } ?: throw mastoWrong("unbekannt", "Diese Person gibt es dort nicht.")
    }

    fun start(people: List<MastoPerson>): String = synchronized(lock) {
        val others = people.filter { it.number != me.number }.distinctBy { it.number }.ifEmpty { throw LiChatException("Mit wem?") }
        val cid = open(others); chat(cid).remove("geloescht"); save(); cid
    }

    /** Blocked from this device: address → number. All of them would need one more right. */
    val blocked: Map<String, String> get() = synchronized(lock) { kept.optJSONObject("blockiert")?.let { b -> b.keys().asSequence().associateWith { b.getString(it) } }.orEmpty() }

    /** In my whole account over there, not only in LiChat. */
    fun block(address: String, on: Boolean) {
        val number = blocked[address] ?: synchronized(lock) { chats.keys().asSequence().toList().flatMap { people(chat(it)) }.firstOrNull { it.address == address }?.number } ?: search(address).number
        call("POST", "/api/v1/accounts/$number/" + if (on) "block" else "unblock")
        synchronized(lock) { (kept.optJSONObject("blockiert") ?: JSONObject().also { kept.put("blockiert", it) }).let { if (on) it.put(address, number) else it.remove(address) }; save() }
        onChange()
    }

    // ------------------------------------------------------------------------------------------------ sending

    fun whyNot(cid: String): String? = when {
        signedOut -> "Dein Mastodon-Account ist hier abgemeldet. Melde dich neu an."
        chat(cid).has("anfrage") -> "Nimm zuerst die Anfrage an."
        people(cid).any { it.address in blocked } -> "Du hast diese Person blockiert."
        kept.optBoolean("nicht_privat") -> "Dein Server hat zuletzt eine Nachricht nicht als private angenommen. Deshalb sendet LiChat hier nichts mehr."
        else -> null
    }

    /** After [NOT_PRIVATE] nothing goes out until the person says so. */
    fun sendAnyway() = synchronized(lock) { kept.remove("nicht_privat"); save() }

    /** What goes out, or why not: the same for a new message and a changed one. */
    /** [alone]: a picture needs no words. */
    private fun fits(cid: String, text: String, alone: Boolean = false): String {
        whyNot(cid)?.let { throw mastoWrong("gesperrt", it) }
        val clean = text.trim().ifEmpty { if (alone) return ""; throw LiChatException("Leere Nachricht") }
        strangers(cid, clean).firstOrNull()?.let { throw mastoWrong("fremde_erwaehnung", "Mit „$it“ ginge die Nachricht auch an diese Person. Nimm das @ weg.") }
        val room = room(cid, clean)
        if (room < 0) throw mastoWrong("zu_lang", if (room == -1) "Das ist ein Zeichen zu lang." else "Das sind ${-room} Zeichen zu viel.")
        return clean
    }

    fun send(cid: String, text: String, replyTo: String? = null, pictures: List<MastoPhoto> = emptyList()): JSONObject? = deliver(cid, queue(cid, text, replyTo, pictures))
    fun deliver(cid: String, mid: String): JSONObject? = post(cid, mid)

    /** Into the conversation, not out yet: from here on nothing of it is lost. → its mid */
    fun queue(cid: String, text: String, replyTo: String? = null, pictures: List<MastoPhoto> = emptyList()): String {
        val clean = fits(cid, text, pictures.isNotEmpty()); val laid = lay(pictures)
        val mid = synchronized(lock) {
            val chat = chat(cid)
            val message = JSONObject().put("mid", ByteArray(8).also { SecureRandom().nextBytes(it) }.hex()).put("from", username).put("at", nowS()).put("text", clean).put("netz", MASTO_NET).put("status", "wartet")
            if (laid != null) message.put("anhaenge", laid)
            replyTo?.let { message(cid, it) }?.words("masto_id")?.takeIf { it.isNotEmpty() }?.let { message.put("bezug", it).put("gewollt", true) }
            chat.getJSONArray("messages").put(message)
            chat.remove("entwurf"); chat.remove("entwurf_antwort"); chat.remove("geloescht"); if (laid != null) bilder.drop(draftName(cid))
            quotes(chat.getJSONArray("messages").things()); save()
            message.getString("mid")
        }
        onChange()
        return mid
    }

    private fun body(cid: String, text: String) = JSONObject().put("status", people(cid).joinToString(" ") { "@" + it.address } + " " + text)

    /** What must not stay at the provider; without a connection the next fetch tries again. */
    private fun takeBack() {
        for (number in synchronized(lock) { kept.optJSONArray("zu_loeschen")?.let { a -> (0 until a.length()).map(a::getString) }.orEmpty() }) {
            try { call("DELETE", "/api/v1/statuses/$number") } catch (e: LiChatException) { if (e.reason != "unbekannt") continue }
            synchronized(lock) { kept.put("zu_loeschen", JSONArray((0 until kept.getJSONArray("zu_loeschen").length()).map { kept.getJSONArray("zu_loeschen").getString(it) }.filter { it != number })); save() }
        }
    }

    /** [patient]: waits here until the provider is done with the pictures. */
    private fun post(cid: String, mid: String, patient: Boolean = true): JSONObject? {
        val message = synchronized(lock) {
            val m = message(cid, mid) ?: return null
            if (m.words("status") != "wartet" || m.optBoolean("unterwegs")) return m
            // What it answers is settled when it leaves: what was meant, else the last one here – or it is a thread of its own over there.
            if (!m.has("bezug")) messages(cid).filter { it !== m && it.words("masto_id").isNotEmpty() && !it.optBoolean("zurueckgerufen") }.map { it.getString("masto_id") }
                .fold("") { a, b -> if (mastoNewer(b, a)) b else a }.takeIf { it.isNotEmpty() }?.let { m.put("bezug", it) }
            if (!m.has("versucht") && !m.has("anhaenge")) m.put("versucht", nowS())
            m.put("unterwegs", true); sending++; save(); m
        }
        val gone = message.words("bezug")
        val body = body(cid, message.getString("text")).put("visibility", "direct").put("allowed_mentions", JSONArray(people(cid).map { it.number }))
        if (gone.isNotEmpty()) body.put("in_reply_to_id", gone)
        var told: JSONObject? = null; var why: LiChatException? = null
        var later = false
        try { told = out(cid, message, body, patient) } catch (e: LiChatException) { why = e } catch (_: MastoNotReady) { later = true }
        if (later) { synchronized(lock) { sending--; message.remove("unterwegs"); save() }; onChange(); return message }          // the next fetch goes on
        val public = told != null && told.words("visibility") != "direct"
        // My provider does not know any of them any more: it kept the message to myself (the circle of a direct status is who is mentioned).
        val alone = told != null && !public && told.optJSONArray("mentions").things().none { it.words("id") != me.number }
        synchronized(lock) {
            sending--; message.remove("unterwegs")
            if (public || alone) (kept.optJSONArray("zu_loeschen") ?: JSONArray().also { kept.put("zu_loeschen", it) }).put(told!!.words("id"))          // written down first: it must not stay there
            when {
                public -> { message.put("status", "fehler").put("gescheitert", "nicht_privat"); kept.put("nicht_privat", true) }
                alone -> message.put("status", "fehler").put("gescheitert", "niemand")
                told != null -> {
                    message.put("status", "gesendet").put("status_um", nowS()).put("masto_id", told.words("id")); message.remove("gescheitert")
                    told.words("url").takeIf(::mastoWeb)?.let { message.put("seite", it) }
                    MastoStatus.time(told.words("created_at"))?.let { message.put("at", it) }
                    early.removeAll { it.id == told.words("id") }
                    if (message.has("anhaenge") && !arrived(message, status(told)?.message)) chat(cid).getJSONArray("messages").put(JSONObject().put("from", "").put("system", true)
                        .put("text", "Dein Anbieter hat nicht alle Bilder angenommen.").put("at", message.getLong("at")))
                    // The answer to an earlier try got lost, but the stream had told of it: it is this one.
                    chat(cid).let { c -> c.put("messages", JSONArray(c.getJSONArray("messages").things().filter { it === message || it.words("masto_id") != told.words("id") })) }
                }
                why!!.reason in setOf("nicht_erreichbar", "zu_oft") -> {}                              // waits, the same key makes sure it goes only once
                else -> message.put("status", "fehler").put("gescheitert", why.reason)
            }
            if (sending == 0) { val waited = early.toList(); early.clear(); waited.forEach { take(it) } }
            quotes(messages(cid)); save()
        }
        takeBack()
        onChange()
        if (public) throw mastoWrong("nicht_privat", NOT_PRIVATE)
        if (alone) throw mastoWrong("niemand", NOBODY)
        if (why != null && why.reason !in setOf("nicht_erreichbar", "zu_oft")) throw why
        return message
    }

    /** What still waits. The provider remembers the key for an hour; after that it could arrive twice, so the person decides. */
    private fun resend() {
        val waiting = synchronized(lock) { chats.keys().asSequence().toList().flatMap { cid -> messages(cid).filter { it.words("status") == "wartet" }.map { cid to it } } }
        for ((cid, m) in waiting) {
            if (m.has("versucht") && nowS() - m.getLong("versucht") > AGAIN_S - 60) synchronized(lock) { m.put("status", "fehler").put("gescheitert", "zu_alt"); save() }
            else try { post(cid, m.getString("mid"), patient = false) } catch (_: LiChatException) { }
        }
    }

    fun retry(cid: String, mid: String): JSONObject? {
        whyNot(cid)?.let { throw mastoWrong("gesperrt", it) }
        synchronized(lock) { message(cid, mid)?.takeIf { it.words("status") == "fehler" }?.let { m -> m.put("status", "wartet"); m.remove("gescheitert"); m.remove("versucht"); if (!m.optBoolean("gewollt")) m.remove("bezug"); save() } }
        return post(cid, mid)
    }

    /** Why a message did not go, for the line under it. */
    fun why(message: JSONObject): String = when (message.words("gescheitert")) {
        "nicht_privat" -> NOT_PRIVATE
        "niemand" -> NOBODY
        "recht_fehlt" -> NO_MEDIA
        "bild_weg" -> "Das Bild gibt es nicht mehr."
        "zu_alt" -> "LiChat weiß nicht, ob diese Nachricht angekommen ist. Sieh nach, bevor du sie noch einmal sendest."
        "abgemeldet" -> "Dein Mastodon-Account ist hier abgemeldet. Melde dich neu an."
        else -> "Dein Mastodon-Server hat die Nachricht abgelehnt."
    }

    private fun mine(cid: String, mid: String) = message(cid, mid)?.takeIf { it.optString("from") == username && it.words("masto_id").isNotEmpty() } ?: throw LiChatException("Das geht nur bei deinen eigenen gesendeten Nachrichten.")

    /** Polls and quotes are only names of a link here: changing the text would lose them. */
    fun editable(m: JSONObject) = m.optJSONArray("anhaenge").things().none { it.words("art") in setOf("umfrage", "zitat") }

    // ------------------------------------------------------------------------------------------------ pictures

    val mostPictures: Int get() = info.optInt("bilder", 4)
    val mostWords: Int get() = info.optInt("alt", 1500)
    private fun draftName(cid: String) = "entwurf $cid"
    /** What a message says in one line. */
    private fun heading(m: JSONObject) = m.words("hinweis").ifEmpty { m.words("text") }.ifEmpty { m.optJSONArray("anhaenge").things().firstOrNull()?.let { if (it.words("art") == "bild") "Foto" else "Anhang" }.orEmpty() }

    /** What waits above the input survives, sealed like the rest. */
    fun draftPhotos(cid: String): List<MastoPhoto> = bilder.kept(draftName(cid))?.let { kept -> runCatching { JSONArray(String(kept)).things().map(MastoPhoto::kept) }.getOrNull() }.orEmpty()
    fun hasDraftPhotos(cid: String) = bilder.has(draftName(cid))
    fun setDraftPhotos(cid: String, photos: List<MastoPhoto>) = if (photos.isEmpty()) bilder.drop(draftName(cid)) else bilder.keep(draftName(cid), JSONArray(photos.map { it.kept() }).toString().toByteArray())

    private fun dropPictures(m: JSONObject) = m.optJSONArray("anhaenge").things().forEach { a -> for (name in listOf("lokal", "vorschau_url", "url")) bilder.drop(a.words(name)) }

    private fun lay(pictures: List<MastoPhoto>): JSONArray? {
        if (pictures.isEmpty()) return null
        if (pictures.size > mostPictures) throw LiChatException("Höchstens $mostPictures Fotos in einer Nachricht.")
        if (pictures.any { it.jpeg.size > info.optInt("bild_groesse", MastoBilder.BYTES_MAX) }) throw LiChatException("Dieses Foto ist deinem Anbieter zu groß.")
        return JSONArray(pictures.map { p ->
            val name = "aus " + random(16); bilder.keep(name, p.jpeg)
            val size = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }.also { android.graphics.BitmapFactory.decodeByteArray(p.jpeg, 0, p.jpeg.size, it) }
            JSONObject().put("art", "bild").put("lokal", name).put("alt", p.alt.trim().take(mostWords)).put("breite", size.outWidth).put("hoehe", size.outHeight)
        })
    }

    /** All pictures of a waiting message to the provider → their numbers. What is up is remembered, so a second try does not send it twice; [again]: it does not know them any more. */
    private fun up(message: JSONObject, again: Boolean, patient: Boolean): JSONArray {
        val end = System.nanoTime() + (if (patient) MastoBilder.readyMs else 0) * 1_000_000; val numbers = JSONArray()
        for (a in message.getJSONArray("anhaenge").things()) {
            var number = if (again) "" else a.words("id"); var done = !again && a.optBoolean("oben")
            while (!done) {
                var told: JSONObject? = null
                if (number.isNotEmpty()) try { told = call("GET", "/api/v1/media/$number").json } catch (e: LiChatException) { if (e.reason != "unbekannt") throw e; number = "" }
                if (told == null) {
                    val data = bilder.kept(a.words("lokal")) ?: throw mastoWrong("bild_weg", "Das Bild gibt es nicht mehr.")
                    told = call("POST", "/api/v2/media", raw = MastoBilder.form(data, a.words("alt"))).json
                    number = told.words("id").takeIf { it.matches(Regex("[A-Za-z0-9]{1,64}")) } ?: throw mastoWrong("abgelehnt", "Dein Anbieter hat das Bild nicht angenommen.")
                    synchronized(lock) { a.put("id", number).remove("oben"); save() }
                }
                done = told.words("url").isNotEmpty()                     // 202 and 206: the number is there, the address not yet
                if (done) synchronized(lock) { a.put("oben", true); save() }
                else if (System.nanoTime() > end) throw MastoNotReady()
                else Thread.sleep(MastoBilder.askMs)
            }
            numbers.put(number)
        }
        return numbers
    }

    /** To the provider, the pictures first. What it answers may be gone by now: then it goes without. */
    private fun out(cid: String, message: JSONObject, body: JSONObject, patient: Boolean): JSONObject {
        val pictures = message.has("anhaenge"); var again = false
        while (true) {
            if (pictures) {
                try { body.put("media_ids", up(message, again, patient)) } catch (e: LiChatException) { throw if (e.status == 403) mastoWrong("recht_fehlt", NO_MEDIA) else e }
                synchronized(lock) { if (!message.has("versucht")) message.put("versucht", nowS()); save() }          // only now it can arrive twice
            }
            try { return call("POST", "/api/v1/statuses", body, key = message.getString("mid")).json } catch (e: LiChatException) {
                if (e.status == 404 && body.has("in_reply_to_id")) { body.remove("in_reply_to_id"); continue }
                if (e.status != 422 || !pictures || again) throw e
                again = true
            }
        }
    }

    /** Sent: the attachments as the provider tells them, the pictures themselves stay as they are here. → did it take all of them? */
    private fun arrived(message: JSONObject, told: JSONObject?): Boolean {
        val mine = message.optJSONArray("anhaenge").things(); val theirs = told?.optJSONArray("anhaenge").things()
        for (a in mine) {
            val there = theirs.firstOrNull { it.words("id").isNotEmpty() && it.words("id") == a.words("id") }
            if (there != null) bilder.kept(a.words("lokal"))?.let { data -> setOf(there.words("vorschau_url"), there.words("url")).forEach { bilder.keep(it, data) } }
            bilder.drop(a.words("lokal"))
        }
        if (theirs.isEmpty()) message.remove("anhaenge") else message.put("anhaenge", JSONArray(theirs))
        return theirs.size >= mine.size
    }

    /** The picture of a message as a JPEG: from this device, else from the provider. [whole]: large, for looking at it. Blocks. */
    fun picture(cid: String, mid: String, index: Int, whole: Boolean = false): ByteArray {
        val (a, asked) = synchronized(lock) { message(cid, mid)?.optJSONArray("anhaenge")?.optJSONObject(index)?.let { JSONObject(it.toString()) } to (chats.optJSONObject(cid)?.has("anfrage") == true) }
        val name = a?.words("lokal")?.ifEmpty { if (a.words("vorschau_url").isEmpty()) "" else if (whole) a.words("url") else a.words("vorschau_url") }.orEmpty()
        if (name.isEmpty()) throw LiChatException("Das Bild gibt es nicht mehr.")
        bilder.kept(name)?.let { return it }
        if (a!!.has("lokal")) throw LiChatException("Das Bild gibt es nicht mehr.")
        if (asked) throw LiChatException("Nimm zuerst die Anfrage an.")
        val data = MastoBilder.madeSafe(MastoBilder.download(name))
        synchronized(lock) {                                              // taken back while it was loading: nothing stays
            if (message(cid, mid)?.optJSONArray("anhaenge").things().any { name == it.words("url") || name == it.words("vorschau_url") }) bilder.keep(name, data)
        }
        return data
    }

    // ------------------------------------------------------------------------------------------------ changing

    fun edit(cid: String, mid: String, text: String) {
        val message = mine(cid, mid); val clean = fits(cid, text, message.has("anhaenge"))
        if (clean == message.words("text")) return
        val body = body(cid, clean).put("spoiler_text", message.words("hinweis"))
        // What is not named again is taken away over there (Michelle 28.12.).
        if (message.has("anhaenge")) call("GET", "/api/v1/statuses/" + message.getString("masto_id")).json.let { now ->
            body.put("media_ids", JSONArray(now.optJSONArray("media_attachments").things().map { it.words("id") }.filter { it.isNotEmpty() })).put("sensitive", now.optBoolean("sensitive")) }
        val told = call("PUT", "/api/v1/statuses/" + message.getString("masto_id"), body).json
        synchronized(lock) { message.put("text", clean).put("bearbeitet_am", MastoStatus.time(told.words("edited_at")) ?: nowS()); quotes(messages(cid)); save() }
        onChange()
    }

    fun unsend(cid: String, mid: String) {
        val message = mine(cid, mid)
        try { call("DELETE", "/api/v1/statuses/" + message.getString("masto_id")) } catch (e: LiChatException) { if (e.reason != "unbekannt") throw e }
        synchronized(lock) { back(message); quotes(messages(cid)); save() }
        onChange()
    }

    // ------------------------------------------------------------------------------------------------ hearing of news

    /** The host the stream may be at: my server or one below the same address, else there is none. */
    private val stream: String? get() = info.words("strom").let { url -> MastoWire.stand["strom"] ?: runCatching { URI(url) }.getOrNull()?.takeIf { it.scheme in setOf("wss", "https") && it.userInfo == null && it.port == -1 }?.host?.lowercase()
        ?.takeIf { h -> h == server || h.endsWith(".$server") || h.endsWith(".$domain") }?.let { "https://$it" } }
    @Volatile private var open: HttpURLConnection? = null
    @Volatile private var hurry = false
    /** Another network, or somebody looks: the stream is opened anew and no pause is waited for. */
    fun interrupt() { hurry = true; open?.disconnect() }

    /** Holds the stream until [stop]. Where there is none it asks now and then: often while the app is [looked] at. */
    fun listen(stop: () -> Boolean, looked: () -> Boolean, heard: (List<News>) -> Unit) {
        var pause = 5L; var none = false
        fun rest(s: Long) { val end = System.nanoTime() + s * 1_000_000_000; while (!stop() && !hurry && System.nanoTime() < end) Thread.sleep(500); hurry = false }
        while (!stop() && !signedOut) {
            try {
                val host = stream
                if (none || host == null) { heard(fetch()); now(true); pause = 5; hurry = false; val began = System.nanoTime(); while (!stop() && !hurry && System.nanoTime() - began < (if (looked()) 15 else 120) * 1_000_000_000L) Thread.sleep(500) }
                else { hurry = false; none = !hold(host, stop, heard) { pause = 5; now(true) }; if (!none) rest(pause) }
            } catch (e: LiChatException) {
                now(false, e.message); rest(maxOf(pause, e.wait)); pause = minOf(pause * 2, 300)
            } catch (e: java.io.IOException) { now(false, trouble); rest(pause); pause = minOf(pause * 2, 300) }
        }
    }

    /** → false: this server has no such stream. Opened first and fetched then, so nothing falls in between. */
    private fun hold(host: String, stop: () -> Boolean, heard: (List<News>) -> Unit, well: () -> Unit): Boolean {
        val connection = (URI("$host/api/v1/streaming/direct").toURL().openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000; readTimeout = 60_000; instanceFollowRedirects = false
            setRequestProperty("Accept", "text/event-stream"); setRequestProperty("Authorization", "Bearer " + wire.token)
        }
        open = connection
        try {
            when (val status = connection.responseCode) {
                200 -> if (connection.contentType?.startsWith("text/event-stream") != true) return false
                401 -> { heard(fetch()); throw java.io.IOException("401") }                 // whether the key is gone is found out there
                429, in 500..599 -> throw java.io.IOException("$status")
                else -> return false
            }
            heard(fetch()); well()
            var asked = System.nanoTime(); var event = ""
            val data = StringBuilder()
            connection.inputStream.bufferedReader().use { lines ->
                while (!stop()) {
                    val line = lines.readLine() ?: break
                    if (line.startsWith("event:")) event = line.substring(6).trim()
                    else if (line.startsWith("data:")) { if (data.length < 4_000_000) data.append(line.substring(5).trim()) }
                    else if (line.isEmpty() && event.isNotEmpty()) {
                        if (event == "conversation") heard(told(data.toString()))
                        event = ""; data.setLength(0)
                    }
                    if (System.nanoTime() - asked > 900_000_000_000) { heard(fetch()); asked = System.nanoTime() }
                }
            }
            return true
        } finally { open = null; connection.disconnect() }
    }

    internal fun told(data: String): List<News> {
        val conversation = runCatching { JSONObject(data) }.getOrNull() ?: return emptyList()
        val news = synchronized(lock) {
            val id = conversation.optJSONObject("last_status")?.words("id").orEmpty()
            conversation(conversation, fresh = mastoNewer(id, kept.words("stand"))).also { if (mastoNewer(id, kept.words("stand"))) kept.put("stand", id); save() }
        }
        onChange()
        return news
    }

    // ------------------------------------------------------------------------------------------------ leaving

    /** Gives the key back and deletes everything here. [onlyHere]: my provider cannot be reached, and the person wants it anyway. */
    fun leave(onlyHere: Boolean = false) {
        interrupt()
        if (!signedOut && !onlyHere) revoke(wire, info.getString("client_id"), secret.getString("client_secret"))
        synchronized(lock) { folder.deleteRecursively() }
    }
}
