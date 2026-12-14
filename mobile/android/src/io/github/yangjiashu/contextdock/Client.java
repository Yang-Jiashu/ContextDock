package io.github.yangjiashu.contextdock;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.time.Instant;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

/** One instance owns one in-memory session. No default CookieHandler, redirects or disk cache. */
final class Client {
    static final class Error extends IOException {
        final int code;
        Error(int code) { this.code = code; }
    }

    final Endpoint endpoint;
    private String cookie;
    private String etag;
    private JSONObject cached;

    Client(String origin) { endpoint = new Endpoint(origin); }

    synchronized void pair(String code) throws Exception {
        if (!code.matches("[0-9]{10}")) throw new IllegalArgumentException();
        request("/api/pair", new JSONObject().put("code", code));
    }

    JSONObject get() throws Exception { return request("/api/personal", null); }

    static boolean canEdit(JSONObject state) {
        JSONObject phone = state == null ? null : state.optJSONObject("phone");
        return phone != null && phone.optBoolean("edit",false) && !phone.optBoolean("read_only",false);
    }

    static JSONObject forgetRequest(JSONObject memory) throws Exception {
        // Legacy, never-edited notes omit the initial revision.
        long revision = memory.has("revision") ? memory.getLong("revision") : 1;
        return new JSONObject().put("memory_id",memory.getLong("id")).put("expected_revision",revision);
    }

    synchronized JSONObject post(String action, JSONObject payload) throws Exception {
        if (cached != null && !canEdit(cached)) throw new Error(403);
        return request("/api/personal/" + action, payload);
    }

    /** Only the explicit approval action may choose either dispatch route. */
    JSONObject approve(JSONObject question, JSONObject preview, String key, Instant when) throws Exception {
        JSONObject body = new JSONObject(question.toString())
            .put("request_id",key).put("digest",preview.getString("digest"));
        if (when == null) return post("send", body);
        return post("schedule", body.put("run_at",Instant.ofEpochMilli(when.toEpochMilli()).toString()));
    }

    synchronized void disconnect() throws Exception {
        try {
            request("/api/disconnect", new JSONObject());
        } finally {
            cookie = null;
            cached = null;
            etag = null;
        }
    }

    private synchronized JSONObject request(String path, JSONObject payload) throws Exception {
        boolean pairing = path.equals("/api/pair");
        String session = cookie;
        if (!pairing && session == null) throw new Error(401);
        HttpsURLConnection http = (HttpsURLConnection) new URL(endpoint.origin + path).openConnection();
        try {
            http.setInstanceFollowRedirects(false);
            http.setConnectTimeout(6000);
            http.setReadTimeout(10000);
            http.setUseCaches(false);
            http.setRequestProperty("Origin", endpoint.origin);
            http.setRequestProperty("Accept", "application/json");
            if (!pairing) http.setRequestProperty("Cookie", session);
            if (payload == null && etag != null) http.setRequestProperty("If-None-Match",etag);
            if (payload != null) {
                byte[] data = payload.toString().getBytes(StandardCharsets.UTF_8);
                http.setRequestMethod("POST");
                http.setDoOutput(true);
                http.setFixedLengthStreamingMode(data.length);
                http.setRequestProperty("Content-Type", "application/json");
                try (OutputStream out = http.getOutputStream()) { out.write(data); }
            }
            int status = http.getResponseCode();
            if (status == 304 && payload == null && cached != null) return cached;
            if (status != 200) {
                if (status == 401) cookie = null;
                throw new Error(status);
            }
            String type = http.getContentType();
            if (type == null || !type.startsWith("application/json")) throw new IOException();
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            try (InputStream stream = http.getInputStream()) {
                byte[] block = new byte[8192];
                int n;
                while ((n = stream.read(block)) != -1) {
                    if (buffer.size() + n > 8 * 1024 * 1024) throw new IOException();
                    buffer.write(block, 0, n);
                }
            }
            JSONObject value = new JSONObject(buffer.toString("UTF-8"));
            if (payload == null) {
                etag = http.getHeaderField("ETag");
                cached = value;
            }
            if (pairing) {
                cookie = endpoint.sessionCookie(http.getHeaderField("Set-Cookie"));
                if (cookie == null || !value.optBoolean("paired")) throw new IOException();
            }
            return value;
        } finally {
            http.disconnect();
        }
    }
}
