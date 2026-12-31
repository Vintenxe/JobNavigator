// What a generated letter says that nothing in the résumé, the notes or the posting shows: the server
// lists it in json_data._claims as { text, where, reason } (backend/analyzer/letter_claims.py). A claim is
// open while the letter still has its text. Pure: neither the letter nor the list is changed here.
const plain = (v) => (typeof v === 'string' ? v : '').replace(/\*\*/g, '').replace(/[’‘]/g, "'").replace(/\s+/g, ' ').trim()

// Where `text` stands in `paragraph` as words of its own, "12" not in "120" or "1.12", or -1.
function find(paragraph, text) {
  const words = text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return paragraph.search(new RegExp(`(?<![\\p{L}\\p{N}]|\\p{N}[.,])${words}(?![\\p{L}\\p{N}]|[.,]\\p{N})`, 'iu'))
}

// Where the sentence around `at` begins and ends.
function sentence(paragraph, at, length) {
  const starts = [...paragraph.matchAll(/[.!?]["”')]*\s+/g)].map((m) => m.index + m[0].length)
  return [starts.filter((n) => n <= at).pop() ?? 0, starts.find((n) => n >= at + length) ?? paragraph.length]
}

// The open claims by sentence, in the order of the letter: [{ paragraph: 1…, text, claims: [{ index in
// json_data._claims, at, text, reason }] }], `at` being where the claim stands in the sentence.
export function openClaims(data) {
  const paragraphs = (Array.isArray(data?.body_paragraphs) ? data.body_paragraphs : []).map(plain)
  const rows = new Map()
  ;(Array.isArray(data?._claims) ? data._claims : []).forEach((c, index) => {
    const text = plain(c?.text)
    const own = Number(/\d+/.exec(c?.where)?.[0]) - 1      // its own paragraph first; it may have moved since
    const n = text ? [own, ...paragraphs.keys()].find((i) => paragraphs[i] !== undefined && find(paragraphs[i], text) >= 0) : undefined
    if (n === undefined) return
    const at = find(paragraphs[n], text)
    const [from, to] = sentence(paragraphs[n], at, text.length)
    const key = `${n}.${from}`
    if (!rows.has(key)) rows.set(key, { paragraph: n + 1, from, to, claims: [] })
    const row = rows.get(key)
    row.to = Math.max(row.to, to)
    row.claims.push({ index, at: at - from, text: paragraphs[n].slice(at, at + text.length), reason: plain(c.reason) })
  })
  return [...rows.values()].sort((a, b) => a.paragraph - b.paragraph || a.from - b.from).map(({ paragraph, from, to, claims }) => ({
    paragraph, text: paragraphs[paragraph - 1].slice(from, to).trimEnd(), claims: claims.sort((a, b) => a.at - b.at || a.index - b.index),
  }))
}
