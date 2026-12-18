package com.aifoundry.runtime.persistence.agent;

import org.springframework.jdbc.core.JdbcTemplate;

public final class FoundrySchemaV3TestFixture {

  private FoundrySchemaV3TestFixture() {}

  public static void create(JdbcTemplate jdbcTemplate) {
    jdbcTemplate.execute(
        """
        CREATE TABLE agent_definitions (
            agent_id TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL CHECK (length(trim(name)) > 0),
            description TEXT NOT NULL,
            instructions TEXT NOT NULL,
            model_json TEXT NOT NULL,
            tool_policy_json TEXT NOT NULL,
            status TEXT NOT NULL
                CHECK (status IN ('draft', 'active', 'archived')),
            version INTEGER NOT NULL CHECK (version >= 1),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_agent_definitions_status_updated
        ON agent_definitions(status, updated_at DESC)
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_agent_definitions_updated
        ON agent_definitions(updated_at DESC)
        """);

    jdbcTemplate.execute(
        """
        CREATE TABLE agent_executions (
            execution_id TEXT PRIMARY KEY NOT NULL,
            agent_id TEXT NOT NULL,
            state TEXT NOT NULL CHECK (
                state IN (
                    'queued', 'preparing', 'running',
                    'awaiting_approval', 'completed',
                    'failed', 'cancelled'
                )
            ),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            error TEXT,
            FOREIGN KEY (agent_id)
                REFERENCES agent_definitions(agent_id)
                ON DELETE RESTRICT,
            CHECK (updated_at >= created_at),
            CHECK (started_at IS NULL OR started_at >= created_at),
            CHECK (finished_at IS NULL OR finished_at >= created_at),
            CHECK (
                started_at IS NULL OR finished_at IS NULL
                OR finished_at >= started_at
            ),
            CHECK (
                (
                    state IN ('completed', 'failed', 'cancelled')
                    AND finished_at IS NOT NULL
                )
                OR (
                    state NOT IN ('completed', 'failed', 'cancelled')
                    AND finished_at IS NULL
                )
            ),
            CHECK (
                (
                    state = 'failed'
                    AND error IS NOT NULL
                    AND length(trim(error)) > 0
                )
                OR (
                    state != 'failed'
                    AND error IS NULL
                )
            ),
            CHECK (error IS NULL OR length(error) <= 2000)
        )
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_agent_executions_agent_created
        ON agent_executions(agent_id, created_at DESC)
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_agent_executions_state_updated
        ON agent_executions(state, updated_at DESC)
        """);

    jdbcTemplate.execute(
        """
        CREATE TABLE agent_execution_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence >= 1),
            event TEXT NOT NULL CHECK (
                event IN (
                    'run_started', 'state_changed', 'message_delta',
                    'approval_required', 'tool_started', 'tool_completed',
                    'run_completed', 'run_failed', 'run_cancelled'
                )
            ),
            state TEXT CHECK (
                state IS NULL OR state IN (
                    'queued', 'preparing', 'running',
                    'awaiting_approval', 'completed',
                    'failed', 'cancelled'
                )
            ),
            content TEXT,
            tool_id TEXT,
            tool_call_id TEXT,
            approval_id TEXT,
            error TEXT,
            occurred_at TEXT NOT NULL,
            FOREIGN KEY (execution_id)
                REFERENCES agent_executions(execution_id)
                ON DELETE RESTRICT,
            UNIQUE (execution_id, sequence),
            CHECK (content IS NULL OR length(content) <= 100000),
            CHECK (tool_id IS NULL OR length(tool_id) <= 128),
            CHECK (tool_call_id IS NULL OR length(tool_call_id) <= 128),
            CHECK (approval_id IS NULL OR length(approval_id) <= 128),
            CHECK (error IS NULL OR length(error) <= 2000),
            CHECK (
                event != 'message_delta'
                OR (
                    content IS NOT NULL
                    AND length(content) > 0
                )
            ),
            CHECK (
                event NOT IN ('tool_started', 'tool_completed')
                OR (
                    tool_id IS NOT NULL
                    AND length(trim(tool_id)) > 0
                    AND tool_call_id IS NOT NULL
                    AND length(trim(tool_call_id)) > 0
                )
            ),
            CHECK (
                event != 'approval_required'
                OR (
                    tool_id IS NOT NULL
                    AND length(trim(tool_id)) > 0
                    AND tool_call_id IS NOT NULL
                    AND length(trim(tool_call_id)) > 0
                    AND approval_id IS NOT NULL
                    AND length(trim(approval_id)) > 0
                )
            ),
            CHECK (event != 'state_changed' OR state IS NOT NULL),
            CHECK (
                event != 'run_failed'
                OR (
                    error IS NOT NULL
                    AND length(trim(error)) > 0
                )
            )
        )
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_agent_execution_events_execution_sequence
        ON agent_execution_events(execution_id, sequence)
        """);

    jdbcTemplate.execute(
        """
        CREATE TRIGGER trg_agent_execution_events_no_update
        BEFORE UPDATE ON agent_execution_events
        BEGIN
            SELECT RAISE(ABORT, 'agent execution events are append-only');
        END
        """);

    jdbcTemplate.execute(
        """
        CREATE TRIGGER trg_agent_execution_events_no_delete
        BEFORE DELETE ON agent_execution_events
        BEGIN
            SELECT RAISE(ABORT, 'agent execution events are append-only');
        END
        """);

    jdbcTemplate.execute("PRAGMA user_version = 3");
  }
}
