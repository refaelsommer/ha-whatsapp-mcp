/**
 * Optional per-run profiler for the serialized terminal binding. It never
 * changes the wire or reads reply contents. Timings overlap worker compute.
 */
export function profileVoiceExchange(exchange, now = Date.now) {
  const buckets = {}
  for (const kind of ['data', 'control', 'ping', 'drain']) {
    buckets[kind] = {calls: 0, input: 0, output: 0, failures: 0, elapsed_ms: 0, max_ms: 0}
  }
  let continuing = false
  async function measured(line) {
    // Only the host generates these inputs. A page can span many fragments.
    // Control replies are always short, single-fragment acknowledgments.
    let bucket
    if (line === '?\n') bucket = buckets.drain
    else {
      const {data} = JSON.parse(line)
      const complete = data.endsWith('\n')
      bucket = !data ? buckets.ping : continuing || !complete || data.includes('"audio_base64":')
        ? buckets.data : buckets.control
      if (data) continuing = !complete
    }
    bucket.calls++
    bucket.input += line.length
    const start = now()
    try {
      const result = await exchange(line)
      if (typeof result === 'string') bucket.output += result.length
      return result
    } catch (error) {
      bucket.failures++
      throw error
    } finally {
      const elapsed = Math.max(0, now() - start)
      bucket.elapsed_ms += elapsed
      bucket.max_ms = Math.max(bucket.max_ms, elapsed)
    }
  }
  return {exchange: measured, snapshot: () => JSON.parse(JSON.stringify(buckets))}
}
