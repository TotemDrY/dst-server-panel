const decoder = new TextDecoder('utf-8')

function entryName(view, offset, length) {
  return decoder.decode(new Uint8Array(view.buffer, offset, length))
}

function findClusterEntry(view, eocd) {
  const count = view.getUint16(eocd + 10, true)
  let offset = view.getUint32(eocd + 16, true)
  let match = null
  for (let i = 0; i < count; i++) {
    if (view.getUint32(offset, true) !== 0x02014b50) break
    const method = view.getUint16(offset + 10, true)
    const compressedSize = view.getUint32(offset + 20, true)
    const nameLength = view.getUint16(offset + 28, true)
    const extraLength = view.getUint16(offset + 30, true)
    const commentLength = view.getUint16(offset + 32, true)
    const localOffset = view.getUint32(offset + 42, true)
    const name = entryName(view, offset + 46, nameLength)
    if (name === 'cluster.ini' || name.endsWith('/cluster.ini')) {
      if (!match || name.length < match.name.length) {
        match = { method, compressedSize, localOffset, name }
      }
    }
    offset += 46 + nameLength + extraLength + commentLength
  }
  return match
}

async function readEntryText(view, entry) {
  if (view.getUint32(entry.localOffset, true) !== 0x04034b50) return ''
  const nameLength = view.getUint16(entry.localOffset + 26, true)
  const extraLength = view.getUint16(entry.localOffset + 28, true)
  const start = entry.localOffset + 30 + nameLength + extraLength
  const bytes = new Uint8Array(view.buffer, start, entry.compressedSize)
  if (entry.method === 0) return decoder.decode(bytes)
  if (entry.method !== 8 || typeof DecompressionStream === 'undefined') return ''
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'))
  return new Response(stream).text()
}

export async function readBackupClusterName(filename) {
  const response = await fetch(`/api/saves/backups/${encodeURIComponent(filename)}/download`, {
    credentials: 'same-origin',
  })
  if (!response.ok) return ''
  const view = new DataView(await response.arrayBuffer())
  const minimum = Math.max(0, view.byteLength - 65557)
  let eocd = -1
  for (let i = view.byteLength - 22; i >= minimum; i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      eocd = i
      break
    }
  }
  if (eocd < 0) return ''
  const entry = findClusterEntry(view, eocd)
  if (!entry) return ''
  const text = await readEntryText(view, entry)
  return text.match(/cluster_name\s*=\s*([^\r\n]+)/)?.[1].trim() || ''
}
