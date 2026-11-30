import { apiRequest } from './client'
import type {
  AnswerMode,
  ChatResponse,
  ConversationHistory,
  ConversationSummary,
} from '../types/chat'

export async function listConversations(): Promise<ConversationSummary[]> {
  return apiRequest<ConversationSummary[]>('/api/chat/conversations')
}

export async function getConversation(
  conversationId: string,
): Promise<ConversationHistory> {
  return apiRequest<ConversationHistory>(
    `/api/chat/conversations/${conversationId}`,
  )
}

export async function sendMessage(
  message: string,
  answerMode: AnswerMode,
  conversationId?: string,
): Promise<ChatResponse> {
  return apiRequest<ChatResponse>('/api/chat', {
    method: 'POST',
    body: JSON.stringify({
      message,
      answer_mode: answerMode,
      ...(conversationId ? { conversation_id: conversationId } : {}),
    }),
  })
}
