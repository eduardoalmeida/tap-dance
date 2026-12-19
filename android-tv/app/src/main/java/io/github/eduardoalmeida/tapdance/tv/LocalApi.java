package io.github.eduardoalmeida.tapdance.tv;

import android.net.Uri;
import android.util.Log;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Answers the player page's requests on the device, with the same endpoints as the
 * desktop GUI server (tapdance/gui/server.py):
 * <pre>
 *   /web/...                       the page itself (APK assets)
 *   /web/api/library               the songs found by {@link SongLibrary}
 *   /web/api/session?song=ID       title, levels, initial level
 *   /web/api/script?song=ID&level= one tap script
 *   /web/audio?song=ID             the song, with Range support so seeking works
 * </pre>
 */
final class LocalApi {
    private static final Pattern RANGE = Pattern.compile("bytes=(\\d*)-(\\d*)");

    private final MainActivity activity;
    private final SongLibrary library;

    LocalApi(MainActivity activity, SongLibrary library) {
        this.activity = activity;
        this.library = library;
    }

    WebResourceResponse handle(WebResourceRequest req) {
        Uri url = req.getUrl();
        String path = url.getPath() == null ? "/" : url.getPath();
        try {
            switch (path) {
                case "/web/api/library":
                    return json(library());
                case "/web/api/session":
                    return json(session(song(url)));
                case "/web/api/script":
                    return script(song(url), url.getQueryParameter("level"));
                case "/web/audio":
                    return audio(song(url), req.getRequestHeaders());
                default:
                    if (path.startsWith("/web/") && !path.contains("..")) return asset(path.substring(1));
                    return error(404, "not found");
            }
        } catch (NotFound e) {
            return error(404, e.getMessage());
        } catch (Exception e) {
            Log.e(MainActivity.TAG, "request failed: " + url, e);
            return error(500, e.toString());
        }
    }

    // ------------------------------------------------------------------ endpoints
    private JSONObject library() throws JSONException {
        List<SongLibrary.Song> songs = library.scan();
        JSONArray list = new JSONArray();
        for (SongLibrary.Song s : songs) {
            list.put(new JSONObject()
                    .put("id", s.id)
                    .put("title", s.title)
                    .put("levels", new JSONArray(s.scripts.keySet()))
                    .put("tempo", s.tempo)
                    .put("duration", s.duration));
        }
        JSONArray folders = new JSONArray();
        folders.put(SongLibrary.publicFolder().getAbsolutePath());
        folders.put(library.appFolder().getAbsolutePath());
        for (Uri t : library.trees()) folders.put(SongLibrary.describe(t));
        String help = "Send songs from the PC with:  tapdance export <song> --adb";
        if (!library.problems.isEmpty()) help += "   ·   Skipped: " + String.join("; ", library.problems);
        return new JSONObject()
                .put("songs", list)
                .put("folders", folders)
                .put("help", help)
                .put("canPick", activity.canPickFolder())
                .put("picked", library.trees().size());
    }

    private JSONObject session(SongLibrary.Song s) throws JSONException {
        String initial = s.scripts.containsKey("beginner") ? "beginner" : s.scripts.keySet().iterator().next();
        return new JSONObject()
                .put("title", s.title)
                .put("levels", new JSONArray(s.scripts.keySet()))
                .put("initial", initial)
                .put("actions", new JSONObject()); // scripts carry their own notation
    }

    private WebResourceResponse script(SongLibrary.Song s, String level) throws IOException, NotFound {
        SongLibrary.Node n = level == null ? null : s.scripts.get(level);
        if (n == null) throw new NotFound("no " + level + " script");
        return response(200, "application/json", n.open(0), n.length(), null);
    }

    private WebResourceResponse audio(SongLibrary.Song s, Map<String, String> reqHeaders) throws IOException {
        SongLibrary.Node a = s.audio;
        long size = a.length();
        String range = null;
        for (Map.Entry<String, String> h : reqHeaders.entrySet()) {
            if ("range".equalsIgnoreCase(h.getKey())) range = h.getValue();
        }
        Map<String, String> headers = new HashMap<>();
        headers.put("Accept-Ranges", "bytes");
        String mime = audioMime(a.name());
        if (range != null) {
            Matcher m = RANGE.matcher(range.trim());
            if (m.matches()) {
                long start, end;
                if (m.group(1).isEmpty()) {           // bytes=-N : the last N bytes
                    start = Math.max(0, size - Long.parseLong(m.group(2)));
                    end = size - 1;
                } else {
                    start = Long.parseLong(m.group(1));
                    end = m.group(2).isEmpty() ? size - 1 : Math.min(size - 1, Long.parseLong(m.group(2)));
                }
                if (start >= size || start > end) {
                    headers.put("Content-Range", "bytes */" + size);
                    return response(416, mime, new ByteArrayInputStream(new byte[0]), 0, headers);
                }
                headers.put("Content-Range", "bytes " + start + "-" + end + "/" + size);
                long len = end - start + 1;
                // The WebView applies the Range itself: it skips to `start` in the stream we return, so the
                // stream starts at byte 0 (opening it at `start` made it skip twice and play the wrong data).
                return response(206, mime, a.open(0), len, headers);
            }
        }
        return response(200, mime, a.open(0), size, headers);
    }

    private WebResourceResponse asset(String path) throws NotFound {
        try {
            InputStream in = activity.getAssets().open(path);
            return response(200, mimeFor(path), in, -1, null);
        } catch (IOException e) {
            throw new NotFound(path);
        }
    }

    private SongLibrary.Song song(Uri url) throws NotFound {
        String id = url.getQueryParameter("song");
        SongLibrary.Song s = id == null ? null : library.get(id);
        if (s == null) throw new NotFound("unknown song " + id);
        return s;
    }

    // ------------------------------------------------------------------ helpers
    private static WebResourceResponse json(JSONObject o) {
        byte[] b = o.toString().getBytes(StandardCharsets.UTF_8);
        return response(200, "application/json", new ByteArrayInputStream(b), b.length, null);
    }

    private static WebResourceResponse error(int status, String msg) {
        byte[] b = String.valueOf(msg).getBytes(StandardCharsets.UTF_8);
        return response(status, "text/plain", new ByteArrayInputStream(b), b.length, null);
    }

    private static WebResourceResponse response(int status, String mime, InputStream in, long length, Map<String, String> extra) {
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-store");
        if (length >= 0) headers.put("Content-Length", Long.toString(length));
        if (extra != null) headers.putAll(extra);
        String reason;
        switch (status) {
            case 200: reason = "OK"; break;
            case 206: reason = "Partial Content"; break;
            case 404: reason = "Not Found"; break;
            case 416: reason = "Range Not Satisfiable"; break;
            default: reason = "Error";
        }
        String charset = mime.startsWith("text/") || mime.endsWith("json") || mime.endsWith("javascript") ? "utf-8" : null;
        return new WebResourceResponse(mime, charset, status, reason, headers, in);
    }

    private static String mimeFor(String path) {
        String p = path.toLowerCase(Locale.ROOT);
        if (p.endsWith(".html")) return "text/html";
        if (p.endsWith(".js")) return "application/javascript";
        if (p.endsWith(".css")) return "text/css";
        if (p.endsWith(".json")) return "application/json";
        if (p.endsWith(".svg")) return "image/svg+xml";
        if (p.endsWith(".png")) return "image/png";
        return "application/octet-stream";
    }

    private static String audioMime(String name) {
        String n = name.toLowerCase(Locale.ROOT);
        if (n.endsWith(".wav")) return "audio/wav";
        if (n.endsWith(".flac")) return "audio/flac";
        if (n.endsWith(".mp3")) return "audio/mpeg";
        if (n.endsWith(".m4a") || n.endsWith(".aac")) return "audio/mp4";
        if (n.endsWith(".ogg") || n.endsWith(".opus")) return "audio/ogg";
        if (n.endsWith(".webm")) return "audio/webm";
        return "application/octet-stream";
    }

    private static final class NotFound extends Exception {
        NotFound(String msg) {
            super(msg);
        }
    }
}
