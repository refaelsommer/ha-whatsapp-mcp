// Called only after one launch with yield_time_ms=1500. The caller retains
// ownership of that child until a checked stop/exit, including on failure.
// deadlineMs already excludes the lease reserve. The supervisor enforces it
// independently even if the provider never resolves a terminal operation.
export async function readVoiceReady(first, {drain, attest, live, deadlineMs, now = Date.now}) {
  const id = first?.session_id
  let line = '', response = first
  function check() {
    if (!Number.isSafeInteger(deadlineMs) || !(now() < deadlineMs) || live() !== true)
      throw new Error('startup_expired')
  }
  try {
    for (let n = 0; n <= 2; n++) {
      check()
      if (!Number.isSafeInteger(id) || id <= 0 || response?.session_id !== id ||
          response.exit_code != null || response.isError || response.error ||
          response.truncated || typeof response.output !== 'string')
        throw new Error()
      line += response.output
      if (line.length > 32768 || /[^ -~\n]/.test(line)) throw new Error()
      if (line.includes('\n')) {
        if (line.indexOf('\n') !== line.length-1 || line.length < 2 ||
            await attest(line, id) !== true) throw new Error()
        check()
        return id
      }
      // Empty provider reads can take five seconds regardless of yield.
      // Never overlap a pending drain with another operation or repeat launch.
      if (n === 2 || deadlineMs-now() <= 5000) break
      response = await drain({session_id:id, chars:'', yield_time_ms:1500})
    }
  } catch { /* No raw host diagnostics or partial attestation. */ }
  throw new Error('startup_unconfirmed')
}
