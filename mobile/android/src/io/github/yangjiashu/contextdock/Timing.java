package io.github.yangjiashu.contextdock;

import java.time.DateTimeException;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;

/** Reject ambiguous clocks instead of letting the system silently adjust the selected time. */
final class Timing {
    static Instant instant(LocalDateTime clock, ZoneId zone) {
        List<ZoneOffset> offsets = zone.getRules().getValidOffsets(clock);
        if (offsets.size() != 1) throw new DateTimeException("Invalid or ambiguous local time");
        return clock.toInstant(offsets.get(0));
    }

    static boolean allowed(Instant at, Instant now, Instant expiry) {
        return at.isAfter(now) && at.isBefore(expiry) && !at.isAfter(now.plusSeconds(7 * 86400L));
    }
}
