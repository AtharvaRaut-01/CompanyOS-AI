import { useState, type FormEvent } from 'react'
import {
  Bot,
  Building2,
  CircleArrowUp,
  LoaderCircle,
  MessageSquareText,
  Sparkles,
  UserRound,
} from 'lucide-react'
import './App.css'

type Message = {
  id: number
  role: 'user' | 'assistant'
  content: string
}

const suggestions = [
  'Help me plan my workday',
  'Summarize a project update',
  'Draft a professional email',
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

function App() {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = draft.trim()

    if (!message || isSending) {
      return
    }

    setDraft('')
    setError(null)
    setMessages((current) => [
      ...current,
      { id: Date.now(), role: 'user', content: message },
    ])
    setIsSending(true)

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

      setMessages((current) => [
        ...current,
        { id: Date.now(), role: 'assistant', content: responseText },
      ])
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

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="CompanyOS AI home">
          <span className="brand-mark">
            <Building2 size={20} strokeWidth={2.2} />
          </span>
          <span>
            <strong>CompanyOS</strong>
            <span className="brand-caption">AI WORKSPACE</span>
          </span>
        </a>
        <span className="workspace-label">Personal workspace</span>
      </header>

      <section className="chat-layout" aria-label="CompanyOS AI chat">
        <div className="conversation">
          {messages.length === 0 ? (
            <div className="welcome">
              <span className="welcome-icon">
                <Sparkles size={22} />
              </span>
              <p className="eyebrow">YOUR WORK, IN GOOD HANDS</p>
              <h1>What can I help you with?</h1>
              <p className="welcome-copy">
                Think through a challenge, get a first draft, or turn a busy
                day into a clear plan.
              </p>
              <div className="suggestions" aria-label="Suggested prompts">
                {suggestions.map((suggestion) => (
                  <button
                    className="suggestion"
                    key={suggestion}
                    onClick={() => setDraft(suggestion)}
                    type="button"
                  >
                    <MessageSquareText size={16} />
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="message-list" aria-live="polite">
              {messages.map((message) => (
                <article
                  className={`message message-${message.role}`}
                  key={message.id}
                >
                  <span className="message-avatar">
                    {message.role === 'assistant' ? (
                      <Bot size={18} />
                    ) : (
                      <UserRound size={18} />
                    )}
                  </span>
                  <div className="message-content">
                    <span className="message-author">
                      {message.role === 'assistant' ? 'CompanyOS AI' : 'You'}
                    </span>
                    <p>{message.content}</p>
                  </div>
                </article>
              ))}
              {isSending && (
                <div className="message message-assistant" role="status">
                  <span className="message-avatar">
                    <Bot size={18} />
                  </span>
                  <div className="message-content">
                    <span className="message-author">CompanyOS AI</span>
                    <p className="thinking">
                      <LoaderCircle size={16} className="spinner" />
                      Thinking…
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="composer-wrap">
          {error && (
            <p className="error-message" role="alert">
              {error}
            </p>
          )}
          <form className="composer" onSubmit={sendMessage}>
            <textarea
              aria-label="Message CompanyOS AI"
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Ask anything about your work…"
              rows={1}
              value={draft}
            />
            <button
              aria-label="Send message"
              className="send-button"
              disabled={!draft.trim() || isSending}
              type="submit"
            >
              {isSending ? (
                <LoaderCircle size={19} className="spinner" />
              ) : (
                <CircleArrowUp size={21} />
              )}
            </button>
          </form>
          <p className="composer-note">
            AI can make mistakes. Review important information before using it.
          </p>
        </div>
      </section>
    </main>
  )
}

export default App
