export const ACCESS_TOKEN_KEY = 'companyos_access_token'

const SESSION_EXPIRED_EVENT = 'companyos:session-expired'

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(
    message: string,
    status: number,
    detail: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export class AuthorizationError extends ApiError {
  constructor(message: string, detail: unknown) {
    super(message, 403, detail)
    this.name = 'AuthorizationError'
  }
}

function getErrorMessage(payload: unknown, fallback: string): string {
  if (
    typeof payload === 'object' &&
    payload !== null &&
    'detail' in payload
  ) {
    const detail = payload.detail
    if (typeof detail === 'string') {
      return detail
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) =>
          typeof item === 'object' &&
          item !== null &&
          'msg' in item &&
          typeof item.msg === 'string'
            ? item.msg
            : null,
        )
        .filter((message): message is string => message !== null)
      if (messages.length) {
        return messages.join(' ')
      }
    }
  }
  return fallback
}

async function parseResponse(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return undefined
  }

  const text = await response.text()
  if (!text) {
    return undefined
  }

  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  options: { authenticated?: boolean } = {},
): Promise<T> {
  const authenticated = options.authenticated ?? true
  const headers = new Headers(init.headers)
  const token = window.sessionStorage.getItem(ACCESS_TOKEN_KEY)
  if (authenticated && token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (typeof init.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(path, { ...init, headers })
  const payload = await parseResponse(response)

  if (response.status === 401 && authenticated) {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
  }
  if (!response.ok) {
    const message = getErrorMessage(payload, `Request failed (${response.status}).`)
    if (response.status === 403) {
      throw new AuthorizationError(message, payload)
    }
    throw new ApiError(message, response.status, payload)
  }
  return payload as T
}

export function subscribeToSessionExpired(handler: () => void): () => void {
  window.addEventListener(SESSION_EXPIRED_EVENT, handler)
  return () => window.removeEventListener(SESSION_EXPIRED_EVENT, handler)
}
