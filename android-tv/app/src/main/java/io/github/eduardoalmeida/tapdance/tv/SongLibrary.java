package io.github.eduardoalmeida.tapdance.tv;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Finds songs on the device.
 *
 * A song is a folder with its audio file and one or more tap scripts
 * ({@code <name>.<level>.tap.json}), as written by {@code tapdance export}.
 * Folders are searched in:
 * <ul>
 *   <li>{@code /sdcard/TapDance} ({@code tapdance export --adb} copies there; needs the
 *       storage permission),</li>
 *   <li>the app's own folder {@code Android/data/<package>/files/songs},</li>
 *   <li>folders the user picked with the system folder picker (e.g. a USB drive).</li>
 * </ul>
 */
final class SongLibrary {
    private static final String PREFS = "library";
    private static final String KEY_TREES = "trees";
    private static final Pattern SCRIPT = Pattern.compile("^(.*)\\.([A-Za-z]+)\\.tap\\.json$");
    private static final List<String> AUDIO_EXT = Arrays.asList("wav", "flac", "m4a", "mp3", "ogg", "opus", "webm", "aac");
    private static final List<String> LEVEL_ORDER = Arrays.asList("beginner", "intermediate", "advanced");

    private final Context ctx;
    private final Map<String, Song> songs = new LinkedHashMap<>();
    final List<String> problems = new ArrayList<>();

    SongLibrary(Context ctx) {
        this.ctx = ctx.getApplicationContext();
    }

    // ------------------------------------------------------------------ model
    static final class Song {
        String id;
        String title;
        Node audio;
        final Map<String, Node> scripts = new LinkedHashMap<>(); // level -> script, in level order
        double tempo;
        double duration;
    }

    /** A file or folder, either a plain file or a document of a picked folder. */
    interface Node {
        String name();

        boolean isDir();

        List<Node> list();

        long length();

        /** Opens the file positioned at {@code offset}. */
        InputStream open(long offset) throws IOException;
    }

    // ------------------------------------------------------------------ folders
    static File publicFolder() {
        return new File(android.os.Environment.getExternalStorageDirectory(), "TapDance");
    }

    File appFolder() {
        File dir = new File(ctx.getExternalFilesDir(null), "songs");
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        return dir;
    }

    List<Uri> trees() {
        List<Uri> out = new ArrayList<>();
        for (String s : prefs().getStringSet(KEY_TREES, Collections.emptySet())) out.add(Uri.parse(s));
        return out;
    }

    void addTree(Uri tree) {
        Set<String> set = new HashSet<>(prefs().getStringSet(KEY_TREES, Collections.emptySet()));
        set.add(tree.toString());
        prefs().edit().putStringSet(KEY_TREES, set).apply();
    }

    void forgetTrees(Context c) {
        for (Uri u : trees()) {
            try {
                c.getContentResolver().releasePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (SecurityException ignored) {
                // permission already gone
            }
        }
        prefs().edit().remove(KEY_TREES).apply();
    }

    static String describe(Uri tree) {
        String id = DocumentsContract.getTreeDocumentId(tree); // e.g. "primary:Music/TapDance" or "1A2B-3C4D:songs"
        int colon = id.indexOf(':');
        String vol = colon < 0 ? id : id.substring(0, colon);
        String path = colon < 0 ? "" : id.substring(colon + 1);
        return ("primary".equals(vol) ? "Internal storage" : "Drive " + vol) + "/" + path;
    }

    private SharedPreferences prefs() {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // ------------------------------------------------------------------ scanning
    synchronized List<Song> scan() {
        songs.clear();
        problems.clear();
        File pub = publicFolder();
        if (pub.isDirectory()) {
            // Android 11+ without "All files access" shows the folder as empty instead of failing.
            boolean blocked = android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.R
                    ? !android.os.Environment.isExternalStorageManager() : pub.listFiles() == null;
            if (blocked) problems.add("no access to " + pub + " (allow \"All files access\" for Tap Dance,"
                    + " or run: adb shell appops set --uid " + ctx.getPackageName() + " MANAGE_EXTERNAL_STORAGE allow)");
            else scanFolder(new FileNode(pub), 0);
        }
        scanFolder(new FileNode(appFolder()), 0);
        for (Uri tree : trees()) {
            try {
                scanFolder(TreeNode.root(ctx.getContentResolver(), tree), 0);
            } catch (RuntimeException e) {
                problems.add("Can't read " + describe(tree) + ": " + e.getMessage());
            }
        }
        return new ArrayList<>(songs.values());
    }

    synchronized Song get(String id) {
        if (songs.isEmpty()) scan();
        return songs.get(id);
    }

    private void scanFolder(Node folder, int depth) {
        List<Node> children = folder.list();
        Map<String, List<Node>> byStem = new TreeMap<>();
        for (Node n : children) {
            if (n.isDir()) continue;
            Matcher m = SCRIPT.matcher(n.name());
            if (m.matches()) byStem.computeIfAbsent(m.group(1), k -> new ArrayList<>()).add(n);
        }
        for (Map.Entry<String, List<Node>> e : byStem.entrySet()) {
            try {
                addSong(e.getKey(), e.getValue(), children);
            } catch (Exception ex) {
                problems.add(e.getKey() + ": " + ex.getMessage());
                Log.w(MainActivity.TAG, "skipping " + e.getKey(), ex);
            }
        }
        if (depth < 3) {
            for (Node n : children) if (n.isDir()) scanFolder(n, depth + 1);
        }
    }

    private void addSong(String stem, List<Node> scriptNodes, List<Node> siblings) throws IOException, org.json.JSONException {
        Song song = new Song();
        Map<String, Node> byLevel = new TreeMap<>((a, b) -> {
            int ia = LEVEL_ORDER.indexOf(a), ib = LEVEL_ORDER.indexOf(b);
            return ia != ib ? Integer.compare(ia < 0 ? 99 : ia, ib < 0 ? 99 : ib) : a.compareTo(b);
        });
        JSONObject first = null;
        for (Node n : scriptNodes) {
            Matcher m = SCRIPT.matcher(n.name());
            if (m.matches()) byLevel.put(m.group(2).toLowerCase(Locale.ROOT), n);
        }
        first = readJson(byLevel.values().iterator().next());
        JSONObject meta = first.getJSONObject("song");
        song.title = meta.optString("title", stem);
        song.tempo = meta.optDouble("tempo", 0);
        song.duration = meta.optDouble("duration", 0);
        song.audio = findAudio(stem, meta.optString("file", ""), siblings);
        if (song.audio == null) throw new IOException("audio file not found next to the scripts");
        song.scripts.putAll(byLevel);
        song.id = "s" + songs.size();
        songs.put(song.id, song);
    }

    private static Node findAudio(String stem, String storedPath, List<Node> siblings) {
        String base = storedPath.replace('\\', '/');
        base = base.substring(base.lastIndexOf('/') + 1);
        Node sameStem = null, any = null;
        for (Node n : siblings) {
            if (n.isDir()) continue;
            String name = n.name();
            if (!base.isEmpty() && name.equalsIgnoreCase(base)) return n;
            int dot = name.lastIndexOf('.');
            if (dot < 0 || !AUDIO_EXT.contains(name.substring(dot + 1).toLowerCase(Locale.ROOT))) continue;
            if (name.substring(0, dot).equalsIgnoreCase(stem)) sameStem = n;
            if (any == null) any = n;
        }
        return sameStem != null ? sameStem : any;
    }

    static JSONObject readJson(Node n) throws IOException, org.json.JSONException {
        try (InputStream in = n.open(0)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[64 * 1024];
            int r;
            while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            return new JSONObject(new String(out.toByteArray(), StandardCharsets.UTF_8));
        }
    }

    // ------------------------------------------------------------------ nodes
    static final class FileNode implements Node {
        private final File f;

        FileNode(File f) {
            this.f = f;
        }

        public String name() {
            return f.getName();
        }

        public boolean isDir() {
            return f.isDirectory();
        }

        public long length() {
            return f.length();
        }

        public List<Node> list() {
            List<Node> out = new ArrayList<>();
            File[] fs = f.listFiles();
            if (fs != null) for (File c : fs) out.add(new FileNode(c));
            return out;
        }

        public InputStream open(long offset) throws IOException {
            FileInputStream in = new FileInputStream(f);
            in.getChannel().position(offset);
            return in;
        }
    }

    /** A document inside a folder picked with the system picker (Storage Access Framework). */
    static final class TreeNode implements Node {
        private final ContentResolver cr;
        private final Uri tree;
        private final String docId, name, mime;
        private final long size;

        private TreeNode(ContentResolver cr, Uri tree, String docId, String name, String mime, long size) {
            this.cr = cr;
            this.tree = tree;
            this.docId = docId;
            this.name = name;
            this.mime = mime;
            this.size = size;
        }

        static TreeNode root(ContentResolver cr, Uri tree) {
            return new TreeNode(cr, tree, DocumentsContract.getTreeDocumentId(tree), "", DocumentsContract.Document.MIME_TYPE_DIR, 0);
        }

        public String name() {
            return name;
        }

        public boolean isDir() {
            return DocumentsContract.Document.MIME_TYPE_DIR.equals(mime);
        }

        public long length() {
            return size;
        }

        public List<Node> list() {
            List<Node> out = new ArrayList<>();
            Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId);
            String[] cols = {DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                    DocumentsContract.Document.COLUMN_MIME_TYPE, DocumentsContract.Document.COLUMN_SIZE};
            try (Cursor c = cr.query(children, cols, null, null, null)) {
                while (c != null && c.moveToNext()) {
                    out.add(new TreeNode(cr, tree, c.getString(0), c.getString(1), c.getString(2), c.isNull(3) ? 0 : c.getLong(3)));
                }
            }
            return out;
        }

        public InputStream open(long offset) throws IOException {
            Uri doc = DocumentsContract.buildDocumentUriUsingTree(tree, docId);
            ParcelFileDescriptor pfd = cr.openFileDescriptor(doc, "r");
            if (pfd == null) throw new IOException("can't open " + name);
            FileInputStream in = new ParcelFileDescriptor.AutoCloseInputStream(pfd);
            in.getChannel().position(offset);
            return in;
        }
    }
}
