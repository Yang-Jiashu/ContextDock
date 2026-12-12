package io.github.yangjiashu.contextdock;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Only an exact, canonical Tailscale node origin can receive a pairing code. */
final class Endpoint {
    private static final String LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
    private static final Pattern NODE = Pattern.compile(
        "https://(" + LABEL + "\\." + LABEL + "\\.ts\\.net)(?::([1-9][0-9]{0,4}))?/?");
    final String origin;
    final String cookieName;

    Endpoint(String input) {
        Matcher match = NODE.matcher(input.trim());
        if (!match.matches()) throw new IllegalArgumentException("Invalid Tailscale address");
        int port = match.group(2) == null ? 443 : Integer.parseInt(match.group(2));
        if (port > 65535) throw new IllegalArgumentException("Invalid port");
        origin = "https://" + match.group(1) + (port == 443 ? "" : ":" + port);
        cookieName = "__Host-contextdock-" + port;
    }

    String sessionCookie(String header) {
        if (header != null) {
            String[] parts = header.split(";\\s*");
            boolean secure = false, httpOnly = false, root = false;
            for (int i = 1; i < parts.length; i++) {
                secure |= parts[i].equalsIgnoreCase("Secure");
                httpOnly |= parts[i].equalsIgnoreCase("HttpOnly");
                root |= parts[i].equalsIgnoreCase("Path=/");
                if (parts[i].regionMatches(true, 0, "domain=", 0, 7)) return null;
            }
            if (secure && httpOnly && root && parts[0].matches(cookieName + "=[A-Za-z0-9_-]{43}")) {
                return parts[0];
            }
        }
        return null;
    }
}
