"""Offline sequential-chunk timing estimate; never grants or executes transfers."""
import argparse
import json
import math


def estimate(size, seconds_per_chunk, remaining_seconds=3600, overhead_seconds=300):
    if (type(size) is not int or not 1 <= size <= 2_000_000_000
            or type(seconds_per_chunk) not in (int, float)
            or not math.isfinite(seconds_per_chunk) or seconds_per_chunk <= 0
            or type(remaining_seconds) is not int or not 1 <= remaining_seconds <= 86400
            or type(overhead_seconds) is not int or not 0 <= overhead_seconds < remaining_seconds):
        raise ValueError('Invalid transfer budget')
    chunk_size = 256 * 1024
    chunks = (size + chunk_size - 1) // chunk_size
    usable = remaining_seconds - overhead_seconds
    estimated = chunks * seconds_per_chunk + overhead_seconds
    # Base64 is padded separately for each request, including the final chunk.
    full_chunks, tail = divmod(size, chunk_size)
    encoded = full_chunks * (4 * ((chunk_size + 2) // 3)) + 4 * ((tail + 2) // 3)
    return dict(size_bytes=size, chunk_bytes=chunk_size, chunk_calls=chunks,
                base64_characters=encoded, remaining_seconds=remaining_seconds,
                reserved_overhead_seconds=overhead_seconds,
                assumed_seconds_per_chunk=seconds_per_chunk,
                maximum_average_seconds_per_chunk=usable / chunks,
                estimated_total_seconds=estimated,
                fits_assumed_budget=estimated < remaining_seconds,
                live_transfer_verified=False, execution_authorized=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--size', type=int, required=True)
    parser.add_argument('--seconds-per-chunk', type=float, required=True)
    parser.add_argument('--remaining-seconds', type=int, default=3600)
    parser.add_argument('--overhead-seconds', type=int, default=300)
    args = parser.parse_args()
    try:
        result = estimate(args.size, args.seconds_per_chunk, args.remaining_seconds, args.overhead_seconds)
    except ValueError:
        parser.error('Invalid transfer budget')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
