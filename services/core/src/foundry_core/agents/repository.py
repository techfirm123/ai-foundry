"""SQLite repository for agent definitions."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
)
from foundry_core.storage.database import SQLiteDatabase


class AgentRepositoryError(RuntimeError):
    """Base error for agent repository failures."""


class AgentAlreadyExistsError(AgentRepositoryError):
    """Raised when an agent identifier already exists."""


class AgentNotFoundError(AgentRepositoryError):
    """Raised when an agent definition cannot be found."""


class AgentVersionConflictError(AgentRepositoryError):
    """Raised when an agent was modified since it was read."""


class ArchivedAgentError(AgentRepositoryError):
    """Raised when an archived agent is modified."""


class AgentRepositoryIntegrityError(AgentRepositoryError):
    """Raised when a persisted agent record cannot be reconstructed."""


class SQLiteAgentRepository:
    """Persistent agent-definition repository."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database
        self._database.initialize()

    def create(self, definition: AgentDefinition) -> AgentDefinition:
        """Persist a new agent definition."""

        if definition.status != AgentDefinitionStatus.DRAFT:
            raise ValueError("New agent definitions must start in draft status.")

        try:
            with self._database.connection() as connection:
                connection.execute(
                    """
                    INSERT INTO agent_definitions (
                        agent_id,
                        name,
                        description,
                        instructions,
                        model_json,
                        tool_policy_json,
                        status,
                        version,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._serialize_definition(definition),
                )

        except sqlite3.IntegrityError as error:
            raise AgentAlreadyExistsError(
                f"Agent '{definition.agent_id}' already exists."
            ) from error

        except sqlite3.Error as error:
            raise AgentRepositoryError(
                f"Unable to persist agent '{definition.agent_id}': {error}"
            ) from error

        return definition

    def get(self, agent_id: str) -> AgentDefinition | None:
        """Retrieve an agent definition by its stable identifier."""

        try:
            with self._database.connection() as connection:
                row = connection.execute(
                    """
                    SELECT *
                    FROM agent_definitions
                    WHERE agent_id = ?
                    """,
                    (agent_id,),
                ).fetchone()

            return self._deserialize_definition(row) if row is not None else None

        except sqlite3.Error as error:
            raise AgentRepositoryError(f"Unable to retrieve agent '{agent_id}': {error}") from error

    def list(
        self,
        *,
        status: AgentDefinitionStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AgentDefinition]:
        """Return agent definitions with deterministic pagination."""

        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200.")

        if offset < 0:
            raise ValueError("offset cannot be negative.")

        try:
            with self._database.connection() as connection:
                if status is None:
                    rows = connection.execute(
                        """
                        SELECT *
                        FROM agent_definitions
                        ORDER BY updated_at DESC, agent_id ASC
                        LIMIT ? OFFSET ?
                        """,
                        (limit, offset),
                    ).fetchall()
                else:
                    rows = connection.execute(
                        """
                        SELECT *
                        FROM agent_definitions
                        WHERE status = ?
                        ORDER BY updated_at DESC, agent_id ASC
                        LIMIT ? OFFSET ?
                        """,
                        (status.value, limit, offset),
                    ).fetchall()

            return [self._deserialize_definition(row) for row in rows]

        except sqlite3.Error as error:
            raise AgentRepositoryError(f"Unable to list agent definitions: {error}") from error

    def update(
        self,
        definition: AgentDefinition,
        *,
        expected_version: int,
    ) -> AgentDefinition:
        """Update an agent definition using optimistic concurrency.

        The caller must supply a definition with version exactly one
        greater than expected_version. An archived definition is immutable.
        """

        if expected_version < 1:
            raise ValueError("expected_version must be at least 1.")

        if definition.version != expected_version + 1:
            raise ValueError("Updated definition version must be expected_version + 1.")

        try:
            with self._database.connection() as connection:
                connection.execute("BEGIN IMMEDIATE")

                current = connection.execute(
                    """
                    SELECT status, version
                    FROM agent_definitions
                    WHERE agent_id = ?
                    """,
                    (definition.agent_id,),
                ).fetchone()

                if current is None:
                    raise AgentNotFoundError(f"Agent '{definition.agent_id}' was not found.")

                if current["status"] == AgentDefinitionStatus.ARCHIVED.value:
                    raise ArchivedAgentError(
                        f"Archived agent '{definition.agent_id}' cannot be modified."
                    )

                if int(current["version"]) != expected_version:
                    raise AgentVersionConflictError(
                        f"Agent '{definition.agent_id}' has changed. "
                        f"Expected version {expected_version}; "
                        f"current version is {current['version']}."
                    )

                values = self._serialize_definition(definition)

                cursor = connection.execute(
                    """
                    UPDATE agent_definitions
                    SET
                        name = ?,
                        description = ?,
                        instructions = ?,
                        model_json = ?,
                        tool_policy_json = ?,
                        status = ?,
                        version = ?,
                        created_at = ?,
                        updated_at = ?
                    WHERE agent_id = ? AND version = ?
                    """,
                    (
                        values[1],
                        values[2],
                        values[3],
                        values[4],
                        values[5],
                        values[6],
                        values[7],
                        values[8],
                        values[9],
                        definition.agent_id,
                        expected_version,
                    ),
                )

                if cursor.rowcount != 1:
                    raise AgentVersionConflictError(
                        f"Agent '{definition.agent_id}' was modified concurrently."
                    )

                connection.commit()

            return definition

        except (
            AgentNotFoundError,
            ArchivedAgentError,
            AgentVersionConflictError,
        ):
            raise

        except sqlite3.Error as error:
            raise AgentRepositoryError(
                f"Unable to update agent '{definition.agent_id}': {error}"
            ) from error

    @staticmethod
    def _serialize_definition(
        definition: AgentDefinition,
    ) -> tuple[Any, ...]:
        """Convert a validated definition into SQLite column values."""

        return (
            definition.agent_id,
            definition.name,
            definition.description,
            definition.instructions,
            json.dumps(
                definition.model.model_dump(mode="json"),
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            json.dumps(
                definition.tool_policy.model_dump(mode="json"),
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            definition.status.value,
            definition.version,
            definition.created_at.astimezone(UTC).isoformat(),
            definition.updated_at.astimezone(UTC).isoformat(),
        )

    @staticmethod
    def _deserialize_definition(
        row: sqlite3.Row,
    ) -> AgentDefinition:
        """Reconstruct and validate an agent definition from SQLite."""

        try:
            model = json.loads(row["model_json"])
            tool_policy = json.loads(row["tool_policy_json"])

            return AgentDefinition.model_validate(
                {
                    "agent_id": row["agent_id"],
                    "name": row["name"],
                    "description": row["description"],
                    "instructions": row["instructions"],
                    "model": model,
                    "tool_policy": tool_policy,
                    "status": row["status"],
                    "version": row["version"],
                    "created_at": datetime.fromisoformat(row["created_at"]),
                    "updated_at": datetime.fromisoformat(row["updated_at"]),
                }
            )

        except (KeyError, TypeError, ValueError) as error:
            raise AgentRepositoryIntegrityError(
                "A persisted agent definition is invalid or corrupted."
            ) from error
