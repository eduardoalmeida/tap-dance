package io.github.eduardoalmeida.tapdance.tv;

import android.app.Activity;
import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ApplicationInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.util.Log;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * Full-screen host for the tap dance player.
 *
 * The player UI is the same web page as the desktop GUI (copied into the APK's
 * assets at build time). The page talks to {@link LocalApi} through ordinary
 * requests to https://appassets.androidplatform.net/, which never leave the
 * device: they are answered here from the song folders found by {@link SongLibrary}.
 */
public class MainActivity extends Activity {
    static final String TAG = "TapDance";
    static final String HOST = "appassets.androidplatform.net";
    private static final String START_URL = "https://" + HOST + "/web/index.html";
    private static final int PICK_FOLDER = 1;
    private static final int READ_STORAGE = 2;

    private WebView web;
    private SongLibrary library;
    private LocalApi api;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        library = new SongLibrary(this);
        api = new LocalApi(this, library);

        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true); // chrome://inspect from the PC
        }
        web = new WebView(this);
        web.setBackgroundColor(0xFF14141F);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);                 // remembers the volumes
        ws.setMediaPlaybackRequiresUserGesture(false); // the remote's OK key starts the music
        ws.setUseWideViewPort(true);                   // honour the page's width=960 layout
        ws.setLoadWithOverviewMode(true);              // ...scaled to fit the screen
        ws.setSupportZoom(false);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                return HOST.equals(url.getHost()) ? api.handle(request) : null;
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !HOST.equals(request.getUrl().getHost()); // stay inside the app
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage m) {
                Log.d(TAG, "web: " + m.message() + " (" + m.sourceId() + ":" + m.lineNumber() + ")");
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "TapTV");
        setContentView(web);
        web.requestFocus();
        web.loadUrl(START_URL);
        askForStorage();
    }

    /** Read access to /sdcard/TapDance: a runtime permission up to Android 10, "All files access" after. */
    private void askForStorage() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            if (checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.READ_EXTERNAL_STORAGE}, READ_STORAGE);
            }
            return;
        }
        if (Environment.isExternalStorageManager() || !SongLibrary.publicFolder().exists()) return;
        // Some TV builds have no settings screen for it; then the song list explains the adb command.
        for (Intent i : new Intent[]{
                new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:" + getPackageName())),
                new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)}) {
            try {
                startActivity(i);
                return;
            } catch (android.content.ActivityNotFoundException e) {
                // try the next one
            }
        }
    }

    @Override
    protected void onRestart() {
        super.onRestart();
        refreshSongs();  // back from the settings screen, or from the launcher after an export
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode == READ_STORAGE) refreshSongs();
    }

    private void refreshSongs() {
        web.evaluateJavascript("window.onFolderPicked && window.onFolderPicked()", null);
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int code = event.getKeyCode();
        // Back: the page decides (controls -> stage -> song list); at the song list the app closes.
        if (code == KeyEvent.KEYCODE_BACK) {
            if (event.getAction() == KeyEvent.ACTION_UP) {
                web.evaluateJavascript("window.tvBack ? String(window.tvBack()) : 'false'", result -> {
                    if (!"\"true\"".equals(result)) finish();
                });
            }
            return true;
        }
        // Media keys of the remote: forward them to the page as key names it understands.
        String key = mediaKeyName(code);
        if (key != null) {
            if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) {
                web.evaluateJavascript("window.dispatchEvent(new KeyboardEvent('keydown',{key:'" + key + "'}))", null);
            }
            return true;
        }
        return super.dispatchKeyEvent(event);
    }

    private static String mediaKeyName(int code) {
        switch (code) {
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
            case KeyEvent.KEYCODE_HEADSETHOOK:
                return "MediaPlayPause";
            case KeyEvent.KEYCODE_MEDIA_PLAY:
                return "MediaPlay";
            case KeyEvent.KEYCODE_MEDIA_PAUSE:
            case KeyEvent.KEYCODE_MEDIA_STOP:
                return "MediaPause";
            case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD:
            case KeyEvent.KEYCODE_MEDIA_NEXT:
                return "MediaFastForward";
            case KeyEvent.KEYCODE_MEDIA_REWIND:
            case KeyEvent.KEYCODE_MEDIA_PREVIOUS:
                return "MediaRewind";
            default:
                return null;
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        // leaving the app (Home button, screensaver): stop the music
        web.evaluateJavascript("(function(a){ if (a) a.pause(); })(document.getElementById('audio'))", null);
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == PICK_FOLDER && resultCode == RESULT_OK && data != null && data.getData() != null) {
            Uri tree = data.getData();
            try {
                getContentResolver().takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (SecurityException e) {
                Log.w(TAG, "could not keep access to " + tree, e);
            }
            library.addTree(tree);
            refreshSongs();
        }
    }

    boolean canPickFolder() {
        return new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).resolveActivity(getPackageManager()) != null;
    }

    /** Called from the page as window.TapTV.* (on a background thread). */
    private final class Bridge {
        @JavascriptInterface
        public void pickFolder() {
            runOnUiThread(() -> {
                if (canPickFolder()) {
                    startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), PICK_FOLDER);
                }
            });
        }

        @JavascriptInterface
        public void forgetFolders() {
            library.forgetTrees(MainActivity.this);
        }
    }
}
