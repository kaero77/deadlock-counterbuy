"""One local match checkpoint. Only a user decision can activate it."""
import sqlite3
import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from . import coach
from .database import get_db, get_meta, set_meta
from .live_tracking import asset_index

KEY = "local_checkpoint_v1"
TTL = 3 * 3600


class Decision(BaseModel):
    token: str
    action: Literal["resume", "discard"]


class Context(BaseModel):
    hero: int | None = None
    owned: list[str] = Field(default_factory=list, max_length=16)
    side: Literal["left", "right"] | None = None
    team: Literal[0, 1] | None = None


class Event(BaseModel):
    hero: str
    event: str
    time: str


class Match(BaseModel):
    builds: dict[int, list[str]] = Field(min_length=1, max_length=7)
    slots: dict[int, int]
    context: Context
    timeline: list[Event] = Field(max_length=60)
    missing: dict[str, list[str]]
    uncertain: dict[str, list[str]]
    frame: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")

    def valid(self):
        heroes = asset_index()["heroes"]
        items = coach.recipes().keys()
        return (len(self.builds.keys() - {0}) <= 6
                and all(-6 <= h <= 0 or str(h) in heroes for h in self.builds)
                and all(1 <= s <= 6 and h in self.builds and h > 0 for s, h in self.slots.items())
                and len(set(self.slots.values())) == len(self.slots)
                and (self.context.hero is None or str(self.context.hero) in heroes)
                and all(len(keys) <= 16 and set(keys) <= items
                        for keys in [*self.builds.values(), self.context.owned])
                and all(k == str(int(k)) and int(k) in self.builds and set(v) <= set(self.builds[int(k)])
                        for flags in (self.missing, self.uncertain) for k, v in flags.items()))


class Saved(BaseModel):
    at: int
    match: Match

    def fresh(self):
        return 0 <= time.time() - self.at < TTL


class Recovery:
    def __init__(self, path):
        self.path = path
        self.pending = self.last = self.warning = None
        self.token = uuid4().hex

    def load(self):
        try:
            with get_db(self.path) as conn:
                raw = get_meta(conn, KEY)
            if not raw:
                return
            saved = Saved.model_validate_json(raw)
            if saved.fresh() and saved.match.valid():
                self.pending = saved
                self.last = saved.match
                return
        except (ValueError, sqlite3.Error):
            pass
        self.clear()

    def summary(self):
        if self.pending:
            builds = self.pending.match.builds
            return dict(token=self.token, at=self.pending.at, enemies=len(builds.keys() - {0}),
                        items=sum(map(len, builds.values())))

    def clear(self):
        self.pending = self.last = None
        self.write("")

    def write(self, data):
        try:
            with get_db(self.path) as conn:
                set_meta(conn, KEY, data)
            self.warning = None
        except sqlite3.Error:
            self.warning = "Could not update recovery data. A previous save may remain."

    def save(self, builds, slots, context, current, board):
        if not builds:
            if not self.pending and (self.last or self.warning):
                self.clear()
            return
        self.pending = None
        frame = board[1][0] if board and board[0] == context.get("session") else None
        match = Match(builds=builds, slots={s:h for s,h in slots.items() if h in builds},
                      context=context, frame=frame, timeline=current["timeline"],
                      missing=current["missing"], uncertain=current["uncertain"])
        if self.last == match and not self.warning:
            return
        self.last = match
        self.write(Saved(at=int(time.time()), match=match).model_dump_json(exclude_unset=True))
