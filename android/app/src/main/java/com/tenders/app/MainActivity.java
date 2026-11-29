package com.tenders.app;

import android.app.Activity;
import android.content.ContentValues;
import android.os.Build;
import android.provider.MediaStore;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.widget.Toast;
import java.io.OutputStream;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Window;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
    private static final String SITE = "https://mohamedgipril1792022-code.github.io/tenders-app/";
    private static final String HOST = "mohamedgipril1792022-code.github.io";
    private WebView web;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Window win = getWindow();
        win.setStatusBarColor(Color.parseColor("#0f1720"));
        win.setNavigationBarColor(Color.parseColor("#0f1720"));
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0f1720"));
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
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (Exception e) { }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame() && !"file".equals(r.getUrl().getScheme())) {
                    v.loadUrl("file:///android_asset/offline.html");
                }
            }
        });
        web.addJavascriptInterface(new Bridge(), "Android");
        if (b != null) web.restoreState(b); else web.loadUrl(SITE);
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

    private void toast(final String m) {
        runOnUiThread(new Runnable() { public void run() { Toast.makeText(MainActivity.this, m, Toast.LENGTH_LONG).show(); } });
    }

    /** Lets the page save a tender card image (PNG, base64) into Pictures/Tenders. */
    private class Bridge {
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
    }
}
