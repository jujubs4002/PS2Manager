package com.ps2manager.app.core

import android.content.ContentUris
import android.content.Context
import android.database.Cursor
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.OpenableColumns
import com.ps2manager.app.workers.DriveManager
import java.io.File
import java.io.FileOutputStream
import java.net.URLDecoder
import java.util.Locale

object StorageUriResolver {

    fun resolveTreeUriToPath(context: Context, treeUri: Uri): String? {
        try {
            if (treeUri.scheme.equals("file", true)) {
                return treeUri.path
            }
            val docId = try {
                DocumentsContract.getTreeDocumentId(treeUri)
            } catch (_: Exception) {
                try {
                    DocumentsContract.getDocumentId(treeUri)
                } catch (_: Exception) {
                    null
                }
            }
            if (!docId.isNullOrEmpty()) {
                resolveDocIdToPath(context, docId)?.let { return it }
            }
            extractRawStoragePath(treeUri.toString())?.let { return it }
        } catch (_: Exception) {
        }
        return null
    }

    fun resolveFileUriToPath(context: Context, uri: Uri, copyFallbackForRead: Boolean = true): String? {
        try {
            if (uri.scheme.equals("file", true)) {
                return uri.path
            }

            if (DocumentsContract.isDocumentUri(context, uri)) {
                val authority = uri.authority ?: ""
                val docId = DocumentsContract.getDocumentId(uri)

                when (authority) {
                    "com.android.externalstorage.documents" -> {
                        resolveDocIdToPath(context, docId)?.let { return it }
                    }
                    "com.android.providers.downloads.documents" -> {
                        if (docId.startsWith("raw:")) {
                            return docId.removePrefix("raw:")
                        }
                        if (docId.startsWith("msf:")) {
                            val dispName = queryDisplayName(context, uri)
                            if (!dispName.isNullOrEmpty()) {
                                val cand = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), dispName)
                                if (cand.exists()) return cand.absolutePath
                            }
                        }
                        val numId = docId.toLongOrNull()
                        if (numId != null) {
                            val prefixes = listOf(
                                "content://downloads/public_downloads",
                                "content://downloads/my_downloads",
                                "content://downloads/all_downloads"
                            )
                            for (p in prefixes) {
                                try {
                                    val cUri = ContentUris.withAppendedId(Uri.parse(p), numId)
                                    queryDataColumn(context, cUri, null, null)?.let { path ->
                                        if (File(path).exists()) return path
                                    }
                                } catch (_: Exception) {
                                }
                            }
                        }
                        val dispName = queryDisplayName(context, uri)
                        if (!dispName.isNullOrEmpty()) {
                            val cand = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), dispName)
                            if (cand.exists()) return cand.absolutePath
                        }
                    }
                    "com.android.providers.media.documents" -> {
                        val parts = docId.split(":")
                        if (parts.size >= 2) {
                            val type = parts[0]
                            val id = parts[1]
                            val contentUri: Uri? = when (type) {
                                "image" -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                                "video" -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                                "audio" -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
                                else -> MediaStore.Files.getContentUri("external")
                            }
                            if (contentUri != null) {
                                queryDataColumn(context, contentUri, "_id=?", arrayOf(id))?.let { path ->
                                    if (File(path).exists()) return path
                                }
                            }
                        }
                    }
                }
            }

            // Direct _data query for third-party file manager content:// URIs
            queryDataColumn(context, uri, null, null)?.let { path ->
                if (path.startsWith("/")) return path
            }

            // Inspect URI string for embedded /storage/... or /sdcard/... path (common in third-party file managers)
            extractRawStoragePath(URLDecoder.decode(uri.toString(), "UTF-8"))?.let { return it }

            // Check if display name exists in active USB drive or Downloads
            val dispName = queryDisplayName(context, uri)
            if (!dispName.isNullOrEmpty()) {
                val activeUsb = DriveManager.getPrimaryUsbMountpoint()
                val searchFolders = mutableListOf<File>()
                if (!activeUsb.isNullOrEmpty()) {
                    val usbRoot = File(activeUsb)
                    searchFolders.add(usbRoot)
                    DriveManager.OPL_FOLDERS.forEach { searchFolders.add(File(usbRoot, it)) }
                }
                searchFolders.add(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS))
                searchFolders.add(Environment.getExternalStorageDirectory())
                for (dir in searchFolders) {
                    val cand = File(dir, dispName)
                    if (cand.exists()) return cand.absolutePath
                }

                // If creating a new file via ACTION_CREATE_DOCUMENT, resolve its parent folder or Downloads
                if (!copyFallbackForRead) {
                    val baseDir = if (!activeUsb.isNullOrEmpty()) File(activeUsb)
                    else Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                    baseDir.mkdirs()
                    return File(baseDir, dispName).absolutePath
                }
            }

            // Fallback for read-only virtual provider URIs: stream to app cache
            if (copyFallbackForRead) {
                val name = (dispName ?: "imported_${System.currentTimeMillis()}.bin").replace(Regex("[^a-zA-Z0-9._\\- ]"), "_")
                val cacheTarget = File(context.cacheDir, name)
                context.contentResolver.openInputStream(uri)?.use { inp ->
                    FileOutputStream(cacheTarget).use { out ->
                        inp.copyTo(out, 512 * 1024)
                    }
                }
                if (cacheTarget.exists() && cacheTarget.length() > 0L) {
                    return cacheTarget.absolutePath
                }
            }
        } catch (_: Exception) {
        }
        return null
    }

    private fun resolveDocIdToPath(context: Context, docId: String): String? {
        if (docId.startsWith("raw:")) {
            return docId.removePrefix("raw:")
        }
        val split = docId.split(":", limit = 2)
        val type = split[0]
        val relPath = if (split.size > 1) split[1].trimStart('/') else ""

        if (type.equals("primary", true)) {
            val base = Environment.getExternalStorageDirectory().absolutePath
            return if (relPath.isEmpty()) base else "$base/$relPath"
        }
        if (type.equals("home", true)) {
            val base = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS).absolutePath
            return if (relPath.isEmpty()) base else "$base/$relPath"
        }

        // USB OTG or MicroSD volume UUID (e.g. "1A2B-3C4D")
        DriveManager.registerDiscoveredUsbUuid(type)
        val candidates = mutableListOf(
            "/storage/$type",
            "/mnt/media_rw/$type",
            "/storage/usb/$type",
            "/mnt/runtime/default/$type"
        )
        try {
            val sm = context.getSystemService(Context.STORAGE_SERVICE) as? StorageManager
            sm?.storageVolumes?.forEach { vol ->
                val uuid = vol.uuid
                if (uuid != null && uuid.equals(type, true)) {
                    getVolumePath(vol)?.let { candidates.add(0, it) }
                }
            }
        } catch (_: Exception) {
        }

        for (root in candidates) {
            val f = File(root)
            if (f.exists()) {
                return if (relPath.isEmpty()) f.absolutePath else "${f.absolutePath}/$relPath"
            }
        }
        return "/storage/$type" + (if (relPath.isEmpty()) "" else "/$relPath")
    }

    fun getVolumePath(vol: android.os.storage.StorageVolume): String? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                vol.directory?.absolutePath?.takeIf { it.isNotBlank() }?.let { return it }
            } catch (_: Exception) {
            }
        }
        for (methodName in listOf("getPath", "getInternalPath")) {
            try {
                val m = vol.javaClass.getMethod(methodName)
                val p = m.invoke(vol) as? String
                if (!p.isNullOrBlank()) return p
            } catch (_: Exception) {
            }
        }
        for (fieldName in listOf("mPath", "mInternalPath")) {
            try {
                val f = vol.javaClass.getDeclaredField(fieldName)
                f.isAccessible = true
                val v = f.get(vol)
                val p = when (v) {
                    is File -> v.absolutePath
                    is String -> v
                    else -> v?.toString()
                }
                if (!p.isNullOrBlank()) return p
            } catch (_: Exception) {
            }
        }
        val uuid = try { vol.uuid } catch (_: Exception) { null }
        if (!uuid.isNullOrBlank()) {
            return "/storage/$uuid"
        }
        return null
    }

    private fun extractRawStoragePath(decodedUriStr: String): String? {
        val markers = listOf("/storage/", "/sdcard/", "/mnt/media_rw/")
        for (mk in markers) {
            val idx = decodedUriStr.indexOf(mk)
            if (idx >= 0) {
                val sub = decodedUriStr.substring(idx).substringBefore('?').substringBefore('#')
                if (File(sub).exists() || File(sub).parentFile?.exists() == true) {
                    return sub
                }
            }
        }
        return null
    }

    private fun queryDataColumn(context: Context, uri: Uri, selection: String?, selectionArgs: Array<String>?): String? {
        var cursor: Cursor? = null
        return try {
            cursor = context.contentResolver.query(uri, arrayOf("_data"), selection, selectionArgs, null)
            if (cursor != null && cursor.moveToFirst()) {
                val idx = cursor.getColumnIndex("_data")
                if (idx >= 0) cursor.getString(idx) else null
            } else null
        } catch (_: Exception) {
            null
        } finally {
            try { cursor?.close() } catch (_: Exception) {}
        }
    }

    private fun queryDisplayName(context: Context, uri: Uri): String? {
        var cursor: Cursor? = null
        return try {
            cursor = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            if (cursor != null && cursor.moveToFirst()) {
                val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (idx >= 0) cursor.getString(idx) else null
            } else null
        } catch (_: Exception) {
            null
        } finally {
            try { cursor?.close() } catch (_: Exception) {}
        }
    }
}
