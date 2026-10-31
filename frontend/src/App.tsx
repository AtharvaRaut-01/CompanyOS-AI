import { useEffect, useMemo, useState, type FormEvent } from 'react'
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
  id: number
  role: 'user' | 'assistant'
  content: string
  createdAt: string
  feedback?: 'helpful' | 'not-helpful' | null
}

type Conversation = {
  id: number
  title: string
  updatedAt: string
  messages: Message[]
}

const suggestions = [
  'Help me understand the company leave policy.',
  'How do I raise an IT support request?',
  'Find information about employee benefits.',
  'Summarize the work-from-home policy.',
]

function getResponseText(payload: unknown): string | null {
  if (
    typeof payload === 'object' &&
    payload !== null &&
    'response' in payload &&
    typeof payload.response === 'string'
  ) {
    return payload.response
  }

  return null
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
    id: Date.now() + Math.random(),
    title,
    updatedAt: new Date().toISOString(),
    messages: [],
  }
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
  const [activeConversationId, setActiveConversationId] = useState<number>(
    conversations[0]?.id ?? 0,
  )
  const [draft, setDraft] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [copiedMessageId, setCopiedMessageId] = useState<number | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [now, setNow] = useState(() => Date.now())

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
      id: Date.now(),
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
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      })
      const payload: unknown = await response.json()

      if (!response.ok) {
        throw new Error(
          getErrorDetail(payload) ?? 'The request could not be completed.',
        )
      }

      const responseText = getResponseText(payload)
      if (responseText === null) {
        throw new Error('The server returned an unexpected response.')
      }

      const assistantMessage: Message = {
        id: Date.now() + 1,
        role: 'assistant',
        content: responseText,
        createdAt: new Date().toISOString(),
        feedback: null,
      }

      setConversations((current) =>
        current.map((conversation) => {
          if (conversation.id !== activeConversationId) {
            return conversation
          }

          return {
            ...conversation,
            updatedAt: new Date().toISOString(),
            messages: [...conversation.messages, assistantMessage],
          }
        }),
      )
    } catch (requestError) {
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

  function handleRegenerate(messageId: number) {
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

  async function handleCopy(content: string, messageId: number) {
    try {
      await navigator.clipboard.writeText(content)
      setCopiedMessageId(messageId)
      window.setTimeout(() => setCopiedMessageId((current) => (current === messageId ? null : current)), 1400)
    } catch {
      setError('Copy failed. Please copy the response manually.')
    }
  }

  function updateMessageFeedback(messageId: number, feedback: 'helpful' | 'not-helpful') {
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
                        onClick={() => {
                          setActiveConversationId(conversation.id)
                          setSidebarOpen(false)
                        }}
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
            <div className="avatar">AD</div>
            <div className="profile-meta">
              <span className="profile-name">Alicia Davis</span>
              <span className="profile-role">Operations Manager</span>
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
                  <button type="button" role="menuitem" className="menu-logout">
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
                CompanyOS AI <span className="status-dot" aria-hidden="true" /> Active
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
