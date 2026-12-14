/**
 * One verified owner invocation, one sealed private process. The caller owns
 * preflight, environment proof, credential binding, translation and finish.
 * call(args, {signal}) injects the original fence, returning only the HA result.
 * The duplex adapter preserves incomplete UTF-8 lines, disables echo and logs,
 * writes the supplied newline and always kills/reaps its child on close().
 * No Web or Node APIs required except timers. Inject setTimer and clearTimer
 * where needed. hash(Uint8Array) -> hex and unbase64(string) -> Uint8Array
 * may override private JS defaults. Optional timing({metric_ms: number})
 * receives durations only. signal aborts the loop, including pending I/O.
 */
const WINDOW_MAX = 8, PAGE = 192 * 1024, MAX_PART = 500 * 1024
const MAX_LINE = 512 * 1024, MAX_TEXT = 64 * 1024, MAX_PARTS = 20
const RESERVE_MS = 15_000, LEASE_MS = 300_000, MAX_RUNTIME_MS = 3_600_000
const LOCAL = new Set(['decode', 'recognition'])
const FAILURES = new Set([...LOCAL, 'integrity', 'authorization', 'lease_deadline',
  'receipt', 'transport', 'cancelled'])
const SERVER_STAGES = new Set(['authorization', 'download', 'format', 'storage', 'decode',
  'recognition', 'encode', 'paging', 'capacity', 'processing'])
const SERVER_CODES = new Set(('READ_NOT_GRANTED AUDIO_SOURCE_UNAVAILABLE ACCOUNT_UNAVAILABLE ' +
  'ATTACHMENT_UNAVAILABLE AUDIO_BUSY AUDIO_DOWNLOAD_FAILED AUDIO_DOWNLOAD_TIMEOUT ' +
  'AUDIO_SOURCE_UNAVAILABLE_AT_WORKER AUDIO_INCOMPLETE AUDIO_INVALID_LENGTH AUDIO_TOO_LARGE ' +
  'AUDIO_FORMAT_UNSUPPORTED UNSUPPORTED_AUDIO_FORMAT AUDIO_CONTAINER_UNSUPPORTED ' +
  'AUDIO_PROBE_FAILED AUDIO_SINGLE_STREAM_REQUIRED AUDIO_CODEC_UNSUPPORTED AUDIO_STORAGE_FULL ' +
  'AUDIO_DECODE_FAILED AUDIO_DECODE_TIMEOUT AUDIO_DURATION_UNSUPPORTED AUDIO_ENCODE_FAILED ' +
  'AUDIO_ENCODE_TIMEOUT AUDIO_REPORT_INVALID AUDIO_PART_UNAVAILABLE TRANSCRIPTION_BUSY ' +
  'TRANSCRIPTION_FAILED').split(' '))
// Supply this function and the two fixed sets to the hosted proxy as well.
// Copy only known categories and the corresponding numeric public limit.
export function voiceFailureDetail(value) {
  const safe = {}
  if (SERVER_CODES.has(value.error_code)) safe.error_code = value.error_code
  if (SERVER_STAGES.has(value.failed_stage)) safe.failed_stage = value.failed_stage
  const key = safe.error_code === 'AUDIO_TOO_LARGE' ? 'limit_bytes' :
    safe.error_code === 'AUDIO_DURATION_UNSUPPORTED' ? 'limit_seconds' : null
  if (key && Number.isSafeInteger(value[key]) && value[key] > 0) safe[key] = value[key]
  return safe
}
const clock = () => globalThis.performance?.now?.() ?? Date.now()
const integer = Number.isSafeInteger
const hex = x => typeof x === 'string' && /^[a-f0-9]{64}$/.test(x)
function size(s) {
  // Count each unpaired surrogate as a replacement character, as UTF-8 does.
  let bytes = 0
  for (let i = 0; i < s.length; i++) {
    const code = s.codePointAt(i)
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4
    if (code >= 0x10000) i++
  }
  return bytes
}
const same = (value, fields) => Object.keys(fields).every(k => value[k] === fields[k])
const select = (value, fields) => Object.fromEntries(fields.map(k => [k, value[k]]))
const PAGE_KEYS = ['window', 'lease_expires', 'mime_type', 'byte_offset', 'byte_count',
  'part_bytes', 'audio_base64', 'chunk_sha256', 'part_sha256', 'part_complete', 'part',
  'parts', 'part_start_ms', 'part_end_ms']

class VoiceError extends Error {
  constructor(code) {
    super(code)
    this.code = code
  }
}
const PTY_STAGES = new Set(['pty_timeout','pty_provider','pty_frame','pty_digest',
  'pty_closed','pty_cleanup_timeout','pty_cleanup_provider'])
function wireFailure(fallback, cause, code = 'transport') {
  const error = new VoiceError(code)
  let stage
  try { stage = cause?.substage } catch { /* Ignore provider getters. */ }
  error.substage = PTY_STAGES.has(stage) ? stage : fallback
  return error
}
function check(valid, code = 'protocol') {
  if (!valid) throw new VoiceError(code)
}
// FIPS 180-4 SHA-256 for bounded in-memory pages and complete parts.
// MAX_PART * 8 fits in the low 32 bits of the final 64-bit length field.
const K = [
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
]
const rotate = (word, n) => (word >>> n) | (word << (32 - n))
export function sha256(bytes) {
  const length = bytes.length
  check(length <= MAX_PART, 'integrity')
  const padded = new Uint8Array(Math.ceil((length + 9) / 64) * 64)
  padded.set(bytes)
  padded[length] = 0x80
  for (let i = 0; i < 4; i++) padded[padded.length - 1 - i] = (length * 8) >>> (8 * i)
  const state = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
    0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]
  const words = new Array(64)
  for (let off = 0; off < padded.length; off += 64) {
    for (let i = 0; i < 16; i++) {
      const j = off + 4*i
      words[i] = (padded[j]<<24) | (padded[j+1]<<16) | (padded[j+2]<<8) | padded[j+3]
    }
    for (let i = 16; i < 64; i++) {
      const x = words[i-15], y = words[i-2]
      const s0 = rotate(x,7) ^ rotate(x,18) ^ (x >>> 3)
      const s1 = rotate(y,17) ^ rotate(y,19) ^ (y >>> 10)
      words[i] = (words[i-16] + s0 + words[i-7] + s1) | 0
    }
    let [a,b,c,d,e,f,g,h] = state
    for (let i = 0; i < 64; i++) {
      const sum1 = rotate(e,6) ^ rotate(e,11) ^ rotate(e,25)
      const sum0 = rotate(a,2) ^ rotate(a,13) ^ rotate(a,22)
      const t1 = (h + sum1 + ((e & f) ^ (~e & g)) + K[i] + words[i]) | 0
      const t2 = (sum0 + ((a & b) ^ (a & c) ^ (b & c))) | 0
      h = g
      g = f
      f = e
      e = (d + t1) | 0
      d = c
      c = b
      b = a
      a = (t1 + t2) | 0
    }
    const block = [a,b,c,d,e,f,g,h]
    for (let i = 0; i < 8; i++) state[i] = (state[i] + block[i]) >>> 0
  }
  padded.fill(0)
  return state.map(x => x.toString(16).padStart(8, '0')).join('')
}

const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
function decode(encoded) {
  check(encoded.length <= 4 * Math.ceil(PAGE / 3) && encoded.length % 4 === 0, 'integrity')
  const padding = encoded.endsWith('==') ? 2 : encoded.endsWith('=') ? 1 : 0
  const out = new Uint8Array(encoded.length / 4 * 3 - padding)
  let bits = 0, count = 0, cursor = 0
  for (let i = 0; i < encoded.length - padding; i++) {
    const value = alphabet.indexOf(encoded[i])
    check(value >= 0, 'integrity')
    bits = (bits << 6) | value
    count += 6
    if (count >= 8) {
      count -= 8
      out[cursor++] = bits >>> count
    }
  }
  check(cursor === out.length && (bits & ((1 << count) - 1)) === 0, 'integrity')
  return out
}

/** A page's digest must pass before a continuation can be requested. */
async function acceptPage(page, cursor, width, hash, unbase64) {
  const {part, offset, parts, end} = cursor
  const {part_bytes: length, part_sha256: digest, part_end_ms: until, byte_count: count} = page
  check(same(page, {part, window: width, byte_offset: offset, mime_type: 'audio/ogg',
    part_start_ms: end}) && !('state' in page) && integer(page.parts) && page.parts > part &&
    page.parts <= MAX_PARTS && (!parts || parts === page.parts) &&
    integer(until) && until > end && until <= 2_700_000 &&
    integer(length) && length > offset && length <= MAX_PART &&
    hex(digest) && hex(page.chunk_sha256) && count === Math.min(length - offset, PAGE) &&
    typeof page.audio_base64 === 'string' && page.audio_base64.length === Math.ceil(count / 3) * 4,
    'integrity')
  const next = offset + count, complete = next === length
  check(page.part_complete === complete &&
    (complete ? !('next_byte_offset' in page) : page.next_byte_offset === next) &&
    (complete && part + 1 < page.parts ? page.next_part === part + 1 : !('next_part' in page)),
    'integrity')
  if (!offset) {
    cursor.bytes = new Uint8Array(length)
    cursor.parts = page.parts
    cursor.digest = digest
    cursor.until = until
  }
  check(cursor.digest === digest && cursor.bytes.length === length && cursor.until === until,
    'integrity')
  const block = unbase64(page.audio_base64)
  check(block.length === count && await hash(block) === page.chunk_sha256, 'integrity')
  cursor.bytes.set(block, offset)
  if (complete) check(await hash(cursor.bytes) === digest, 'integrity')
  const reply = select(page, PAGE_KEYS)
  if (!complete) reply.next_byte_offset = next
  else if (part + 1 < page.parts) reply.next_part = part + 1
  if (integer(page.gaps) && page.gaps >= 0 && page.gaps <= part) reply.gaps = page.gaps
  return reply
}

export async function runVoiceHost({call, readLine, writeLine, close, leaseExpires,
  signal, width = WINDOW_MAX, hash = sha256, unbase64 = decode, timing,
  setTimer = globalThis.setTimeout, clearTimer = globalThis.clearTimeout}) {
  const controller = globalThis.AbortController ? new AbortController() : null
  let stopped = false
  function stop() {
    stopped = true
    controller?.abort()
  }
  function elapsed(key, start) {
    if (!timing) return
    try {
      Promise.resolve(timing({[key]: Math.max(0, clock() - start)})).catch(() => {})
    } catch { /* Metrics are optional and have no authority over this call. */ }
  }
  const cursor = {part: 0, offset: 0, parts: 0, end: 0}
  const slots = new Map(), results = []
  const cap = Date.now() + MAX_RUNTIME_MS
  const began = clock()
  let acknowledged = 0
  function diagnostic(error) {
    error.accepted_parts = acknowledged
    error.elapsed_ms = Math.max(0, Math.round(clock() - began))
    if (slots.size) error.oldest_slot_remaining_ms = Math.max(0,
      Math.floor(Math.min(...Array.from(slots.values(), s => s.until)) - Date.now()))
    return error
  }
  let expiry = leaseExpires, deadline, timer, pendingTimer, id = 0
  let reading = false, reporting = false, completed = 0, gaps = 0, lastDigest
  let writes = Promise.resolve(), resolve, reject
  const done = new Promise((yes, no) => { resolve = yes; reject = no })
  const snapshot = () => ({completed, gaps, parts: cursor.parts, lease_expires: expiry,
    last_part: results.length - 1, last_part_sha256: lastDigest, results: results.slice()})
  function fail(error) {
    if (stopped) return
    stop()
    reject(error instanceof VoiceError ? error : new VoiceError('transport'))
  }
  const cancel = () => fail(new VoiceError('cancelled'))
  function live() {
    check(!stopped && !signal?.aborted, 'cancelled')
    check(Date.now() < deadline, 'lease_deadline')
  }
  function arm(lease = expiry) {
    const now = Date.now()
    check(Number.isFinite(lease) && lease * 1000 <= now + LEASE_MS + 1000, 'lease_deadline')
    // Responses can race across read and report. A later renewal never extends a slot.
    expiry = Math.max(expiry, lease)
    deadline = Math.min(cap, expiry * 1000, ...Array.from(slots.values(), s => s.until)) - RESERVE_MS
    live()
    if (timer !== undefined) clearTimer(timer)
    timer = setTimer(() => fail(new VoiceError('lease_deadline')), deadline - now)
  }
  async function rpc(args) {
    live()
    const started = clock()
    let value
    const operation = args.progress_action === 'read' ? 'mcp_read' :
      args.progress_action === 'verify' ? 'mcp_verify' : 'mcp_report'
    try {
      value = await call(args, {signal: controller?.signal ?? signal})
    } catch {
      throw wireFailure(operation)
    } finally {
      elapsed(args.progress_action === 'read' ? 'read_ms' :
        args.progress_action === 'verify' ? 'verify_ms' : 'report_ms', started)
    }
    live()
    if (!value || typeof value !== 'object')
      throw wireFailure(operation)
    if (value.isError || value.error) {
      const err = wireFailure(operation)
      throw Object.assign(err, voiceFailureDetail(value))
    }
    if (args.progress_action === 'read' && value.state === 'processing') {
      check(value.error_code === 'TRANSCRIPTION_PREPARING' && value.window === width &&
        integer(value.retry_after_seconds) && value.retry_after_seconds > 0 &&
        !('audio_base64' in value), 'processing')
    } else if ('error_code' in value || value.state === 'failed') {
      const error = new VoiceError('denied')
      error.substage = operation
      throw Object.assign(error, voiceFailureDetail(value))
    }
    return value
  }
  // Frames may finish out of order. Commit state immediately before the write
  // so a fast child may react before the write promise settles.
  function send(id, reply, commit) {
    const line = JSON.stringify({id, reply}) + '\n'
    check(size(line) <= MAX_LINE)
    writes = writes.then(async () => {
      live()
      commit()
      try { await writeLine(line) }
      catch (cause) { throw wireFailure('bridge_write', cause) }
    })
    return writes
  }
  async function page(frame) {
    const {part, byte_offset: offset} = frame
    // A fetch may already have started on the private side when the head
    // reports. Never depend on that unconfirmed report for window capacity.
    check(!reading && part === cursor.part && offset === cursor.offset &&
      part < (cursor.parts || MAX_PARTS) && slots.size < width)
    reading = true
    const args = {progress_action: 'read', part, byte_offset: offset, byte_limit: PAGE, window: width}
    for (;;) {
      const value = await rpc({...args})
      check(Number.isFinite(value.lease_expires) && value.lease_expires * 1000 > Date.now() + RESERVE_MS,
        'lease_deadline')
      arm(value.lease_expires)
      if (value.state === 'processing') {
        const delay = value.retry_after_seconds * 1000
        check(Date.now() + delay < deadline, 'lease_deadline')
        await new Promise(r => { pendingTimer = setTimer(r, delay) })
        continue
      }
      const reply = await acceptPage(value, cursor, width, hash, unbase64)
      return send(frame.id, reply, () => {
        if (reply.part_complete) {
          slots.set(part, {digest: cursor.digest, start_ms: cursor.end, end_ms: cursor.until,
            until: reply.lease_expires * 1000, verified: 0, busy: false})
          cursor.bytes = undefined
          cursor.offset = 0
          cursor.end = cursor.until
          cursor.part++
          arm()
        } else cursor.offset = reply.next_byte_offset
        reading = false
      })
    }
  }
  async function control(frame) {
    const {op, part, part_sha256} = frame
    const slot = slots.get(part)
    check(slot && !slot.busy && part_sha256 === slot.digest, 'authorization')
    slot.busy = true
    const identity = {part, part_sha256}
    if (op === 'verify') {
      // Initial, two bounded retries, post-attempt and optional gap release.
      check(slot.verified < 5, 'authorization')
      const reply = await rpc({progress_action: 'verify', ...identity})
      const expected = {state: 'authorized', ...identity}
      check(same(reply, expected) && !('lease_expires' in reply), 'authorization')
      return send(frame.id, expected, () => { slot.verified++; slot.verifiedAt = clock(); slot.busy = false })
    }
    const gap = op === 'gap'
    check((gap || op === 'result') && part === results.length && !reporting && slot.verified >= 2,
      'receipt')
    const entry = {part, start_ms: slot.start_ms, end_ms: slot.end_ms}
    const request = {progress_action: gap ? 'gap' : 'recognized', ...identity}
    const successes = completed + Number(!gap)
    const expected = {state: 'reported', stage: 'recognition', ...identity,
      completed: successes, gaps: gaps + Number(gap),
      progress_percent: Math.floor(100 * successes / cursor.parts)}
    if (gap) {
      check(same(frame, entry) && LOCAL.has(frame.failure_stage) && !('text' in frame))
      expected.failure_stage = request.failure_stage = entry.failure_stage = frame.failure_stage
    } else {
      check(typeof frame.text === 'string' && frame.text.trim() && size(frame.text) <= MAX_TEXT &&
        !('failure_stage' in frame))
    }
    elapsed('verify_to_result_ms', slot.verifiedAt)
    reporting = true
    const receipt = await rpc(request)
    check(same(receipt, expected) && ('failure_stage' in receipt) === gap, 'receipt')
    check(Number.isFinite(receipt.lease_expires) && receipt.lease_expires * 1000 > Date.now() + RESERVE_MS,
      'lease_deadline')
    acknowledged = successes + expected.gaps
    return send(frame.id, {...expected, lease_expires: receipt.lease_expires}, () => {
      slots.delete(part)
      arm(receipt.lease_expires)
      if (!gap) entry.text = frame.text
      results.push(entry)
      completed = successes
      gaps = expected.gaps
      lastDigest = part_sha256
      reporting = false
    })
  }
  async function pump() {
    for (;;) {
      live()
      let line, frame
      try { line = await readLine() }
      catch (cause) { throw wireFailure('bridge_read', cause) }
      live()
      if (typeof line !== 'string' || size(line) > MAX_LINE) throw wireFailure('bridge_frame')
      try { frame = JSON.parse(line) }
      catch { throw wireFailure('bridge_frame') }
      check(frame && typeof frame === 'object')
      if (frame.op === 'failed') {
        const error = new VoiceError(FAILURES.has(frame.stage) ? frame.stage : 'transport')
        if (error.code === 'transport') error.substage = 'worker_transport'
        if (LOCAL.has(error.code) && !reporting) {
          if (completed) error.partial = snapshot()
          // HA stops at the earliest uncommitted slot regardless of which
          // concurrent decoder failed. Exclude partial or unverified pages.
          const head = slots.get(results.length)
          if (head?.verified && !head.busy) {
            error.stopped = {progress_action:'stopped', part:results.length,
              part_sha256:head.digest, failure_stage:error.code}
          }
        }
        throw error
      }
      if (frame.op === 'done') {
        check(cursor.parts > 0 && results.length === cursor.parts && !slots.size &&
          !reading && !reporting && same(frame, {completed, gaps}), 'receipt')
        await writes
        live()
        resolve(snapshot())
        return
      }
      check(frame.id === ++id && integer(frame.part))
      // Do not block the sole reader on a fetch, verification or progress edit.
      const task = frame.op === 'read' ? page(frame) : control(frame)
      task.catch(fail)
    }
  }
  try {
    signal?.addEventListener('abort', cancel, {once: true})
    check(integer(width) && width >= 2 && width <= WINDOW_MAX)
    check(typeof setTimer === 'function' && typeof clearTimer === 'function', 'timers')
    arm()
    pump().catch(fail)
    return await done
  } catch (cause) {
    throw diagnostic(cause instanceof VoiceError ? cause : wireFailure('controller'))
  } finally {
    stop()
    signal?.removeEventListener('abort', cancel)
    if (timer !== undefined) clearTimer(timer)
    if (pendingTimer !== undefined) clearTimer(pendingTimer)
    cursor.bytes = undefined
    slots.clear()
    try { await close() } catch (cause) {
      throw diagnostic(wireFailure('bridge_cleanup', cause, 'cleanup'))
    }
  }
}
