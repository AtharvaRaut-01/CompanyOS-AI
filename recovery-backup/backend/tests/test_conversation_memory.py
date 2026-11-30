import unittest

from app.services.conversation_memory import (
    ConversationContextMessage,
    build_contextual_retrieval_query,
    format_history_section,
    select_recent_history,
)


class ConversationMemoryTests(unittest.TestCase):
    def test_empty_history_stays_empty(self):
        self.assertEqual(
            select_recent_history([], token_budget=100, max_messages=20),
            [],
        )

    def test_history_respects_token_and_message_budgets(self):
        messages = [
            ConversationContextMessage("user", "Question one"),
            ConversationContextMessage("assistant", "Answer one"),
            ConversationContextMessage("user", "Question two"),
            ConversationContextMessage("assistant", "Answer two"),
            ConversationContextMessage("user", "Question three"),
            ConversationContextMessage("assistant", "Answer three"),
        ]
        selected = select_recent_history(
            messages,
            token_budget=25,
            max_messages=6,
            token_counter=lambda payload: len(payload.split()),
        )
        self.assertTrue(selected)
        self.assertEqual(selected[0].role, "user")
        self.assertLessEqual(
            len(format_history_section(selected).split()),
            25,
        )
        self.assertIn("Question three", [item.content for item in selected])
        self.assertNotIn("Question one", [item.content for item in selected])

    def test_long_history_is_limited_to_recent_complete_turns(self):
        messages = [
            item
            for turn in range(15)
            for item in (
                ConversationContextMessage("user", f"Question {turn}"),
                ConversationContextMessage("assistant", f"Answer {turn}"),
            )
        ]
        selected = select_recent_history(
            messages,
            token_budget=1000,
            max_messages=6,
            token_counter=lambda payload: len(payload.split()),
        )
        self.assertLessEqual(len(selected), 6)
        self.assertEqual(selected[0].role, "user")
        self.assertEqual(selected[-1].content, "Answer 14")
        self.assertNotIn("Question 0", [item.content for item in selected])

    def test_retrieval_query_uses_recent_user_questions_and_current_question(self):
        history = [
            ConversationContextMessage("user", "Annual leave allowance?"),
            ConversationContextMessage("assistant", "18 days."),
            ConversationContextMessage("user", "Is it prorated?"),
        ]
        query = build_contextual_retrieval_query(history, "What about probation?")
        self.assertIn("Annual leave allowance?", query)
        self.assertIn("Is it prorated?", query)
        self.assertIn("What about probation?", query)


if __name__ == "__main__":
    unittest.main()
