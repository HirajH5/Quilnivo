CREATE EXTENSION IF NOT EXISTS vector;
SET LOCAL search_path TO public, extensions;
CREATE SCHEMA IF NOT EXISTS analyzer;
REVOKE ALL ON SCHEMA analyzer FROM PUBLIC;

CREATE TABLE IF NOT EXISTS analyzer.documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace text NOT NULL,
    digest text NOT NULL,
    name text NOT NULL,
    units integer NOT NULL,
    ocr_pages integer NOT NULL,
    tables jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace, digest)
);
CREATE TABLE IF NOT EXISTS analyzer.chunks (
    document_id uuid NOT NULL REFERENCES analyzer.documents(id) ON DELETE CASCADE,
    position integer NOT NULL,
    location text NOT NULL,
    content text NOT NULL,
    embedding vector(1024),
    PRIMARY KEY (document_id, position)
);
CREATE TABLE IF NOT EXISTS analyzer.conversations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace text NOT NULL,
    document_ids uuid[] NOT NULL,
    question text NOT NULL,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_lookup ON analyzer.conversations(workspace, id);
ALTER TABLE analyzer.documents ADD COLUMN IF NOT EXISTS sections jsonb;
ALTER TABLE analyzer.conversations ADD COLUMN IF NOT EXISTS turn_id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS conversations_turn ON analyzer.conversations(workspace, turn_id);
ALTER TABLE analyzer.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE analyzer.chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE analyzer.conversations ENABLE ROW LEVEL SECURITY;

-- All library queries run under this role for the duration of one transaction.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'quillnivo_runtime') THEN
        CREATE ROLE quillnivo_runtime NOLOGIN NOINHERIT;
        GRANT quillnivo_runtime TO CURRENT_USER;
    ELSIF EXISTS (SELECT FROM pg_roles WHERE rolname = 'quillnivo_runtime'
                  AND (rolcanlogin OR rolbypassrls OR rolsuper OR rolcreaterole)) THEN
        RAISE EXCEPTION 'Unexpected privileges on quillnivo_runtime';
    END IF;
END $$;
GRANT USAGE ON SCHEMA analyzer TO quillnivo_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON analyzer.documents, analyzer.chunks TO quillnivo_runtime;
GRANT SELECT, INSERT, DELETE ON analyzer.conversations TO quillnivo_runtime;

DROP POLICY IF EXISTS quillnivo_documents ON analyzer.documents;
CREATE POLICY quillnivo_documents ON analyzer.documents TO quillnivo_runtime
    USING (workspace = current_setting('quillnivo.account', true))
    WITH CHECK (workspace = current_setting('quillnivo.account', true));
DROP POLICY IF EXISTS quillnivo_chunks ON analyzer.chunks;
CREATE POLICY quillnivo_chunks ON analyzer.chunks TO quillnivo_runtime
    USING (EXISTS (SELECT 1 FROM analyzer.documents d WHERE d.id = document_id));
DROP POLICY IF EXISTS quillnivo_chats ON analyzer.conversations;
CREATE POLICY quillnivo_chats ON analyzer.conversations TO quillnivo_runtime
    USING (workspace = current_setting('quillnivo.account', true))
    WITH CHECK (workspace = current_setting('quillnivo.account', true));
