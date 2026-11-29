package com.tenders.app;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

public class MainActivity extends Activity {
    private static final String SITE = "https://mohamedgipril1792022-code.github.io/tenders-app/";
    private static final String HOST = "mohamedgipril1792022-code.github.io";
    private WebView web;
    private ValueCallback<Uri[]> chooser;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Window win = getWindow();
        win.setStatusBarColor(Color.parseColor("#0b121a"));
        win.setNavigationBarColor(Color.parseColor("#0b121a"));
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b121a"));
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setAllowFileAccess(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("file".equals(u.getScheme())) return false;
                if (HOST.equals(u.getHost())) return false;
                openExternal(u);
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame() && !"file".equals(r.getUrl().getScheme())) {
                    v.loadUrl("file:///android_asset/offline.html");
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (chooser != null) chooser.onReceiveValue(null);
                chooser = cb;
                try {
                    startActivityForResult(p.createIntent(), 77);
                } catch (Exception e) {
                    chooser = null;
                    return false;
                }
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "Android");
        if (b != null) web.restoreState(b); else web.loadUrl(SITE);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == 77 && chooser != null) {
            chooser.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(res, data));
            chooser = null;
        } else super.onActivityResult(req, res, data);
    }

    @Override
    protected void onSaveInstanceState(Bundle o) {
        super.onSaveInstanceState(o);
        web.saveState(o);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }

    private void openExternal(Uri u) {
        String sc = u.getScheme();
        if (!"https".equals(sc) && !"http".equals(sc)) return;
        try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { }
    }

    private void toast(final String m) {
        runOnUiThread(new Runnable() { public void run() { Toast.makeText(MainActivity.this, m, Toast.LENGTH_LONG).show(); } });
    }

    /** Native helpers for the page: save a file (backup / CSV / calendar) and open a link. */
    private class Bridge {
        @JavascriptInterface
        public void openUrl(String url) {
            try { openExternal(Uri.parse(url)); } catch (Exception e) { }
        }

        @JavascriptInterface
        public boolean saveImage(String b64, String name) {
            try {
                if (b64 == null || b64.length() > 8000000) { toast("تعذّر حفظ الصورة"); return false; }
                byte[] data = Base64.decode(b64, Base64.DEFAULT);
                String n = (name == null ? "tender.png" : name.replaceAll("[^A-Za-z0-9._-]", "_"));
                if (!n.endsWith(".png")) n = n + ".png";
                ContentValues v = new ContentValues();
                v.put(MediaStore.Images.Media.DISPLAY_NAME, n);
                v.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
                if (Build.VERSION.SDK_INT >= 29) v.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Tenders");
                Uri u = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
                if (u == null) { toast("تعذّر حفظ الصورة"); return false; }
                OutputStream os = getContentResolver().openOutputStream(u);
                os.write(data);
                os.close();
                toast("اتحفظت صورة البطاقة في الصور (Tenders)");
                return true;
            } catch (Exception e) {
                toast("تعذّر حفظ الصورة");
                return false;
            }
        }

        @JavascriptInterface
        public boolean saveFile(String b64, String name, String mime) {
            try {
                if (b64 == null || b64.length() > 20000000) { toast("تعذّر حفظ الملف"); return false; }
                byte[] data = Base64.decode(b64, Base64.DEFAULT);
                String n = (name == null ? "radar.dat" : name.replaceAll("[^A-Za-z0-9._-]", "_"));
                String mt = (mime == null || mime.length() > 80) ? "application/octet-stream" : mime;
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.MediaColumns.DISPLAY_NAME, n);
                    v.put(MediaStore.MediaColumns.MIME_TYPE, mt);
                    v.put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/Radar");
                    Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    if (u == null) { toast("تعذّر حفظ الملف"); return false; }
                    OutputStream os = getContentResolver().openOutputStream(u);
                    os.write(data);
                    os.close();
                    toast("اتحفظ الملف في التنزيلات (Radar): " + n);
                } else {
                    File dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
                    File f = new File(dir, n);
                    FileOutputStream os = new FileOutputStream(f);
                    os.write(data);
                    os.close();
                    toast("اتحفظ الملف في: " + f.getAbsolutePath());
                }
                return true;
            } catch (Exception e) {
                toast("تعذّر حفظ الملف");
                return false;
            }
        }
    }
}
