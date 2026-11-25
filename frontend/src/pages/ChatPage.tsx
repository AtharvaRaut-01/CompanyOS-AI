import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import {
  ArrowUp,
  BookOpen,
  Bot,
  Check,
  Copy,
  FileText,
  LoaderCircle,
  MessageSquareText,
  Plus,
  Search,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  UserRound,
  X,
} from 'lucide-react'
import { ApiError } from '../api/client'
import { getConversation, listConversations, sendMessage } from '../api/chat'
import { getDocumentChunk } from '../api/documents'
import { useAuth } from '../auth/useAuth'
import type {
  AnswerMode,
  Citation,
  ConversationHistory,
  ConversationSummary,
  ResponseAnswerMode,
} from '../types/chat'
import type { DocumentChunkInspection } from '../types/documents'
import '../App.css'

type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  createdAt: string
  answerMode: ResponseAnswerMode
  citations: Citation[]
  feedback?: 'helpful' | 'not-helpful' | null
}

type Conversation = {
  id: string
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

function fromSummary(item: ConversationSummary): Conversation {
  return {
    id: item.id,
    title: item.title,
    updatedAt: item.updated_at,
    messages: [],
  }
}

function fromHistory(item: ConversationHistory): Conversation {
  return {
    ...fromSummary(item),
    messages: item.messages.map((message) => ({
      id: message.id,
      role: message.role,
      content: message.content,
      createdAt: message.created_at,
      answerMode: message.answer_mode,
      citations: message.citations,
    })),
  }
}

function uniqueCitations(citations: Citation[]): Citation[] {
  const seenChunkIds = new Set<string>()
  return citations.filter((citation) => {
    if (seenChunkIds.has(citation.chunk_id)) return false
    seenChunkIds.add(citation.chunk_id)
    return true
  })
}

export default function ChatPage() {
  const { isLoading } = useAuth()
  const [conversations, setConversations] = useState<Conversation[]>([
    createConversation('New chat'),
  ])
  const [activeConversationId, setActiveConversationId] = useState(
    conversations[0]?.id ?? '',
  )
  const [draft, setDraft] = useState('')
  const [answerMode, setAnswerMode] = useState<AnswerMode>('general')
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isLoadingHistory, setIsLoadingHistory] = useState(true)
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [now, setNow] = useState(() => Date.now())
  const [sourceInspection, setSourceInspection] = useState<DocumentChunkInspection | null>(null)
  const [isLoadingSource, setIsLoadingSource] = useState(false)
  const [sourceError, setSourceError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const history = await listConversations()
        if (cancelled) return

        const next = history.length
          ? history.map(fromSummary)
          : [createConversation('New chat')]
        setConversations(next)
        setActiveConversationId(next[0].id)

        if (history.length) {
          const selectedHistory = await getConversation(next[0].id)
          if (!cancelled) {
            setConversations((current) =>
              current.map((conversation) =>
                conversation.id === selectedHistory.id
                  ? fromHistory(selectedHistory)
                  : conversation,
              ),
            )
          }
        }
      } catch (loadError: unknown) {
        if (!cancelled) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Could not load your chat history.',
          )
        }
      } finally {
        if (!cancelled) setIsLoadingHistory(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60000)
    return () => window.clearInterval(timer)
  }, [])

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ??
    conversations[0]

  const filteredConversations = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return query
      ? conversations.filter((conversation) =>
          conversation.title.toLowerCase().includes(query),
        )
      : conversations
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
      if (diffDays === 0) groups.today.push(conversation)
      else if (diffDays === 1) groups.yesterday.push(conversation)
      else if (diffDays <= 7) groups.last7days.push(conversation)
      else groups.older.push(conversation)
    }
    return groups
  }, [filteredConversations, now])

  async function submitMessage(
    message: string,
    replaceLastAssistant = false,
    requestAnswerMode: AnswerMode = answerMode,
  ) {
    if (!message.trim() || isSending) return

    const requestConversationId = activeConversationId
    const userMessage: Message = {
      id: `local-${Date.now()}-user`,
      role: 'user',
      content: message,
      createdAt: new Date().toISOString(),
      answerMode: 'general',
      citations: [],
    }
    setError(null)
    setDraft('')
    setIsSending(true)
    setConversations((current) =>
      current.map((conversation) => {
        if (conversation.id !== requestConversationId) return conversation
        const nextMessages = replaceLastAssistant
          ? conversation.messages.filter(
              (item) =>
                item.role !== 'assistant' ||
                item.id !== conversation.messages.at(-1)?.id,
            )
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
      const response = await sendMessage(
        message,
        requestAnswerMode,
        isServerConversationId(requestConversationId)
          ? requestConversationId
          : undefined,
      )
      const assistantMessage: Message = {
        id: `local-${Date.now()}-assistant`,
        role: 'assistant',
        content: response.response,
        createdAt: new Date().toISOString(),
        answerMode: response.answer_mode,
        citations: response.citations,
        feedback: null,
      }
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === requestConversationId
            ? {
                ...conversation,
                id: response.conversation_id,
                updatedAt: new Date().toISOString(),
                messages: [...conversation.messages, assistantMessage],
              }
            : conversation,
        ),
      )
      setActiveConversationId((current) =>
        current === requestConversationId ? response.conversation_id : current,
      )
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 401) return
      if (requestError instanceof ApiError && requestError.status === 422) {
        setConversations((current) =>
          current.map((conversation) =>
            conversation.id === requestConversationId
              ? {
                  ...conversation,
                  messages: conversation.messages.filter(
                    (item) => item.id !== userMessage.id,
                  ),
                }
              : conversation,
          ),
        )
        setDraft(message)
      }
      setError(
        requestError instanceof ApiError && requestError.status === 422
          ? 'Enter a message containing text and no more than 8,000 characters.'
          : requestError instanceof TypeError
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

  function handleNewChat() {
    const nextConversation = createConversation('New chat')
    setConversations((current) => [nextConversation, ...current])
    setActiveConversationId(nextConversation.id)
    setDraft('')
    setError(null)
  }

  async function handleSelectConversation(conversationId: string) {
    setActiveConversationId(conversationId)
    const selected = conversations.find((item) => item.id === conversationId)
    if (!selected || selected.messages.length || !isServerConversationId(conversationId)) {
      return
    }
    try {
      const history = await getConversation(conversationId)
      setConversations((current) =>
        current.map((item) =>
          item.id === conversationId ? fromHistory(history) : item,
        ),
      )
    } catch (historyError) {
      if (historyError instanceof ApiError && historyError.status === 401) return
      setError(
        historyError instanceof Error
          ? historyError.message
          : 'Could not load this conversation.',
      )
    }
  }

  function handleRegenerate(messageId: string) {
    const currentMessages = activeConversation?.messages ?? []
    const responseToRegenerate = currentMessages.find(
      (item) => item.id === messageId && item.role === 'assistant',
    )
    const messageToResend = currentMessages
      .slice()
      .reverse()
      .find((item) => item.role === 'user' && item.id !== messageId)
    if (!messageToResend) return

    const assistantMessage = currentMessages.at(-1)
    if (assistantMessage?.role === 'assistant') {
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === activeConversationId
            ? {
                ...conversation,
                messages: conversation.messages.filter(
                  (item) => item.id !== assistantMessage.id,
                ),
              }
            : conversation,
        ),
      )
    }
    void submitMessage(
      messageToResend.content,
      true,
      responseToRegenerate?.answerMode === 'grounded' ||
        responseToRegenerate?.answerMode === 'insufficient_evidence'
        ? 'grounded'
        : 'general',
    )
  }

  async function handleCopy(content: string, messageId: string) {
    try {
      await navigator.clipboard.writeText(content)
      setCopiedMessageId(messageId)
      window.setTimeout(
        () =>
          setCopiedMessageId((current) =>
            current === messageId ? null : current,
          ),
        1400,
      )
    } catch {
      setError('Copy failed. Please copy the response manually.')
    }
  }

  async function inspectCitation(citation: Citation) {
    setSourceInspection(null)
    setSourceError(null)
    setIsLoadingSource(true)
    try {
      const source = await getDocumentChunk(
        citation.document_id,
        citation.document_version_id,
        citation.chunk_id,
      )
      setSourceInspection(source)
    } catch (requestError) {
      setSourceError(
        requestError instanceof ApiError && requestError.status === 404
          ? 'This source is no longer available to you.'
          : requestError instanceof Error
            ? requestError.message
            : 'Could not load this source excerpt.',
      )
    } finally {
      setIsLoadingSource(false)
    }
  }

  function closeSourceInspection() {
    setSourceInspection(null)
    setSourceError(null)
    setIsLoadingSource(false)
  }

  function updateMessageFeedback(
    messageId: string,
    feedback: 'helpful' | 'not-helpful',
  ) {
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === activeConversationId
          ? {
              ...conversation,
              messages: conversation.messages.map((message) =>
                message.id === messageId
                  ? {
                      ...message,
                      feedback:
                        message.feedback === feedback ? null : feedback,
                    }
                  : message,
              ),
            }
          : conversation,
      ),
    )
  }

  const groupLabels = {
    today: 'Today',
    yesterday: 'Yesterday',
    last7days: 'Previous 7 days',
    older: 'Older',
  }

  const historySidebar = (
    <aside className="chat-history-sidebar" aria-label="Conversation history">
      <label className="search-box chat-search" aria-label="Search conversations">
        <Search size={14} />
        <input
          value={searchQuery}
          onChange={(event) => setSearchQuery(event.target.value)}
          placeholder="Search conversations"
          type="search"
        />
      </label>
      <button className="new-chat-button" onClick={handleNewChat} type="button">
        <Plus size={16} />
        <span>New Chat</span>
      </button>
      <div className="section-heading-row">Recent conversations</div>
      <div className="conversation-list" role="list">
        {isLoadingHistory ? (
          <p className="empty-history" role="status">Loading your history…</p>
        ) : filteredConversations.length === 0 ? (
          <p className="empty-history">No conversations match your search.</p>
        ) : (
          (Object.keys(groupLabels) as Array<keyof typeof groupedConversations>).map(
            (groupName) => {
              const items = groupedConversations[groupName]
              if (!items.length) return null
              return (
                <div key={groupName} className="conversation-group">
                  <div className="group-label">{groupLabels[groupName]}</div>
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
                    </button>
                  ))}
                </div>
              )
            },
          )
        )}
      </div>
    </aside>
  )

  return (
    <main className="workspace chat-workspace">
      {document.getElementById('chat-history-slot') &&
        createPortal(historySidebar, document.getElementById('chat-history-slot')!)}

      <section className="chat-content">
        <header className="workspace-header">
          <div>
            <div className="header-title">
              {activeConversation?.title || 'New chat'}
            </div>
            <div className="header-subtitle">
              CompanyOS AI{' '}
              {isLoading ? (
                'Restoring session…'
              ) : (
                <>
                  <span className="status-dot" aria-hidden="true" /> Active
                </>
              )}
            </div>
          </div>
        </header>

        <section className="chat-panel" aria-label="CompanyOS AI chat">
          {activeConversation && activeConversation.messages.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon"><Sparkles size={20} /></span>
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
                    onClick={() => setDraft(suggestion)}
                    type="button"
                  >
                    <MessageSquareText size={15} />
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="message-scroll-area">
              <div className="message-list" aria-live="polite">
              {activeConversation?.messages.map((message) => (
                <article
                  key={message.id}
                  className={`message message-${message.role}${
                    message.answerMode === 'insufficient_evidence'
                      ? ' message-insufficient-evidence'
                      : ''
                  }`}
                >
                  <div className="message-avatar" aria-hidden="true">
                    {message.role === 'assistant' ? (
                      <Bot size={17} />
                    ) : (
                      <UserRound size={17} />
                    )}
                  </div>
                  <div className="message-body">
                    <div className="message-meta">
                      <span>{message.role === 'assistant' ? 'CompanyOS AI' : 'You'}</span>
                      <time>{formatTime(message.createdAt)}</time>
                    </div>
                    {message.role === 'assistant' ? (
                      <>
                        {message.answerMode === 'insufficient_evidence' && (
                          <div className="evidence-status">
                            Insufficient document evidence
                          </div>
                        )}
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
                        {message.answerMode === 'grounded' &&
                          uniqueCitations(message.citations).length > 0 && (
                            <section
                              className="message-sources"
                              aria-label="Sources"
                            >
                              <h2><BookOpen size={14} /> Sources</h2>
                              <ul>
                                {uniqueCitations(message.citations).map((citation) => {
                                  const location = [
                                    citation.page_number !== null
                                      ? `Page ${citation.page_number}`
                                      : null,
                                    citation.paragraph_number !== null
                                      ? `Paragraph ${citation.paragraph_number}`
                                      : null,
                                  ].filter((part): part is string => part !== null)
                                  return (
                                    <li key={citation.chunk_id}>
                                      <button
                                        className="source-link"
                                        onClick={() => void inspectCitation(citation)}
                                        type="button"
                                      >
                                      <span className="source-title">
                                        {citation.document_title}
                                      </span>
                                      {(location.length > 0 || citation.heading) && (
                                        <span className="source-location">
                                          {[...location, citation.heading]
                                            .filter((part): part is string => Boolean(part))
                                            .join(' · ')}
                                        </span>
                                      )}
                                      </button>
                                    </li>
                                  )
                                })}
                              </ul>
                            </section>
                          )}
                      </>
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
                          className={`message-action ${message.feedback === 'helpful' ? 'is-active' : ''}`}
                          onClick={() => updateMessageFeedback(message.id, 'helpful')}
                          type="button"
                          aria-label="Mark response as helpful"
                        >
                          <ThumbsUp size={14} />
                          Helpful
                        </button>
                        <button
                          className={`message-action ${message.feedback === 'not-helpful' ? 'is-active' : ''}`}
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
                  <div className="message-avatar" aria-hidden="true"><Bot size={17} /></div>
                  <div className="message-body">
                    <div className="message-meta"><span>CompanyOS AI</span></div>
                    <div className="thinking-state">
                      <LoaderCircle size={15} className="spinner" />
                      Thinking…
                    </div>
                  </div>
                </article>
              )}
              </div>
            </div>
          )}

          <div className="composer-wrap">
            {error && <div className="error-message" role="alert">{error}</div>}
            <div className="chat-mode-selector" role="group" aria-label="Answer mode">
              <button
                aria-pressed={answerMode === 'general'}
                className={`chat-mode-button${answerMode === 'general' ? ' active' : ''}`}
                onClick={() => setAnswerMode('general')}
                type="button"
              >
                General
              </button>
              <button
                aria-pressed={answerMode === 'grounded'}
                className={`chat-mode-button${answerMode === 'grounded' ? ' active' : ''}`}
                onClick={() => setAnswerMode('grounded')}
                type="button"
              >
                Company Documents
              </button>
            </div>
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
                    if (draft.trim()) void submitMessage(draft)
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
            <p className="composer-note">
              AI can make mistakes. Verify important company information.
            </p>
          </div>
        </section>
      </section>
      {(isLoadingSource || sourceInspection || sourceError) && (
        <div className="source-inspector-backdrop" role="presentation">
          <aside
            aria-label="Source excerpt"
            aria-modal="true"
            className="source-inspector"
            role="dialog"
          >
            <header className="source-inspector-header">
              <div>
                <p className="eyebrow">DOCUMENT EVIDENCE</p>
                <h2>{sourceInspection?.document_title ?? 'Source excerpt'}</h2>
              </div>
              <button
                aria-label="Close source excerpt"
                className="source-inspector-close"
                onClick={closeSourceInspection}
                type="button"
              >
                <X size={18} />
              </button>
            </header>
            {isLoadingSource ? (
              <p className="source-inspector-state" role="status">
                <LoaderCircle className="spinner" size={17} /> Loading source excerpt…
              </p>
            ) : sourceError ? (
              <p className="source-inspector-state source-inspector-error" role="alert">
                {sourceError}
              </p>
            ) : sourceInspection ? (
              <div className="source-inspector-content">
                <div className="source-inspector-meta">
                  <span><FileText size={14} /> Version {sourceInspection.version_number}</span>
                  {sourceInspection.page_number !== null && <span>Page {sourceInspection.page_number}</span>}
                  {sourceInspection.paragraph_number !== null && <span>Paragraph {sourceInspection.paragraph_number}</span>}
                </div>
                {sourceInspection.heading && <h3>{sourceInspection.heading}</h3>}
                <p className="source-excerpt">{sourceInspection.text}</p>
              </div>
            ) : null}
          </aside>
        </div>
      )}
    </main>
  )
}
