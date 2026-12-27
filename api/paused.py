"""Where a coach question waits for its price: LangGraph's Postgres checkpointer, one owner at a time."""

from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from .db import set_owner


class PausedQuestions(PostgresSaver):
    """Opens a short connection for each read or write, so none is held during a model call.

    Row level security shows only the rows of `owner`. The tables come from our own migration.
    """

    def __init__(self, settings, owner):
        super().__init__(None)
        self.settings, self.owner = settings, owner

    def thread(self, answer_id):
        return f"{self.owner}:{answer_id}"

    def waiting(self, answer_id):
        return self.get_tuple({"configurable": {"thread_id": self.thread(answer_id)}}) is not None

    @contextmanager
    def _cursor(self, *, pipeline=False):
        with self.lock, self.settings.connect() as db:
            set_owner(db, self.owner)
            with db.cursor(binary=True, row_factory=dict_row) as cur:
                yield cur
