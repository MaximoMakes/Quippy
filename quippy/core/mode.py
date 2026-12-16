"""GameMode interface and registry for extensible party game modes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from .types import CommandResult, Phase, PlayerId, SpectatorId


class GameMode(ABC):
    mode_id: str
    display_name: str
    description: str
    min_players: int = 3
    max_players: int = 64

    @abstractmethod
    def get_phase(self) -> Phase: ...

    @abstractmethod
    def tick(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def handle_player_command(
        self, player_id: PlayerId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def handle_spectator_command(
        self, spectator_id: SpectatorId, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def handle_host_command(
        self, actor_id: str, cmd_type: str, payload: dict[str, Any]
    ) -> CommandResult: ...

    @abstractmethod
    def project_for_player(self, player_id: PlayerId) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_spectator(self, spectator_id: SpectatorId) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_presentation(self) -> dict[str, Any]: ...

    @abstractmethod
    def project_for_host(self) -> dict[str, Any]: ...


class ModeRegistry:
    def __init__(self) -> None:
        self._modes: dict[str, type[GameMode]] = {}

    def register(self, mode_cls: type[GameMode]) -> None:
        self._modes[mode_cls.mode_id] = mode_cls

    def get(self, mode_id: str) -> type[GameMode] | None:
        return self._modes.get(mode_id)

    def list_modes(self) -> list[dict[str, Any]]:
        return [
            {
                "id": cls.mode_id,
                "name": cls.display_name,
                "description": cls.description,
                "min_players": cls.min_players,
                "max_players": cls.max_players,
            }
            for cls in self._modes.values()
        ]
