package app.localshare

import org.junit.Assert.assertEquals
import org.junit.Test

/** Same table as backend/tests/test_range.py::test_parse_range. Run with `./gradlew test`. */
class RangeParserTest {
    private fun check(header: String?, size: Long, status: Int, start: Long, end: Long) {
        val p = RangeParser.parse(header, size)
        assertEquals("status for $header", status, p.status); assertEquals(start, p.start); assertEquals(end, p.end)
    }
    @Test fun noHeaderIsFull() = check(null, 100, 200, 0, 99)
    @Test fun simpleRange() = check("bytes=0-9", 100, 206, 0, 9)
    @Test fun openEnded() = check("bytes=10-", 100, 206, 10, 99)
    @Test fun suffix() = check("bytes=-5", 100, 206, 95, 99)
    @Test fun suffixLongerThanFile() = check("bytes=-500", 100, 206, 0, 99)
    @Test fun endClamped() = check("bytes=90-500", 100, 206, 90, 99)
    @Test fun startPastEnd() = check("bytes=100-", 100, 416, 0, 0)
    @Test fun reversed() = check("bytes=50-10", 100, 416, 0, 0)
    @Test fun zeroSuffix() = check("bytes=-0", 100, 416, 0, 0)
    @Test fun garbage() = check("bytes=abc", 100, 416, 0, 0)
    @Test fun multiRangeFallsBackToFull() = check("bytes=0-1,5-6", 100, 200, 0, 99)
    @Test fun unknownUnitIgnored() = check("items=0-5", 100, 200, 0, 99)
    @Test fun emptyFile() = check("bytes=0-", 0, 416, 0, 0)
    @Test fun beyond4GiB() = check("bytes=4294967296-4294967299", 10_000_000_000, 206, 4294967296, 4294967299)
    @Test fun emptyFileLengthIsZero() = assertEquals(0L, RangeParser.parse(null, 0).length)
}
