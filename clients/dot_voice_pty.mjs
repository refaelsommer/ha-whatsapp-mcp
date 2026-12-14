/**
 * One raw, echo-disabled, isolated PTY per invocation. The trusted caller binds
 * exchange and terminate to that exact process. Only exchange consumes frames.
 * Never print either side of this stream, including errors from its provider.
 */
const FRAGMENT = 15000, OUTBOUND = 32000, PHYSICAL = 32768, LOGICAL = 512 * 1024
const MAX_WAITERS = 16, IDLE_MS = 40
const validData = s => typeof s === 'string' && !/[^\x20-\x7e\n]/.test(s)
const validHash = s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s)
// Compare internal sentinels by identity. Providers can throw arbitrary objects
// (including getters or a forged substage). Never inspect or rethrow them.
const ptyTimeout = Symbol(), ptyDigest = Symbol(), ptyProvider = Symbol()
function failure(substage = 'pty_frame') {
  const code = substage.startsWith('pty_cleanup_') ? 'cleanup' : 'transport'
  return Object.assign(new Error(code), {code, substage})
}
function requireFrame(ok) {
  if (!ok) throw failure()
}

export function createVoicePTY({exchange, terminate, hash, timeoutMs = 10000, cleanupTimeoutMs = 30000,
  setTimer = globalThis.setTimeout, clearTimer = globalThis.clearTimeout}) {
  requireFrame([exchange, terminate, hash, setTimer, clearTimer].every(f => typeof f === 'function') &&
    [timeoutMs, cleanupTimeoutMs].every(ms => Number.isSafeInteger(ms) && ms > 0 && ms <= 60000))

  // Keep a single budget for a physical request and all reads of its response.
  async function bounded(operation, timeout) {
    let timer
    try {
      return await Promise.race([
        new Promise((_, reject) => { timer = setTimer(() => reject(ptyTimeout), timeout) }),
        Promise.resolve().then(operation),
      ])
    } finally {
      clearTimer(timer)
    }
  }

  const reads = [], writes = [], ready = []
  let tail = '', queued = 0, received = 0, seq = 0
  let pump, wake, physical, closing, closed = false
  let lastSettled = 0, started = 0, elapsed = 0

  // Settlement describes ownership of the terminal, never success of a
  // request. A drain shares its originating sequence. Only close() confirms
  // that the trusted provider checked the process exits.
  function ptyStatus() {
    return {exchange_settled: !physical, last_settled_seq: lastSettled,
      exchange_elapsed_ms: physical ? Math.max(0, Date.now() - started) : elapsed}
  }

  async function digest(data) {
    // ASCII is the only physical alphabet, including escaped Unicode text.
    try {
      const value = await hash(Uint8Array.from(data, c => c.charCodeAt(0)))
      if (validHash(value)) return value
    } catch { /* Never expose a failed hash provider's payload. */ }
    throw ptyDigest
  }

  async function frame(data) {
    const request = JSON.stringify({seq: ++seq, data, sha256: await digest(data)}) + '\n'
    requireFrame(request.length <= PHYSICAL)
    let response = '', sent = false
    do {
      requireFrame(!closed)
      // '?' drains the existing response. Never repeat an uncertain write.
      // The logical deadline can expire while the provider still owns stdin.
      // Register the actual exchange before entering any provider code.
      started = Date.now()
      physical = Promise.resolve().then(() => {
        requireFrame(!closed)
        return exchange(sent ? '?\n' : request)
      })
      let piece
      try {
        piece = await physical
      } catch {
        throw ptyProvider
      } finally {
        lastSettled = seq
        elapsed = Math.max(0, Date.now() - started)
        physical = undefined
      }
      requireFrame(!closed)
      sent = true
      requireFrame(validData(piece) && response.length + piece.length <= PHYSICAL)
      response += piece
      if (!piece) await new Promise(resolve => setTimer(resolve, IDLE_MS))
    } while (!response.includes('\n'))
    requireFrame(response.indexOf('\n') === response.length - 1)
    const reply = JSON.parse(response)
    requireFrame(reply && Object.keys(reply).length === 3 && reply.seq === seq &&
      validData(reply.data) && reply.data.length <= FRAGMENT)
    if (!validHash(reply.sha256) || reply.sha256 !== await digest(reply.data)) throw ptyDigest
    return reply.data
  }

  function receive(data) {
    received += data.length
    requireFrame(received <= LOGICAL)
    tail += data
    for (let end; (end = tail.indexOf('\n')) !== -1;) {
      requireFrame(end > 0 && ready.length < MAX_WAITERS)
      const line = tail.slice(0, end + 1)
      tail = tail.slice(end + 1)
      if (reads.length) {
        received -= line.length
        reads.shift().resolve(line)
      } else ready.push(line)
    }
  }

  function idle() {
    return new Promise(resolve => {
      const timer = setTimer(() => wake(), IDLE_MS)
      wake = () => { clearTimer(timer); wake = undefined; resolve() }
    })
  }

  async function drive() {
    while (!closed && (writes.length || reads.length)) {
      const writer = writes[0]
      let data = writer ? writer.line.slice(writer.offset, writer.offset + OUTBOUND) : ''
      // Most input is plain base64. Leave room for escaping and the envelope.
      if (data.length > FRAGMENT && JSON.stringify(data).length >= 32500)
        data = data.slice(0, FRAGMENT)
      const incoming = await bounded(() => frame(data), timeoutMs)
      if (closed) return
      receive(incoming)
      if (writer) {
        writer.offset += data.length
        queued -= data.length
        if (writer.offset === writer.line.length) writes.shift().resolve()
      }
      // A nonempty wire ping avoids an empty stdin call. A queued reply
      // interrupts the short idle delay without a second PTY reader.
      if (!incoming && !writes.length && reads.length) await idle()
    }
  }

  function start() {
    if (closed) return
    if (writes.length) wake?.()
    if (pump || (!reads.length && !writes.length)) return
    pump = drive().catch(reason => {
      shutdown(reason === ptyTimeout ? 'pty_timeout' : reason === ptyDigest ? 'pty_digest'
        : reason === ptyProvider ? 'pty_provider' : 'pty_frame')
    }).finally(() => {
      pump = undefined
      start()
    })
  }

  function shutdown(substage) {
    if (closing) return closing
    closed = true
    wake?.()
    for (const item of [...reads, ...writes]) item.reject(failure(substage))
    reads.length = writes.length = ready.length = 0
    tail = ''
    // A logical timeout never grants a second writer access to the session.
    // On cleanup timeout the caller sees failure, but the one reap remains
    // chained to the real exchange, even if it settles much later.
    const idle = physical?.catch(() => {})
    closing = bounded(async () => {
      await idle
      await terminate()
    }, cleanupTimeoutMs).catch(reason => {
      throw failure(reason === ptyTimeout ? 'pty_cleanup_timeout' : 'pty_cleanup_provider')
    })
    closing.catch(() => {}) // A failed pump can close before the host's finally.
    return closing
  }

  function close() { return shutdown('pty_closed') }

  function readLine() {
    if (closed) return Promise.reject(failure('pty_closed'))
    if (reads.length >= MAX_WAITERS) {
      shutdown('pty_frame')
      return Promise.reject(failure())
    }
    if (ready.length) {
      const line = ready.shift()
      received -= line.length
      return Promise.resolve(line)
    }
    return new Promise((resolve, reject) => {
      reads.push({resolve, reject})
      start()
    })
  }

  function writeLine(line) {
    if (closed) return Promise.reject(failure('pty_closed'))
    if (writes.length >= MAX_WAITERS || !validData(line) ||
        line.length < 2 || line.indexOf('\n') !== line.length - 1 || queued + line.length > LOGICAL) {
      shutdown('pty_frame')
      return Promise.reject(failure())
    }
    return new Promise((resolve, reject) => {
      queued += line.length
      writes.push({line, offset: 0, resolve, reject})
      start()
    })
  }

  return {readLine, writeLine, close, ptyStatus}
}
