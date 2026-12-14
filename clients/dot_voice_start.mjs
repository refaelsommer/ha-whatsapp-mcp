// Call once after this invocation's fresh fixture and before private launch.
// renew is bound by the caller to the original responder key, token and epoch.
// Do not pass credentials to the sealed worker or retry ambiguous renewals.
export async function voiceStartLease({epoch, lease_expires}, renew, now = Date.now) {
  const reserve = 15000, launchBudget = 60000, ceiling = 301000
  function requireLease(ok, category) {
    if (!ok) throw new Error(category)
  }
  const start = now()
  requireLease(Number.isSafeInteger(epoch) && epoch > 0 && Number.isSafeInteger(lease_expires)
    && lease_expires*1000 <= start+ceiling && lease_expires*1000 > start+reserve, 'lease_deadline')
  if (lease_expires*1000 > start+launchBudget+reserve) return lease_expires
  let result
  try { result = await renew() } catch { throw new Error('renew_transport') }
  function valid(value) {
    requireLease(value && typeof value === 'object' && !Array.isArray(value)
      && !value.isError && !value.error && !value.error_code && value.state !== 'failed', 'renew_failed')
    return value
  }
  valid(result)
  const candidates = []
  if ('structuredContent' in result) {
    const data = valid(result.structuredContent)
    candidates.push('structuredContent' in data ? valid(data.structuredContent) : data)
    if ('structuredContent' in data && ('epoch' in data || 'expires' in data)) candidates.push(data)
  }
  if ('content' in result) {
    const blocks = result.content
    requireLease(Array.isArray(blocks) && blocks.length === 1 && blocks[0]?.type === 'text'
      && typeof blocks[0].text === 'string' && blocks[0].text.length <= 4096, 'renew_shape')
    let data
    try { data = JSON.parse(blocks[0].text) } catch { throw new Error('renew_shape') }
    candidates.push(valid(data))
  }
  const end = now()
  requireLease(end >= start && end+reserve < lease_expires*1000, 'lease_deadline')
  requireLease(candidates.length > 0 && candidates.every(x => x.epoch === epoch &&
    Number.isSafeInteger(x.expires) && x.expires === candidates[0].expires &&
    x.expires > lease_expires && x.expires*1000 > end+launchBudget+reserve &&
    x.expires*1000 <= end+ceiling), 'renew_invalid')
  return candidates[0].expires
}
