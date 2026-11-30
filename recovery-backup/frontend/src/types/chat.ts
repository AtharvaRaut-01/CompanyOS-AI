export type AnswerMode = 'general' | 'grounded'

export type ResponseAnswerMode = AnswerMode | 'insufficient_evidence'

export type Citation = {
  document_id: string
  document_version_id: string
  chunk_id: string
  document_title: string
  page_number: number | null
  paragraph_number: number | null
  heading: string | null
}

export type ChatRequest = {
  message: string
  conversation_id?: string
  answer_mode: AnswerMode
}

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  answer_mode: ResponseAnswerMode
  citations: Citation[]
  created_at: string
}

export type ConversationSummary = {
  id: string
  title: string
  created_at: string
  updated_at: string
}

export type ConversationHistory = ConversationSummary & {
  messages: Message[]
}

export type ChatResponse = {
  response: string
  conversation_id: string
  answer_mode: ResponseAnswerMode
  citations: Citation[]
}
