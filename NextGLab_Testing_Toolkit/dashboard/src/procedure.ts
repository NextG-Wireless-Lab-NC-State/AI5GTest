/** Parse library step prose into from → message → to (+ interface). */

export type ProcedureHop = {
  step: number
  from: string
  to: string
  message: string
  iface: string
  raw: string
}

const SEND_RE =
  /^(?:The\s+)?(.+?)\s+(?:sends|forwards|replies with|transmits|delivers)\s+(.+?)\s+to\s+(?:the\s+)?(.+?)(?:\s+over\s+([A-Za-z0-9_/-]+))?\s*\.?$/i

const CARRYING_RE =
  /^(?:The\s+)?(.+?)\s+(?:sends|forwards)\s+(.+?)\s+carrying\s+(.+?)\s+to\s+(?:the\s+)?(.+?)(?:\s+over\s+([A-Za-z0-9_/-]+))?\s*\.?$/i

export function parseProcedureStep(raw: string, step: number): ProcedureHop {
  const text = raw.trim()
  const carry = text.match(CARRYING_RE)
  if (carry) {
    return {
      step,
      from: cleanEntity(carry[1]),
      message: cleanMsg(`${carry[2]} / ${carry[3]}`),
      to: cleanEntity(carry[4]),
      iface: carry[5] ? carry[5].trim() : '—',
      raw: text,
    }
  }
  const send = text.match(SEND_RE)
  if (send) {
    return {
      step,
      from: cleanEntity(send[1]),
      message: cleanMsg(send[2]),
      to: cleanEntity(send[3]),
      iface: send[4] ? send[4].trim() : '—',
      raw: text,
    }
  }
  return {
    step,
    from: '—',
    to: '—',
    message: text,
    iface: '—',
    raw: text,
  }
}

function cleanEntity(s: string): string {
  return s.replace(/^the\s+/i, '').replace(/\s+/g, ' ').trim()
}

function cleanMsg(s: string): string {
  return s.replace(/\s+/g, ' ').trim()
}

export function parseProcedure(steps: string[]): ProcedureHop[] {
  return steps.map((s, i) => parseProcedureStep(s, i + 1))
}
