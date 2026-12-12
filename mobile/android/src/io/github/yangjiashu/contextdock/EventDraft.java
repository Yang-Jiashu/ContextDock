package io.github.yangjiashu.contextdock;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.ResolverStyle;
import java.util.Locale;

/** A single timed iCalendar event. No invitations, URLs, attachments or alarms are followed. */
final class EventDraft {
    final String title;
    final Instant start;

    private EventDraft(String title, Instant start) {
        this.title = title;
        this.start = start;
    }

    static EventDraft read(InputStream stream, ZoneId local) throws IOException {
        if (stream == null) throw new IOException();
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int n;
        while ((n = stream.read(buffer)) != -1) {
            if (n == 0 || data.size() + n > 65536) throw new IOException();
            data.write(buffer,0,n);
        }
        String file = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(data.toByteArray()))
            .toString().replaceFirst("^\uFEFF","").replaceAll("\\r?\\n[ \\t]","");
        String title = null;
        Instant start = null;
        int depth = 0;
        boolean seen = false;
        for (String line : file.split("\\r?\\n")) {
            if (line.isEmpty()) continue;
            int colon = line.indexOf(':');
            if (colon < 1) throw new IOException();
            String field = line.substring(0,colon);
            String value = line.substring(colon+1);
            String key = field.split(";",2)[0].toUpperCase(Locale.ROOT);
            if ("BEGIN".equals(key)) {
                if (depth == 0 && value.equalsIgnoreCase("VCALENDAR")) depth = 1;
                else if (depth == 1 && !seen && value.equalsIgnoreCase("VEVENT")) {
                    seen = true;
                    depth = 2;
                } else if (depth == 2 && value.equalsIgnoreCase("VALARM")) depth = 3;
                else throw new IOException();
            } else if ("END".equals(key)) {
                if (depth == 3 && value.equalsIgnoreCase("VALARM")) depth = 2;
                else if (depth == 2 && value.equalsIgnoreCase("VEVENT")) depth = 1;
                else if (depth == 1 && value.equalsIgnoreCase("VCALENDAR")) depth = -1;
                else throw new IOException();
            } else if (depth < 1) throw new IOException();
            else if (depth == 3) continue;
            else if (key.equals("METHOD") && !value.equalsIgnoreCase("PUBLISH")) throw new IOException();
            else if (depth == 2) {
                switch (key) {
                    case "RRULE": case "EXRULE": case "RDATE": case "EXDATE": case "RECURRENCE-ID":
                        throw new IOException();
                    case "STATUS":
                        if (value.equalsIgnoreCase("CANCELLED")) throw new IOException();
                        break;
                    case "SUMMARY":
                        if (title != null || field.contains(";")) throw new IOException();
                        title = unescape(value);
                        break;
                    case "DTSTART":
                        if (start != null) throw new IOException();
                        start = parseTime(field, value, local);
                        break;
                    default: break;
                }
            }
        }
        if (depth != -1 || title == null || start == null) throw new IOException();
        return new EventDraft(title, start);
    }

    static boolean hasOverride(String raw) {
        for (int i=0; i<raw.length(); i++) {
            char c=raw.charAt(i);
            if ((c>=0x202a && c<=0x202e) || (c>=0x2066 && c<=0x2069)) return true;
        }
        return false;
    }

    private static String unescape(String raw) throws IOException {
        if (hasOverride(raw)) throw new IOException();
        StringBuilder text = new StringBuilder();
        for (int i=0; i<raw.length(); i++) {
            char c = raw.charAt(i);
            if (c == '\\') {
                if (++i == raw.length()) throw new IOException();
                c = raw.charAt(i);
                if (c == 'n' || c == 'N') c = ' ';
                else if (c != ';' && c != ',' && c != '\\') throw new IOException();
            }
            if (Character.isISOControl(c)) throw new IOException();
            text.append(c);
        }
        String title = text.toString().trim();
        if (title.isEmpty() || title.length() > 240) throw new IOException();
        return title;
    }

    private static Instant parseTime(String field, String value, ZoneId local) throws IOException {
        ZoneId zone = local;
        if (field.regionMatches(true,0,"DTSTART;TZID=",0,13)) {
            if (value.endsWith("Z")) throw new IOException();
            zone = ZoneId.of(field.substring(13));
        } else if (!field.equalsIgnoreCase("DTSTART") &&
                   !field.equalsIgnoreCase("DTSTART;VALUE=DATE-TIME")) throw new IOException();
        if (value.endsWith("Z")) {
            zone = ZoneOffset.UTC;
            value = value.substring(0,value.length()-1);
        }
        if (!value.matches("[0-9]{8}T[0-9]{6}")) throw new IOException();
        DateTimeFormatter format = DateTimeFormatter.ofPattern("uuuuMMdd'T'HHmmss",Locale.ROOT)
            .withResolverStyle(ResolverStyle.STRICT);
        return Timing.instant(LocalDateTime.parse(value,format),zone);
    }
}
