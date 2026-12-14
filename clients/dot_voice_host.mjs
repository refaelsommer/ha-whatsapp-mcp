/**
 * One verified owner invocation, one sealed private process. The caller owns
 * preflight, environment proof, credential binding, translation and finish.
 * call(args, {signal}) injects the original fence, returning only the HA result.
 * The duplex adapter preserves incomplete UTF-8 lines, disables echo and logs,
 * writes the supplied newline and always kills/reaps its child on close().
 * Supply hash(Uint8Array) -> hex and unbase64(string) -> Uint8Array when
 * WebCrypto or atob are unavailable. Optional timing({metric_ms: number})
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
const clock = () => globalThis.performance?.now?.() ?? Date.now()
const integer = Number.isSafeInteger
const hex = x => typeof x === 'string' && /^[a-f0-9]{64}$/.test(x)
const size = s => new TextEncoder().encode(s).length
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
function check(valid, code = 'protocol') {
  if (!valid) throw new VoiceError(code)
}
async function sha256(bytes) {
  const hash = await globalThis.crypto.subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('')
}
function decode(encoded) {
  const raw = atob(encoded)
  return Uint8Array.from(raw, ch => ch.charCodeAt(0))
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
  signal, width = WINDOW_MAX, hash = sha256, unbase64 = decode, timing}) {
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
    clearTimeout(timer)
    timer = setTimeout(() => fail(new VoiceError('lease_deadline')), deadline - now)
  }
  async function rpc(args) {
    live()
    const started = clock()
    let value
    try {
      value = await call(args, {signal: controller?.signal ?? signal})
    } finally {
      elapsed(args.progress_action === 'read' ? 'read_ms' :
        args.progress_action === 'verify' ? 'verify_ms' : 'report_ms', started)
    }
    live()
    check(value && typeof value === 'object' && !value.isError && !value.error, 'transport')
    if (args.progress_action === 'read' && value.state === 'processing') {
      check(value.error_code === 'TRANSCRIPTION_PREPARING' && value.window === width &&
        integer(value.retry_after_seconds) && value.retry_after_seconds > 0 &&
        !('audio_base64' in value), 'processing')
    } else if ('error_code' in value || value.state === 'failed') {
      const error = new VoiceError('denied')
      if (SERVER_CODES.has(value.error_code)) error.error_code = value.error_code
      if (SERVER_STAGES.has(value.failed_stage)) error.failed_stage = value.failed_stage
      for (const key of ['limit_bytes', 'limit_seconds']) {
        if (integer(value[key]) && value[key] > 0) error[key] = value[key]
      }
      throw error
    }
    return value
  }
  // Frames may finish out of order. Commit state immediately before the write
  // so a fast child may react before the write promise settles.
  function send(id, reply, commit) {
    const line = JSON.stringify({id, reply}) + '\n'
    check(size(line) <= MAX_LINE)
    writes = writes.then(() => {
      live()
      commit()
      return writeLine(line)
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
        await new Promise(r => { pendingTimer = setTimeout(r, delay) })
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
      const line = await readLine()
      live()
      check(typeof line === 'string' && size(line) <= MAX_LINE, 'transport')
      const frame = JSON.parse(line)
      check(frame && typeof frame === 'object')
      if (frame.op === 'failed') {
        const error = new VoiceError(FAILURES.has(frame.stage) ? frame.stage : 'transport')
        if (LOCAL.has(error.code) && completed && !reporting) error.partial = snapshot()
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
    arm()
    pump().catch(fail)
    return await done
  } finally {
    stop()
    signal?.removeEventListener('abort', cancel)
    clearTimeout(timer)
    clearTimeout(pendingTimer)
    cursor.bytes = undefined
    slots.clear()
    try { await close() } catch { throw new VoiceError('cleanup') }
  }
}
