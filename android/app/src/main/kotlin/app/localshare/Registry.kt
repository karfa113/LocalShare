package app.localshare

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.webkit.MimeTypeMap
import org.json.JSONArray
import org.json.JSONObject
import java.io.FileNotFoundException
import java.util.Locale

class ShareException(val status: Int, val code: String, override val message: String) : Exception(message)

class SharedFile(
    val id: String, val shareId: String, val name: String, val ext: String, val mime: String,
    @Volatile var size: Long, @Volatile var mtime: Long, val folderId: String?, val relDir: String, val uri: Uri,
    @Volatile var status: String = "available", @Volatile var error: String? = null,
)
class FolderNode(val id: String, val shareId: String, val name: String, val parentId: String)
class Share(val id: String, val kind: String, val name: String, val uri: Uri, val added: Long) {
    @Volatile var status = "available"; @Volatile var error: String? = null; @Volatile var fileCount = 0
    var folderId: String? = null; var fileId: String? = null
}

/**
 * ANDROID: files are referenced by Storage Access Framework content:// URIs, never by filesystem paths.
 * Access survives restarts through persistable URI permissions; if the user revokes a grant (or the SD card/USB
 * drive disappears) the item turns "unavailable" instead of crashing the server.
 */
class Registry(private val ctx: Context, private val prefs: SharedPreferences, private val emit: (String, Map<String, Any?>, Boolean) -> Unit) {
    private val cr = ctx.contentResolver
    private val secret: ByteArray = (prefs.getString("secret", null) ?: Crypto.token(32).also { prefs.edit().putString("secret", it).apply() }).toByteArray()
    val shares = LinkedHashMap<String, Share>()
    val files = LinkedHashMap<String, SharedFile>()
    val folders = LinkedHashMap<String, FolderNode>()
    private val folderDirs = HashMap<String, MutableList<String>>()
    private val folderFiles = HashMap<String, MutableList<String>>()
    private val excluded = HashSet<String>(prefs.getStringSet("excluded", emptySet()) ?: emptySet())

    private fun id(vararg p: String) = Crypto.hmacId(secret, *p)

    // ---- persistence ------------------------------------------------------------------------------
    private fun persist() {
        val arr = JSONArray()
        for (s in shares.values) arr.put(JSONObject().put("id", s.id).put("kind", s.kind).put("uri", s.uri.toString()).put("name", s.name).put("added", s.added))
        prefs.edit().putString("shares", arr.toString()).putStringSet("excluded", excluded).apply()
    }
    @Synchronized fun load() {
        val arr = JSONArray(prefs.getString("shares", "[]"))
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            val s = Share(o.getString("id"), o.getString("kind"), o.getString("name"), Uri.parse(o.getString("uri")), o.getLong("added"))
            shares[s.id] = s
            index(s)
        }
    }

    private fun hasGrant(uri: Uri) = cr.persistedUriPermissions.any { it.isReadPermission && (it.uri == uri || uri.toString().startsWith(it.uri.toString())) }

    // ---- registration -------------------------------------------------------------------------------------
    /** [uris] are content:// URIs handed over by the SAF pickers in MainActivity (which already took persistable permission). */
    @Synchronized fun add(uris: List<String>, folder: Boolean): JSONObject {
        val added = JSONArray(); val dups = JSONArray(); val errs = JSONArray()
        for (raw in uris) {
            try {
                val uri = Uri.parse(raw)
                if (uri.scheme != "content") throw ShareException(400, "bad_uri", "Only content:// documents from the system picker can be shared on Android")
                val sid = id("share", if (folder) "folder" else "file", raw)
                shares[sid]?.let { dups.put(pub(it)); return@let }
                if (shares.containsKey(sid)) continue
                if (!hasGrant(uri)) throw ShareException(403, "permission_denied", "No persistent access to this item. Pick it again.")
                val name = if (folder) treeName(uri) else queryName(uri) ?: throw ShareException(404, "not_found", "Item not found")
                val s = Share(sid, if (folder) "folder" else "file", name, uri, System.currentTimeMillis() / 1000)
                shares[sid] = s; index(s); persist()
                added.put(pub(s)); emit(if (folder) "folder_added" else "file_added", mapOf("share_id" to sid, "name" to name), false)
            } catch (e: ShareException) {
                errs.put(JSONObject().put("path_hint", raw.substringAfterLast('/').take(40)).put("code", e.code).put("message", e.message))
            } catch (e: Exception) {
                errs.put(JSONObject().put("path_hint", "item").put("code", "bad_uri").put("message", e.message ?: "Could not add"))
            }
        }
        return JSONObject().put("added", added).put("duplicates", dups).put("errors", errs)
    }

    private fun treeName(tree: Uri): String = try {
        val doc = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        queryName(doc) ?: "Folder"
    } catch (e: Exception) { "Folder" }

    private fun queryName(uri: Uri): String? = try {
        cr.query(uri, arrayOf(Document.COLUMN_DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
    } catch (e: Exception) { null }

    // ---- indexing --------------------------------------------------------------------------------------------------
    private fun dropIndex(shareId: String) {
        files.values.removeAll { it.shareId == shareId }
        val gone = folders.values.filter { it.shareId == shareId }.map { it.id }
        gone.forEach { folders.remove(it); folderDirs.remove(it); folderFiles.remove(it) }
    }

    @Synchronized private fun index(s: Share) {
        dropIndex(s.id)
        if (!hasGrant(s.uri)) { s.status = "unavailable"; s.error = "permission_denied"; return }
        if (s.kind == "file") indexSingle(s) else indexTree(s)
    }

    private fun indexSingle(s: Share) {
        val fid = id("file", s.id); s.fileId = fid
        var size = 0L; var mtime = 0L; var mime: String? = null; var err: String? = null
        try {
            cr.query(s.uri, arrayOf(Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_MIME_TYPE), null, null, null)?.use {
                if (it.moveToFirst()) { size = it.getLong(0); mtime = it.getLong(1) / 1000; mime = it.getString(2) } else err = "file_missing"
            } ?: run { err = "file_missing" }
        } catch (e: SecurityException) { err = "permission_denied" } catch (e: Exception) { err = "file_inaccessible" }
        val ext = s.name.substringAfterLast('.', "").lowercase(Locale.ROOT)
        files[fid] = SharedFile(fid, s.id, s.name, ext, pickMime(mime, ext), size, mtime, null, "", s.uri, if (err == null) "available" else "unavailable", err)
        s.fileCount = 1; s.status = if (err == null) "available" else "unavailable"; s.error = err
    }

    private fun indexTree(s: Share) {
        val rootId = id("folder", s.id, ""); s.folderId = rootId
        folders[rootId] = FolderNode(rootId, s.id, s.name, "root"); folderDirs[rootId] = mutableListOf(); folderFiles[rootId] = mutableListOf()
        var count = 0
        try {
            val stack = ArrayDeque<Triple<String, String, String>>() // docId, relPath, folderNodeId
            stack.add(Triple(DocumentsContract.getTreeDocumentId(s.uri), "", rootId))
            while (stack.isNotEmpty()) {
                val (docId, rel, nodeId) = stack.removeLast()
                val children = DocumentsContract.buildChildDocumentsUriUsingTree(s.uri, docId)
                val cols = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED)
                cr.query(children, cols, null, null, null)?.use { c ->
                    while (c.moveToNext()) {
                        val cid = c.getString(0); val name = c.getString(1) ?: continue; val mime = c.getString(2)
                        if (name.startsWith(".") && !prefs.getBoolean("include_hidden", false)) continue
                        val childRel = if (rel.isEmpty()) name else "$rel/$name"
                        if (mime == Document.MIME_TYPE_DIR) {
                            val nid = id("folder", s.id, childRel)
                            folders[nid] = FolderNode(nid, s.id, name, nodeId); folderDirs[nid] = mutableListOf(); folderFiles[nid] = mutableListOf()
                            folderDirs[nodeId]!!.add(nid); stack.add(Triple(cid, childRel, nid))
                        } else {
                            val fid = id("file", s.id, childRel)
                            if (fid in excluded) continue
                            val ext = name.substringAfterLast('.', "").lowercase(Locale.ROOT)
                            files[fid] = SharedFile(fid, s.id, name, ext, pickMime(mime, ext), if (c.isNull(3)) 0 else c.getLong(3), c.getLong(4) / 1000, nodeId, rel,
                                DocumentsContract.buildDocumentUriUsingTree(s.uri, cid))
                            folderFiles[nodeId]!!.add(fid); count++
                        }
                    }
                } ?: throw FileNotFoundException()
            }
            s.status = "available"; s.error = null
        } catch (e: SecurityException) { s.status = "unavailable"; s.error = "permission_denied" }
        catch (e: FileNotFoundException) { s.status = "unavailable"; s.error = "folder_missing" }
        catch (e: Exception) { s.status = "unavailable"; s.error = "file_inaccessible" }
        s.fileCount = count
    }

    @Synchronized fun refresh(shareId: String?, resetExclusions: Boolean) {
        if (resetExclusions) { excluded.clear(); persist() }
        val targets = if (shareId != null) listOf(shares[shareId] ?: throw ShareException(404, "not_found", "Unknown share")) else shares.values.toList()
        for (s in targets) {
            index(s)
            val event = when {
                s.kind == "folder" -> "folder_refreshed"
                s.status != "available" -> "file_unavailable"
                else -> "folder_refreshed"
            }
            emit(event, mapOf("share_id" to s.id, "name" to s.name), false)
        }
    }

    @Synchronized fun remove(shareId: String) {
        val s = shares.remove(shareId) ?: throw ShareException(404, "not_found", "Unknown share")
        dropIndex(shareId); persist()
        // release the persisted grant: we no longer need it
        try { cr.releasePersistableUriPermission(s.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) {}
        emit(if (s.kind == "folder") "folder_removed" else "file_removed", mapOf("share_id" to shareId, "name" to s.name), false)
    }
    @Synchronized fun clear() { shares.keys.toList().forEach { remove(it) }; excluded.clear(); persist() }
    @Synchronized fun unshareFile(fileId: String) {
        val f = files[fileId] ?: throw ShareException(404, "not_found", "Unknown file")
        val s = shares[f.shareId]
        if (s != null && s.kind == "file") { remove(s.id); return }
        excluded.add(fileId); files.remove(fileId); folderFiles[f.folderId]?.remove(fileId); s?.let { it.fileCount = maxOf(0, it.fileCount - 1) }; persist()
        emit("file_removed", mapOf("file_id" to fileId, "name" to f.name), false)
    }

    // ---- request-time access ---------------------------------------------------------------------------------------------------
    fun lookup(fileId: String): SharedFile {
        if (!Regex("^[0-9a-f]{20}$").matches(fileId)) throw ShareException(404, "not_found", "File not found")
        return files[fileId] ?: throw ShareException(404, "not_found", "File not found")
    }

    /** Opens the ORIGINAL document (nothing is copied) and verifies it is still readable. Caller closes the descriptor. */
    fun open(f: SharedFile): android.os.ParcelFileDescriptor {
        try {
            if (!hasGrant(f.uri)) throw SecurityException()
            val pfd = cr.openFileDescriptor(f.uri, "r") ?: throw FileNotFoundException()
            if (pfd.statSize >= 0) { f.size = pfd.statSize }
            mark(f, "available", null); return pfd
        } catch (e: FileNotFoundException) { mark(f, "unavailable", "file_missing"); throw ShareException(404, "file_missing", "The original file was moved, renamed or deleted on this phone.") }
        catch (e: SecurityException) { mark(f, "unavailable", "permission_denied"); throw ShareException(403, "permission_denied", "Access to this file was revoked in Android settings. Share it again.") }
        catch (e: IllegalArgumentException) { mark(f, "unavailable", "file_missing"); throw ShareException(404, "file_missing", "The storage holding this file is not available (SD card or USB drive removed?).") }
        catch (e: java.io.IOException) { mark(f, "unavailable", "file_inaccessible"); throw ShareException(503, "file_inaccessible", "The file is temporarily inaccessible.") }
    }
    private fun mark(f: SharedFile, status: String, err: String?) {
        val changed = f.status != status || f.error != err; f.status = status; f.error = err
        if (changed && status != "available") emit("file_unavailable", mapOf("file_id" to f.id, "name" to f.name, "reason" to err), false)
    }

    // ---- serialisation (never includes the URI) ------------------------------------------------------------------------------------
    fun pub(s: Share) = JSONObject().put("id", s.id).put("kind", s.kind).put("name", s.name).put("added", s.added).put("status", s.status)
        .put("error", s.error ?: JSONObject.NULL).put("file_count", s.fileCount).put("folder_id", s.folderId ?: JSONObject.NULL).put("file_id", s.fileId ?: JSONObject.NULL).put("truncated", false)
    fun pub(f: SharedFile) = JSONObject().put("type", "file").put("id", f.id).put("name", f.name).put("ext", f.ext).put("mime", f.mime).put("size", f.size)
        .put("mtime", f.mtime).put("category", category(f.mime, f.ext)).put("status", f.status).put("error", f.error ?: JSONObject.NULL).put("rel_dir", f.relDir)
    private fun pub(n: FolderNode): JSONObject {
        val s = shares[n.shareId]
        return JSONObject().put("type", "folder").put("id", n.id).put("name", n.name).put("share_id", n.shareId)
            .put("item_count", (folderDirs[n.id]?.size ?: 0) + (folderFiles[n.id]?.size ?: 0)).put("status", s?.status ?: "unavailable")
            .put("error", s?.error ?: JSONObject.NULL).put("is_share_root", n.parentId == "root")
    }

    fun metadata(f: SharedFile): JSONObject {
        val d = pub(f)
        val ok = category(f.mime, f.ext).let { it == "video" || it == "audio" }
        d.put("playback", JSONObject().put("playable", if (ok) JSONObject.NULL else true).put("note", if (ok) "Original file is streamed without transcoding; browser support for the container and codecs varies." else JSONObject.NULL))
        d.put("parent_folder_id", f.folderId ?: "root")
        val subs = JSONArray()
        if (category(f.mime, f.ext) == "video" && f.folderId != null) {
            val stem = f.name.substringBeforeLast('.').lowercase(Locale.ROOT)
            for (sid in folderFiles[f.folderId] ?: emptyList<String>()) {
                val sf = files[sid] ?: continue
                if ((sf.ext == "srt" || sf.ext == "vtt") && sf.name.lowercase(Locale.ROOT).startsWith(stem))
                    subs.put(JSONObject().put("id", sf.id).put("label", sf.name.substringBeforeLast('.').drop(stem.length).trim(' ', '.', '_', '-').ifEmpty { "Subtitles" }).put("format", sf.ext))
            }
        }
        return d.put("subtitles", subs)
    }

    fun counts() = JSONObject().put("shares", shares.size).put("files", files.size).put("folders", shares.values.count { it.kind == "folder" }).put("unavailable", files.values.count { it.status != "available" })

    @Synchronized fun list(folderId: String, q: String, type: String, sort: String, order: String, page: Int, pageSize: Int, recursive: Boolean): JSONObject {
        var fo: List<FolderNode>; var fi: List<SharedFile>; val info: JSONObject
        fun subFiles(root: String): List<SharedFile> { val out = ArrayList<SharedFile>(); val st = ArrayDeque(listOf(root)); while (st.isNotEmpty()) { val n = st.removeLast(); folderFiles[n]?.forEach { files[it]?.let(out::add) }; folderDirs[n]?.let(st::addAll) }; return out }
        fun subFolders(root: String): List<FolderNode> { val out = ArrayList<FolderNode>(); val st = ArrayDeque(folderDirs[root] ?: emptyList<String>()); while (st.isNotEmpty()) { val n = st.removeLast(); folders[n]?.let(out::add); folderDirs[n]?.let(st::addAll) }; return out }
        if (folderId == "root") {
            fo = shares.values.filter { it.kind == "folder" }.mapNotNull { folders[it.folderId] }
            fi = shares.values.filter { it.kind == "file" }.mapNotNull { files[it.fileId] }
            if (recursive) { val roots = fo; fo = fo + roots.flatMap { subFolders(it.id) }; fi = fi + roots.flatMap { subFiles(it.id) } }
            info = JSONObject().put("id", "root").put("name", "Shared").put("parent_id", JSONObject.NULL)
        } else {
            val node = folders[folderId] ?: throw ShareException(404, "not_found", "Folder not found")
            if (recursive) { fo = subFolders(folderId); fi = subFiles(folderId) }
            else { fo = (folderDirs[folderId] ?: emptyList<String>()).mapNotNull { folders[it] }; fi = (folderFiles[folderId] ?: emptyList<String>()).mapNotNull { files[it] } }
            info = JSONObject().put("id", node.id).put("name", node.name).put("parent_id", node.parentId)
        }
        val ql = q.trim().lowercase(Locale.ROOT)
        if (ql.isNotEmpty()) { fo = fo.filter { ql in it.name.lowercase(Locale.ROOT) }; fi = fi.filter { ql in it.name.lowercase(Locale.ROOT) } }
        if (type.isNotEmpty() && type != "all") { if (type == "folder") fi = emptyList() else { fo = emptyList(); fi = fi.filter { category(it.mime, it.ext) == type } } }
        val cmp: Comparator<SharedFile> = when (sort) { "size" -> compareBy { it.size }; "modified" -> compareBy { it.mtime }; "type" -> compareBy<SharedFile> { it.ext }.thenBy { it.name.lowercase(Locale.ROOT) }; else -> compareBy { it.name.lowercase(Locale.ROOT) } }
        fi = fi.sortedWith(if (order == "desc") cmp.reversed() else cmp)
        fo = fo.sortedBy { it.name.lowercase(Locale.ROOT) }
        val all = fo.map { pub(it) } + fi.map { pub(it) }
        val pages = maxOf(1, (all.size + pageSize - 1) / pageSize); val p = page.coerceIn(1, pages)
        val items = JSONArray(); all.drop((p - 1) * pageSize).take(pageSize).forEach(items::put)
        val crumbs = JSONArray().put(JSONObject().put("id", "root").put("name", "Shared"))
        if (folderId != "root") { val chain = ArrayList<FolderNode>(); var cur = folders[folderId]; while (cur != null) { chain.add(cur); cur = folders[cur.parentId] }; chain.reversed().forEach { crumbs.put(JSONObject().put("id", it.id).put("name", it.name)) } }
        return JSONObject().put("folder", info).put("breadcrumbs", crumbs).put("items", items).put("total", all.size).put("total_folders", fo.size).put("total_files", fi.size)
            .put("page", p).put("page_size", pageSize).put("pages", pages)
    }

    companion object {
        fun pickMime(provider: String?, ext: String): String {
            if (!provider.isNullOrEmpty() && provider != "application/octet-stream") return provider
            return MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: when (ext) { "mkv" -> "video/x-matroska"; "flac" -> "audio/flac"; "srt" -> "application/x-subrip"; "vtt" -> "text/vtt"; else -> "application/octet-stream" }
        }
        fun category(mime: String, ext: String): String = when {
            mime.startsWith("video/") -> "video"; mime.startsWith("audio/") -> "audio"; mime.startsWith("image/") -> "image"
            mime == "application/pdf" || mime.startsWith("text/") || "officedocument" in mime || ext in setOf("doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md", "csv", "epub") -> "document"
            ext in setOf("zip", "rar", "7z", "tar", "gz", "iso") || "zip" in mime -> "archive"; else -> "other"
        }
        fun inlineSafe(mime: String) = mime.startsWith("video/") || mime.startsWith("audio/") || mime.startsWith("image/") || mime in setOf("application/pdf", "text/plain", "text/vtt")
    }
}
