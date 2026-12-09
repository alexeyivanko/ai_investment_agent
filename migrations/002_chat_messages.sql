-- =========================================================
-- CHAT MESSAGES: история диалога с LLM-агентом
-- (сообщения хранятся в формате OpenAI chat completions)
-- =========================================================

CREATE TABLE chat_messages (
    id BIGSERIAL PRIMARY KEY,
    chat_id BIGINT NOT NULL,
    message JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_chat_messages_chat_id_id
ON chat_messages (chat_id, id);
