export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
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
}
