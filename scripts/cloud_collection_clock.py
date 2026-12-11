"""Time bounds shared by offline operator container observations."""

NANOSECONDS_PER_SECOND = 1_000_000_000
COLLECTION_WINDOW_NS = 30 * NANOSECONDS_PER_SECOND
# Last representable nanosecond of 9999-12-31 UTC.
MAX_TIMESTAMP_NS = 253_402_300_800 * NANOSECONDS_PER_SECOND - 1


class CollectionClock:
    def __init__(self, monotonic_clock, wall_clock):
        self.monotonic_clock = monotonic_clock
        self.wall_clock = wall_clock
        start = monotonic_clock()
        if type(start) is not int or start < 0:
            raise ValueError('Invalid observation clock')
        self.deadline = start + COLLECTION_WINDOW_NS
        self.last_tick = start
        self.last_wall = 0

    def tick(self):
        now = self.monotonic_clock()
        if type(now) is not int or not self.last_tick <= now <= self.deadline:
            raise ValueError('Observation outside collection window')
        self.last_tick = now
        return now

    def stamp(self):
        self.tick()
        now = self.wall_clock()
        if type(now) is not int or not 0 < now <= MAX_TIMESTAMP_NS or now < self.last_wall:
            raise ValueError('Invalid observation timestamp')
        self.last_wall = now
        return now
