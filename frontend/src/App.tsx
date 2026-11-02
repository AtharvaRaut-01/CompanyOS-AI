import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import {
  ArrowUp,
  Bot,
  Building2,
  Check,
  ChevronDown,
  Copy,
  Ellipsis,
  LoaderCircle,
  LogOut,
  Menu,
  MessageSquareText,
  Plus,
  Search,
  Settings,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  UserRound,
} from 'lucide-react'
import './App.css'

type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  createdAt: string
  feedback?: 'helpful' | 'not-helpful' | null
}

type Conversation = {
  id: string
  title: string
  updatedAt: string
  messages: Message[]
}

type AuthenticatedUser = {
  name: string
  role: { name: string }
}

type ChatResult = {
  response: string
  conversation_id: string
}

const ACCESS_TOKEN_KEY = 'companyos_access_token'

class UnauthorizedError extends Error {}

const suggestions = [
  'Help me understand the company leave policy.',
  'How do I raise an IT support request?',
  'Find information about employee benefits.',
  'Summarize the work-from-home policy.',
]

function isRecord(payload: unknown): payload is Record<string, unknown> {
  return typeof payload === 'object' && payload !== null
}

function getChatResult(payload: unknown): ChatResult | null {
  if (
    isRecord(payload) &&
    typeof payload.response === 'string' &&
    typeof payload.conversation_id === 'string'
  ) {
    return {
      response: payload.response,
      conversation_id: payload.conversation_id,
    }
  }

  return null
}

function getAuthenticatedUser(payload: unknown): AuthenticatedUser | null {
  if (
    !isRecord(payload) ||
    !isRecord(payload.user) ||
    typeof payload.user.name !== 'string' ||
    !isRecord(payload.user.role) ||
    typeof payload.user.role.name !== 'string'
  ) {
    return null
  }

  return {
    name: payload.user.name,
    role: { name: payload.user.role.name },
  }
}

function getConversationList(payload: unknown): Conversation[] | null {
  if (!Array.isArray(payload)) {
    return null
  }

  const conversations: Conversation[] = []
  for (const item of payload) {
    if (
      !isRecord(item) ||
      typeof item.id !== 'string' ||
      typeof item.title !== 'string' ||
      typeof item.updated_at !== 'string'
    ) {
      return null
    }
    conversations.push({
      id: item.id,
      title: item.title,
      updatedAt: item.updated_at,
      messages: [],
    })
  }
  return conversations
}

function getConversationHistory(payload: unknown): Conversation | null {
  if (
    !isRecord(payload) ||
    typeof payload.id !== 'string' ||
    typeof payload.title !== 'string' ||
    typeof payload.updated_at !== 'string' ||
    !Array.isArray(payload.messages)
  ) {
    return null
  }

  const messages: Message[] = []
  for (const item of payload.messages) {
    if (
      !isRecord(item) ||
      typeof item.id !== 'string' ||
      (item.role !== 'user' && item.role !== 'assistant') ||
      typeof item.content !== 'string' ||
      typeof item.created_at !== 'string'
    ) {
      return null
    }
    messages.push({
      id: item.id,
      role: item.role,
      content: item.content,
      createdAt: item.created_at,
    })
  }
  return {
    id: payload.id,
    title: payload.title,
    updatedAt: payload.updated_at,
    messages,
  }
}

function getErrorDetail(payload: unknown): string | null {
  if (
    typeof payload === 'object' &&
    payload !== null &&
    'detail' in payload &&
    typeof payload.detail === 'string'
  ) {
    return payload.detail
  }

  return null
}

function createConversation(title = 'New chat'): Conversation {
  return {
    id: `local-${Date.now()}-${Math.random()}`,
    title,
    updatedAt: new Date().toISOString(),
    messages: [],
  }
}

function isServerConversationId(id: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)
}

function formatTime(timestamp: string): string {
  return new Date(timestamp).toLocaleTimeString([], {
    hour: 'numeric',
    minute: '2-digit',
  })
}

function summarizeConversationTitle(text: string): string {
  const cleaned = text.trim().replace(/\s+/g, ' ')
  return cleaned.length > 32 ? `${cleaned.slice(0, 32).trim()}…` : cleaned
}

function App() {
  const [conversations, setConversations] = useState<Conversation[]>([
    createConversation('New chat'),
  ])
  const [activeConversationId, setActiveConversationId] = useState<string>(
    conversations[0]?.id ?? '',
  )
  const [accessToken, setAccessToken] = useState<string | null>(() =>
    window.sessionStorage.getItem(ACCESS_TOKEN_KEY),
  )
  const [authenticatedUser, setAuthenticatedUser] = useState<AuthenticatedUser | null>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [isLoggingIn, setIsLoggingIn] = useState(false)
  const [isLoadingHistory, setIsLoadingHistory] = useState(() =>
    Boolean(window.sessionStorage.getItem(ACCESS_TOKEN_KEY)),
  )
  const [authError, setAuthError] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [now, setNow] = useState(() => Date.now())

  const endSession = useCallback((message: string) => {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    setAccessToken(null)
    setAuthenticatedUser(null)
    setIsLoadingHistory(false)
    setAuthError(message)
  }, [])

  const fetchProtected = useCallback(
    async (path: string, init: RequestInit = {}): Promise<Response> => {
      const headers = new Headers(init.headers)
      headers.set('Authorization', `Bearer ${accessToken}`)
      const response = await fetch(path, { ...init, headers })
      if (response.status === 401) {
        endSession('Your session has expired. Sign in again to continue.')
        throw new UnauthorizedError('Authentication is required.')
      }
      return response
    },
    [accessToken, endSession],
  )

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAuthError(null)
    setIsLoggingIn(true)

    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })
      const payload: unknown = await response.json()

      if (!response.ok) {
        throw new Error(
          getErrorDetail(payload) ?? 'Sign in could not be completed.',
        )
      }
      if (
        !isRecord(payload) ||
        typeof payload.access_token !== 'string' ||
        !payload.access_token
      ) {
        throw new Error('The server returned an unexpected sign-in response.')
      }

      const user = getAuthenticatedUser(payload)
      if (!user) {
        throw new Error('The server returned an unexpected user profile.')
      }

      window.sessionStorage.setItem(ACCESS_TOKEN_KEY, payload.access_token)
      setAuthenticatedUser(user)
      setIsLoadingHistory(true)
      setAccessToken(payload.access_token)
      setPassword('')
    } catch (loginError) {
      setAuthError(
        loginError instanceof TypeError
          ? 'Could not reach the backend. Make sure the API server is running.'
          : loginError instanceof Error
            ? loginError.message
            : 'Sign in could not be completed.',
      )
    } finally {
      setIsLoggingIn(false)
    }
  }

  function handleLogout() {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    setAccessToken(null)
    setAuthenticatedUser(null)
    setIsLoadingHistory(false)
    setAuthError(null)
    setPassword('')
    setError(null)
  }

  useEffect(() => {
    if (!accessToken) {
      return
    }

    let cancelled = false
    async function loadAuthenticatedWorkspace() {
      try {
        const [profileResponse, conversationsResponse] = await Promise.all([
          fetchProtected('/api/auth/me'),
          fetchProtected('/api/chat/conversations'),
        ])
        const profilePayload: unknown = await profileResponse.json()
        const conversationsPayload: unknown = await conversationsResponse.json()

        if (!profileResponse.ok || !conversationsResponse.ok) {
          const detail = getErrorDetail(
            !profileResponse.ok ? profilePayload : conversationsPayload,
          )
          throw new Error(detail ?? 'Could not load your chat history.')
        }

        const user = getAuthenticatedUser({ user: profilePayload })
        const history = getConversationList(conversationsPayload)
        if (!user || !history) {
          throw new Error('The server returned unexpected account or history data.')
        }

        if (!cancelled) {
          setAuthError(null)
          setAuthenticatedUser(user)
          const nextConversations = history.length
            ? history
            : [createConversation('New chat')]
          setConversations(nextConversations)
          setActiveConversationId(nextConversations[0].id)
        }
      } catch (loadError) {
        if (!cancelled && !(loadError instanceof UnauthorizedError)) {
          setAuthError(
            loadError instanceof TypeError
              ? 'Could not reach the backend. Make sure the API server is running.'
              : loadError instanceof Error
                ? loadError.message
                : 'Could not load your chat history.',
          )
        }
      } finally {
        if (!cancelled) {
          setIsLoadingHistory(false)
        }
      }
    }

    void loadAuthenticatedWorkspace()
    return () => {
      cancelled = true
    }
  }, [accessToken, fetchProtected])

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNow(Date.now())
    }, 60000)

    return () => {
      window.clearInterval(timer)
    }
  }, [])

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ??
    conversations[0]

  const filteredConversations = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    if (!query) {
      return conversations
    }

    return conversations.filter((conversation) =>
      conversation.title.toLowerCase().includes(query),
    )
  }, [conversations, searchQuery])

  const groupedConversations = useMemo(() => {
    const groups = {
      today: [] as Conversation[],
      yesterday: [] as Conversation[],
      last7days: [] as Conversation[],
      older: [] as Conversation[],
    }

    for (const conversation of filteredConversations) {
      const updated = new Date(conversation.updatedAt)
      const diffDays = Math.floor(
        (now - updated.getTime()) / (1000 * 60 * 60 * 24),
      )

      if (diffDays === 0) {
        groups.today.push(conversation)
      } else if (diffDays === 1) {
        groups.yesterday.push(conversation)
      } else if (diffDays <= 7) {
        groups.last7days.push(conversation)
      } else {
        groups.older.push(conversation)
      }
    }

    return groups
  }, [filteredConversations, now])

  async function submitMessage(message: string, replaceLastAssistant = false) {
    if (!message.trim() || isSending) {
      return
    }

    const userMessage: Message = {
      id: `local-${Date.now()}-user`,
      role: 'user',
      content: message,
      createdAt: new Date().toISOString(),
    }

    setError(null)
    setDraft('')
    setIsSending(true)

    setConversations((current) =>
      current.map((conversation) => {
        if (conversation.id !== activeConversationId) {
          return conversation
        }

        const nextMessages = replaceLastAssistant
          ? conversation.messages.filter((item) => item.role !== 'assistant' || item.id !== conversation.messages.at(-1)?.id)
          : conversation.messages

        const title =
          conversation.messages.length === 0 && conversation.title === 'New chat'
            ? summarizeConversationTitle(message)
            : conversation.title

        return {
          ...conversation,
          title,
          updatedAt: new Date().toISOString(),
          messages: [...nextMessages, userMessage],
        }
      }),
    )

    try {
      const requestConversationId = activeConversationId
      const chatBody: { message: string; conversation_id?: string } = { message }
      if (isServerConversationId(requestConversationId)) {
        chatBody.conversation_id = requestConversationId
      }

      const response = await fetchProtected('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(chatBody),
      })
      const payload: unknown = await response.json()

      if (!response.ok) {
        throw new Error(
          getErrorDetail(payload) ?? 'The request could not be completed.',
        )
      }

      const result = getChatResult(payload)
      if (result === null) {
        throw new Error('The server returned an unexpected response.')
      }

      const assistantMessage: Message = {
        id: `local-${Date.now()}-assistant`,
        role: 'assistant',
        content: result.response,
        createdAt: new Date().toISOString(),
        feedback: null,
      }

      setConversations((current) =>
        current.map((conversation) => {
          if (conversation.id !== requestConversationId) {
            return conversation
          }

          return {
            ...conversation,
            id: result.conversation_id,
            updatedAt: new Date().toISOString(),
            messages: [...conversation.messages, assistantMessage],
          }
        }),
      )
      setActiveConversationId((current) =>
        current === requestConversationId ? result.conversation_id : current,
      )
    } catch (requestError) {
      if (requestError instanceof UnauthorizedError) {
        return
      }
      setError(
        requestError instanceof TypeError
          ? 'Could not reach the backend. Make sure the API server is running.'
          : requestError instanceof Error
            ? requestError.message
            : 'Something went wrong. Please try again.',
      )
    } finally {
      setIsSending(false)
    }
  }

  function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void submitMessage(draft)
  }

  function handleSuggestionClick(suggestion: string) {
    setDraft(suggestion)
    setSidebarOpen(false)
  }

  function handleNewChat() {
    const nextConversation = createConversation('New chat')
    setConversations((current) => [nextConversation, ...current])
    setActiveConversationId(nextConversation.id)
    setDraft('')
    setError(null)
    setSidebarOpen(false)
  }

  async function handleSelectConversation(conversationId: string) {
    setActiveConversationId(conversationId)
    setSidebarOpen(false)
    const selected = conversations.find((item) => item.id === conversationId)
    if (
      !selected ||
      selected.messages.length ||
      !isServerConversationId(conversationId)
    ) {
      return
    }

    try {
      const response = await fetchProtected(
        `/api/chat/conversations/${conversationId}`,
      )
      const payload: unknown = await response.json()
      if (!response.ok) {
        throw new Error(
          getErrorDetail(payload) ?? 'Could not load this conversation.',
        )
      }
      const history = getConversationHistory(payload)
      if (!history) {
        throw new Error('The server returned unexpected conversation data.')
      }
      setConversations((current) =>
        current.map((item) => (item.id === conversationId ? history : item)),
      )
    } catch (historyError) {
      if (historyError instanceof UnauthorizedError) {
        return
      }
      setError(
        historyError instanceof Error
          ? historyError.message
          : 'Could not load this conversation.',
      )
    }
  }

  function handleRegenerate(messageId: string) {
    const currentMessages = activeConversation?.messages ?? []
    const messageToResend = currentMessages
      .slice()
      .reverse()
      .find((item) => item.role === 'user' && item.id !== messageId)

    if (!messageToResend) {
      return
    }

    const assistantMessage = currentMessages.at(-1)
    if (assistantMessage?.role === 'assistant') {
      setConversations((current) =>
        current.map((conversation) => {
          if (conversation.id !== activeConversationId) {
            return conversation
          }

          return {
            ...conversation,
            messages: conversation.messages.filter(
              (item) => item.id !== assistantMessage.id,
            ),
          }
        }),
      )
    }

    void submitMessage(messageToResend.content, true)
  }

  async function handleCopy(content: string, messageId: string) {
    try {
      await navigator.clipboard.writeText(content)
      setCopiedMessageId(messageId)
      window.setTimeout(() => setCopiedMessageId((current) => (current === messageId ? null : current)), 1400)
    } catch {
      setError('Copy failed. Please copy the response manually.')
    }
  }

  function updateMessageFeedback(messageId: string, feedback: 'helpful' | 'not-helpful') {
    setConversations((current) =>
      current.map((conversation) => {
        if (conversation.id !== activeConversationId) {
          return conversation
        }

        return {
          ...conversation,
          messages: conversation.messages.map((message) =>
            message.id === messageId
              ? { ...message, feedback: message.feedback === feedback ? null : feedback }
              : message,
          ),
        }
      }),
    )
  }

  if (!accessToken) {
    return (
      <main className="login-shell">
        <section className="login-card" aria-labelledby="login-title">
          <div className="login-brand">
            <span className="brand-mark" aria-hidden="true">
              <Building2 size={18} strokeWidth={2.2} />
            </span>
            <div>
              <div className="brand-name">CompanyOS</div>
              <div className="brand-subtitle">Enterprise AI Workspace</div>
            </div>
          </div>
          <p className="eyebrow">WELCOME BACK</p>
          <h1 id="login-title">Sign in to your workspace</h1>
          <p className="login-description">
            Use your CompanyOS account to continue to your secure AI workspace.
          </p>
          {authError && (
            <div className="error-message" role="alert">
              {authError}
            </div>
          )}
          <form className="login-form" onSubmit={(event) => void handleLogin(event)}>
            <label htmlFor="login-email">Work email</label>
            <input
              autoComplete="username"
              id="login-email"
              onChange={(event) => setEmail(event.target.value)}
              required
              type="email"
              value={email}
            />
            <label htmlFor="login-password">Password</label>
            <input
              autoComplete="current-password"
              id="login-password"
              onChange={(event) => setPassword(event.target.value)}
              required
              type="password"
              value={password}
            />
            <button className="login-button" disabled={isLoggingIn} type="submit">
              {isLoggingIn ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
          <p className="login-security-note">
            Your session ends when this browser tab is closed.
          </p>
        </section>
      </main>
    )
  }

  const profileName = authenticatedUser?.name ?? 'CompanyOS user'
  const profileInitials = profileName
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join('')
  const profileRole = authenticatedUser?.role.name ?? 'employee'

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="sidebar-header">
          <div className="brand-row">
            <span className="brand-mark" aria-hidden="true">
              <Building2 size={18} strokeWidth={2.2} />
            </span>
            <div>
              <div className="brand-name">CompanyOS</div>
              <div className="brand-subtitle">Enterprise AI Workspace</div>
            </div>
          </div>

          <button className="new-chat-button" onClick={handleNewChat} type="button">
            <Plus size={16} />
            <span>New Chat</span>
          </button>
        </div>

        <div className="sidebar-section conversation-panel">
          <label className="search-box" aria-label="Search conversations">
            <Search size={14} />
            <input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search conversations"
              type="search"
            />
          </label>

          <div className="section-heading-row">
            <span>Recent conversations</span>
          </div>

          <div className="conversation-list" role="list">
            {filteredConversations.length === 0 ? (
              <p className="empty-history">No conversations match your search.</p>
            ) : (
              ['today', 'yesterday', 'last7days', 'older'].map((groupName) => {
                const key = groupName as keyof typeof groupedConversations
                const items = groupedConversations[key]

                if (!items.length) {
                  return null
                }

                const heading =
                  groupName === 'today'
                    ? 'Today'
                    : groupName === 'yesterday'
                      ? 'Yesterday'
                      : groupName === 'last7days'
                        ? 'Previous 7 days'
                        : 'Older'

                return (
                  <div key={groupName} className="conversation-group">
                    <div className="group-label">{heading}</div>
                    {items.map((conversation) => (
                      <button
                        key={conversation.id}
                        className={`conversation-item ${
                          activeConversationId === conversation.id ? 'active' : ''
                        }`}
                        onClick={() => void handleSelectConversation(conversation.id)}
                        type="button"
                      >
                        <span className="conversation-title">
                          {conversation.title || 'New chat'}
                        </span>
                        <span className="conversation-menu" aria-label="Conversation options">
                          <Ellipsis size={14} />
                        </span>
                      </button>
                    ))}
                  </div>
                )
              })
            )}
          </div>
        </div>

        <div className="sidebar-footer">
          <div className="profile-card">
            <div className="avatar">{profileInitials}</div>
            <div className="profile-meta">
              <span className="profile-name">{profileName}</span>
              <span className="profile-role">{profileRole}</span>
            </div>
            <div className="profile-menu-wrap">
              <button
                className="profile-toggle"
                onClick={() => setProfileMenuOpen((current) => !current)}
                type="button"
                aria-label="Open profile menu"
              >
                <ChevronDown size={15} />
              </button>

              {profileMenuOpen && (
                <div className="profile-menu" role="menu" aria-label="Profile menu">
                  <button type="button" role="menuitem">
                    <UserRound size={14} />
                    My Profile
                  </button>
                  <button type="button" role="menuitem">
                    <Settings size={14} />
                    Settings
                  </button>
                  <button type="button" role="menuitem">
                    <Sparkles size={14} />
                    Theme preferences
                  </button>
                  <button
                    className="menu-logout"
                    onClick={() => {
                      setProfileMenuOpen(false)
                      handleLogout()
                    }}
                    role="menuitem"
                    type="button"
                  >
                    <LogOut size={14} />
                    Log out
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </aside>

      <main className="workspace">
        <header className="workspace-header">
          <div className="header-left">
            <button
              className="mobile-menu-button"
              onClick={() => setSidebarOpen((current) => !current)}
              type="button"
              aria-label="Toggle sidebar"
            >
              <Menu size={18} />
            </button>
            <div>
              <div className="header-title">{activeConversation?.title || 'New chat'}</div>
              <div className="header-subtitle">
                CompanyOS AI{' '}
                {isLoadingHistory ? (
                  'Loading your history…'
                ) : (
                  <>
                    <span className="status-dot" aria-hidden="true" /> Active
                  </>
                )}
              </div>
            </div>
          </div>
          <button className="ghost-button" type="button">
            Workspace overview
          </button>
        </header>

        <section className="chat-panel" aria-label="CompanyOS AI chat">
          {activeConversation && activeConversation.messages.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon">
                <Sparkles size={20} />
              </span>
              <p className="eyebrow">HOW CAN I HELP?</p>
              <h1>How can I help you today?</h1>
              <p>
                Your workplace assistant for company information and everyday
                operations.
              </p>
              <div className="suggestions" aria-label="Suggested prompts">
                {suggestions.map((suggestion) => (
                  <button
                    className="suggestion"
                    key={suggestion}
                    onClick={() => handleSuggestionClick(suggestion)}
                    type="button"
                  >
                    <MessageSquareText size={15} />
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="message-list" aria-live="polite">
              {activeConversation?.messages.map((message) => (
                <article
                  key={message.id}
                  className={`message message-${message.role}`}
                >
                  <div className="message-avatar" aria-hidden="true">
                    {message.role === 'assistant' ? <Bot size={17} /> : <UserRound size={17} />}
                  </div>

                  <div className="message-body">
                    <div className="message-meta">
                      <span>{message.role === 'assistant' ? 'CompanyOS AI' : 'You'}</span>
                      <time>{formatTime(message.createdAt)}</time>
                    </div>

                    {message.role === 'assistant' ? (
                      <div className="markdown-body">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            code({ children, className }) {
                              const match = /language-(\w+)/.exec(className || '')
                              const language = match ? match[1] : ''

                              if (!language) {
                                return <code className={className}>{children}</code>
                              }

                              return (
                                <SyntaxHighlighter
                                  language={language}
                                  PreTag="pre"
                                  style={oneDark}
                                  customStyle={{
                                    margin: '1rem 0',
                                    borderRadius: '12px',
                                    fontSize: '0.8rem',
                                  }}
                                >
                                  {String(children).replace(/\n$/, '')}
                                </SyntaxHighlighter>
                              )
                            },
                          }}
                        >
                          {message.content}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <div className="user-message-text">{message.content}</div>
                    )}

                    {message.role === 'assistant' && (
                      <div className="message-actions">
                        <button
                          className="message-action"
                          onClick={() => void handleCopy(message.content, message.id)}
                          type="button"
                          aria-label="Copy assistant response"
                        >
                          {copiedMessageId === message.id ? <Check size={14} /> : <Copy size={14} />}
                          {copiedMessageId === message.id ? 'Copied!' : 'Copy'}
                        </button>

                        <button
                          className="message-action"
                          onClick={() => handleRegenerate(message.id)}
                          type="button"
                        >
                          <LoaderCircle size={14} />
                          Regenerate
                        </button>

                        <button
                          className={`message-action ${
                            message.feedback === 'helpful' ? 'is-active' : ''
                          }`}
                          onClick={() => updateMessageFeedback(message.id, 'helpful')}
                          type="button"
                          aria-label="Mark response as helpful"
                        >
                          <ThumbsUp size={14} />
                          Helpful
                        </button>

                        <button
                          className={`message-action ${
                            message.feedback === 'not-helpful' ? 'is-active' : ''
                          }`}
                          onClick={() => updateMessageFeedback(message.id, 'not-helpful')}
                          type="button"
                          aria-label="Mark response as not helpful"
                        >
                          <ThumbsDown size={14} />
                          Not helpful
                        </button>
                      </div>
                    )}
                  </div>
                </article>
              ))}

              {isSending && (
                <article className="message message-assistant" role="status">
                  <div className="message-avatar" aria-hidden="true">
                    <Bot size={17} />
                  </div>
                  <div className="message-body">
                    <div className="message-meta">
                      <span>CompanyOS AI</span>
                    </div>
                    <div className="thinking-state">
                      <LoaderCircle size={15} className="spinner" />
                      Thinking…
                    </div>
                  </div>
                </article>
              )}
            </div>
          )}

          <div className="composer-wrap">
            {authError && (
              <div className="error-message" role="alert">
                {authError}
              </div>
            )}
            {error && (
              <div className="error-message" role="alert">
                {error}
              </div>
            )}

            <form className="composer" onSubmit={handleSend}>
              <textarea
                aria-label="Message CompanyOS AI"
                rows={1}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Ask CompanyOS AI about your work..."
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    if (draft.trim()) {
                      void submitMessage(draft)
                    }
                  }
                }}
              />
              <button
                aria-label="Send message"
                className="send-button"
                disabled={!draft.trim() || isSending}
                type="submit"
              >
                {isSending ? <LoaderCircle size={18} className="spinner" /> : <ArrowUp size={18} />}
              </button>
            </form>
            <p className="composer-note">AI can make mistakes. Verify important company information.</p>
          </div>
        </section>
      </main>

      {sidebarOpen && <button className="overlay" onClick={() => setSidebarOpen(false)} type="button" aria-label="Close sidebar" />}
    </div>
  )
}

export default App
